"""AI Doubt Assistant conversations, messages, attachments, and privacy-safe admin telemetry."""

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class AIConversation(db.Model):
    __tablename__ = "ai_conversations"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(100), nullable=False, default="New conversation")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    messages = db.relationship(
        "AIMessage",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="AIMessage.created_at.asc()",
    )

    def to_dict(self, include_messages: bool = False) -> dict:
        data = {
            "id": self.id,
            "title": self.title,
            "createdAt": isoformat_utc(self.created_at),
            "updatedAt": isoformat_utc(self.updated_at),
            "messageCount": len(self.messages),
        }
        if include_messages:
            data["messages"] = [m.to_dict() for m in self.messages]
        return data


class AIMessage(db.Model):
    __tablename__ = "ai_messages"
    __table_args__ = (
        db.CheckConstraint("role IN ('user', 'assistant')", name="ck_ai_message_role"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    conversation_id = db.Column(
        db.String(36), db.ForeignKey("ai_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role = db.Column(db.String(20), nullable=False)
    content = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    conversation = db.relationship("AIConversation", back_populates="messages")
    attachments = db.relationship("AIAttachment", back_populates="message", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "role": self.role,
            "content": self.content,
            "attachments": [a.to_dict() for a in self.attachments],
            "createdAt": isoformat_utc(self.created_at),
        }


class AIAttachment(db.Model):
    __tablename__ = "ai_attachments"
    __table_args__ = (
        db.CheckConstraint("kind IN ('document', 'image', 'audio')", name="ck_ai_attachment_kind"),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    message_id = db.Column(
        db.String(36), db.ForeignKey("ai_messages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    stored_key = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    message = db.relationship("AIMessage", back_populates="attachments")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "kind": self.kind,
            "name": self.original_name,
            "type": self.mime_type,
            "size": self.size_bytes,
            "url": f"/api/ai/attachments/{self.id}",
            "createdAt": isoformat_utc(self.created_at),
        }


class AIActivityLog(db.Model):
    """Privacy-safe telemetry for Admin Monitoring — never stores raw prompts."""

    __tablename__ = "ai_activity_logs"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    topic = db.Column(db.String(80), nullable=False, default="General learning")
    action_type = db.Column(db.String(80), nullable=False, default="Asked a question")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    user = db.relationship("User", foreign_keys=[user_id])

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "studentId": self.user_id,
            "student": self.user.name if self.user else "Deleted Student",
            "topic": self.topic,
            "activity": self.action_type,
            "date": isoformat_utc(self.created_at),
        }
