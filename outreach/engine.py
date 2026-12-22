"""The background worker that moves every professor through the pipeline.

found -> checking -> ready -> queued -> contacted -> finished
                  \\-> skipped                  \\-> replied / bounced
Each tick does a little of every stage, so one slow call never blocks sending.
"""

import json
import threading
import traceback
from datetime import datetime, timedelta, timezone

from . import ai, mailer, openalex
from . import settings as settings_store
from .db import connect, log, now_iso

TICK_SECONDS = 20
CHECKS_PER_TICK = 2
DRAFTS_PER_TICK = 2
REPLY_CHECK_MINUTES = 10
REPLY_WATCH_DAYS = 30
SEND_RETRY_MINUTES = 30
MIN_FIT_SCORE = 5
CANDIDATES_PER_SLOT = 3  # OpenAlex lists more people than will pass the web check

CONTACT_STATUSES = ("queued", "contacted", "finished", "replied", "bounced", "stopped")


class Engine:
    def __init__(self):
        self._wake = threading.Event()
        self._last_reply_check = datetime.min.replace(tzinfo=timezone.utc)

    def start(self) -> None:
        threading.Thread(target=self._run_forever, name="outreach-engine", daemon=True).start()

    def wake(self) -> None:
        self._wake.set()

    def _run_forever(self) -> None:
        while True:
            try:
                self.tick()
            except Exception:  # keep the worker alive; the log shows what broke
                log(f"Worker error: {traceback.format_exc(limit=3)}", "error")
            self._wake.wait(TICK_SECONDS)
            self._wake.clear()

    def tick(self) -> None:
        values = settings_store.load()
        for campaign in _running_campaigns():
            if not campaign["discovered_at"]:
                discover(campaign, values)
        check_candidates(values)
        draft_first_emails(values)
        send_next_due(values)
        if datetime.now(timezone.utc) - self._last_reply_check > timedelta(minutes=REPLY_CHECK_MINUTES):
            self._last_reply_check = datetime.now(timezone.utc)
            check_replies(values)


# Discovery ------------------------------------------------------------------

def discover(campaign: dict, values: dict) -> None:
    api_key = values["openalex_api_key"]
    try:
        topic_ids = openalex.find_topic_ids(campaign["fields"], api_key)
    except openalex.OpenAlexError as error:
        _pause(campaign["id"], f"Couldn't match the research fields: {error}")
        return
    for university in campaign["universities"]:
        try:
            institution = openalex.find_institution(university, api_key)
            limit = campaign["per_university"] * CANDIDATES_PER_SLOT
            candidates = openalex.find_authors(institution, topic_ids, campaign["seniority"], limit, api_key)
        except openalex.OpenAlexError as error:
            log(f"{campaign['name']}: skipped {university}. {error}", "error")
            continue
        added = _insert_candidates(campaign["id"], candidates)
        log(f"{campaign['name']}: found {added} researchers at {institution['name']}")
    with connect() as conn:
        conn.execute("UPDATE campaigns SET discovered_at = ? WHERE id = ?", (now_iso(), campaign["id"]))


def _insert_candidates(campaign_id: int, candidates: list) -> int:
    added = 0
    with connect() as conn:
        for person in candidates:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO professors (campaign_id, source_id, name, university, "
                "university_domain, topics, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, 'found', ?, ?)",
                (campaign_id, person["source_id"], person["name"], person["university"],
                 person["university_domain"], json.dumps(person["topics"]), now_iso(), now_iso()),
            )
            added += cursor.rowcount
    return added


# Web check ------------------------------------------------------------------

def check_candidates(values: dict) -> None:
    for professor in _professors_in_running_campaigns("found", CHECKS_PER_TICK):
        if _quota_reached(professor):
            _set_status(professor["id"], "skipped", "This university already has enough professors")
            continue
        _set_status(professor["id"], "checking")
        try:
            facts = _research(professor, values)
        except ai.CredentialsError as problem:
            _set_status(professor["id"], "found")
            _pause(professor["campaign_id"], str(problem))
            return
        except (ai.AIError, openalex.OpenAlexError) as error:
            _set_status(professor["id"], "failed", f"Web check failed: {error}")
            continue
        _apply_facts(professor, facts)


def _research(professor: dict, values: dict) -> ai.ProfessorFacts:
    if professor["source_id"].startswith("A"):
        professor["hint_papers"] = openalex.recent_papers(professor["source_id"], values["openalex_api_key"])
    idea = f"{values['research_title']}\n{values['research_summary']}"
    return ai.research_professor(ai.make_backend(values), professor, idea)


def _apply_facts(professor: dict, facts: ai.ProfessorFacts) -> None:
    email = (facts.email or professor["email"]).strip().lower()  # a manual entry may bring one
    reason = _skip_reason(professor, facts, email)
    with connect() as conn:
        conn.execute(
            "UPDATE professors SET title = ?, department = ?, email = ?, email_source = ?, "
            "homepage = ?, research_summary = ?, papers = ?, status = ?, note = ?, updated_at = ? "
            "WHERE id = ?",
            (facts.title, facts.department, email, facts.email_source_url, facts.homepage_url,
             facts.research_summary, json.dumps([paper.model_dump() for paper in facts.recent_papers]),
             "skipped" if reason else "ready", reason or f"Fit {facts.fit_score}/10. {facts.fit_reason}",
             now_iso(), professor["id"]),
        )


def _skip_reason(professor: dict, facts: ai.ProfessorFacts, email: str) -> str:
    if not facts.is_current_faculty:
        return f"Not current faculty at {professor['university']}"
    if not email:
        return "No published email address found"
    if not is_institutional_email(email, professor["university_domain"]):
        return f"{email} isn't a university address, so it wasn't used"
    if facts.fit_score < MIN_FIT_SCORE:
        return f"Weak fit ({facts.fit_score}/10). {facts.fit_reason}"
    if _already_contacted(email, professor["id"]):
        return "Already contacted in another campaign"
    return ""


ACADEMIC_SUFFIXES = (".edu", ".ac.", ".edu.", ".uni-", "university", "univ")


def is_institutional_email(email: str, university_domain: str) -> bool:
    """True when the address belongs to the university or looks academic.

    Universities often use several domains (utoronto.ca and toronto.edu), so a
    known academic shape is accepted as well as the exact homepage domain.
    """
    domain = email.rsplit("@", 1)[-1]
    if university_domain and (domain == university_domain or domain.endswith("." + university_domain)):
        return True
    return domain.endswith(".edu") or any(marker in domain for marker in ACADEMIC_SUFFIXES)


def _already_contacted(email: str, professor_id: int) -> bool:
    with connect() as conn:
        row = conn.execute(
            f"SELECT 1 FROM professors WHERE lower(email) = ? AND id != ? "
            f"AND status IN ({','.join('?' * len(CONTACT_STATUSES))})",
            (email, professor_id, *CONTACT_STATUSES),
        ).fetchone()
    return row is not None


def _quota_reached(professor: dict) -> bool:
    with connect() as conn:
        taken = conn.execute(
            "SELECT count(*) FROM professors WHERE campaign_id = ? AND university = ? "
            "AND status IN ('ready', 'queued', 'contacted', 'finished', 'replied', 'bounced')",
            (professor["campaign_id"], professor["university"]),
        ).fetchone()[0]
        quota = conn.execute(
            "SELECT per_university FROM campaigns WHERE id = ?", (professor["campaign_id"],)
        ).fetchone()[0]
    return taken >= quota


# Writing --------------------------------------------------------------------

def draft_first_emails(values: dict) -> None:
    for professor in _professors_in_running_campaigns("ready", DRAFTS_PER_TICK):
        campaign = _campaign(professor["campaign_id"])
        try:
            draft = ai.write_first_email(ai.make_backend(values), values, professor, campaign["pitch"])
        except ai.CredentialsError as problem:
            _pause(professor["campaign_id"], str(problem))
            return
        except ai.AIError as error:
            _set_status(professor["id"], "failed", f"Writing failed: {error}")
            continue
        with connect() as conn:
            conn.execute(
                "INSERT INTO messages (professor_id, step, subject, body, status, due_at) "
                "VALUES (?, 0, ?, ?, 'scheduled', ?)",
                (professor["id"], draft.subject, draft.body, now_iso()),
            )
        _set_status(professor["id"], "queued")


def _follow_up_body(message: dict, professor: dict, values: dict) -> str:
    with connect() as conn:
        first = conn.execute(
            "SELECT * FROM messages WHERE professor_id = ? AND step = 0", (professor["id"],)
        ).fetchone()
    campaign = _campaign(professor["campaign_id"])
    sent = datetime.fromisoformat(first["sent_at"])
    draft = ai.write_follow_up(ai.make_backend(values), {
        "sender": values,
        "professor": professor,
        "first_email": f"Subject: {first['subject']}\n\n{first['body']}",
        "days_since_first": (datetime.now(timezone.utc) - sent).days,
        "step": message["step"],
        "is_last": message["step"] >= campaign["follow_ups"],
    })
    return draft.body


# Sending --------------------------------------------------------------------

def send_next_due(values: dict) -> None:
    if not can_send_now(values, datetime.now().astimezone()):
        return
    message = _next_due_message()
    if not message:
        return
    professor = _professor(message["professor_id"])
    try:
        if message["step"] > 0 and not message["body"]:
            message["body"] = _follow_up_body(message, professor, values)
        elif message["step"] == 0 and ai.body_problem(message["body"], ai.FIRST_EMAIL_WORDS):
            _redraft(message, professor)
            return
        thread = _first_message(professor["id"])
        outgoing = outgoing_email(message, professor, thread, values)
        message_id = mailer.send(
            {"name": values["profile_name"], "address": values["gmail_address"],
             "password": values["gmail_app_password"]},
            outgoing,
        )
    except (mailer.MailError, ai.AIError) as error:
        _postpone(message, professor, str(error))
        return
    _record_sent(message, professor, message_id, outgoing)


def outgoing_email(message: dict, professor: dict, thread: dict | None, values: dict) -> dict:
    """Address and thread one email. In test mode it goes to the sender instead."""
    is_follow_up = message["step"] > 0 and thread is not None
    subject = f"Re: {thread['subject']}" if is_follow_up else message["subject"]
    recipient = professor["email"]
    if settings_store.is_test_mode(values):
        subject = f"[Test, for {recipient}] {subject}"
        recipient = values["gmail_address"]
    return {
        "to": recipient,
        "subject": subject,
        "body": message["body"],
        "in_reply_to": thread["message_id"] if is_follow_up else None,
    }


def can_send_now(values: dict, local_now: datetime) -> bool:
    """Weekdays, inside the sending hours, under the daily cap, spaced out."""
    if local_now.weekday() >= 5:
        return False
    if not int(values["window_start_hour"]) <= local_now.hour < int(values["window_end_hour"]):
        return False
    day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    with connect() as conn:
        sent_today = conn.execute(
            "SELECT count(*) FROM messages WHERE status = 'sent' AND sent_at >= ?", (day_start.isoformat(),)
        ).fetchone()[0]
        last = conn.execute("SELECT max(sent_at) FROM messages WHERE status = 'sent'").fetchone()[0]
    if sent_today >= int(values["daily_cap"]):
        return False
    if last:
        gap = local_now.astimezone(timezone.utc) - datetime.fromisoformat(last)
        if gap < timedelta(minutes=int(values["min_gap_minutes"])):
            return False
    return True


def _next_due_message() -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT messages.* FROM messages "
            "JOIN professors ON professors.id = messages.professor_id "
            "JOIN campaigns ON campaigns.id = professors.campaign_id "
            "WHERE messages.status = 'scheduled' AND messages.due_at <= ? "
            "AND campaigns.status = 'running' AND professors.status IN ('queued', 'contacted') "
            "ORDER BY messages.due_at LIMIT 1",
            (now_iso(),),
        ).fetchone()
    return dict(row) if row else None


def _record_sent(message: dict, professor: dict, message_id: str, outgoing: dict) -> None:
    campaign = _campaign(professor["campaign_id"])
    is_last = message["step"] >= campaign["follow_ups"]
    with connect() as conn:
        conn.execute(
            "UPDATE messages SET status = 'sent', sent_at = ?, message_id = ?, body = ?, "
            "sent_to = ?, error = '' WHERE id = ?",
            (now_iso(), message_id, message["body"], outgoing["to"], message["id"]),
        )
        if not is_last:
            due = datetime.now(timezone.utc) + timedelta(days=campaign["follow_up_days"])
            conn.execute(
                "INSERT INTO messages (professor_id, step, status, due_at) VALUES (?, ?, 'scheduled', ?)",
                (professor["id"], message["step"] + 1, due.replace(microsecond=0).isoformat()),
            )
    _set_status(professor["id"], "finished" if is_last else "contacted")
    kind = "first email" if message["step"] == 0 else f"follow-up {message['step']}"
    log(f"Sent {kind} to {professor['name']} ({outgoing['to']})", "success")


def _redraft(message: dict, professor: dict) -> None:
    """Last line of defence: never send a broken first email, write a new one instead."""
    problem = ai.body_problem(message["body"], ai.FIRST_EMAIL_WORDS)
    with connect() as conn:
        conn.execute("DELETE FROM messages WHERE id = ?", (message["id"],))
    _set_status(professor["id"], "ready", f"Email rewritten: {problem}")
    log(f"Held back the email to {professor['name']} ({problem}). Writing a new one.", "error")


def _postpone(message: dict, professor: dict, error: str) -> None:
    due = datetime.now(timezone.utc) + timedelta(minutes=SEND_RETRY_MINUTES)
    with connect() as conn:
        conn.execute(
            "UPDATE messages SET due_at = ?, error = ? WHERE id = ?",
            (due.replace(microsecond=0).isoformat(), error, message["id"]),
        )
    log(f"Couldn't send to {professor['name']}: {error}. Trying again in "
        f"{SEND_RETRY_MINUTES} minutes.", "error")


# Replies --------------------------------------------------------------------

def check_replies(values: dict) -> None:
    if settings_store.is_test_mode(values) or not values["gmail_app_password"]:
        return
    watched = _professors_awaiting_reply()
    if not watched:
        return
    try:
        with mailer.Inbox(values["gmail_address"], values["gmail_app_password"]) as inbox:
            for professor in watched:
                since = professor["first_sent"][:10].replace("-", "/")
                if inbox.has_reply_from(professor["email"], since):
                    _stop_professor(professor, "replied")
                    log(f"{professor['name']} replied. Follow-ups stopped.", "success")
                elif inbox.has_bounce_for(professor["email"], since):
                    _stop_professor(professor, "bounced")
                    log(f"Email to {professor['name']} bounced. Follow-ups stopped.", "error")
    except mailer.MailError as error:
        log(f"Couldn't check for replies: {error}", "error")


def _professors_awaiting_reply() -> list:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=REPLY_WATCH_DAYS)).isoformat()
    with connect() as conn:
        rows = conn.execute(
            "SELECT professors.*, min(messages.sent_at) AS first_sent, max(messages.sent_at) AS last_sent "
            "FROM professors JOIN messages ON messages.professor_id = professors.id "
            "WHERE professors.status IN ('contacted', 'finished') AND messages.status = 'sent' "
            "AND messages.sent_to = professors.email "
            "GROUP BY professors.id HAVING last_sent >= ?",
            (cutoff,),
        ).fetchall()
    return [dict(row) for row in rows]


def _stop_professor(professor: dict, status: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE messages SET status = 'cancelled' WHERE professor_id = ? AND status = 'scheduled'",
            (professor["id"],),
        )
        conn.execute(
            "UPDATE professors SET status = ?, replied_at = ?, updated_at = ? WHERE id = ?",
            (status, now_iso() if status == "replied" else None, now_iso(), professor["id"]),
        )


def stop_professor(professor_id: int, status: str) -> None:
    """Called from the UI: mark replied by hand, or stop contacting someone."""
    _stop_professor({"id": professor_id}, status)


# Shared queries -------------------------------------------------------------

def _running_campaigns() -> list:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM campaigns WHERE status = 'running'").fetchall()
    return [_campaign_from_row(row) for row in rows]


def _campaign(campaign_id: int) -> dict:
    with connect() as conn:
        row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
    return _campaign_from_row(row)


def _campaign_from_row(row) -> dict:
    campaign = dict(row)
    campaign["universities"] = json.loads(campaign["universities"])
    campaign["fields"] = json.loads(campaign["fields"])
    return campaign


def _professor(professor_id: int) -> dict:
    with connect() as conn:
        row = conn.execute("SELECT * FROM professors WHERE id = ?", (professor_id,)).fetchone()
    return _professor_from_row(row)


def _professor_from_row(row) -> dict:
    professor = dict(row)
    for field in ("topics", "hint_papers", "papers"):
        professor[field] = json.loads(professor[field])
    return professor


def _professors_in_running_campaigns(status: str, limit: int) -> list:
    with connect() as conn:
        rows = conn.execute(
            "SELECT professors.* FROM professors JOIN campaigns ON campaigns.id = professors.campaign_id "
            "WHERE campaigns.status = 'running' AND professors.status = ? ORDER BY professors.id LIMIT ?",
            (status, limit),
        ).fetchall()
    return [_professor_from_row(row) for row in rows]


def _first_message(professor_id: int) -> dict | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM messages WHERE professor_id = ? AND step = 0 AND status = 'sent'", (professor_id,)
        ).fetchone()
    return dict(row) if row else None


def _set_status(professor_id: int, status: str, note: str | None = None) -> None:
    with connect() as conn:
        if note is None:
            conn.execute("UPDATE professors SET status = ?, updated_at = ? WHERE id = ?",
                         (status, now_iso(), professor_id))
        else:
            conn.execute("UPDATE professors SET status = ?, note = ?, updated_at = ? WHERE id = ?",
                         (status, note, now_iso(), professor_id))


def _pause(campaign_id: int, reason: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE campaigns SET status = 'paused' WHERE id = ?", (campaign_id,))
    log(f"Campaign paused. {reason}", "error")
