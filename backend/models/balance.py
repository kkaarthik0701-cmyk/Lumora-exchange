"""Append-only double-entry skill credit ledger."""

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class CreditTransaction(db.Model):
    __tablename__ = "credit_transactions"
    __table_args__ = (
        db.CheckConstraint("credits > 0", name="ck_credit_positive"),
        db.CheckConstraint(
            "direction IN ('earned', 'spent', 'bonus', 'adjustment', 'refund')",
            name="ck_credit_direction",
        ),
        db.CheckConstraint(
            "status IN ('pending', 'completed', 'disputed', 'cancelled')",
            name="ck_credit_status",
        ),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    exchange_group_id = db.Column(db.String(36), nullable=False, index=True)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    counterparty_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    partnership_id = db.Column(db.String(36), db.ForeignKey("partnerships.id", ondelete="SET NULL"), nullable=True)
    session_id = db.Column(db.String(36), db.ForeignKey("learning_sessions.id", ondelete="SET NULL"), nullable=True)

    direction = db.Column(db.String(20), nullable=False, index=True)  # earned | spent | bonus | adjustment | refund
    skill_label = db.Column(db.String(100), nullable=False, default="")
    description = db.Column(db.String(200), nullable=False, default="")
    duration_minutes = db.Column(db.Integer, nullable=False, default=0)
    credits = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)

    initiated_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    user = db.relationship("User", foreign_keys=[user_id])
    counterparty = db.relationship("User", foreign_keys=[counterparty_id])

    def signed_amount(self) -> int:
        if self.direction == "spent":
            return -self.credits
        return self.credits

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "exchangeId": self.exchange_group_id,
            "studentId": self.user_id,
            "studentName": self.user.name if self.user else "",
            "partnerId": self.counterparty_id,
            "partnerName": self.counterparty.name if self.counterparty else "Lumora Exchange",
            "partnershipId": self.partnership_id,
            "sessionId": self.session_id,
            "type": self.direction,
            "skill": self.skill_label,
            "description": self.description,
            "duration": self.duration_minutes,
            "credits": self.credits,
            "status": self.status,
            "initiatedBy": self.initiated_by,
            "confirmedBy": self.confirmed_by,
            "confirmedAt": isoformat_utc(self.confirmed_at),
            "createdAt": isoformat_utc(self.created_at),
        }
