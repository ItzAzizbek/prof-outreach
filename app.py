"""Local web app: serves the UI and a small JSON API, and runs the outreach worker."""

import json
import os

from flask import Flask, abort, jsonify, request, send_from_directory

from outreach import engine as engine_module
from outreach import mailer
from outreach import settings as settings_store
from outreach.db import connect, init_db, log, now_iso, row_to_dict

HOST = "127.0.0.1"  # local only: this app holds your Gmail password
PORT = int(os.environ.get("PORT", "5050"))
MAX_UNIVERSITIES = 30
MAX_PER_UNIVERSITY = 25
MAX_FOLLOW_UPS = 3
ACTIVITY_LIMIT = 200

app = Flask(__name__, static_folder="static", static_url_path="/static")
engine = engine_module.Engine()


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


# Settings -------------------------------------------------------------------

@app.get("/api/settings")
def get_settings():
    values = settings_store.load()
    return jsonify(settings=settings_store.public_view(values),
                   missing=settings_store.missing_requirements(values))


@app.put("/api/settings")
def put_settings():
    settings_store.save(request.get_json(force=True))
    engine.wake()
    return get_settings()


@app.delete("/api/settings/secrets/<key>")
def remove_secret(key: str):
    try:
        settings_store.remove_secret(key)
    except KeyError:
        abort(404)
    return get_settings()


@app.post("/api/settings/check-gmail")
def check_gmail():
    values = settings_store.load()
    try:
        mailer.check_login(values["gmail_address"], values["gmail_app_password"])
    except mailer.MailError as error:
        return jsonify(ok=False, error=str(error)), 400
    return jsonify(ok=True)


# Campaigns ------------------------------------------------------------------

@app.get("/api/campaigns")
def list_campaigns():
    with connect() as conn:
        rows = conn.execute("SELECT * FROM campaigns ORDER BY id DESC").fetchall()
        counts = conn.execute(
            "SELECT campaign_id, status, count(*) AS total FROM professors GROUP BY campaign_id, status"
        ).fetchall()
    campaigns = [row_to_dict(row, ("universities", "fields")) for row in rows]
    for campaign in campaigns:
        campaign["counts"] = {c["status"]: c["total"] for c in counts if c["campaign_id"] == campaign["id"]}
    return jsonify(campaigns=campaigns)


@app.post("/api/campaigns")
def create_campaign():
    form = request.get_json(force=True)
    try:
        campaign = _validated_campaign(form)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    with connect() as conn:
        cursor = conn.execute(
            "INSERT INTO campaigns (name, universities, fields, per_university, seniority, pitch, "
            "follow_ups, follow_up_days, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)",
            (campaign["name"], json.dumps(campaign["universities"]), json.dumps(campaign["fields"]),
             campaign["per_university"], campaign["seniority"], campaign["pitch"],
             campaign["follow_ups"], campaign["follow_up_days"], now_iso()),
        )
    return jsonify(id=cursor.lastrowid), 201


def _validated_campaign(form: dict) -> dict:
    universities = _clean_lines(form.get("universities", ""))
    fields = _clean_lines(form.get("fields", ""))
    if not form.get("name", "").strip():
        raise ValueError("Give the campaign a name.")
    if not 1 <= len(universities) <= MAX_UNIVERSITIES:
        raise ValueError(f"Add between 1 and {MAX_UNIVERSITIES} universities, one per line.")
    if not fields:
        raise ValueError("Add at least one research field.")
    if form.get("seniority") not in engine_module.openalex.SENIORITY_FILTERS:
        raise ValueError("Pick who to prioritize.")
    return {
        "name": form["name"].strip(),
        "universities": universities,
        "fields": fields,
        "per_university": _bounded_int(form.get("per_university"), 1, MAX_PER_UNIVERSITY, "Professors per university"),
        "seniority": form["seniority"],
        "pitch": form.get("pitch", "").strip(),
        "follow_ups": _bounded_int(form.get("follow_ups"), 0, MAX_FOLLOW_UPS, "Follow-ups"),
        "follow_up_days": _bounded_int(form.get("follow_up_days"), 2, 30, "Days between emails"),
    }


def _clean_lines(text: str) -> list:
    return list(dict.fromkeys(line.strip() for line in str(text).splitlines() if line.strip()))


def _bounded_int(value, low: int, high: int, label: str) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a whole number.") from None
    if not low <= number <= high:
        raise ValueError(f"{label} must be between {low} and {high}.")
    return number


@app.post("/api/campaigns/<int:campaign_id>/start")
def start_campaign(campaign_id: int):
    missing = settings_store.missing_requirements(settings_store.load())
    if missing:
        return jsonify(error="Finish Settings first.", missing=missing), 400
    _set_campaign_status(campaign_id, "running")
    log(f"Campaign {_campaign_name(campaign_id)} started.")
    engine.wake()
    return jsonify(ok=True)


@app.post("/api/campaigns/<int:campaign_id>/pause")
def pause_campaign(campaign_id: int):
    _set_campaign_status(campaign_id, "paused")
    log(f"Campaign {_campaign_name(campaign_id)} paused.")
    return jsonify(ok=True)


@app.delete("/api/campaigns/<int:campaign_id>")
def delete_campaign(campaign_id: int):
    name = _campaign_name(campaign_id)
    with connect() as conn:
        conn.execute("DELETE FROM campaigns WHERE id = ?", (campaign_id,))
    log(f"Campaign {name} deleted.")
    return jsonify(ok=True)


def _set_campaign_status(campaign_id: int, status: str) -> None:
    with connect() as conn:
        updated = conn.execute("UPDATE campaigns SET status = ? WHERE id = ?", (status, campaign_id)).rowcount
    if not updated:
        abort(404)


def _campaign_name(campaign_id: int) -> str:
    with connect() as conn:
        row = conn.execute("SELECT name FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
    if not row:
        abort(404)
    return f"“{row['name']}”"


# Professors -----------------------------------------------------------------

@app.get("/api/campaigns/<int:campaign_id>/professors")
def list_professors(campaign_id: int):
    with connect() as conn:
        professors = conn.execute(
            "SELECT * FROM professors WHERE campaign_id = ? ORDER BY updated_at DESC", (campaign_id,)
        ).fetchall()
        messages = conn.execute(
            "SELECT messages.* FROM messages JOIN professors ON professors.id = messages.professor_id "
            "WHERE professors.campaign_id = ? ORDER BY messages.step", (campaign_id,)
        ).fetchall()
    result = [row_to_dict(row, ("topics", "papers")) for row in professors]
    for professor in result:
        professor.pop("hint_papers", None)
        professor["messages"] = [dict(m) for m in messages if m["professor_id"] == professor["id"]]
    return jsonify(professors=result)


@app.post("/api/campaigns/<int:campaign_id>/professors")
def add_professor(campaign_id: int):
    form = request.get_json(force=True)
    name, university = form.get("name", "").strip(), form.get("university", "").strip()
    if not name or not university:
        return jsonify(error="Name and university are both needed."), 400
    with connect() as conn:
        conn.execute(
            "INSERT INTO professors (campaign_id, source_id, name, university, email, status, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'found', ?, ?)",
            (campaign_id, f"manual:{name.lower()}|{university.lower()}", name, university,
             form.get("email", "").strip().lower(), now_iso(), now_iso()),
        )
    engine.wake()
    return jsonify(ok=True), 201


@app.post("/api/professors/<int:professor_id>/<action>")
def change_professor(professor_id: int, action: str):
    statuses = {"replied": "replied", "stop": "stopped"}
    if action == "retry":
        with connect() as conn:
            conn.execute("UPDATE professors SET status = 'found', note = '' WHERE id = ? AND status = 'failed'",
                         (professor_id,))
        engine.wake()
        return jsonify(ok=True)
    if action not in statuses:
        abort(404)
    engine_module.stop_professor(professor_id, statuses[action])
    return jsonify(ok=True)


# Activity -------------------------------------------------------------------

@app.get("/api/activity")
def activity():
    with connect() as conn:
        rows = conn.execute("SELECT * FROM activity ORDER BY id DESC LIMIT ?", (ACTIVITY_LIMIT,)).fetchall()
    return jsonify(activity=[dict(row) for row in rows])


def main() -> None:
    init_db()
    engine.start()
    print(f"Professor outreach is running at http://{HOST}:{PORT}")
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
