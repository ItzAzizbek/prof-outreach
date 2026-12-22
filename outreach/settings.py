"""User settings: the sender's profile, credentials and sending limits."""

from .db import connect

SECRET_KEYS = ("gmail_app_password", "anthropic_api_key", "openrouter_api_key", "openalex_api_key")

DEFAULTS = {
    # Who is writing
    "profile_name": "",
    "profile_status": "",
    "profile_background": "",
    "research_title": "",
    "research_summary": "",
    "ask": "",
    "cv_url": "",
    "signature": "",
    # Accounts
    "gmail_address": "",
    "gmail_app_password": "",
    "anthropic_api_key": "",
    "openrouter_api_key": "",
    "openalex_api_key": "",
    "ai_model": "claude-opus-5.5",
    # Sending rules
    "test_mode": "1",
    "daily_cap": "20",
    "min_gap_minutes": "4",
    "window_start_hour": "9",
    "window_end_hour": "17",
}

PROFILE_KEYS = (
    "profile_name",
    "profile_status",
    "profile_background",
    "research_title",
    "research_summary",
    "ask",
)


def load() -> dict:
    with connect() as conn:
        stored = {row["key"]: row["value"] for row in conn.execute("SELECT * FROM settings")}
    return {**DEFAULTS, **stored}


def save(changes: dict) -> None:
    """Store known keys. An empty secret means 'keep the current one'."""
    with connect() as conn:
        for key, value in changes.items():
            if key not in DEFAULTS:
                continue
            value = str(value).strip()
            if key in SECRET_KEYS and not value:
                continue
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )


def remove_secret(key: str) -> None:
    """Forget a saved key or password. Raises KeyError for anything that isn't a secret."""
    if key not in SECRET_KEYS:
        raise KeyError(key)
    with connect() as conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (key,))


def public_view(values: dict) -> dict:
    """Settings safe to send to the browser: secrets become masked previews."""
    view = {key: value for key, value in values.items() if key not in SECRET_KEYS}
    for key in SECRET_KEYS:
        view[f"{key}_preview"] = mask_secret(values[key])
    return view


MASK = "********"
VISIBLE_CHARACTERS = 2


def mask_secret(secret: str) -> str:
    """'abcd efgh' -> 'ab********'. Empty stays empty, meaning 'not saved'."""
    compact = secret.replace(" ", "")
    return compact[:VISIBLE_CHARACTERS] + MASK if compact else ""


def missing_requirements(values: dict) -> list:
    """What must be filled in before a campaign can run."""
    missing = [key for key in PROFILE_KEYS if not values[key]]
    if not values["gmail_address"] or not values["gmail_app_password"]:
        missing.append("gmail")
    return missing


def is_test_mode(values: dict) -> bool:
    return values["test_mode"] == "1"
