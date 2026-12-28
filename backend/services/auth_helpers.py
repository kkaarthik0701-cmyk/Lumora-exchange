"""Authentication decorators, response helpers, and shared input validators."""

from functools import wraps
import re
from urllib.parse import urlparse

from flask import g, jsonify, request, session

from extensions import db
from models.user import User

EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
SLUG_RE = re.compile(r"[^a-z0-9]+")


def ok(data=None, status: int = 200, message: str | None = None):
    payload = {"ok": True}
    if message:
        payload["message"] = message
    if data is not None:
        payload["data"] = data
    return jsonify(payload), status


def fail(error: str, status: int = 400, details: dict | None = None):
    payload = {"ok": False, "error": error}
    if details:
        payload["details"] = details
    return jsonify(payload), status


def get_json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(email and len(email) <= 255 and EMAIL_RE.match(email))


def validate_password(password: str) -> tuple[bool, list[str]]:
    """Enforce the exact 5 rules displayed in frontend/auth.html."""
    errors = []
    if not isinstance(password, str) or len(password) < 8:
        errors.append("Password must be at least 8 characters long.")
    if not isinstance(password, str) or not re.search(r"[A-Z]", password):
        errors.append("Password must contain at least one uppercase letter.")
    if not isinstance(password, str) or not re.search(r"[a-z]", password):
        errors.append("Password must contain at least one lowercase letter.")
    if not isinstance(password, str) or not re.search(r"\d", password):
        errors.append("Password must contain at least one number.")
    if not isinstance(password, str) or not re.search(r"[^A-Za-z0-9]", password):
        errors.append("Password must contain at least one special character.")
    return len(errors) == 0, errors


def is_valid_http_url(value: str) -> bool:
    if not value:
        return False
    try:
        parsed = urlparse(value.strip())
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def slugify(text: str) -> str:
    cleaned = SLUG_RE.sub("-", (text or "").strip().lower()).strip("-")
    return cleaned or "skill"


def normalize_skill_text(text: str) -> str:
    """Normalize skill names for matching while keeping C++ / C# intact."""
    lowered = (text or "").strip().lower()
    lowered = re.sub(r"[^a-z0-9+#/\s]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


SKILL_ALIAS_GROUPS = [
    {"ui/ux design", "ui ux design", "ui/ux", "ux design", "ui design", "wireframing", "figma"},
    {"web development", "html", "css", "javascript", "frontend"},
    {"artificial intelligence", "ai", "machine learning", "ml"},
]


def skills_match(query_skill: str, candidate_skill: str) -> bool:
    """Safe matching that avoids false positives like 'java' -> 'javascript' or 'jav' -> 'javascript'."""
    q = normalize_skill_text(query_skill)
    c = normalize_skill_text(candidate_skill)
    if not q or not c:
        return False
    if q == c:
        return True
    # Exact token match (e.g., query "python" matches "python programming", never "jav" -> "javascript")
    q_tokens = set(q.split())
    c_tokens = set(c.split())
    if q_tokens.issubset(c_tokens):
        return True
    # Check curated alias groups for exact equivalences
    for group in SKILL_ALIAS_GROUPS:
        if q in group and c in group:
            return True
    return False


def load_current_user() -> User | None:
    user_id = session.get("user_id")
    if not user_id:
        g.current_user = None
        return None
    user = db.session.get(User, user_id)
    if user is None or user.status in {"banned", "suspended"}:
        session.pop("user_id", None)
        g.current_user = None
        return None
    g.current_user = user
    return user


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = load_current_user()
        if user is None:
            return fail("Authentication required. Please log in.", status=401)
        if user.status == "inactive":
            return fail("Your account is inactive. Please contact support.", status=403)
        return fn(*args, **kwargs)

    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = load_current_user()
        if user is None:
            return fail("Authentication required. Please log in.", status=401)
        if user.role != "admin":
            return fail("Admin access required.", status=403)
        return fn(*args, **kwargs)

    return wrapper
