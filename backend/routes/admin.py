"""Admin Dashboard API routes (strict RBAC + audit logging + safe CSV exports)."""

from datetime import datetime, timezone
import secrets
import uuid

from flask import Blueprint, request
from sqlalchemy import func, or_

from extensions import db
from models.admin import AdminAuditLog, Feedback, PlatformSetting
from models.ai import AIActivityLog, AIAttachment
from models.balance import CreditTransaction
from models.base import isoformat_utc, utcnow
from models.matching import Agreement, MatchRequest, Partnership
from models.notifications import Notification
from models.skills import EvidenceFile, Skill, UserSkill
from models.user import User, UserProfile
from models.workspace import LearningSession
from services.auth_helpers import (
    admin_required,
    fail,
    get_json_body,
    is_valid_email,
    load_current_user,
    normalize_email,
    ok,
    slugify,
)
from services.credit_service import get_available_balance, lock_users_ordered
from services.csv_service import build_csv_response
from services.email_service import send_email
from services.notification_service import create_notification
from services.storage_service import delete_stored_file

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _paginate_rows(rows: list, default_per_page: int = 100) -> tuple[list, dict]:
    """Slice a list cleanly using optional ?page=&perPage= query parameters."""
    try:
        page = max(1, int(request.args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        per_page = min(200, max(1, int(request.args.get("perPage", default_per_page))))
    except (TypeError, ValueError):
        per_page = default_per_page
    total = len(rows)
    start = (page - 1) * per_page
    return rows[start : start + per_page], {"page": page, "perPage": per_page, "totalFiltered": total}


def _audit(action: str, target_type: str = "", target_id: str = "", details: dict | None = None) -> None:
    admin = load_current_user()
    db.session.add(
        AdminAuditLog(
            admin_id=admin.id if admin else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
        )
    )


def _rolling_six_month_activity():
    """Real rolling 6-month platform activity (fixes admin.js month % 6 collision bug)."""
    now = datetime.now(timezone.utc)
    buckets = []
    bucket_map = {}
    for offset in range(5, -1, -1):
        year = now.year
        month = now.month - offset
        while month <= 0:
            month += 12
            year -= 1
        key = f"{year:04d}-{month:02d}"
        entry = {
            "key": key,
            "label": datetime(year, month, 1).strftime("%b %Y"),
            "students": 0,
            "matches": 0,
            "sessions": 0,
        }
        buckets.append(entry)
        bucket_map[key] = entry

    for u in User.query.filter_by(role="student").all():
        if u.created_at:
            k = f"{u.created_at.year:04d}-{u.created_at.month:02d}"
            if k in bucket_map:
                bucket_map[k]["students"] += 1
    for m in MatchRequest.query.all():
        if m.created_at:
            k = f"{m.created_at.year:04d}-{m.created_at.month:02d}"
            if k in bucket_map:
                bucket_map[k]["matches"] += 1
    for s in LearningSession.query.all():
        if s.created_at:
            k = f"{s.created_at.year:04d}-{s.created_at.month:02d}"
            if k in bucket_map:
                bucket_map[k]["sessions"] += 1
    return buckets


@admin_bp.get("/overview")
@admin_required
def overview():
    total_students = User.query.filter_by(role="student").count()
    active_students = User.query.filter_by(role="student", status="active").count()
    total_partnerships = Partnership.query.count()
    total_sessions = LearningSession.query.count()
    recent_students = (
        User.query.filter_by(role="student").order_by(User.created_at.desc()).limit(5).all()
    )
    return ok(
        {
            "kpis": {
                "totalStudents": total_students,
                "activeStudents": active_students,
                "totalPartnerships": total_partnerships,
                "totalSessions": total_sessions,
            },
            "activitySeries": _rolling_six_month_activity(),
            "recentStudents": [u.to_summary_dict() for u in recent_students],
        }
    )


# --- Students ---
@admin_bp.get("/students")
@admin_required
def list_students():
    search = (request.args.get("search") or "").strip().lower()
    status_filter = (request.args.get("status") or "all").strip().lower()

    q = User.query.filter_by(role="student")
    if status_filter in {"active", "inactive", "suspended", "banned"}:
        q = q.filter_by(status=status_filter)
    rows = q.order_by(User.created_at.desc()).all()
    if search:
        rows = [
            u
            for u in rows
            if search in u.name.lower()
            or search in u.email.lower()
            or search in u.department.lower()
            or search in u.section.lower()
        ]
    page_rows, meta = _paginate_rows(rows)
    return ok(
        {
            "students": [u.to_summary_dict() for u in page_rows],
            "total": len(rows),
            "active": sum(1 for u in rows if u.status == "active"),
            "inactive": sum(1 for u in rows if u.status != "active"),
            **meta,
        }
    )


@admin_bp.post("/students")
@admin_required
def create_student():
    data = get_json_body()
    name = (data.get("name") or "").strip()
    email = normalize_email(data.get("email") or "")
    department = (data.get("department") or "").strip()[:120]
    section = (data.get("section") or "").strip()[:40]
    status = (data.get("status") or "active").strip().lower()

    if not name or len(name) < 2:
        return fail("Please enter a valid student name.")
    if not is_valid_email(email):
        return fail("Please enter a valid email address.")
    if status not in {"active", "inactive", "suspended", "banned"}:
        return fail("Invalid student status.")
    if User.query.filter_by(email=email).first():
        return fail("A student with this email already exists.", status=409)

    temp_pw = secrets.token_urlsafe(12) + "A1!"
    user = User(name=name, email=email, department=department, section=section, role="student", status=status)
    user.set_password(temp_pw)
    db.session.add(user)
    db.session.flush()
    db.session.add(UserProfile(user_id=user.id))
    _audit("student.create", "user", user.id, {"email": email})
    db.session.commit()

    # Deliver the generated temporary password privately instead of exposing it in the API response.
    # With EMAIL_PROVIDER=console (local dev), the credentials are printed to the backend terminal.
    emailed = send_email(
        to_email=user.email,
        subject="Your Lumora Exchange student account",
        text_body=(
            f"Hi {user.name},\n\n"
            f"An administrator created your Lumora Exchange account.\n"
            f"Email: {user.email}\n"
            f"Temporary password: {temp_pw}\n\n"
            f"Please log in and change your password from your profile settings."
        ),
    )
    return ok(
        {"student": user.to_summary_dict(), "credentialsEmailed": emailed},
        status=201,
        message="Student created." if emailed else "Student created, but the credentials email could not be sent.",
    )


@admin_bp.patch("/students/<user_id>")
@admin_required
def update_student(user_id: str):
    user = User.query.filter_by(id=user_id, role="student").first()
    if user is None:
        return fail("Student not found.", status=404)

    data = get_json_body()
    if "name" in data:
        name = (data.get("name") or "").strip()
        if len(name) < 2:
            return fail("Name must be at least 2 characters.")
        user.name = name
    if "email" in data:
        email = normalize_email(data.get("email") or "")
        if not is_valid_email(email):
            return fail("Invalid email address.")
        dup = User.query.filter(User.email == email, User.id != user.id).first()
        if dup:
            return fail("Email already in use by another account.", status=409)
        user.email = email
    if "department" in data:
        user.department = (data.get("department") or "").strip()[:120]
    if "section" in data:
        user.section = (data.get("section") or "").strip()[:40]
    if "status" in data:
        st = (data.get("status") or "").strip().lower()
        if st not in {"active", "inactive", "suspended", "banned"}:
            return fail("Invalid status.")
        user.status = st
        user.status_reason = (data.get("statusReason") or "").strip()[:300]

    _audit("student.update", "user", user.id, {"fields": list(data.keys())})
    db.session.commit()
    return ok({"student": user.to_summary_dict()})


@admin_bp.delete("/students/<user_id>")
@admin_required
def delete_student(user_id: str):
    user = User.query.filter_by(id=user_id, role="student").first()
    if user is None:
        return fail("Student not found.", status=404)
    email = user.email

    # Collect physical storage keys before DB rows cascade away
    stored_keys = [f.stored_key for f in EvidenceFile.query.filter_by(user_id=user.id).all()]
    stored_keys += [a.stored_key for a in AIAttachment.query.filter_by(user_id=user.id).all()]

    # Cancel any open pending/disputed credit groups involving this student on BOTH sides so
    # surviving partners never get stuck with half-deleted, unconfirmable pending entries.
    involved_open = CreditTransaction.query.filter(
        or_(CreditTransaction.user_id == user.id, CreditTransaction.counterparty_id == user.id),
        CreditTransaction.status.in_(["pending", "disputed"]),
    ).all()
    open_group_ids = {r.exchange_group_id for r in involved_open}
    if open_group_ids:
        db.session.query(CreditTransaction).filter(
            CreditTransaction.exchange_group_id.in_(open_group_ids),
            CreditTransaction.status.in_(["pending", "disputed"]),
        ).update({"status": "cancelled"}, synchronize_session=False)
        db.session.flush()

    _audit("student.delete", "user", user.id, {"email": email, "cancelledCreditGroups": len(open_group_ids)})
    try:
        db.session.delete(user)
        db.session.commit()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        return fail("Could not delete this student safely. No changes were saved.", status=500)

    # Storage files are removed after DB commit succeeds
    for key in stored_keys:
        delete_stored_file(key)
    return ok(message="Student deleted.")


# --- Skills ---
@admin_bp.get("/skills")
@admin_required
def list_skills():
    search = (request.args.get("search") or "").strip().lower()
    category = (request.args.get("category") or "all").strip().lower()
    q = Skill.query
    if category != "all":
        q = q.filter(func.lower(Skill.category) == category)
    rows = q.order_by(Skill.name.asc()).all()
    if search:
        rows = [s for s in rows if search in s.name.lower() or search in s.category.lower()]
    owner_count = db.session.query(func.count(func.distinct(UserSkill.user_id))).scalar() or 0
    categories = sorted({s.category for s in Skill.query.all()})
    return ok(
        {
            "skills": [s.to_dict() for s in rows],
            "categories": categories,
            "stats": {"total": len(rows), "categories": len(categories), "owners": int(owner_count)},
        }
    )


@admin_bp.post("/skills")
@admin_required
def create_skill():
    data = get_json_body()
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "technology").strip().lower()[:60]
    description = (data.get("description") or "").strip()[:300]
    if not name or len(name) > 100:
        return fail("Please enter a valid skill name.")
    slug = slugify(name)
    if Skill.query.filter_by(slug=slug).first():
        return fail("Skill already exists.", status=409)

    admin = load_current_user()
    skill = Skill(
        name=name,
        slug=slug,
        category=category,
        description=description,
        search_keywords=f"{name.lower()} {category}",
        is_featured=bool(data.get("isFeatured", False)),
        created_by=admin.id,
    )
    db.session.add(skill)
    db.session.flush()
    _audit("skill.create", "skill", skill.id, {"name": name})
    db.session.commit()
    return ok({"skill": skill.to_dict()}, status=201)


@admin_bp.delete("/skills/<skill_id>")
@admin_required
def delete_skill(skill_id: str):
    skill = db.session.get(Skill, skill_id)
    if skill is None:
        return fail("Skill not found.", status=404)
    _audit("skill.delete", "skill", skill.id, {"name": skill.name})
    db.session.delete(skill)
    db.session.commit()
    return ok(message="Skill deleted.")


# --- Monitoring ---
@admin_bp.get("/matches")
@admin_required
def list_matches():
    status = (request.args.get("status") or "all").strip().lower()
    q = MatchRequest.query
    if status in {"pending", "accepted", "declined", "cancelled"}:
        q = q.filter_by(status=status)
    rows = q.order_by(MatchRequest.created_at.desc()).all()
    all_rows = MatchRequest.query.all()
    page_rows, meta = _paginate_rows(rows)
    return ok(
        {
            "matches": [r.to_dict() for r in page_rows],
            "stats": {
                "total": len(all_rows),
                "pending": sum(1 for r in all_rows if r.status == "pending"),
                "accepted": sum(1 for r in all_rows if r.status == "accepted"),
            },
            **meta,
        }
    )


@admin_bp.get("/agreements")
@admin_required
def list_agreements():
    status = (request.args.get("status") or "all").strip().lower()
    q = Agreement.query
    if status in {"pending", "active", "completed", "cancelled", "disputed"}:
        q = q.filter_by(status=status)
    rows = q.order_by(Agreement.created_at.desc()).all()
    all_rows = Agreement.query.all()
    page_rows, meta = _paginate_rows(rows)
    return ok(
        {
            "agreements": [a.to_dict() for a in page_rows],
            "stats": {
                "total": len(all_rows),
                "active": sum(1 for a in all_rows if a.status == "active"),
                "completed": sum(1 for a in all_rows if a.status == "completed"),
            },
            **meta,
        }
    )


@admin_bp.get("/sessions")
@admin_required
def list_sessions():
    status = (request.args.get("status") or "all").strip().lower()
    q = LearningSession.query
    if status in {"upcoming", "completed", "cancelled", "rescheduled"}:
        q = q.filter_by(status=status)
    rows = q.order_by(LearningSession.scheduled_at.desc()).all()
    all_rows = LearningSession.query.all()
    page_rows, meta = _paginate_rows(rows)
    return ok(
        {
            "sessions": [s.to_dict() for s in page_rows],
            "stats": {
                "total": len(all_rows),
                "completed": sum(1 for s in all_rows if s.status == "completed"),
                "upcoming": sum(1 for s in all_rows if s.status in {"upcoming", "rescheduled"}),
            },
            **meta,
        }
    )


@admin_bp.get("/ai-activity")
@admin_required
def ai_activity():
    logs = AIActivityLog.query.order_by(AIActivityLog.created_at.desc()).limit(200).all()
    distinct_users = len({l.user_id for l in logs if l.user_id})
    ai_feedback_count = Feedback.query.filter_by(category="ai").count()
    return ok(
        {
            "activity": [l.to_dict() for l in logs],
            "stats": {
                "questions": AIActivityLog.query.count(),
                "distinctUsers": distinct_users,
                "aiFeedback": ai_feedback_count,
            },
        }
    )


# --- Notifications & Broadcast ---
@admin_bp.get("/notifications")
@admin_required
def admin_notifications():
    me = load_current_user()
    rows = (
        Notification.query.filter_by(user_id=me.id, is_dismissed=False)
        .order_by(Notification.created_at.desc())
        .all()
    )
    return ok({"notifications": [n.to_dict() for n in rows]})


@admin_bp.post("/notifications/broadcast")
@admin_required
def broadcast_notification():
    data = get_json_body()
    title = (data.get("title") or "").strip()
    message = (data.get("message") or "").strip()
    if not title or not message:
        return fail("Title and message are required.")

    students = User.query.filter_by(role="student", status="active").all()
    broadcast_id = uuid.uuid4().hex
    for s in students:
        create_notification(
            user_id=s.id,
            category="system",
            event_key=f"broadcast:{broadcast_id}:{s.id}",
            title=title,
            message=message,
            actor_name="Lumora Admin",
            respect_preferences=False,
        )
    _audit("notification.broadcast", "broadcast", broadcast_id, {"recipients": len(students), "title": title})
    db.session.commit()
    return ok({"recipients": len(students)}, status=201, message="Broadcast sent.")


# --- Balance & Adjustments ---
def _disputed_group_summaries() -> list[dict]:
    rows = (
        CreditTransaction.query.filter_by(status="disputed")
        .order_by(CreditTransaction.created_at.desc())
        .all()
    )
    grouped: dict[str, list[CreditTransaction]] = {}
    for r in rows:
        grouped.setdefault(r.exchange_group_id, []).append(r)
    summaries = []
    for gid, group_rows in grouped.items():
        first = group_rows[0]
        summaries.append(
            {
                "exchangeId": gid,
                "skill": first.skill_label,
                "description": first.description,
                "credits": first.credits,
                "duration": first.duration_minutes,
                "createdAt": isoformat_utc(first.created_at),
                "participants": [
                    {
                        "userId": r.user_id,
                        "name": r.user.name if r.user else "Deleted Student",
                        "direction": r.direction,
                    }
                    for r in group_rows
                ],
            }
        )
    return summaries


@admin_bp.get("/balance")
@admin_required
def admin_balance():
    tx_type = (request.args.get("type") or "all").strip().lower()
    status_filter = (request.args.get("status") or "all").strip().lower()
    q = CreditTransaction.query
    if tx_type in {"earned", "spent", "bonus", "adjustment", "refund"}:
        q = q.filter_by(direction=tx_type)
    elif tx_type in {"pending", "completed", "disputed", "cancelled"}:
        q = q.filter_by(status=tx_type)
    if status_filter in {"pending", "completed", "disputed", "cancelled"}:
        q = q.filter_by(status=status_filter)
    rows = q.order_by(CreditTransaction.created_at.desc()).limit(300).all()
    total_earned = sum(r.credits for r in rows if r.status == "completed" and r.direction == "earned")
    total_spent = sum(r.credits for r in rows if r.status == "completed" and r.direction == "spent")
    disputes = _disputed_group_summaries()
    return ok(
        {
            "transactions": [r.to_dict() for r in rows],
            "disputes": disputes,
            "stats": {
                "count": len(rows),
                "earned": total_earned,
                "spent": total_spent,
                "disputedGroups": len(disputes),
            },
        }
    )


@admin_bp.post("/balance/disputes/<group_id>/resolve")
@admin_required
def resolve_balance_dispute(group_id: str):
    admin = load_current_user()
    data = get_json_body()
    action = (data.get("action") or "").strip().lower()
    reason = (data.get("reason") or "").strip()[:200]
    if action not in {"complete", "cancel"}:
        return fail("Resolution action must be 'complete' or 'cancel'.")
    if not reason or len(reason) < 3:
        return fail("Please provide a resolution reason (at least 3 characters).")

    rows = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
    if len(rows) != 2:
        return fail("Exchange transaction group not found.", status=404)
    if any(r.status != "disputed" for r in rows):
        return fail(f"Exchange is not disputed (current status: {rows[0].status}).", status=409)

    new_status = "completed" if action == "complete" else "cancelled"
    if action == "complete":
        user_ids = sorted({r.user_id for r in rows})
        lock_users_ordered(user_ids[0], user_ids[1])
        spent_row = next((r for r in rows if r.direction == "spent"), None)
        if spent_row and get_available_balance(spent_row.user_id) < spent_row.credits:
            return fail(
                "Payer does not currently have enough unreserved credits to complete this exchange. "
                "Cancel the exchange or adjust balances instead.",
                status=409,
            )

    values: dict = {"status": new_status}
    if action == "complete":
        values["confirmed_by"] = admin.id
        values["confirmed_at"] = utcnow()

    updated = (
        db.session.query(CreditTransaction)
        .filter(
            CreditTransaction.exchange_group_id == group_id,
            CreditTransaction.status == "disputed",
        )
        .update(values, synchronize_session=False)
    )
    if updated != 2:
        db.session.rollback()
        return fail("Dispute was already resolved by another action.", status=409)

    skill_label = rows[0].skill_label
    credits = rows[0].credits
    for uid in {r.user_id for r in rows}:
        create_notification(
            user_id=uid,
            category="balance",
            event_key=f"credit:{group_id}:resolved:{action}:{uid}",
            title="Credit Dispute Resolved",
            message=(
                f"An administrator resolved the {skill_label} dispute ({credits} LC) by marking it "
                f"{'completed' if action == 'complete' else 'cancelled'}. Reason: {reason}"
            ),
            actor_name="Lumora Admin",
            action_url="balance.html",
            action_label="View Wallet",
        )
    _audit(
        "balance.dispute_resolve",
        "credit_exchange",
        group_id,
        {"action": action, "reason": reason, "skill": skill_label, "credits": credits},
    )
    try:
        db.session.commit()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        return fail("Could not save the dispute resolution. Please try again.", status=500)

    return ok(
        {"exchangeId": group_id, "status": new_status},
        message=f"Dispute resolved: exchange marked {new_status}.",
    )


@admin_bp.post("/balance/adjust")
@admin_required
def adjust_balance():
    admin = load_current_user()
    data = get_json_body()
    user_id = (data.get("userId") or "").strip()
    direction = (data.get("direction") or "adjustment").strip().lower()
    reason = (data.get("reason") or "").strip()[:200]
    raw_credits = data.get("credits")
    if isinstance(raw_credits, bool) or not isinstance(raw_credits, (int, str)):
        return fail("Credits must be a positive integer.")
    try:
        credits = int(str(raw_credits).strip())
    except (TypeError, ValueError):
        return fail("Credits must be a positive integer.")

    if direction not in {"adjustment", "refund", "bonus"} or credits <= 0 or not reason:
        return fail("Valid user, positive credits, direction, and reason are required.")
    target = db.session.get(User, user_id)
    if target is None:
        return fail("User not found.", status=404)

    tx = CreditTransaction(
        exchange_group_id=f"ADJ-{uuid.uuid4().hex}",
        user_id=target.id,
        counterparty_id=admin.id,
        direction=direction,
        skill_label="Admin Adjustment",
        description=reason,
        credits=credits,
        status="completed",
        initiated_by=admin.id,
        confirmed_by=admin.id,
        confirmed_at=utcnow(),
    )
    db.session.add(tx)
    create_notification(
        user_id=target.id,
        category="balance",
        event_key=f"credit:adj:{tx.exchange_group_id}:{target.id}",
        title="Credit Adjustment Added",
        message=f"An administrator added {credits} LC ({direction}) to your account. Reason: {reason}",
        actor_name="Lumora Admin",
        action_url="balance.html",
        action_label="View Wallet",
    )
    _audit("balance.adjust", "user", target.id, {"credits": credits, "direction": direction, "reason": reason})
    db.session.commit()
    return ok({"transaction": tx.to_dict()}, status=201)


# --- Reports ---
@admin_bp.get("/reports")
@admin_required
def reports():
    summary = {
        "totalStudents": User.query.filter_by(role="student").count(),
        "activeStudents": User.query.filter_by(role="student", status="active").count(),
        "totalSkills": Skill.query.count(),
        "matchRequests": MatchRequest.query.count(),
        "acceptedPartnerships": Partnership.query.count(),
        "agreements": Agreement.query.count(),
        "sessions": LearningSession.query.count(),
        "pendingFeedback": Feedback.query.filter_by(status="pending").count(),
    }
    return ok({"summary": summary, "activitySeries": _rolling_six_month_activity()})


# --- Feedback ---
@admin_bp.get("/feedback")
@admin_required
def list_feedback():
    status = (request.args.get("status") or "all").strip().lower()
    q = Feedback.query
    if status in {"pending", "reviewed", "resolved"}:
        q = q.filter_by(status=status)
    rows = q.order_by(Feedback.created_at.desc()).all()
    all_rows = Feedback.query.all()
    avg = round(sum(r.rating for r in all_rows) / len(all_rows), 2) if all_rows else 0.0
    page_rows, meta = _paginate_rows(rows)
    return ok(
        {
            "feedback": [r.to_dict() for r in page_rows],
            "stats": {
                "total": len(all_rows),
                "average": avg,
                "pending": sum(1 for r in all_rows if r.status == "pending"),
            },
            **meta,
        }
    )


@admin_bp.patch("/feedback/<feedback_id>")
@admin_required
def update_feedback(feedback_id: str):
    admin = load_current_user()
    fb = db.session.get(Feedback, feedback_id)
    if fb is None:
        return fail("Feedback not found.", status=404)
    data = get_json_body()
    new_status = (data.get("status") or "reviewed").strip().lower()
    if new_status not in {"pending", "reviewed", "resolved"}:
        return fail("Invalid feedback status.")
    fb.status = new_status
    if "adminNote" in data:
        fb.admin_note = (data.get("adminNote") or "").strip()[:500]
    fb.reviewed_by = admin.id
    fb.reviewed_at = utcnow()
    _audit("feedback.update", "feedback", fb.id, {"status": new_status})
    db.session.commit()
    return ok({"feedback": fb.to_dict()})


# --- Settings & Audit Logs ---
@admin_bp.get("/settings")
@admin_required
def get_settings():
    admin = load_current_user()
    rows = {r.key: r.value_json for r in PlatformSetting.query.all()}
    return ok({"admin": admin.to_summary_dict(), "settings": rows})


_ALLOWED_PLATFORM_SETTINGS = {
    "showWelcome": "bool",
    "compactTables": "bool",
    "creditsPer30Min": (1, 50),
    "starterCredits": (0, 1000),
}


def _validate_platform_setting(key: str, value) -> str | None:
    rule = _ALLOWED_PLATFORM_SETTINGS[key]
    if rule == "bool":
        if not isinstance(value, bool):
            return f"Setting '{key}' must be true or false."
        return None
    min_v, max_v = rule
    if isinstance(value, bool) or not isinstance(value, int):
        return f"Setting '{key}' must be a whole number."
    if not (min_v <= value <= max_v):
        return f"Setting '{key}' must be between {min_v} and {max_v}."
    return None


@admin_bp.put("/settings")
@admin_required
def update_settings():
    admin = load_current_user()
    data = get_json_body()

    # Validate everything before mutating anything (no partial saves on invalid input)
    new_name = None
    if "adminName" in data:
        new_name = (data.get("adminName") or "").strip()
        if len(new_name) < 2:
            return fail("Administrator display name must be at least 2 characters.")

    clean_settings = {}
    if "settings" in data:
        if not isinstance(data["settings"], dict):
            return fail("Settings must be a JSON object.")
        for key, value in data["settings"].items():
            clean_key = str(key)
            if clean_key not in _ALLOWED_PLATFORM_SETTINGS:
                return fail(f"Unknown platform setting '{clean_key}'.", status=400)
            err = _validate_platform_setting(clean_key, value)
            if err:
                return fail(err, status=400)
            clean_settings[clean_key] = value

    if new_name is not None:
        admin.name = new_name[:120]
    for clean_key, value in clean_settings.items():
        setting = db.session.get(PlatformSetting, clean_key)
        if setting is None:
            setting = PlatformSetting(key=clean_key, value_json=value, updated_by=admin.id)
            db.session.add(setting)
        else:
            setting.value_json = value
            setting.updated_by = admin.id
    _audit("settings.update", "settings", "platform", {"keys": sorted(clean_settings.keys())})
    db.session.commit()
    return ok(message="Settings saved.")


@admin_bp.get("/audit-logs")
@admin_required
def audit_logs():
    rows = AdminAuditLog.query.order_by(AdminAuditLog.created_at.desc()).limit(500).all()
    page_rows, meta = _paginate_rows(rows)
    return ok({"logs": [r.to_dict() for r in page_rows], **meta})


# --- Safe CSV Exports ---
@admin_bp.get("/exports/<resource>")
@admin_required
def export_csv(resource: str):
    if resource == "students":
        rows = User.query.filter_by(role="student").order_by(User.created_at.desc()).all()
        return build_csv_response(
            "lumora-students.csv",
            ["ID", "Name", "Email", "Department", "Section", "Status", "Joined"],
            [
                [u.id, u.name, u.email, u.department, u.section, u.status, u.created_at.isoformat()]
                for u in rows
            ],
        )
    if resource == "transactions":
        rows = CreditTransaction.query.order_by(CreditTransaction.created_at.desc()).all()
        return build_csv_response(
            "lumora-exchange-transactions.csv",
            ["ID", "Exchange Group", "Student", "Description", "Type", "Credits", "Status", "Date"],
            [
                [
                    r.id,
                    r.exchange_group_id,
                    r.user.name if r.user else "",
                    r.description,
                    r.direction,
                    r.credits,
                    r.status,
                    r.created_at.isoformat(),
                ]
                for r in rows
            ],
        )
    if resource == "report":
        summary = [
            ["Total Students", User.query.filter_by(role="student").count()],
            ["Active Students", User.query.filter_by(role="student", status="active").count()],
            ["Total Skills", Skill.query.count()],
            ["Match Requests", MatchRequest.query.count()],
            ["Accepted Partnerships", Partnership.query.count()],
            ["Agreements", Agreement.query.count()],
            ["Sessions", LearningSession.query.count()],
        ]
        return build_csv_response("lumora-platform-report.csv", ["Metric", "Value"], summary)

    return fail("Unknown export resource.", status=404)
