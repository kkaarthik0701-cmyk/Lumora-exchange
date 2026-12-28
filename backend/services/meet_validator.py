"""Strict Google Meet URL validation and timezone-aware session scheduling helpers."""

from datetime import datetime, timedelta, timezone
import re
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

FALLBACK_TIMEZONES = {
    "UTC": timezone.utc,
    "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30)),
    "Asia/Calcutta": timezone(timedelta(hours=5, minutes=30)),
}

# Standard Meet room code: abc-defg-hij (also allows /new or /lookup/<token>)
MEET_CODE_RE = re.compile(r"^/[a-z]{3}-[a-z]{4}-[a-z]{3}/?$", re.IGNORECASE)
MEET_LOOKUP_RE = re.compile(r"^/lookup/[A-Za-z0-9_-]{4,64}/?$")


def validate_google_meet_link(raw_url: str) -> tuple[bool, str]:
    """Validate that a provided link is a real HTTPS Google Meet room URL."""
    url = (raw_url or "").strip()
    if not url:
        return True, ""  # Meet link is optional when scheduling a draft session

    if len(url) > 300:
        return False, "Google Meet link must be 300 characters or fewer."

    try:
        parsed = urlparse(url)
    except ValueError:
        return False, "Please enter a valid Google Meet link."

    if parsed.scheme != "https":
        return False, "Google Meet link must start with https://"

    if (parsed.hostname or "").lower() != "meet.google.com":
        return False, "Only official https://meet.google.com links are allowed."

    if not parsed.path or parsed.path == "/":
        return False, "Please include the full Google Meet room code (e.g., https://meet.google.com/abc-defg-hij)."

    if not (MEET_CODE_RE.match(parsed.path) or MEET_LOOKUP_RE.match(parsed.path)):
        return (
            False,
            "Invalid Google Meet code format. Use https://meet.google.com/abc-defg-hij.",
        )

    # Strip fragments while keeping clean URL
    clean_url = f"https://meet.google.com{parsed.path.rstrip('/')}"
    return True, clean_url


def parse_session_datetime(
    date_str: str,
    time_str: str,
    tz_name: str = "Asia/Kolkata",
    require_future: bool = True,
) -> tuple[datetime | None, str | None]:
    """Parse YYYY-MM-DD + HH:MM in a given timezone and convert to UTC."""
    date_clean = (date_str or "").strip()
    time_clean = (time_str or "").strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_clean):
        return None, "Date must be in YYYY-MM-DD format."
    if not re.match(r"^\d{2}:\d{2}$", time_clean):
        return None, "Time must be in HH:MM format."

    try:
        tz = ZoneInfo(tz_name or "Asia/Kolkata")
    except ZoneInfoNotFoundError:
        tz = FALLBACK_TIMEZONES.get(tz_name or "Asia/Kolkata")
        if tz is None:
            return None, f"Unknown timezone: {tz_name}."

    try:
        local_dt = datetime.strptime(f"{date_clean} {time_clean}", "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    except ValueError:
        return None, "Invalid date or time value."

    utc_dt = local_dt.astimezone(timezone.utc)
    if require_future and utc_dt <= datetime.now(timezone.utc):
        return None, "Session date and time must be in the future."

    return utc_dt, None
