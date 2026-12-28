"""Feedback, platform settings, and admin audit trail models."""

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class Feedback(db.Model):
    __tablename__ = "feedback"
    __table_args__ = (
        db.CheckConstraint("rating >= 1 AND rating <= 5", name="ck_feedback_rating_range"),
        db.CheckConstraint("status IN ('pending', 'reviewed', 'resolved')", name="ck_feedback_status"),
        db.CheckConstraint("category IN ('platform', 'ai', 'session')", name="ck_feedback_category"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    category = db.Column(db.String(20), nullable=False, default="platform")
    rating = db.Column(db.Integer, nullable=False)
    message = db.Column(db.String(1000), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    admin_note = db.Column(db.String(500), nullable=False, default="")
    reviewed_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    user = db.relationship("User", foreign_keys=[user_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "studentId": self.user_id,
            "student": self.user.name if self.user else "Anonymous",
            "category": self.category,
            "rating": self.rating,
            "message": self.message,
            "status": self.status,
            "adminNote": self.admin_note,
            "reviewedAt": isoformat_utc(self.reviewed_at),
            "date": isoformat_utc(self.created_at),
        }


class PlatformSetting(db.Model):
    __tablename__ = "platform_settings"

    key = db.Column(db.String(80), primary_key=True)
    value_json = db.Column(db.JSON, nullable=False)
    updated_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class AdminAuditLog(db.Model):
    __tablename__ = "admin_audit_logs"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    admin_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    target_type = db.Column(db.String(60), nullable=False, default="")
    target_id = db.Column(db.String(64), nullable=False, default="")
    details = db.Column(db.JSON, nullable=False, default=dict)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    admin = db.relationship("User", foreign_keys=[admin_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "adminId": self.admin_id,
            "adminName": self.admin.name if self.admin else "System",
            "action": self.action,
            "targetType": self.target_type,
            "targetId": self.target_id,
            "details": self.details or {},
            "createdAt": isoformat_utc(self.created_at),
        }
