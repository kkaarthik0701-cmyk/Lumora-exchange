"""Skill catalog, user skills, portfolio projects, and uploaded evidence files."""

from extensions import db
from models.base import isoformat_utc, new_id, utcnow


class Skill(db.Model):
    __tablename__ = "skills"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    name = db.Column(db.String(100), nullable=False, unique=True, index=True)
    slug = db.Column(db.String(120), nullable=False, unique=True, index=True)
    category = db.Column(db.String(60), nullable=False, default="technology", index=True)
    description = db.Column(db.String(300), nullable=False, default="")
    default_level = db.Column(db.String(40), nullable=False, default="Beginner friendly")
    tags = db.Column(db.JSON, nullable=False, default=list)
    search_keywords = db.Column(db.String(300), nullable=False, default="")
    is_featured = db.Column(db.Boolean, nullable=False, default=False)
    created_by = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "slug": self.slug,
            "category": self.category,
            "description": self.description,
            "level": self.default_level,
            "tags": self.tags or [],
            "searchKeywords": self.search_keywords,
            "isFeatured": self.is_featured,
            "createdAt": isoformat_utc(self.created_at),
        }


class UserSkill(db.Model):
    __tablename__ = "user_skills"
    __table_args__ = (
        db.UniqueConstraint("user_id", "skill_id", "direction", name="uq_user_skill_direction"),
        db.CheckConstraint("direction IN ('teach', 'learn')", name="ck_user_skill_direction"),
        db.CheckConstraint(
            "proficiency IN ('Beginner', 'Intermediate', 'Advanced')",
            name="ck_user_skill_proficiency",
        ),
    )

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    skill_id = db.Column(db.String(36), db.ForeignKey("skills.id", ondelete="CASCADE"), nullable=False, index=True)
    direction = db.Column(db.String(10), nullable=False)  # teach | learn
    proficiency = db.Column(db.String(20), nullable=False, default="Intermediate")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="skills")
    skill = db.relationship("Skill")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "skillId": self.skill_id,
            "name": self.skill.name if self.skill else "",
            "category": self.skill.category if self.skill else "",
            "direction": self.direction,
            "proficiency": self.proficiency,
            "createdAt": isoformat_utc(self.created_at),
        }


class Project(db.Model):
    __tablename__ = "projects"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    skill_label = db.Column(db.String(80), nullable=False, default="")
    url = db.Column(db.String(500), nullable=False)
    description = db.Column(db.String(600), nullable=False, default="")
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="projects")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "skill": self.skill_label,
            "url": self.url,
            "description": self.description,
            "createdAt": isoformat_utc(self.created_at),
        }


class EvidenceFile(db.Model):
    """Metadata for uploaded profile photos and proof-of-work certificates."""

    __tablename__ = "evidence_files"

    id = db.Column(db.String(36), primary_key=True, default=new_id)
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = db.Column(db.String(20), nullable=False, default="evidence")  # photo | evidence
    original_name = db.Column(db.String(255), nullable=False)
    stored_key = db.Column(db.String(500), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)

    user = db.relationship("User", back_populates="evidence_files")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "purpose": self.purpose,
            "name": self.original_name,
            "type": self.mime_type,
            "size": self.size_bytes,
            "url": f"/api/files/{self.id}",
            "createdAt": isoformat_utc(self.created_at),
        }
