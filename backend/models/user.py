"""Identity, profile, and authentication token models."""

from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="student", index=True)  # student | admin
    status = db.Column(db.String(20), nullable=False, default="active", index=True)  # active | inactive | suspended | banned
    is_verified = db.Column(db.Boolean, nullable=False, default=False)
    department = db.Column(db.String(120), nullable=False, default="")
    section = db.Column(db.String(40), nullable=False, default="")
    status_reason = db.Column(db.String(300), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    last_login_at = db.Column(db.DateTime(timezone=True), nullable=True)

    profile = db.relationship("UserProfile", back_populates="user", uselist=False, cascade="all, delete-orphan")
    skills = db.relationship("UserSkill", back_populates="user", cascade="all, delete-orphan")
    projects = db.relationship("Project", back_populates="user", cascade="all, delete-orphan")
    evidence_files = db.relationship("EvidenceFile", back_populates="user", cascade="all, delete-orphan")
    notification_preferences = db.relationship(
        "NotificationPreference", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    @property
    def initials(self) -> str:
        parts = [p for p in self.name.strip().split() if p]
        if not parts:
            return "?"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    def to_summary_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "initials": self.initials,
            "role": self.role,
            "status": self.status,
            "isVerified": self.is_verified,
            "department": self.department,
            "section": self.section,
            "joined": isoformat_utc(self.created_at),
            "lastLoginAt": isoformat_utc(self.last_login_at),
        }


class UserProfile(db.Model):
    __tablename__ = "user_profiles"

    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    headline = db.Column(db.String(160), nullable=False, default="")
    education = db.Column(db.String(160), nullable=False, default="")
    year_of_study = db.Column(db.String(60), nullable=False, default="")
    location = db.Column(db.String(120), nullable=False, default="")
    bio = db.Column(db.Text, nullable=False, default="")
    photo_file_id = db.Column(db.String(36), db.ForeignKey("evidence_files.id", ondelete="SET NULL"), nullable=True)
    github_url = db.Column(db.String(500), nullable=False, default="")
    portfolio_url = db.Column(db.String(500), nullable=False, default="")
    linkedin_url = db.Column(db.String(500), nullable=False, default="")
    interests = db.Column(db.JSON, nullable=False, default=list)
    updated_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    user = db.relationship("User", back_populates="profile")


class AuthToken(db.Model):
    """Stores hashed OTP codes and password-reset tokens (never raw values)."""

    __tablename__ = "auth_tokens"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = db.Column(db.String(30), nullable=False, index=True)  # otp_login | otp_signup | password_reset | email_verify
    token_hash = db.Column(db.String(255), nullable=False)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    consumed_at = db.Column(db.DateTime(timezone=True), nullable=True)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
