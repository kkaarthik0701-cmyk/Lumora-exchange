"""Event-driven notifications and per-user notification preferences."""

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class Notification(db.Model):
    __tablename__ = "notifications"
    __table_args__ = (
        db.UniqueConstraint("user_id", "event_key", name="uq_notification_user_event"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    type = db.Column(db.String(30), nullable=False, default="system", index=True)
    event_key = db.Column(db.String(160), nullable=False)
    title = db.Column(db.String(140), nullable=False)
    message = db.Column(db.String(500), nullable=False)
    actor_name = db.Column(db.String(120), nullable=False, default="Lumora Exchange")
    action_url = db.Column(db.String(200), nullable=False, default="")
    action_label = db.Column(db.String(60), nullable=False, default="")
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_at = db.Column(db.DateTime(timezone=True), nullable=True)
    is_dismissed = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "type": self.type,
            "event": self.event_key,
            "title": self.title,
            "message": self.message,
            "actor": self.actor_name,
            "actionUrl": self.action_url,
            "actionLabel": self.action_label,
            "read": self.is_read,
            "readAt": isoformat_utc(self.read_at),
            "createdAt": isoformat_utc(self.created_at),
        }


class NotificationPreference(db.Model):
    __tablename__ = "notification_preferences"

    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    requests = db.Column(db.Boolean, nullable=False, default=True)
    partnerships = db.Column(db.Boolean, nullable=False, default=True)
    agreements = db.Column(db.Boolean, nullable=False, default=True)
    sessions = db.Column(db.Boolean, nullable=False, default=True)
    balance = db.Column(db.Boolean, nullable=False, default=True)
    system = db.Column(db.Boolean, nullable=False, default=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="notification_preferences")

    def to_dict(self) -> dict:
        return {
            "requests": self.requests,
            "partnerships": self.partnerships,
            "agreements": self.agreements,
            "sessions": self.sessions,
            "balance": self.balance,
            "system": self.system,
        }
