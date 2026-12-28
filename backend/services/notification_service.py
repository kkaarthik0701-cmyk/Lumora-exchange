"""Event-driven notification creation with deduplication and user preference respect."""

from extensions import db
from models.notifications import Notification, NotificationPreference


def ensure_preferences(user_id: str) -> NotificationPreference:
    prefs = db.session.get(NotificationPreference, user_id)
    if prefs is None:
        prefs = NotificationPreference(user_id=user_id)
        db.session.add(prefs)
        db.session.flush()
    return prefs


def create_notification(
    *,
    user_id: str,
    category: str,
    event_key: str,
    title: str,
    message: str,
    actor_name: str = "Lumora Exchange",
    action_url: str = "",
    action_label: str = "",
    respect_preferences: bool = True,
) -> Notification | None:
    """Create a notification unless duplicated by event_key or muted by user preferences."""
    if respect_preferences:
        prefs = ensure_preferences(user_id)
        if hasattr(prefs, category) and not getattr(prefs, category):
            return None

    existing = Notification.query.filter_by(user_id=user_id, event_key=event_key).first()
    if existing:
        return existing

    note = Notification(
        user_id=user_id,
        type=category,
        event_key=event_key,
        title=title[:140],
        message=message[:500],
        actor_name=(actor_name or "Lumora Exchange")[:120],
        action_url=action_url[:200],
        action_label=action_label[:60],
    )
    db.session.add(note)
    return note
