"""Match requests, partnerships, and mutual exchange agreements."""

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class MatchRequest(db.Model):
    __tablename__ = "match_requests"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('pending', 'accepted', 'declined', 'cancelled')",
            name="ck_match_request_status",
        ),
        db.CheckConstraint("sender_id <> receiver_id", name="ck_match_no_self"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    sender_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    receiver_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    offered_skill_id = db.Column(db.String(36), db.ForeignKey("skills.id", ondelete="SET NULL"), nullable=True)
    requested_skill_id = db.Column(db.String(36), db.ForeignKey("skills.id", ondelete="SET NULL"), nullable=True)
    offered_skill_label = db.Column(db.String(100), nullable=False)
    requested_skill_label = db.Column(db.String(100), nullable=False)
    requested_level = db.Column(db.String(20), nullable=True)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    cancelled_at = db.Column(db.DateTime(timezone=True), nullable=True)

    sender = db.relationship("User", foreign_keys=[sender_id])
    receiver = db.relationship("User", foreign_keys=[receiver_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "senderId": self.sender_id,
            "senderName": self.sender.name if self.sender else "",
            "receiverId": self.receiver_id,
            "receiverName": self.receiver.name if self.receiver else "",
            "offeredSkill": self.offered_skill_label,
            "requestedSkill": self.requested_skill_label,
            "requestedSkillLevel": self.requested_level,
            "status": self.status,
            "createdAt": isoformat_utc(self.created_at),
            "updatedAt": isoformat_utc(self.updated_at),
            "cancelledAt": isoformat_utc(self.cancelled_at),
        }


class Partnership(db.Model):
    __tablename__ = "partnerships"
    __table_args__ = (
        db.CheckConstraint("student_a_id <> student_b_id", name="ck_partnership_distinct_students"),
        db.CheckConstraint("status IN ('active', 'paused', 'ended')", name="ck_partnership_status"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    source_request_id = db.Column(db.String(36), db.ForeignKey("match_requests.id", ondelete="SET NULL"), nullable=True)
    student_a_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    student_b_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    offered_skill_label = db.Column(db.String(100), nullable=False)  # taught by student_a (original sender)
    requested_skill_label = db.Column(db.String(100), nullable=False)  # taught by student_b (original receiver)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    student_a = db.relationship("User", foreign_keys=[student_a_id])
    student_b = db.relationship("User", foreign_keys=[student_b_id])

    def involves(self, user_id: str) -> bool:
        return user_id in (self.student_a_id, self.student_b_id)

    def partner_for(self, user_id: str) -> "User":
        return self.student_b if self.student_a_id == user_id else self.student_a

    def skills_for(self, user_id: str) -> tuple[str, str]:
        """Return (teach_skill, learn_skill) from the perspective of user_id."""
        if self.student_a_id == user_id:
            return self.offered_skill_label, self.requested_skill_label
        return self.requested_skill_label, self.offered_skill_label

    def to_dict(self, viewer_id: str | None = None) -> dict:
        payload = {
            "id": self.id,
            "sourceRequestId": self.source_request_id,
            "students": [self.student_a_id, self.student_b_id],
            "studentA": self.student_a.to_summary_dict() if self.student_a else None,
            "studentB": self.student_b.to_summary_dict() if self.student_b else None,
            "offeredSkill": self.offered_skill_label,
            "requestedSkill": self.requested_skill_label,
            "status": self.status,
            "createdAt": isoformat_utc(self.created_at),
        }
        if viewer_id and self.involves(viewer_id):
            partner = self.partner_for(viewer_id)
            teach_skill, learn_skill = self.skills_for(viewer_id)
            payload["partner"] = partner.to_summary_dict() if partner else None
            payload["teachSkill"] = teach_skill
            payload["learnSkill"] = learn_skill
        return payload


class Agreement(db.Model):
    __tablename__ = "agreements"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('pending', 'active', 'completed', 'cancelled', 'disputed')",
            name="ck_agreement_status",
        ),
        db.UniqueConstraint("partnership_id", "version", name="uq_agreement_partnership_version"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    partnership_id = db.Column(
        db.String(36), db.ForeignKey("partnerships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version = db.Column(db.Integer, nullable=False, default=1)
    learning_goals = db.Column(db.Text, nullable=False)
    duration_label = db.Column(db.String(40), nullable=False)  # e.g. "4 weeks"
    sessions_per_week = db.Column(db.Integer, nullable=False)
    session_length_minutes = db.Column(db.Integer, nullable=False)
    meeting_platform = db.Column(db.String(40), nullable=False, default="Google Meet")
    rules = db.Column(db.JSON, nullable=False, default=list)
    additional_notes = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)

    student_a_confirmed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    student_b_confirmed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    created_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    cancelled_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    cancel_reason = db.Column(db.String(500), nullable=False, default="")
    cancelled_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    partnership = db.relationship("Partnership")

    @property
    def is_locked(self) -> bool:
        return bool(self.student_a_confirmed_at or self.student_b_confirmed_at) or self.status in {
            "active",
            "completed",
            "cancelled",
            "disputed",
        }

    def to_dict(self) -> dict:
        p = self.partnership
        confirmations = {}
        if p:
            if self.student_a_confirmed_at:
                confirmations[p.student_a_id] = {
                    "confirmed": True,
                    "confirmedAt": isoformat_utc(self.student_a_confirmed_at),
                }
            if self.student_b_confirmed_at:
                confirmations[p.student_b_id] = {
                    "confirmed": True,
                    "confirmedAt": isoformat_utc(self.student_b_confirmed_at),
                }
        return {
            "id": self.id,
            "partnershipId": self.partnership_id,
            "version": self.version,
            "students": [p.student_a_id, p.student_b_id] if p else [],
            "learningGoals": self.learning_goals,
            "duration": self.duration_label,
            "sessionsPerWeek": self.sessions_per_week,
            "sessionLength": f"{self.session_length_minutes} minutes",
            "sessionLengthMinutes": self.session_length_minutes,
            "meetingPlatform": self.meeting_platform,
            "rules": self.rules or [],
            "additionalNotes": self.additional_notes,
            "status": self.status,
            "isLocked": self.is_locked,
            "confirmations": confirmations,
            "createdBy": self.created_by,
            "updatedBy": self.updated_by,
            "cancelledBy": self.cancelled_by,
            "cancelReason": self.cancel_reason,
            "cancelledAt": isoformat_utc(self.cancelled_at),
            "createdAt": isoformat_utc(self.created_at),
            "updatedAt": isoformat_utc(self.updated_at),
        }
