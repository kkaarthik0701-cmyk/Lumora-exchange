"""Exchange Balance routes: wallet summary, dual-party credit exchanges, safe CSV export."""

import re

from flask import Blueprint, request
from sqlalchemy import or_

from extensions import db
from models.balance import CreditTransaction
from models.matching import Partnership
from models.user import User
from models.workspace import LearningSession
from services.auth_helpers import fail, get_json_body, load_current_user, login_required, ok
from services.credit_service import (
    cancel_pending_exchange as _cancel_group,
    confirm_exchange,
    dispute_pending_exchange as _dispute_group,
    get_wallet_summary,
    initiate_exchange,
    make_idempotent_group_id,
)
from services.csv_service import build_csv_response
from services.notification_service import create_notification

balance_bp = Blueprint("balance", __name__, url_prefix="/api/balance")

_IDEMPOTENCY_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{8,128}$")


def _filtered_transactions(user_id: str):
    search = (request.args.get("search") or "").strip().lower()
    tx_filter = (request.args.get("type") or "all").strip().lower()
    sort = (request.args.get("sort") or "newest").strip().lower()

    q = CreditTransaction.query.filter_by(user_id=user_id)
    if tx_filter in {"earned", "spent", "bonus", "adjustment", "refund"}:
        q = q.filter(CreditTransaction.direction == tx_filter)
    elif tx_filter in {"pending", "completed", "disputed", "cancelled"}:
        q = q.filter(CreditTransaction.status == tx_filter)

    rows = q.all()
    if search:
        filtered = []
        for r in rows:
            partner_name = (r.counterparty.name if r.counterparty else "Lumora Exchange").lower()
            if (
                search in (r.skill_label or "").lower()
                or search in (r.description or "").lower()
                or search in partner_name
                or search in (r.id or "").lower()
            ):
                filtered.append(r)
        rows = filtered

    if sort == "oldest":
        rows.sort(key=lambda r: r.created_at)
    elif sort == "highest":
        rows.sort(key=lambda r: r.credits, reverse=True)
    elif sort == "lowest":
        rows.sort(key=lambda r: r.credits)
    else:
        rows.sort(key=lambda r: r.created_at, reverse=True)

    return rows


@balance_bp.get("/summary")
@login_required
def wallet_summary():
    me = load_current_user()
    summary = get_wallet_summary(me.id)
    return ok({"summary": summary})


@balance_bp.get("/transactions")
@login_required
def list_transactions():
    me = load_current_user()
    rows = _filtered_transactions(me.id)

    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("perPage", 25))))
    except ValueError:
        page, per_page = 1, 25

    total = len(rows)
    start = (page - 1) * per_page
    items = [r.to_dict() for r in rows[start : start + per_page]]
    return ok({"transactions": items, "total": total, "page": page, "perPage": per_page})


@balance_bp.post("/exchanges")
@login_required
def create_exchange():
    me = load_current_user()
    data = get_json_body()
    partner_id = (data.get("partnerId") or "").strip()
    exchange_type = (data.get("type") or "").strip().lower()
    skill = (data.get("skill") or "").strip()
    session_id = (data.get("sessionId") or "").strip() or None
    confirmed_checkbox = bool(data.get("completionConfirmed", False))

    if not partner_id or partner_id == me.id:
        return fail("Please select a valid learning partner.")
    if not skill or len(skill) > 80:
        return fail("Please enter the exchanged skill (1–80 characters).")
    if not confirmed_checkbox:
        return fail("Please confirm that the session was completed.")

    try:
        duration_minutes = int(data.get("duration"))
    except (TypeError, ValueError):
        return fail("Duration must be an integer between 30 and 180 minutes.")

    partnership = Partnership.query.filter(
        Partnership.status == "active",
        or_(
            (Partnership.student_a_id == me.id) & (Partnership.student_b_id == partner_id),
            (Partnership.student_a_id == partner_id) & (Partnership.student_b_id == me.id),
        ),
    ).first()
    if partnership is None:
        return fail("You can only exchange credits with an established learning partner.", status=403)

    # Optional Idempotency-Key header: deterministic group ID makes retries/double-clicks safe
    raw_key = (request.headers.get("Idempotency-Key") or "").strip()
    idem_group_id = None
    if raw_key:
        if not _IDEMPOTENCY_KEY_RE.match(raw_key):
            return fail("Idempotency-Key must be 8–128 letters, digits, hyphens, or underscores.", status=400)
        idem_group_id = make_idempotent_group_id(me.id, raw_key)
        prior = CreditTransaction.query.filter_by(exchange_group_id=idem_group_id).first()
        if prior is not None:
            if prior.initiated_by != me.id:
                return fail("Idempotency-Key conflict for another account.", status=409)
            return ok(
                {
                    "exchangeId": prior.exchange_group_id,
                    "status": prior.status,
                    "partnerName": prior.counterparty.name if prior.counterparty else "",
                },
                status=200,
                message="Exchange was already recorded.",
            )

    if session_id:
        linked_session = db.session.get(LearningSession, session_id)
        if linked_session is None or linked_session.partnership_id != partnership.id:
            return fail("The selected learning session does not belong to this partnership.")
        if linked_session.status == "cancelled":
            return fail("Cannot log credits against a cancelled session.")
        prior_session_tx = (
            CreditTransaction.query.filter(
                CreditTransaction.session_id == session_id,
                CreditTransaction.status != "cancelled",
            )
            .order_by(CreditTransaction.created_at.asc())
            .first()
        )
        if prior_session_tx is not None:
            if prior_session_tx.initiated_by != me.id:
                return fail("An exchange is already linked to this session.", status=409)
            return ok(
                {
                    "exchangeId": prior_session_tx.exchange_group_id,
                    "status": prior_session_tx.status,
                    "partnerName": prior_session_tx.counterparty.name if prior_session_tx.counterparty else "",
                },
                status=200,
                message="This session already has a logged exchange.",
            )

    group_id, err = initiate_exchange(
        initiator_id=me.id,
        partner_id=partner_id,
        partnership_id=partnership.id,
        exchange_type=exchange_type,
        skill=skill,
        duration_minutes=duration_minutes,
        session_id=session_id,
        group_id=idem_group_id,
    )
    if err:
        code = 409 if "already linked" in err.lower() or "idempotency-key" in err.lower() else 400
        return fail(err, status=code)

    partner = db.session.get(User, partner_id)
    create_notification(
        user_id=partner_id,
        category="balance",
        event_key=f"credit:{group_id}:pending",
        title="Confirm Credit Exchange",
        message=f"{me.name} logged a {duration_minutes}-minute {skill} session. Please confirm or dispute.",
        actor_name=me.name,
        action_url="balance.html",
        action_label="Review Credits",
    )
    try:
        db.session.commit()
    except Exception:  # noqa: BLE001
        db.session.rollback()
        # Concurrent retry with same idempotency key already committed: return existing cleanly
        if idem_group_id:
            existing = CreditTransaction.query.filter_by(exchange_group_id=idem_group_id).first()
            if existing is not None and existing.initiated_by == me.id:
                return ok(
                    {
                        "exchangeId": group_id,
                        "status": existing.status,
                        "partnerName": partner.name if partner else "",
                    },
                    status=200,
                    message="Exchange was already recorded.",
                )
        return fail("Could not record the exchange. Please try again.", status=500)
    return ok(
        {
            "exchangeId": group_id,
            "status": "pending",
            "partnerName": partner.name if partner else "",
        },
        status=201,
        message="Exchange logged as pending. Credits will settle once your partner confirms.",
    )


@balance_bp.post("/exchanges/<group_id>/confirm")
@login_required
def confirm_pending_exchange(group_id: str):
    me = load_current_user()
    rows, err, code = confirm_exchange(group_id, me.id)
    if err:
        return fail(err, status=code)

    initiator_id = rows[0].initiated_by
    if initiator_id:
        create_notification(
            user_id=initiator_id,
            category="balance",
            event_key=f"credit:{group_id}:confirmed",
            title="Credit Exchange Confirmed!",
            message=f"{me.name} confirmed your {rows[0].skill_label} exchange. Your balance has been updated.",
            actor_name=me.name,
            action_url="balance.html",
            action_label="View Wallet",
        )
    db.session.commit()
    return ok({"exchangeId": group_id, "status": "completed", "summary": get_wallet_summary(me.id)})


@balance_bp.post("/exchanges/<group_id>/dispute")
@login_required
def dispute_pending_exchange(group_id: str):
    me = load_current_user()
    ok_flag, err, code, other_id = _dispute_group(group_id, me.id)
    if not ok_flag:
        return fail(err, status=code)

    skill_row = CreditTransaction.query.filter_by(exchange_group_id=group_id).first()
    create_notification(
        user_id=other_id,
        category="balance",
        event_key=f"credit:{group_id}:disputed",
        title="Credit Exchange Disputed",
        message=f"{me.name} flagged the {(skill_row.skill_label if skill_row else '')} credit entry for review.",
        actor_name=me.name,
        action_url="balance.html",
        action_label="View Details",
    )
    db.session.commit()
    return ok({"exchangeId": group_id, "status": "disputed"}, message="Exchange marked as disputed.")


@balance_bp.post("/exchanges/<group_id>/cancel")
@login_required
def cancel_pending_exchange(group_id: str):
    me = load_current_user()
    ok_flag, err, code, other_id = _cancel_group(group_id, me.id)
    if not ok_flag:
        return fail(err, status=code)

    row = CreditTransaction.query.filter_by(exchange_group_id=group_id).first()
    skill_label = row.skill_label if row else "exchange"
    credits = row.credits if row else 0
    create_notification(
        user_id=other_id,
        category="balance",
        event_key=f"credit:{group_id}:cancelled",
        title="Credit Exchange Cancelled",
        message=f"{me.name} cancelled the pending {skill_label} exchange ({credits} LC). No credits were moved.",
        actor_name=me.name,
        action_url="balance.html",
        action_label="View Wallet",
    )
    db.session.commit()
    return ok(
        {"exchangeId": group_id, "status": "cancelled", "summary": get_wallet_summary(me.id)},
        message="Pending exchange cancelled.",
    )


@balance_bp.get("/export")
@login_required
def export_transactions_csv():
    me = load_current_user()
    rows = _filtered_transactions(me.id)
    headers = ["Transaction ID", "Student", "Partner", "Type", "Skill", "Duration Minutes", "Credits", "Status", "Date"]
    data_rows = [
        [
            r.id,
            me.name,
            r.counterparty.name if r.counterparty else "Lumora Exchange",
            r.direction,
            r.skill_label,
            r.duration_minutes,
            r.credits,
            r.status,
            r.created_at.isoformat() if r.created_at else "",
        ]
        for r in rows
    ]
    return build_csv_response("lumora-balance-transactions.csv", headers, data_rows)
