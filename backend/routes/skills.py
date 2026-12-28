"""Public skill catalog routes (powers index.html explore grid)."""

from flask import Blueprint, request
from sqlalchemy import func, or_

from extensions import db
from models.skills import Skill
from services.auth_helpers import ok

skills_bp = Blueprint("skills", __name__, url_prefix="/api/skills")


@skills_bp.get("")
def list_skills():
    query_text = (request.args.get("q") or "").strip().lower()
    category = (request.args.get("category") or "all").strip().lower()

    q = Skill.query
    if category and category != "all":
        q = q.filter(func.lower(Skill.category) == category)
    if query_text:
        like_term = f"%{query_text}%"
        q = q.filter(
            or_(
                func.lower(Skill.name).like(like_term),
                func.lower(Skill.description).like(like_term),
                func.lower(Skill.search_keywords).like(like_term),
                func.lower(Skill.category).like(like_term),
            )
        )

    skills = q.order_by(Skill.is_featured.desc(), Skill.name.asc()).all()
    return ok({"skills": [s.to_dict() for s in skills], "total": len(skills)})


@skills_bp.get("/categories")
def list_categories():
    rows = (
        db.session.query(Skill.category, func.count(Skill.id))
        .group_by(Skill.category)
        .order_by(Skill.category.asc())
        .all()
    )
    categories = [{"name": cat, "count": count} for cat, count in rows]
    return ok({"categories": categories})
