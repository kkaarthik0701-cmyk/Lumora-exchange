"""Idempotent seed data & CLI commands for Lumora Exchange."""

import os

import click

from extensions import db
from models.admin import PlatformSetting
from models.skills import Skill, UserSkill
from models.user import User, UserProfile
from services.auth_helpers import normalize_email, slugify
from services.credit_service import grant_starter_credits
from services.notification_service import ensure_preferences

DEFAULT_SKILLS = [
    ("UI / UX Design", "design", "Intermediate", ["Figma", "Wireframes", "Prototyping"], "ui ux design figma interface wireframe", True),
    ("Python", "technology", "Beginner friendly", ["Programming", "Automation", "Logic"], "python programming coding automation", True),
    ("Photography", "creative", "Intermediate", ["Composition", "Lighting", "Editing"], "photography camera editing light", True),
    ("JavaScript", "technology", "Intermediate", ["Frontend", "DOM", "Web apps"], "javascript web development frontend coding", True),
    ("Digital Marketing", "business", "Beginner friendly", ["Branding", "Social media", "SEO"], "marketing branding social media", True),
    ("Graphic Design", "design", "Intermediate", ["Illustration", "Layouts", "Visuals"], "graphic design visual design illustration", True),
    ("Artificial Intelligence", "technology", "Beginner friendly", ["AI", "ML basics", "Projects"], "machine learning artificial intelligence ai", True),
    ("Video Editing", "creative", "Intermediate", ["Editing", "Transitions", "Storytelling"], "video editing filmmaking storytelling", True),
    ("Public Speaking", "business", "Beginner friendly", ["Speaking", "Confidence", "Presentation"], "communication public speaking presentation", True),
    ("Web Development", "technology", "Beginner friendly", ["HTML", "CSS", "Web"], "html css website development", True),
    ("Music", "creative", "Beginner friendly", ["Rhythm", "Instruments", "Practice"], "music piano guitar instruments", True),
    ("Entrepreneurship", "business", "Beginner friendly", ["Strategy", "Ideas", "Startups"], "entrepreneurship business startup strategy", True),
    ("Figma", "design", "Intermediate", ["UI", "Components", "Prototyping"], "figma ui design prototype", False),
    ("HTML", "technology", "Beginner friendly", ["Markup", "Web"], "html web frontend", False),
    ("CSS", "technology", "Beginner friendly", ["Styling", "Layout"], "css flexbox grid web", False),
    ("Java", "technology", "Intermediate", ["OOP", "Backend"], "java programming oop", False),
    ("AutoCAD", "engineering", "Intermediate", ["CAD", "Drafting"], "autocad engineering drafting", False),
    ("Circuit Design", "engineering", "Intermediate", ["Electronics", "PCB"], "circuit electronics engineering", False),
]


def seed_skills() -> int:
    added = 0
    for name, category, level, tags, keywords, featured in DEFAULT_SKILLS:
        slug = slugify(name)
        if not Skill.query.filter_by(slug=slug).first():
            db.session.add(
                Skill(
                    name=name,
                    slug=slug,
                    category=category,
                    default_level=level,
                    tags=tags,
                    search_keywords=keywords,
                    is_featured=featured,
                )
            )
            added += 1
    db.session.commit()
    return added


def seed_platform_settings() -> None:
    defaults = {
        "showWelcome": True,
        "compactTables": False,
        "creditsPer30Min": int(os.getenv("CREDITS_PER_30_MINUTES", "2")),
        "starterCredits": int(os.getenv("STARTER_CREDITS", "10")),
    }
    for key, val in defaults.items():
        if db.session.get(PlatformSetting, key) is None:
            db.session.add(PlatformSetting(key=key, value_json=val))
    db.session.commit()


def seed_admin() -> User:
    from flask import current_app

    name = os.getenv("ADMIN_NAME", "Administrator").strip()
    email = normalize_email(os.getenv("ADMIN_EMAIL", "admin@lumora.demo"))
    password = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")

    user = User.query.filter_by(email=email).first()
    if user is None:
        if current_app.config.get("ENV") == "production" and (
            password == "ChangeMe123!" or len(password) < 12
        ):
            raise RuntimeError(
                "Refusing to create admin in production with a default or weak ADMIN_PASSWORD. "
                "Set a strong ADMIN_PASSWORD (12+ characters) in environment variables."
            )
        user = User(name=name, email=email, role="admin", status="active", is_verified=True)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        db.session.add(UserProfile(user_id=user.id, headline="Lumora Platform Administrator"))
        ensure_preferences(user.id)
        db.session.commit()
    return user


def seed_demo_students() -> None:
    """Seed Alex Morgan and Sophia Williams matching the existing frontend demo."""
    seed_skills()
    demo_specs = [
        {
            "name": "Alex Morgan",
            "email": "alex@lumora.demo",
            "department": "Computer Science",
            "section": "A",
            "headline": "CS Student & Python Enthusiast",
            "education": "B.Tech Computer Science, Lumora University",
            "year": "3rd Year",
            "location": "Hyderabad, India",
            "bio": "Love building web apps and learning clean UI/UX design.",
            "interests": ["Technology", "Web Development", "Problem Solving"],
            "teach": [("Python", "Intermediate"), ("JavaScript", "Intermediate"), ("HTML", "Advanced"), ("CSS", "Advanced")],
            "learn": [("UI / UX Design", "Beginner"), ("Figma", "Beginner")],
        },
        {
            "name": "Sophia Williams",
            "email": "sophia@lumora.demo",
            "department": "Design",
            "section": "B",
            "headline": "Interaction Designer & Figma Mentor",
            "education": "B.Des Interaction Design, Lumora University",
            "year": "2nd Year",
            "location": "Hyderabad, India",
            "bio": "Passionate about user-centered interfaces and excited to learn Python.",
            "interests": ["Design", "Creativity", "Technology"],
            "teach": [("UI / UX Design", "Advanced"), ("Figma", "Advanced")],
            "learn": [("Python", "Beginner"), ("Java", "Beginner"), ("Web Development", "Beginner")],
        },
    ]

    for spec in demo_specs:
        user = User.query.filter_by(email=spec["email"]).first()
        if user is None:
            user = User(
                name=spec["name"],
                email=spec["email"],
                role="student",
                status="active",
                is_verified=True,
                department=spec["department"],
                section=spec["section"],
            )
            user.set_password("DemoPass123!")
            db.session.add(user)
            db.session.flush()
            db.session.add(
                UserProfile(
                    user_id=user.id,
                    headline=spec["headline"],
                    education=spec["education"],
                    year_of_study=spec["year"],
                    location=spec["location"],
                    bio=spec["bio"],
                    interests=spec["interests"],
                )
            )
            ensure_preferences(user.id)
            grant_starter_credits(user.id)

            for sname, level in spec["teach"]:
                skill = Skill.query.filter_by(slug=slugify(sname)).first()
                if skill:
                    db.session.add(UserSkill(user_id=user.id, skill_id=skill.id, direction="teach", proficiency=level))
            for sname, level in spec["learn"]:
                skill = Skill.query.filter_by(slug=slugify(sname)).first()
                if skill:
                    db.session.add(UserSkill(user_id=user.id, skill_id=skill.id, direction="learn", proficiency=level))
    db.session.commit()


def register_cli_commands(app) -> None:
    @app.cli.command("seed-skills")
    def cmd_seed_skills():
        """Seed the global skill catalog."""
        count = seed_skills()
        seed_platform_settings()
        click.echo(f"Seeded {count} new skills and default platform settings.")

    @app.cli.command("seed-admin")
    def cmd_seed_admin():
        """Create or verify the initial admin account from .env."""
        user = seed_admin()
        click.echo(f"Admin ready: {user.email}")

    @app.cli.command("seed-demo")
    def cmd_seed_demo():
        """Seed skills, admin, and two demo students (Alex & Sophia)."""
        seed_skills()
        seed_platform_settings()
        seed_admin()
        seed_demo_students()
        click.echo("Demo data seeded successfully.")


if __name__ == "__main__":
    from app import create_app

    application = create_app()
    with application.app_context():
        db.create_all()
        seed_skills()
        seed_platform_settings()
        seed_admin()
        print("Database initialized with skills, settings, and admin account.")
