"""Mutual exchange agreement routes with draft locking & versioned re-agreements."""

from flask import Blueprint, request
from sqlalchemy import func

from extensions import db
from models.base import utcnow
from models.matching import Agreement, Partnership
from services.auth_helpers import fail, get_json_body, load_current_user, login_required, ok
from services.notification_service import create_notification

agreements_bp = Blueprint("agreements", __name__, url_prefix="/api")

VALID_DURATIONS = {"2 weeks", "4 weeks", "6 weeks", "8 weeks", "12 weeks"}
VALID_SESSION_LENGTHS = {30, 45, 60, 90}
REQUIRED_RULES = [
    "Respect each other's time",
    "Attend agreed learning sessions",
    "Communicate schedule changes early",
    "Give constructive feedback",
    "Maintain respectful communication",
]


def _parse_agreement_payload(data: dict) -> tuple[dict | None, str | None]:
    goals = (data.get("learningGoals") or "").strip()
    duration = (data.get("duration") or "").strip()
    notes = (data.get("additionalNotes") or "").strip()[:600]
    rules = data.get("rules")

    try:
        sessions_per_week = int(data.get("sessionsPerWeek"))
    except (TypeError, ValueError):
        return None, "Please select sessions per week (1–5)."

    raw_len = str(data.get("sessionLengthMinutes") or data.get("sessionLength") or "").replace("minutes", "").strip()
    try:
        session_length_min = int(raw_len)
    except (TypeError, ValueError):
        return None, "Please select a valid session length (30, 45, 60, or 90 minutes)."

    if not goals or len(goals) > 1000:
        return None, "Please enter learning goals (1–1000 characters)."
    if duration not in VALID_DURATIONS:
        return None, "Please select a valid agreement duration."
    if sessions_per_week < 1 or sessions_per_week > 5:
        return None, "Sessions per week must be between 1 and 5."
    if session_length_min not in VALID_SESSION_LENGTHS:
        return None, "Session length must be 30, 45, 60, or 90 minutes."
    if not isinstance(rules, list) or len(rules) < 5:
        return None, "All 5 partnership expectation rules must be accepted."

    return {
        "learning_goals": goals,
        "duration_label": duration,
        "sessions_per_week": sessions_per_week,
        "session_length_minutes": session_length_min,
        "rules": [str(r)[:120] for r in rules[:10]],
        "additional_notes": notes,
    }, None


@agreements_bp.get("/agreements")
@login_required
def list_agreements():
    me = load_current_user()
    pid = (request.args.get("partnershipId") or "").strip()

    q = Agreement.query.join(Partnership).filter(
        (Partnership.student_a_id == me.id) | (Partnership.student_b_id == me.id)
    )
    if pid:
        q = q.filter(Agreement.partnership_id == pid)
    rows = q.order_by(Agreement.partnership_id.asc(), Agreement.version.desc()).all()
    return ok({"agreements": [a.to_dict() for a in rows]})


@agreements_bp.get("/agreements/<agreement_id>")
@login_required
def get_agreement(agreement_id: str):
    me = load_current_user()
    ag = db.session.get(Agreement, agreement_id)
    if ag is None or ag.partnership is None:
        return fail("Agreement not found.", status=404)
    if not ag.partnership.involves(me.id) and me.role != "admin":
        return fail("Access denied.", status=403)
    return ok({"agreement": ag.to_dict()})


@agreements_bp.post("/partnerships/<partnership_id>/agreements")
@login_required
def create_agreement(partnership_id: str):
    me = load_current_user()
    partnership = db.session.get(Partnership, partnership_id)
    if partnership is None:
        return fail("Partnership not found.", status=404)
    if not partnership.involves(me.id):
        return fail("You are not part of this partnership.", status=403)

    latest = (
        Agreement.query.filter_by(partnership_id=partnership_id)
        .order_by(Agreement.version.desc())
        .first()
    )
    if latest and latest.status in {"pending", "active"}:
        return fail(
            "An open or active agreement already exists for this partnership. Update or cancel it first.",
            status=409,
        )

    fields, err = _parse_agreement_payload(get_json_body())
    if err:
        return fail(err)

    max_ver = (
        db.session.query(func.coalesce(func.max(Agreement.version), 0))
        .filter_by(partnership_id=partnership_id)
        .scalar()
    )
    ag = Agreement(
        partnership_id=partnership_id,
        version=int(max_ver) + 1,
        meeting_platform="Google Meet",
        status="pending",
        created_by=me.id,
        updated_by=me.id,
        **fields,
    )
    db.session.add(ag)
    db.session.flush()

    partner = partnership.partner_for(me.id)
    create_notification(
        user_id=partner.id,
        category="agreements",
        event_key=f"agreement:{ag.id}:created",
        title="New Exchange Agreement Draft",
        message=f"{me.name} created agreement v{ag.version}. Please review and confirm.",
        actor_name=me.name,
        action_url=f"agreement.html?partnershipId={partnership.id}",
        action_label="Review Agreement",
    )
    db.session.commit()
    return ok({"agreement": ag.to_dict()}, status=201, message="Agreement created.")


@agreements_bp.put("/agreements/<agreement_id>")
@login_required
def update_agreement(agreement_id: str):
    me = load_current_user()
    ag = db.session.get(Agreement, agreement_id)
    if ag is None or ag.partnership is None:
        return fail("Agreement not found.", status=404)
    if not ag.partnership.involves(me.id):
        return fail("Access denied.", status=403)
    if ag.is_locked:
        return fail("This agreement is locked after confirmation or cancellation.", status=409)

    fields, err = _parse_agreement_payload(get_json_body())
    if err:
        return fail(err)

    for attr, val in fields.items():
        setattr(ag, attr, val)
    ag.updated_by = me.id
    db.session.commit()
    return ok({"agreement": ag.to_dict()}, message="Agreement updated.")


@agreements_bp.post("/agreements/<agreement_id>/confirm")
@login_required
def confirm_agreement(agreement_id: str):
    me = load_current_user()
    ag = db.session.get(Agreement, agreement_id)
    if ag is None or ag.partnership is None:
        return fail("Agreement not found.", status=404)
    p = ag.partnership
    if not p.involves(me.id):
        return fail("Access denied.", status=403)
    if ag.status in {"cancelled", "completed", "disputed"}:
        return fail(f"Cannot confirm an agreement that is {ag.status}.", status=409)

    now = utcnow()
    if p.student_a_id == me.id:
        if ag.student_a_confirmed_at:
            return fail("You have already confirmed this agreement.", status=409)
        ag.student_a_confirmed_at = now
    else:
        if ag.student_b_confirmed_at:
            return fail("You have already confirmed this agreement.", status=409)
        ag.student_b_confirmed_at = now

    partner = p.partner_for(me.id)
    if ag.student_a_confirmed_at and ag.student_b_confirmed_at:
        ag.status = "active"
        for uid in (p.student_a_id, p.student_b_id):
            create_notification(
                user_id=uid,
                category="agreements",
                event_key=f"agreement:{ag.id}:active:{uid}",
                title="Agreement Activated!",
                message="Both partners confirmed the terms. Your Learning Workspace is now active!",
                actor_name=me.name,
                action_url=f"exchange.html?partnershipId={p.id}",
                action_label="Open Workspace",
            )
    else:
        create_notification(
            user_id=partner.id,
            category="agreements",
            event_key=f"agreement:{ag.id}:confirmed_by:{me.id}",
            title="Partner Confirmed Agreement",
            message=f"{me.name} confirmed agreement v{ag.version}. Confirm to activate your partnership.",
            actor_name=me.name,
            action_url=f"agreement.html?partnershipId={p.id}",
            action_label="Confirm Agreement",
        )

    db.session.commit()
    return ok({"agreement": ag.to_dict()}, message="Agreement confirmed.")


@agreements_bp.post("/agreements/<agreement_id>/cancel")
@login_required
def cancel_agreement(agreement_id: str):
    me = load_current_user()
    ag = db.session.get(Agreement, agreement_id)
    if ag is None or ag.partnership is None:
        return fail("Agreement not found.", status=404)
    p = ag.partnership
    if not p.involves(me.id):
        return fail("Access denied.", status=403)
    if ag.status in {"cancelled", "completed"}:
        return fail(f"Agreement is already {ag.status}.", status=409)

    data = get_json_body()
    ag.status = "cancelled"
    ag.cancelled_by = me.id
    ag.cancelled_at = utcnow()
    ag.cancel_reason = (data.get("reason") or "").strip()[:500]

    partner = p.partner_for(me.id)
    create_notification(
        user_id=partner.id,
        category="agreements",
        event_key=f"agreement:{ag.id}:cancelled",
        title="Agreement Cancelled",
        message=f"{me.name} cancelled agreement v{ag.version}. You can create a new agreement anytime.",
        actor_name=me.name,
        action_url=f"agreement.html?partnershipId={p.id}",
        action_label="View Agreement",
    )
    db.session.commit()
    return ok({"agreement": ag.to_dict()}, message="Agreement cancelled. You may now create a new version.")
