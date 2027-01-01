"""Atomic double-entry credit ledger service."""

from datetime import datetime, timezone
import uuid

from flask import current_app
from sqlalchemy import func

from extensions import db
from models.admin import PlatformSetting
from models.balance import CreditTransaction
from models.base import utcnow
from models.matching import Partnership
from models.user import User
from models.workspace import LearningSession


def _read_int_setting(key: str, config_key: str, min_value: int, max_value: int, default: int) -> int:
    """Read validated admin platform setting, falling back to env config defaults."""
    try:
        setting = db.session.get(PlatformSetting, key)
        raw = setting.value_json if setting is not None else None
        if isinstance(raw, bool):
            raise ValueError("boolean is not a valid credit rate")
        if raw is None:
            raise ValueError("missing setting")
        value = int(raw)
        if min_value <= value <= max_value:
            return value
    except (TypeError, ValueError):
        pass
    try:
        fallback = int(current_app.config.get(config_key, default))
        return fallback if min_value <= fallback <= max_value else default
    except (TypeError, ValueError):
        return default


def get_credits_per_30_min() -> int:
    return _read_int_setting("creditsPer30Min", "CREDITS_PER_30_MINUTES", 1, 50, 2)


def get_starter_credits() -> int:
    return _read_int_setting("starterCredits", "STARTER_CREDITS", 0, 1000, 10)


def calculate_credits(duration_minutes: int) -> int:
    return (duration_minutes // 30) * get_credits_per_30_min()


def make_idempotent_group_id(initiator_id: str, idempotency_key: str) -> str:
    """Deterministic 36-char UUID group ID scoped to the initiating user."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"lumora-credit:{initiator_id}:{idempotency_key}"))


def grant_starter_credits(user_id: str) -> CreditTransaction | None:
    """Grant one-time starter LC credits recorded as a real ledger bonus entry.

    Dedupe is scoped to the Welcome Bonus entry so unrelated admin 'bonus' adjustments
    never consume or block a student's one-time starter grant.
    """
    amount = get_starter_credits()
    if amount <= 0:
        return None
    already = CreditTransaction.query.filter_by(
        user_id=user_id, direction="bonus", skill_label="Welcome Bonus"
    ).first()
    if already:
        return already
    tx = CreditTransaction(
        exchange_group_id=str(uuid.uuid4()),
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


def lock_users_ordered(user_id_a: str, user_id_b: str) -> None:
    """Serialize balance-affecting transactions for a pair of users.

    PostgreSQL: row-level FOR UPDATE locks on users rows (deterministic order avoids deadlocks).
    SQLite: a no-op UPDATE acquires the database write lock immediately, blocking concurrent
    writers until commit/rollback so balance checks + inserts cannot interleave (overdraft-safe).
    """
    ordered = sorted({user_id_a, user_id_b})
    dialect = db.engine.dialect.name
    if dialect == "sqlite":
        # No-op UPDATE acquires SQLite's database write lock immediately, blocking concurrent
        # writers until commit/rollback so balance checks + inserts cannot interleave.
        db.session.query(User).filter(User.id.in_(ordered)).update(
            {User.id: User.id}, synchronize_session=False
        )
        return
    db.session.query(User).filter(User.id.in_(ordered)).order_by(User.id.asc()).with_for_update().all()


def get_wallet_summary(user_id: str) -> dict:
    """Compute balance, stats, rolling 6-month chart buckets, and teaching/learning share.

    `available` reserves pending outgoing spends so users cannot commit the same LC twice,
    and equals get_available_balance(user_id) exactly.
    """
    rows = CreditTransaction.query.filter_by(user_id=user_id).all()

    total_earned = 0
    total_bonus_adj = 0
    total_spent = 0
    pending_incoming = 0
    pending_outgoing = 0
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
            if r.direction == "spent":
                pending_outgoing += r.credits
            elif r.direction == "earned":
                pending_incoming += r.credits

    available = total_earned + total_bonus_adj - total_spent - pending_outgoing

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
        "pendingCredits": pending_incoming,
        "pendingOutgoing": pending_outgoing,
        "creditsPer30Min": get_credits_per_30_min(),
        "completedExchanges": len(completed_exchange_ids),
        "monthlyActivity": months,
        "teachingShare": teaching_pct,
        "learningShare": learning_pct,
    }


def get_available_balance(user_id: str, exclude_group_id: str | None = None) -> int:
    """Completed inflows minus completed outflows minus pending outgoing reservations."""
    base_filters = [CreditTransaction.user_id == user_id]
    if exclude_group_id:
        base_filters.append(CreditTransaction.exchange_group_id != exclude_group_id)

    completed_in = (
        db.session.query(func.coalesce(func.sum(CreditTransaction.credits), 0))
        .filter(
            *base_filters,
            CreditTransaction.status == "completed",
            CreditTransaction.direction.in_(["earned", "bonus", "refund", "adjustment"]),
        )
        .scalar()
    )
    completed_out = (
        db.session.query(func.coalesce(func.sum(CreditTransaction.credits), 0))
        .filter(
            *base_filters,
            CreditTransaction.status == "completed",
            CreditTransaction.direction == "spent",
        )
        .scalar()
    )
    pending_out = (
        db.session.query(func.coalesce(func.sum(CreditTransaction.credits), 0))
        .filter(
            *base_filters,
            CreditTransaction.status == "pending",
            CreditTransaction.direction == "spent",
        )
        .scalar()
    )
    return int(completed_in) - int(completed_out) - int(pending_out)


def initiate_exchange(
    *,
    initiator_id: str,
    partner_id: str,
    partnership_id: str,
    exchange_type: str,
    skill: str,
    duration_minutes: int,
    session_id: str | None = None,
    group_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Create paired PENDING credit entries awaiting partner confirmation."""
    if exchange_type not in {"teaching", "learning"}:
        return None, "Exchange type must be 'teaching' or 'learning'."
    if not isinstance(duration_minutes, int) or duration_minutes < 30 or duration_minutes > 180 or duration_minutes % 30 != 0:
        return None, "Duration must be between 30 and 180 minutes in 30-minute increments."

    partnership = db.session.get(Partnership, partnership_id)
    if partnership is None or partnership.status != "active":
        return None, "Partnership is not active."
    if partner_id == initiator_id or not partnership.involves(initiator_id) or not partnership.involves(partner_id):
        return None, "Partnership participants do not match this exchange."

    if session_id:
        linked_session = db.session.get(LearningSession, session_id)
        if linked_session is None:
            return None, "The selected learning session was not found."
        if linked_session.partnership_id != partnership_id:
            return None, "That learning session does not belong to this partnership."
        if linked_session.status == "cancelled":
            return None, "Cannot log credits against a cancelled session."

    group_id = group_id or str(uuid.uuid4())
    if len(group_id) > 36:
        return None, "Invalid exchange group reference."

    # Acquire write locks BEFORE dedupe and balance checks to close race windows
    lock_users_ordered(initiator_id, partner_id)

    # Idempotent replay: identical group_id for same initiator & pair returns existing group
    existing_group_rows = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
    if existing_group_rows:
        participants = {r.user_id for r in existing_group_rows}
        if (
            len(existing_group_rows) == 2
            and existing_group_rows[0].initiated_by == initiator_id
            and participants == {initiator_id, partner_id}
        ):
            return group_id, None
        return None, "Idempotency-Key was already used for a different exchange."

    # One non-cancelled credit exchange per learning session
    if session_id:
        existing_for_session = (
            CreditTransaction.query.filter(
                CreditTransaction.session_id == session_id,
                CreditTransaction.status != "cancelled",
            )
            .order_by(CreditTransaction.created_at.asc())
            .first()
        )
        if existing_for_session is not None:
            if existing_for_session.initiated_by == initiator_id:
                return existing_for_session.exchange_group_id, None
            return None, "An exchange is already linked to this session."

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

    partnership_id = rows[0].partnership_id
    if partnership_id:
        partnership = db.session.get(Partnership, partnership_id)
        if partnership is not None and partnership.status != "active":
            return None, "Cannot confirm credits for an inactive partnership.", 409

    # Lock both users & re-check payer balance atomically at confirmation time.
    # Pending reservations for THIS group are excluded because pending -> completed is net-neutral.
    sorted_ids = sorted(participant_ids)
    lock_users_ordered(sorted_ids[0], sorted_ids[1])
    spent_row = next((r for r in rows if r.direction == "spent"), None)
    if spent_row and get_available_balance(spent_row.user_id, exclude_group_id=group_id) < spent_row.credits:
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


def cancel_pending_exchange(group_id: str, actor_id: str) -> tuple[bool, str | None, int, str | None]:
    """Atomically cancel a pending exchange group by a participant. Returns (ok, err, status, other_user_id)."""
    rows = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
    if len(rows) != 2:
        return False, "Exchange transaction not found.", 404, None

    participant_ids = [r.user_id for r in rows]
    if actor_id not in participant_ids:
        return False, "Access denied.", 403, None
    if any(r.status != "pending" for r in rows):
        return False, f"Exchange is already {rows[0].status}.", 409, None

    updated_count = (
        db.session.query(CreditTransaction)
        .filter(
            CreditTransaction.exchange_group_id == group_id,
            CreditTransaction.status == "pending",
        )
        .update({"status": "cancelled"}, synchronize_session=False)
    )
    if updated_count != 2:
        db.session.rollback()
        return False, "Exchange has already been processed.", 409, None

    other_id = next(uid for uid in participant_ids if uid != actor_id)
    return True, None, 200, other_id


def dispute_pending_exchange(group_id: str, actor_id: str) -> tuple[bool, str | None, int, str | None]:
    """Atomically mark a pending exchange disputed by a participant."""
    rows = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
    if len(rows) != 2:
        return False, "Exchange transaction not found.", 404, None

    participant_ids = [r.user_id for r in rows]
    if actor_id not in participant_ids:
        return False, "Access denied.", 403, None
    if any(r.status != "pending" for r in rows):
        return False, f"Exchange is already {rows[0].status}.", 409, None

    updated_count = (
        db.session.query(CreditTransaction)
        .filter(
            CreditTransaction.exchange_group_id == group_id,
            CreditTransaction.status == "pending",
        )
        .update({"status": "disputed"}, synchronize_session=False)
    )
    if updated_count != 2:
        db.session.rollback()
        return False, "Exchange has already been processed.", 409, None

    other_id = next(uid for uid in participant_ids if uid != actor_id)
    return True, None, 200, other_id
