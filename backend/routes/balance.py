"""Exchange Balance routes: wallet summary, dual-party credit exchanges, safe CSV export."""

from flask import Blueprint, request
from sqlalchemy import or_

from extensions import db
from models.balance import CreditTransaction
from models.matching import Partnership
from models.user import User
from services.auth_helpers import fail, get_json_body, load_current_user, login_required, ok
from services.credit_service import confirm_exchange, get_wallet_summary, initiate_exchange
from services.csv_service import build_csv_response
from services.notification_service import create_notification

balance_bp = Blueprint("balance", __name__, url_prefix="/api/balance")


def _filtered_transactions(user_id: str):
    search = (request.args.get("search") or "").strip().lower()
    tx_filter = (request.args.get("type") or "all").strip().lower()
    sort = (request.args.get("sort") or "newest").strip().lower()

    q = CreditTransaction.query.filter_by(user_id=user_id)
    if tx_filter in {"earned", "spent", "bonus", "adjustment", "refund"}:
        q = q.filter(CreditTransaction.direction == tx_filter)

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

    group_id, err = initiate_exchange(
        initiator_id=me.id,
        partner_id=partner_id,
        partnership_id=partnership.id,
        exchange_type=exchange_type,
        skill=skill,
        duration_minutes=duration_minutes,
        session_id=session_id,
    )
    if err:
        return fail(err, status=400)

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
    db.session.commit()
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
    rows = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
    if len(rows) != 2:
        return fail("Exchange transaction not found.", status=404)
    if me.id not in {r.user_id for r in rows}:
        return fail("Access denied.", status=403)
    if any(r.status != "pending" for r in rows):
        return fail(f"Exchange is already {rows[0].status}.", status=409)

    for r in rows:
        r.status = "disputed"

    other_id = next(r.user_id for r in rows if r.user_id != me.id)
    create_notification(
        user_id=other_id,
        category="balance",
        event_key=f"credit:{group_id}:disputed",
        title="Credit Exchange Disputed",
        message=f"{me.name} flagged the {rows[0].skill_label} credit entry for review.",
        actor_name=me.name,
        action_url="balance.html",
        action_label="View Details",
    )
    db.session.commit()
    return ok({"exchangeId": group_id, "status": "disputed"}, message="Exchange marked as disputed.")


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
