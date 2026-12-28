"""Learning Workspace models scoped per partnership, with Google Meet scheduling."""

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class WorkspaceGoal(db.Model):
    __tablename__ = "workspace_goals"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    partnership_id = db.Column(
        db.String(36), db.ForeignKey("partnerships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False)
    created_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "partnershipId": self.partnership_id,
            "title": self.title,
            "createdBy": self.created_by,
            "createdAt": isoformat_utc(self.created_at),
        }


class WorkspaceTask(db.Model):
    __tablename__ = "workspace_tasks"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    partnership_id = db.Column(
        db.String(36), db.ForeignKey("partnerships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(120), nullable=False)
    assignee_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    assignee_label = db.Column(db.String(50), nullable=False, default="You")
    completed = db.Column(db.Boolean, nullable=False, default=False)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "partnershipId": self.partnership_id,
            "title": self.title,
            "assigneeId": self.assignee_id,
            "assignee": self.assignee_label,
            "completed": self.completed,
            "completedAt": isoformat_utc(self.completed_at),
            "createdBy": self.created_by,
            "createdAt": isoformat_utc(self.created_at),
        }


class LearningSession(db.Model):
    """Scheduled peer learning session using Google Meet links (no WebRTC)."""

    __tablename__ = "learning_sessions"
    __table_args__ = (
        db.CheckConstraint(
            "status IN ('upcoming', 'completed', 'cancelled', 'rescheduled')",
            name="ck_learning_session_status",
        ),
        db.CheckConstraint("duration_minutes >= 15 AND duration_minutes <= 360", name="ck_session_duration"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    partnership_id = db.Column(
        db.String(36), db.ForeignKey("partnerships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agreement_id = db.Column(db.String(36), db.ForeignKey("agreements.id", ondelete="SET NULL"), nullable=True)
    topic = db.Column(db.String(100), nullable=False)
    scheduled_at = db.Column(db.DateTime(timezone=True), nullable=False, index=True)
    date_str = db.Column(db.String(10), nullable=False)  # YYYY-MM-DD in session timezone
    time_str = db.Column(db.String(5), nullable=False)  # HH:MM in session timezone
    timezone = db.Column(db.String(64), nullable=False, default="Asia/Kolkata")
    duration_minutes = db.Column(db.Integer, nullable=False, default=60)
    meet_link = db.Column(db.String(300), nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="upcoming", index=True)
    notes = db.Column(db.String(500), nullable=False, default="")
    created_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    partnership = db.relationship("Partnership")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "partnershipId": self.partnership_id,
            "agreementId": self.agreement_id,
            "topic": self.topic,
            "scheduledAt": isoformat_utc(self.scheduled_at),
            "date": self.date_str,
            "time": self.time_str,
            "timezone": self.timezone,
            "durationMinutes": self.duration_minutes,
            "meetLink": self.meet_link,
            "status": self.status,
            "notes": self.notes,
            "createdBy": self.created_by,
            "createdAt": isoformat_utc(self.created_at),
            "updatedAt": isoformat_utc(self.updated_at),
        }


class WorkspaceResource(db.Model):
    __tablename__ = "workspace_resources"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    partnership_id = db.Column(
        db.String(36), db.ForeignKey("partnerships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title = db.Column(db.String(100), nullable=False)
    link = db.Column(db.String(500), nullable=False)
    created_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "partnershipId": self.partnership_id,
            "title": self.title,
            "link": self.link,
            "createdBy": self.created_by,
            "createdAt": isoformat_utc(self.created_at),
        }


class JournalEntry(db.Model):
    __tablename__ = "journal_entries"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    partnership_id = db.Column(
        db.String(36), db.ForeignKey("partnerships.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    title = db.Column(db.String(100), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    author = db.relationship("User", foreign_keys=[author_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "partnershipId": self.partnership_id,
            "authorId": self.author_id,
            "authorName": self.author.name if self.author else "Student",
            "title": self.title,
            "content": self.content,
            "createdAt": isoformat_utc(self.created_at),
            "updatedAt": isoformat_utc(self.updated_at),
        }
