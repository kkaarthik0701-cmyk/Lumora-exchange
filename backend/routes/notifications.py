"""Event-driven notification feed, preferences, and JSON export routes."""

from datetime import datetime, timezone

from flask import Blueprint, Response, json, request

from extensions import db
from models.base import utcnow
from models.notifications import Notification
from services.auth_helpers import fail, get_json_body, load_current_user, login_required, ok
from services.notification_service import ensure_preferences

notifications_bp = Blueprint("notifications", __name__, url_prefix="/api/notifications")


@notifications_bp.get("")
@login_required
def list_notifications():
    me = load_current_user()
    filter_type = (request.args.get("filter") or "all").strip().lower()
    search = (request.args.get("search") or "").strip().lower()
    sort = (request.args.get("sort") or "newest").strip().lower()

    q = Notification.query.filter_by(user_id=me.id, is_dismissed=False)
    if filter_type == "unread":
        q = q.filter_by(is_read=False)
    elif filter_type in {"requests", "partnerships", "agreements", "sessions", "balance", "system"}:
        q = q.filter_by(type=filter_type)

    rows = q.all()
    if search:
        rows = [
            n
            for n in rows
            if search in n.title.lower()
            or search in n.message.lower()
            or search in n.actor_name.lower()
            or search in n.type.lower()
        ]
    rows.sort(key=lambda n: n.created_at, reverse=(sort != "oldest"))

    all_visible = Notification.query.filter_by(user_id=me.id, is_dismissed=False).all()
    unread_count = sum(1 for n in all_visible if not n.is_read)

    return ok(
        {
            "notifications": [n.to_dict() for n in rows],
            "total": len(all_visible),
            "unreadCount": unread_count,
        }
    )


@notifications_bp.patch("/<notification_id>")
@login_required
def mark_notification(notification_id: str):
    me = load_current_user()
    note = Notification.query.filter_by(id=notification_id, user_id=me.id, is_dismissed=False).first()
    if note is None:
        return fail("Notification not found.", status=404)

    is_read = bool(get_json_body().get("read", True))
    note.is_read = is_read
    note.read_at = utcnow() if is_read else None
    db.session.commit()
    return ok({"notification": note.to_dict()})


@notifications_bp.post("/read-all")
@login_required
def mark_all_read():
    me = load_current_user()
    now = utcnow()
    Notification.query.filter_by(user_id=me.id, is_dismissed=False, is_read=False).update(
        {"is_read": True, "read_at": now}, synchronize_session=False
    )
    db.session.commit()
    return ok(message="All notifications marked as read.")


@notifications_bp.delete("/<notification_id>")
@login_required
def dismiss_notification(notification_id: str):
    me = load_current_user()
    note = Notification.query.filter_by(id=notification_id, user_id=me.id).first()
    if note is None:
        return fail("Notification not found.", status=404)
    note.is_dismissed = True
    db.session.commit()
    return ok(message="Notification dismissed.")


@notifications_bp.delete("")
@login_required
def clear_notifications():
    me = load_current_user()
    Notification.query.filter_by(user_id=me.id, is_dismissed=False).update(
        {"is_dismissed": True}, synchronize_session=False
    )
    db.session.commit()
    return ok(message="Notification history cleared.")


@notifications_bp.get("/preferences")
@login_required
def get_preferences():
    me = load_current_user()
    prefs = ensure_preferences(me.id)
    db.session.commit()
    return ok({"preferences": prefs.to_dict()})


@notifications_bp.put("/preferences")
@login_required
def update_preferences():
    me = load_current_user()
    prefs = ensure_preferences(me.id)
    data = get_json_body()
    for field in ("requests", "partnerships", "agreements", "sessions", "balance", "system"):
        if field in data:
            setattr(prefs, field, bool(data[field]))
    db.session.commit()
    return ok({"preferences": prefs.to_dict()}, message="Preferences saved.")


@notifications_bp.get("/export")
@login_required
def export_notifications():
    me = load_current_user()
    rows = (
        Notification.query.filter_by(user_id=me.id, is_dismissed=False)
        .order_by(Notification.created_at.desc())
        .all()
    )
    payload = {
        "application": "Lumora Exchange",
        "exportedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "userEmail": me.email,
        "notifications": [n.to_dict() for n in rows],
    }
    return Response(
        json.dumps(payload, indent=2),
        mimetype="application/json",
        headers={"Content-Disposition": 'attachment; filename="lumora-notifications.json"'},
    )
