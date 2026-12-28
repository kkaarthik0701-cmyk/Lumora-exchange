"""Export all SQLAlchemy models so Alembic & create_all discover every table."""

from models.admin import AdminAuditLog, Feedback, PlatformSetting
from models.ai import AIActivityLog, AIAttachment, AIConversation, AIMessage
from models.balance import CreditTransaction
from models.matching import Agreement, MatchRequest, Partnership
from models.notifications import Notification, NotificationPreference
from models.skills import EvidenceFile, Project, Skill, UserSkill
from models.user import AuthToken, User, UserProfile
from models.workspace import (
    JournalEntry,
    LearningSession,
    WorkspaceGoal,
    WorkspaceResource,
    WorkspaceTask,
)

__all__ = [
    "User",
    "UserProfile",
    "AuthToken",
    "Skill",
    "UserSkill",
    "Project",
    "EvidenceFile",
    "MatchRequest",
    "Partnership",
    "Agreement",
    "WorkspaceGoal",
    "WorkspaceTask",
    "LearningSession",
    "WorkspaceResource",
    "JournalEntry",
    "CreditTransaction",
    "AIConversation",
    "AIMessage",
    "AIAttachment",
    "AIActivityLog",
    "Notification",
    "NotificationPreference",
    "Feedback",
    "PlatformSetting",
    "AdminAuditLog",
]
