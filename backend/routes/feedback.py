"""Student feedback submission route."""

from flask import Blueprint

from extensions import db
from models.admin import Feedback
from services.auth_helpers import fail, get_json_body, load_current_user, login_required, ok

feedback_bp = Blueprint("feedback", __name__, url_prefix="/api/feedback")


@feedback_bp.post("")
@login_required
def submit_feedback():
    me = load_current_user()
    data = get_json_body()
    category = (data.get("category") or "platform").strip().lower()
    message = (data.get("message") or "").strip()

    try:
        rating = int(data.get("rating"))
    except (TypeError, ValueError):
        return fail("Please provide a rating from 1 to 5.")

    if category not in {"platform", "ai", "session"}:
        return fail("Category must be platform, ai, or session.")
    if rating < 1 or rating > 5:
        return fail("Rating must be between 1 and 5.")
    if not message or len(message) > 1000:
        return fail("Feedback message must be between 1 and 1000 characters.")

    fb = Feedback(user_id=me.id, category=category, rating=rating, message=message, status="pending")
    db.session.add(fb)
    db.session.commit()
    return ok({"feedback": fb.to_dict()}, status=201, message="Thank you for your feedback!")
