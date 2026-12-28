"""Atomic double-entry credit ledger service."""

from datetime import datetime, timezone
import uuid

from flask import current_app
from sqlalchemy import func

from extensions import db
from models.balance import CreditTransaction
from models.base import utcnow
from models.user import User


def get_credits_per_30_min() -> int:
    return int(current_app.config.get("CREDITS_PER_30_MINUTES", 2))


def get_starter_credits() -> int:
    return int(current_app.config.get("STARTER_CREDITS", 10))


def calculate_credits(duration_minutes: int) -> int:
    return (duration_minutes // 30) * get_credits_per_30_min()


def grant_starter_credits(user_id: str) -> CreditTransaction | None:
    """Grant one-time starter LC credits recorded as a real ledger bonus entry."""
    amount = get_starter_credits()
    if amount <= 0:
        return None
    already = CreditTransaction.query.filter_by(user_id=user_id, direction="bonus").first()
    if already:
        return already
    tx = CreditTransaction(
        exchange_group_id=f"BONUS-{uuid.uuid4()}",
        user_id=user_id,
        counterparty_id=None,
        direction="bonus",
        skill_label="Welcome Bonus",
        description="Lumora starter exchange credits",
        duration_minutes=0,
        credits=amount,
        status="completed",
        initiated_by=user_id,
        confirmed_by=user_id,
        confirmed_at=utcnow(),
    )
    db.session.add(tx)
    return tx


def _lock_users_ordered(user_id_a: str, user_id_b: str) -> None:
    """Lock user rows in deterministic order on PostgreSQL to prevent deadlocks & race overdrafts."""
    dialect = db.engine.dialect.name
    if dialect == "sqlite":
        return
    ordered = sorted([user_id_a, user_id_b])
    db.session.query(User).filter(User.id.in_(ordered)).order_by(User.id.asc()).with_for_update().all()


def get_wallet_summary(user_id: str) -> dict:
    """Compute balance, stats, rolling 6-month chart buckets, and teaching/learning share."""
    rows = CreditTransaction.query.filter_by(user_id=user_id).all()

    total_earned = 0
    total_bonus_adj = 0
    total_spent = 0
    pending_credits = 0
    completed_exchange_ids = set()

    for r in rows:
        if r.status == "completed":
            if r.direction == "earned":
                total_earned += r.credits
                completed_exchange_ids.add(r.exchange_group_id)
            elif r.direction == "spent":
                total_spent += r.credits
                completed_exchange_ids.add(r.exchange_group_id)
            elif r.direction in {"bonus", "refund", "adjustment"}:
                total_bonus_adj += r.credits
        elif r.status == "pending":
            pending_credits += r.credits

    available = max(0, total_earned + total_bonus_adj - total_spent)

    # Rolling 6 calendar months
    now = datetime.now(timezone.utc)
    months = []
    month_map = {}
    for offset in range(5, -1, -1):
        year = now.year
        month = now.month - offset
        while month <= 0:
            month += 12
            year -= 1
        key = f"{year:04d}-{month:02d}"
        label = datetime(year, month, 1).strftime("%b %Y")
        bucket = {"key": key, "label": label, "earned": 0, "spent": 0}
        months.append(bucket)
        month_map[key] = bucket

    for r in rows:
        if r.status != "completed" or r.direction not in {"earned", "spent"}:
            continue
        ts = r.created_at
        if ts is None:
            continue
        key = f"{ts.year:04d}-{ts.month:02d}"
        if key in month_map:
            month_map[key][r.direction] += r.credits

    share_total = total_earned + total_spent
    teaching_pct = round((total_earned / share_total) * 100) if share_total > 0 else 0
    learning_pct = 100 - teaching_pct if share_total > 0 else 0

    return {
        "available": available,
        "totalEarned": total_earned,
        "totalSpent": total_spent,
        "starterAndAdjustments": total_bonus_adj,
        "pendingCredits": pending_credits,
        "completedExchanges": len(completed_exchange_ids),
        "monthlyActivity": months,
        "teachingShare": teaching_pct,
        "learningShare": learning_pct,
    }


def get_available_balance(user_id: str) -> int:
    completed_in = (
        db.session.query(func.coalesce(func.sum(CreditTransaction.credits), 0))
        .filter(
            CreditTransaction.user_id == user_id,
            CreditTransaction.status == "completed",
            CreditTransaction.direction.in_(["earned", "bonus", "refund", "adjustment"]),
        )
        .scalar()
    )
    completed_out = (
        db.session.query(func.coalesce(func.sum(CreditTransaction.credits), 0))
        .filter(
            CreditTransaction.user_id == user_id,
            CreditTransaction.status == "completed",
            CreditTransaction.direction == "spent",
        )
        .scalar()
    )
    return int(completed_in) - int(completed_out)


def initiate_exchange(
    *,
    initiator_id: str,
    partner_id: str,
    partnership_id: str,
    exchange_type: str,
    skill: str,
    duration_minutes: int,
    session_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Create paired PENDING credit entries awaiting partner confirmation."""
    if exchange_type not in {"teaching", "learning"}:
        return None, "Exchange type must be 'teaching' or 'learning'."
    if not isinstance(duration_minutes, int) or duration_minutes < 30 or duration_minutes > 180 or duration_minutes % 30 != 0:
        return None, "Duration must be between 30 and 180 minutes in 30-minute increments."

    _lock_users_ordered(initiator_id, partner_id)

    credits = calculate_credits(duration_minutes)
    if exchange_type == "teaching":
        payer_id = partner_id
        initiator_dir, partner_dir = "earned", "spent"
        init_desc = f"Teaching {skill}"
        part_desc = f"Learning {skill}"
    else:
        payer_id = initiator_id
        initiator_dir, partner_dir = "spent", "earned"
        init_desc = f"Learning {skill}"
        part_desc = f"Teaching {skill}"

    payer_balance = get_available_balance(payer_id)
    if payer_balance < credits:
        if payer_id == initiator_id:
            return None, f"Insufficient balance ({payer_balance} LC available, {credits} LC required)."
        return None, f"Your partner has insufficient balance ({payer_balance} LC available, {credits} LC required)."

    group_id = str(uuid.uuid4())
    tx_initiator = CreditTransaction(
        exchange_group_id=group_id,
        user_id=initiator_id,
        counterparty_id=partner_id,
        partnership_id=partnership_id,
        session_id=session_id,
        direction=initiator_dir,
        skill_label=skill,
        description=init_desc,
        duration_minutes=duration_minutes,
        credits=credits,
        status="pending",
        initiated_by=initiator_id,
    )
    tx_partner = CreditTransaction(
        exchange_group_id=group_id,
        user_id=partner_id,
        counterparty_id=initiator_id,
        partnership_id=partnership_id,
        session_id=session_id,
        direction=partner_dir,
        skill_label=skill,
        description=part_desc,
        duration_minutes=duration_minutes,
        credits=credits,
        status="pending",
        initiated_by=initiator_id,
    )
    db.session.add(tx_initiator)
    db.session.add(tx_partner)
    db.session.flush()
    return group_id, None


def confirm_exchange(group_id: str, confirmer_id: str) -> tuple[list[CreditTransaction] | None, str | None, int]:
    """Partner confirms pending exchange -> atomically completes both entries."""
    rows = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
    if len(rows) != 2:
        return None, "Exchange transaction not found.", 404

    participant_ids = {r.user_id for r in rows}
    if confirmer_id not in participant_ids:
        return None, "You are not part of this exchange.", 403
    if rows[0].initiated_by == confirmer_id:
        return None, "Only your partner can confirm this exchange.", 403
    if any(r.status != "pending" for r in rows):
        return None, f"Exchange is already {rows[0].status}.", 409

    # Lock both users & re-check payer balance atomically at confirmation time
    sorted_ids = sorted(participant_ids)
    _lock_users_ordered(sorted_ids[0], sorted_ids[1])
    spent_row = next((r for r in rows if r.direction == "spent"), None)
    if spent_row and get_available_balance(spent_row.user_id) < spent_row.credits:
        return None, "Payer no longer has enough credits to complete this exchange.", 409

    now = utcnow()
    updated_count = (
        db.session.query(CreditTransaction)
        .filter(
            CreditTransaction.exchange_group_id == group_id,
            CreditTransaction.status == "pending",
        )
        .update(
            {
                "status": "completed",
                "confirmed_by": confirmer_id,
                "confirmed_at": now,
            },
            synchronize_session=False,
        )
    )
    if updated_count != 2:
        db.session.rollback()
        return None, "Exchange has already been processed.", 409

    refreshed = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
    return refreshed, None, 200
