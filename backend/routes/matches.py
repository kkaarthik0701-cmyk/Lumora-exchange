"""Reciprocal skill matching, match requests, and partnerships routes."""

from flask import Blueprint, request
from sqlalchemy import or_

from extensions import db
from models.base import utcnow
from models.matching import MatchRequest, Partnership
from models.skills import Skill
from models.user import User
from services.auth_helpers import (
    fail,
    get_json_body,
    load_current_user,
    login_required,
    ok,
    skills_match,
    slugify,
)
from services.notification_service import create_notification

matches_bp = Blueprint("matches", __name__, url_prefix="/api")


def _find_pending_between(user_a: str, user_b: str) -> MatchRequest | None:
    return MatchRequest.query.filter(
        MatchRequest.status == "pending",
        or_(
            (MatchRequest.sender_id == user_a) & (MatchRequest.receiver_id == user_b),
            (MatchRequest.sender_id == user_b) & (MatchRequest.receiver_id == user_a),
        ),
    ).first()


def _find_partnership_between(user_a: str, user_b: str) -> Partnership | None:
    return Partnership.query.filter(
        Partnership.status == "active",
        or_(
            (Partnership.student_a_id == user_a) & (Partnership.student_b_id == user_b),
            (Partnership.student_a_id == user_b) & (Partnership.student_b_id == user_a),
        ),
    ).first()


@matches_bp.get("/matches/discover")
@login_required
def discover_matches():
    me = load_current_user()
    query_skill = (request.args.get("skill") or "").strip()
    preferred_level = (request.args.get("level") or "Any").strip()

    if not query_skill:
        return fail("Please enter a skill you want to learn.")
    if preferred_level not in {"Any", "Beginner", "Intermediate", "Advanced"}:
        return fail("Invalid skill level filter.")

    my_teach = [s for s in me.skills if s.direction == "teach" and s.skill]
    candidates = User.query.filter(User.id != me.id, User.status == "active", User.role == "student").all()

    results = []
    for cand in candidates:
        cand_teach = [s for s in cand.skills if s.direction == "teach" and s.skill]
        cand_learn = [s for s in cand.skills if s.direction == "learn" and s.skill]

        matched_teach = None
        for us in cand_teach:
            if skills_match(query_skill, us.skill.name):
                if preferred_level == "Any" or us.proficiency == preferred_level:
                    matched_teach = us
                    break
        if matched_teach is None:
            continue

        # Reciprocal check: I must be able to teach at least one skill they want to learn
        reciprocal = []
        for my_s in my_teach:
            if any(skills_match(my_s.skill.name, their_want.skill.name) for their_want in cand_learn):
                reciprocal.append(my_s.skill.name)
        if not reciprocal:
            continue

        prof = cand.profile
        pending = _find_pending_between(me.id, cand.id)
        partnership = _find_partnership_between(me.id, cand.id)

        results.append(
            {
                "student": {
                    "id": cand.id,
                    "name": cand.name,
                    "initials": cand.initials,
                    "department": cand.department,
                    "headline": prof.headline if prof else "",
                    "education": prof.education if prof else "",
                    "location": prof.location if prof else "",
                    "photoUrl": f"/api/files/{prof.photo_file_id}" if (prof and prof.photo_file_id) else "",
                    "offered": [s.skill.name for s in cand_teach],
                    "wanted": [s.skill.name for s in cand_learn],
                },
                "matchedSkill": matched_teach.skill.name,
                "matchedSkillLevel": matched_teach.proficiency,
                "reciprocalSkills": sorted(set(reciprocal)),
                "hasPendingRequest": pending is not None,
                "pendingDirection": (
                    "sent" if (pending and pending.sender_id == me.id) else ("received" if pending else None)
                ),
                "isConnected": partnership is not None,
                "partnershipId": partnership.id if partnership else None,
            }
        )

    results.sort(key=lambda item: len(item["reciprocalSkills"]), reverse=True)
    return ok({"matches": results, "total": len(results)})


@matches_bp.get("/matches/requests")
@login_required
def list_requests():
    me = load_current_user()
    incoming = (
        MatchRequest.query.filter_by(receiver_id=me.id)
        .order_by(MatchRequest.created_at.desc())
        .all()
    )
    sent = (
        MatchRequest.query.filter_by(sender_id=me.id)
        .order_by(MatchRequest.created_at.desc())
        .all()
    )
    return ok(
        {
            "incoming": [r.to_dict() for r in incoming],
            "sent": [r.to_dict() for r in sent],
        }
    )


@matches_bp.post("/matches/requests")
@login_required
def create_request():
    me = load_current_user()
    data = get_json_body()
    receiver_id = (data.get("receiverId") or "").strip()
    requested_skill = (data.get("requestedSkill") or "").strip()[:100]
    offered_skill = (data.get("offeredSkill") or "").strip()[:100]
    requested_level = (data.get("requestedLevel") or "").strip() or None

    if not receiver_id or not requested_skill or not offered_skill:
        return fail("Receiver, requested skill, and offered skill are required.")
    if receiver_id == me.id:
        return fail("You cannot send an exchange request to yourself.")

    receiver = db.session.get(User, receiver_id)
    if receiver is None or receiver.status != "active":
        return fail("Student not found.", status=404)

    if _find_partnership_between(me.id, receiver.id):
        return fail("You already have an active partnership with this student.", status=409)
    if _find_pending_between(me.id, receiver.id):
        return fail("A pending exchange request already exists between you two.", status=409)

    offered_obj = Skill.query.filter_by(slug=slugify(offered_skill)).first()
    requested_obj = Skill.query.filter_by(slug=slugify(requested_skill)).first()

    req = MatchRequest(
        sender_id=me.id,
        receiver_id=receiver.id,
        offered_skill_id=offered_obj.id if offered_obj else None,
        requested_skill_id=requested_obj.id if requested_obj else None,
        offered_skill_label=offered_skill,
        requested_skill_label=requested_skill,
        requested_level=requested_level,
        status="pending",
    )
    db.session.add(req)
    db.session.flush()

    create_notification(
        user_id=receiver.id,
        category="requests",
        event_key=f"request:{req.id}:received",
        title="New Exchange Request",
        message=f"{me.name} wants to learn {requested_skill} and can teach {offered_skill}.",
        actor_name=me.name,
        action_url="matches.html",
        action_label="Review Request",
    )
    db.session.commit()
    return ok({"request": req.to_dict()}, status=201, message="Exchange request sent.")


@matches_bp.post("/matches/requests/<request_id>/accept")
@login_required
def accept_request(request_id: str):
    me = load_current_user()
    req = db.session.get(MatchRequest, request_id)
    if req is None:
        return fail("Request not found.", status=404)
    if req.receiver_id != me.id:
        return fail("Only the recipient can accept this request.", status=403)
    if req.status != "pending":
        return fail(f"Request is already {req.status}.", status=409)

    req.status = "accepted"
    partnership = _find_partnership_between(req.sender_id, req.receiver_id)
    if partnership is None:
        partnership = Partnership(
            source_request_id=req.id,
            student_a_id=req.sender_id,
            student_b_id=req.receiver_id,
            offered_skill_label=req.offered_skill_label,
            requested_skill_label=req.requested_skill_label,
            status="active",
        )
        db.session.add(partnership)
        db.session.flush()

    create_notification(
        user_id=req.sender_id,
        category="requests",
        event_key=f"request:{req.id}:accepted",
        title="Exchange Request Accepted!",
        message=f"{me.name} accepted your request to exchange {req.offered_skill_label} for {req.requested_skill_label}.",
        actor_name=me.name,
        action_url=f"agreement.html?partnershipId={partnership.id}",
        action_label="Create Agreement",
    )
    for uid in (req.sender_id, req.receiver_id):
        other_name = me.name if uid == req.sender_id else (req.sender.name if req.sender else "your partner")
        create_notification(
            user_id=uid,
            category="partnerships",
            event_key=f"partnership:{partnership.id}:created:{uid}",
            title="New Learning Partnership",
            message=f"You are now partnered with {other_name}. Set up your exchange agreement to begin!",
            actor_name=other_name,
            action_url=f"agreement.html?partnershipId={partnership.id}",
            action_label="Open Agreement",
        )
    db.session.commit()
    return ok(
        {"request": req.to_dict(), "partnership": partnership.to_dict(viewer_id=me.id)},
        message="Partnership created!",
    )


@matches_bp.post("/matches/requests/<request_id>/decline")
@login_required
def decline_request(request_id: str):
    me = load_current_user()
    req = db.session.get(MatchRequest, request_id)
    if req is None:
        return fail("Request not found.", status=404)
    if req.receiver_id != me.id:
        return fail("Only the recipient can decline this request.", status=403)
    if req.status != "pending":
        return fail(f"Request is already {req.status}.", status=409)

    req.status = "declined"
    create_notification(
        user_id=req.sender_id,
        category="requests",
        event_key=f"request:{req.id}:declined",
        title="Exchange Request Declined",
        message=f"{me.name} declined your exchange request for {req.requested_skill_label}.",
        actor_name=me.name,
        action_url="matches.html",
        action_label="Find Another Match",
    )
    db.session.commit()
    return ok({"request": req.to_dict()}, message="Request declined.")


@matches_bp.post("/matches/requests/<request_id>/cancel")
@login_required
def cancel_request(request_id: str):
    me = load_current_user()
    req = db.session.get(MatchRequest, request_id)
    if req is None:
        return fail("Request not found.", status=404)
    if req.sender_id != me.id:
        return fail("Only the sender can cancel this request.", status=403)
    if req.status != "pending":
        return fail(f"Request is already {req.status}.", status=409)

    req.status = "cancelled"
    req.cancelled_at = utcnow()
    db.session.commit()
    return ok({"request": req.to_dict()}, message="Request cancelled.")


@matches_bp.get("/partnerships")
@login_required
def list_partnerships():
    me = load_current_user()
    rows = (
        Partnership.query.filter(
            or_(Partnership.student_a_id == me.id, Partnership.student_b_id == me.id)
        )
        .order_by(Partnership.created_at.desc())
        .all()
    )
    return ok({"partnerships": [p.to_dict(viewer_id=me.id) for p in rows]})
