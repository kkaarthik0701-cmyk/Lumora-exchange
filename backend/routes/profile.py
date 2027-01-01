"""Student profile, skills, projects, and proof-of-work file upload routes."""

from flask import Blueprint, current_app, request

from extensions import db
from models.skills import EvidenceFile, Project, Skill, UserSkill
from models.user import User, UserProfile
from services.auth_helpers import (
    fail,
    get_json_body,
    is_valid_http_url,
    load_current_user,
    login_required,
    ok,
    slugify,
)
from services.storage_service import (
    EVIDENCE_MIMES,
    PHOTO_MIMES,
    delete_stored_file,
    save_bytes,
    serve_stored_file,
    validate_upload,
)

profile_bp = Blueprint("profile", __name__, url_prefix="/api")


def _ensure_profile(user: User) -> UserProfile:
    if user.profile is None:
        prof = UserProfile(user_id=user.id)
        db.session.add(prof)
        db.session.flush()
        return prof
    return user.profile


def _compute_completion(user: User, profile: UserProfile, teach: list, learn: list, projects: list, evidence: list) -> int:
    # Includes linkedinUrl (fixing the profile.js omission)
    checks = [
        bool(user.name.strip()),
        bool(profile.headline.strip()),
        bool(profile.education.strip()),
        bool(profile.location.strip()),
        bool(profile.bio.strip()),
        bool(profile.photo_file_id),
        len(teach) > 0,
        len(learn) > 0,
        bool(profile.github_url or profile.portfolio_url or profile.linkedin_url),
        len(projects) > 0,
        len(evidence) > 0,
    ]
    return round((sum(checks) / len(checks)) * 100)


def _serialize_profile(user: User, include_private: bool = True) -> dict:
    prof = _ensure_profile(user)
    teach = [s.to_dict() for s in user.skills if s.direction == "teach"]
    learn = [s.to_dict() for s in user.skills if s.direction == "learn"]
    projects = [p.to_dict() for p in user.projects]
    evidence = [e.to_dict() for e in user.evidence_files if e.purpose == "evidence"]
    completion = _compute_completion(user, prof, teach, learn, projects, evidence)

    data = {
        "id": user.id,
        "name": user.name,
        "initials": user.initials,
        "department": user.department,
        "headline": prof.headline,
        "education": prof.education,
        "yearOfStudy": prof.year_of_study,
        "location": prof.location,
        "bio": prof.bio,
        "photoUrl": f"/api/files/{prof.photo_file_id}" if prof.photo_file_id else "",
        "github": prof.github_url,
        "portfolio": prof.portfolio_url,
        "linkedin": prof.linkedin_url,
        "interests": prof.interests or [],
        "teachSkills": teach,
        "learnSkills": learn,
        "projects": projects,
        "completionPercent": completion,
    }
    if include_private:
        data["email"] = user.email
        data["evidence"] = evidence
        data["isVerified"] = user.is_verified
    return data


@profile_bp.get("/profile/me")
@login_required
def get_my_profile():
    user = load_current_user()
    return ok({"profile": _serialize_profile(user, include_private=True)})


@profile_bp.get("/profiles/<user_id>")
@login_required
def get_public_profile(user_id: str):
    target = db.session.get(User, user_id)
    if target is None or target.status != "active":
        return fail("Student profile not found.", status=404)
    return ok({"profile": _serialize_profile(target, include_private=False)})


@profile_bp.put("/profile/me")
@login_required
def update_my_profile():
    user = load_current_user()
    prof = _ensure_profile(user)
    data = get_json_body()

    if "name" in data:
        name = (data.get("name") or "").strip()
        if len(name) < 2 or len(name) > 120:
            return fail("Name must be between 2 and 120 characters.")
        user.name = name

    for key, attr, max_len in [
        ("department", "department", 120),
        ("section", "section", 40),
    ]:
        if key in data:
            setattr(user, attr, (data.get(key) or "").strip()[:max_len])

    for key, attr, max_len in [
        ("headline", "headline", 160),
        ("education", "education", 160),
        ("yearOfStudy", "year_of_study", 60),
        ("location", "location", 120),
        ("bio", "bio", 2000),
    ]:
        if key in data:
            setattr(prof, attr, (data.get(key) or "").strip()[:max_len])

    for key, attr in [
        ("github", "github_url"),
        ("portfolio", "portfolio_url"),
        ("linkedin", "linkedin_url"),
    ]:
        if key in data:
            val = (data.get(key) or "").strip()
            if val and not is_valid_http_url(val):
                return fail(f"Please provide a valid http:// or https:// URL for {key}.")
            setattr(prof, attr, val[:500])

    if "interests" in data:
        raw = data.get("interests")
        if not isinstance(raw, list):
            return fail("Interests must be a list of strings.")
        prof.interests = [str(item).strip()[:60] for item in raw if str(item).strip()][:15]

    db.session.commit()
    return ok({"profile": _serialize_profile(user, include_private=True)}, message="Profile updated.")


@profile_bp.post("/profile/photo")
@login_required
def upload_photo():
    user = load_current_user()
    prof = _ensure_profile(user)
    file_storage = request.files.get("photo") or request.files.get("file")

    data, mime, err = validate_upload(
        file_storage,
        allowed_mimes=PHOTO_MIMES,
        max_bytes=current_app.config["PROFILE_PHOTO_MAX_BYTES"],
    )
    if err:
        return fail(err)

    stored_key = save_bytes(data, file_storage.filename, folder="photos", mime_type=mime)

    old_photo_id = prof.photo_file_id
    record = EvidenceFile(
        user_id=user.id,
        purpose="photo",
        original_name=file_storage.filename[:255],
        stored_key=stored_key,
        mime_type=mime,
        size_bytes=len(data),
    )
    db.session.add(record)
    db.session.flush()
    prof.photo_file_id = record.id

    old_stored_key = None
    if old_photo_id:
        old_rec = db.session.get(EvidenceFile, old_photo_id)
        if old_rec:
            old_stored_key = old_rec.stored_key
            db.session.delete(old_rec)

    try:
        db.session.commit()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        delete_stored_file(stored_key)
        return fail("Could not save the photo. Please try again.", status=500)
    if old_stored_key:
        delete_stored_file(old_stored_key)
    return ok({"photoUrl": f"/api/files/{record.id}", "file": record.to_dict()}, status=201)


@profile_bp.post("/profile/skills")
@login_required
def add_profile_skill():
    user = load_current_user()
    data = get_json_body()
    raw_name = (data.get("name") or "").strip()
    direction = (data.get("direction") or "").strip().lower()
    proficiency = (data.get("proficiency") or "Intermediate").strip().title()
    category = (data.get("category") or "technology").strip().lower()[:60]

    if not raw_name or len(raw_name) > 100:
        return fail("Please enter a valid skill name (1–100 characters).")
    if direction not in {"teach", "learn"}:
        return fail("Direction must be 'teach' or 'learn'.")
    if proficiency not in {"Beginner", "Intermediate", "Advanced"}:
        return fail("Proficiency must be Beginner, Intermediate, or Advanced.")

    slug = slugify(raw_name)
    skill = Skill.query.filter_by(slug=slug).first()
    if skill is None:
        skill = Skill(
            name=raw_name,
            slug=slug,
            category=category,
            search_keywords=raw_name.lower(),
            created_by=user.id,
        )
        db.session.add(skill)
        db.session.flush()

    existing = UserSkill.query.filter_by(user_id=user.id, skill_id=skill.id, direction=direction).first()
    if existing:
        existing.proficiency = proficiency
        db.session.commit()
        return ok({"skill": existing.to_dict()}, message="Skill updated.")

    link = UserSkill(user_id=user.id, skill_id=skill.id, direction=direction, proficiency=proficiency)
    db.session.add(link)
    db.session.commit()
    return ok({"skill": link.to_dict()}, status=201, message="Skill added.")


@profile_bp.delete("/profile/skills/<user_skill_id>")
@login_required
def delete_profile_skill(user_skill_id: str):
    user = load_current_user()
    link = UserSkill.query.filter_by(id=user_skill_id, user_id=user.id).first()
    if link is None:
        return fail("Skill not found.", status=404)
    db.session.delete(link)
    db.session.commit()
    return ok(message="Skill removed.")


@profile_bp.post("/profile/projects")
@login_required
def add_project():
    user = load_current_user()
    data = get_json_body()
    name = (data.get("name") or "").strip()
    skill_label = (data.get("skill") or "").strip()[:80]
    url = (data.get("url") or "").strip()
    description = (data.get("description") or "").strip()[:600]

    if not name or len(name) > 120:
        return fail("Please enter a project name (1–120 characters).")
    if not is_valid_http_url(url):
        return fail("Please enter a valid http:// or https:// project URL.")

    project = Project(user_id=user.id, name=name, skill_label=skill_label, url=url, description=description)
    db.session.add(project)
    db.session.commit()
    return ok({"project": project.to_dict()}, status=201, message="Project added.")


@profile_bp.delete("/profile/projects/<project_id>")
@login_required
def delete_project(project_id: str):
    user = load_current_user()
    project = Project.query.filter_by(id=project_id, user_id=user.id).first()
    if project is None:
        return fail("Project not found.", status=404)
    db.session.delete(project)
    db.session.commit()
    return ok(message="Project removed.")


@profile_bp.post("/profile/evidence")
@login_required
def upload_evidence():
    user = load_current_user()
    file_storage = request.files.get("file") or request.files.get("evidence")

    data, mime, err = validate_upload(
        file_storage,
        allowed_mimes=EVIDENCE_MIMES,
        max_bytes=current_app.config["EVIDENCE_FILE_MAX_BYTES"],
    )
    if err:
        return fail(err)

    stored_key = save_bytes(data, file_storage.filename, folder="evidence", mime_type=mime)
    record = EvidenceFile(
        user_id=user.id,
        purpose="evidence",
        original_name=file_storage.filename[:255],
        stored_key=stored_key,
        mime_type=mime,
        size_bytes=len(data),
    )
    db.session.add(record)
    db.session.commit()
    return ok({"evidence": record.to_dict()}, status=201, message="Evidence uploaded.")


@profile_bp.delete("/profile/evidence/<file_id>")
@login_required
def delete_evidence(file_id: str):
    user = load_current_user()
    record = EvidenceFile.query.filter_by(id=file_id, user_id=user.id, purpose="evidence").first()
    if record is None:
        return fail("Evidence file not found.", status=404)
    stored_key = record.stored_key
    db.session.delete(record)
    db.session.commit()
    delete_stored_file(stored_key)
    return ok(message="Evidence removed.")


@profile_bp.get("/files/<file_id>")
@login_required
def download_file(file_id: str):
    user = load_current_user()
    record = db.session.get(EvidenceFile, file_id)
    if record is None:
        return fail("File not found.", status=404)

    # Profile photos are visible to logged-in members; evidence files only to owner or admin
    if record.purpose != "photo" and record.user_id != user.id and user.role != "admin":
        return fail("You do not have permission to access this file.", status=403)

    resp = serve_stored_file(
        record.stored_key,
        mime_type=record.mime_type,
        download_name=record.original_name,
        as_attachment=(request.args.get("download") == "1"),
    )
    if resp is None:
        return fail("Stored file is missing.", status=404)
    return resp
