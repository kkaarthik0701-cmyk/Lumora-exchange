"""Learning Workspace routes scoped per partnership, with Google Meet scheduling."""

from flask import Blueprint, current_app, request

from extensions import db
from models.balance import CreditTransaction
from models.base import utcnow
from models.matching import Agreement, Partnership
from models.workspace import (
    JournalEntry,
    LearningSession,
    WorkspaceGoal,
    WorkspaceResource,
    WorkspaceTask,
)
from services.auth_helpers import (
    fail,
    get_json_body,
    is_valid_http_url,
    load_current_user,
    login_required,
    ok,
)
from services.meet_validator import parse_session_datetime, validate_google_meet_link
from services.notification_service import create_notification

workspace_bp = Blueprint("workspace", __name__, url_prefix="/api/partnerships/<partnership_id>")


def _get_authorized_partnership(partnership_id: str):
    me = load_current_user()
    partnership = db.session.get(Partnership, partnership_id)
    if partnership is None:
        return None, None, fail("Partnership not found.", status=404)
    if not partnership.involves(me.id):
        return None, None, fail("You do not have access to this workspace.", status=403)
    if request.method not in {"GET", "HEAD", "OPTIONS"} and partnership.status != "active":
        return None, None, fail("This partnership is not active, so its workspace is read-only.", status=403)
    return me, partnership, None


@workspace_bp.get("/workspace")
@login_required
def get_workspace(partnership_id: str):
    me, partnership, err = _get_authorized_partnership(partnership_id)
    if err:
        return err

    goals = WorkspaceGoal.query.filter_by(partnership_id=partnership_id).order_by(WorkspaceGoal.created_at.asc()).all()
    tasks = WorkspaceTask.query.filter_by(partnership_id=partnership_id).order_by(WorkspaceTask.created_at.asc()).all()
    sessions = (
        LearningSession.query.filter_by(partnership_id=partnership_id)
        .order_by(LearningSession.scheduled_at.asc())
        .all()
    )
    resources = (
        WorkspaceResource.query.filter_by(partnership_id=partnership_id)
        .order_by(WorkspaceResource.created_at.desc())
        .all()
    )
    journal = (
        JournalEntry.query.filter_by(partnership_id=partnership_id)
        .order_by(JournalEntry.created_at.desc())
        .all()
    )
    active_agreement = (
        Agreement.query.filter_by(partnership_id=partnership_id, status="active")
        .order_by(Agreement.version.desc())
        .first()
    )

    completed_tasks = sum(1 for t in tasks if t.completed)
    progress_pct = round((completed_tasks / len(tasks)) * 100) if tasks else 0

    return ok(
        {
            "partnership": partnership.to_dict(viewer_id=me.id),
            "activeAgreement": active_agreement.to_dict() if active_agreement else None,
            "stats": {
                "goalCount": len(goals),
                "taskCount": len(tasks),
                "completedTaskCount": completed_tasks,
                "progressPercent": progress_pct,
                "sessionCount": len(sessions),
                "journalCount": len(journal),
            },
            "goals": [g.to_dict() for g in goals],
            "tasks": [t.to_dict() for t in tasks],
            "sessions": [s.to_dict() for s in sessions],
            "resources": [r.to_dict() for r in resources],
            "journal": [j.to_dict() for j in journal],
        }
    )


# --- Goals ---
@workspace_bp.post("/goals")
@login_required
def add_goal(partnership_id: str):
    me, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    title = (get_json_body().get("title") or "").strip()
    if not title or len(title) > 120:
        return fail("Goal title must be between 1 and 120 characters.")
    goal = WorkspaceGoal(partnership_id=partnership_id, title=title, created_by=me.id)
    db.session.add(goal)
    db.session.commit()
    return ok({"goal": goal.to_dict()}, status=201)


@workspace_bp.delete("/goals/<goal_id>")
@login_required
def delete_goal(partnership_id: str, goal_id: str):
    _, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    goal = WorkspaceGoal.query.filter_by(id=goal_id, partnership_id=partnership_id).first()
    if goal is None:
        return fail("Goal not found.", status=404)
    db.session.delete(goal)
    db.session.commit()
    return ok(message="Goal deleted.")


# --- Tasks ---
@workspace_bp.post("/tasks")
@login_required
def add_task(partnership_id: str):
    me, partnership, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    data = get_json_body()
    title = (data.get("title") or "").strip()
    assignee_label = (data.get("assignee") or "You").strip()[:50]
    assignee_id = data.get("assigneeId")

    if not title or len(title) > 120:
        return fail("Task title must be between 1 and 120 characters.")
    if assignee_id and not partnership.involves(assignee_id):
        return fail("Assignee must belong to this partnership.")

    task = WorkspaceTask(
        partnership_id=partnership_id,
        title=title,
        assignee_id=assignee_id,
        assignee_label=assignee_label,
        created_by=me.id,
    )
    db.session.add(task)
    db.session.commit()
    return ok({"task": task.to_dict()}, status=201)


@workspace_bp.patch("/tasks/<task_id>")
@login_required
def update_task(partnership_id: str, task_id: str):
    _, partnership, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    task = WorkspaceTask.query.filter_by(id=task_id, partnership_id=partnership_id).first()
    if task is None:
        return fail("Task not found.", status=404)

    data = get_json_body()
    if "title" in data:
        title = (data.get("title") or "").strip()
        if not title or len(title) > 120:
            return fail("Task title must be between 1 and 120 characters.")
        task.title = title
    if "assignee" in data:
        task.assignee_label = (data.get("assignee") or "You").strip()[:50]
    if "assigneeId" in data:
        aid = data.get("assigneeId")
        if aid and not partnership.involves(aid):
            return fail("Assignee must belong to this partnership.")
        task.assignee_id = aid
    if "completed" in data:
        completed = bool(data.get("completed"))
        task.completed = completed
        task.completed_at = utcnow() if completed else None

    db.session.commit()
    return ok({"task": task.to_dict()})


@workspace_bp.delete("/tasks/<task_id>")
@login_required
def delete_task(partnership_id: str, task_id: str):
    _, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    task = WorkspaceTask.query.filter_by(id=task_id, partnership_id=partnership_id).first()
    if task is None:
        return fail("Task not found.", status=404)
    db.session.delete(task)
    db.session.commit()
    return ok(message="Task deleted.")


# --- Learning Sessions (Google Meet links only) ---
@workspace_bp.get("/sessions")
@login_required
def list_sessions(partnership_id: str):
    _, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    sessions = (
        LearningSession.query.filter_by(partnership_id=partnership_id)
        .order_by(LearningSession.scheduled_at.asc())
        .all()
    )
    return ok({"sessions": [s.to_dict() for s in sessions]})


@workspace_bp.post("/sessions")
@login_required
def create_session(partnership_id: str):
    me, partnership, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    data = get_json_body()
    topic = (data.get("topic") or "").strip()
    date_str = (data.get("date") or "").strip()
    time_str = (data.get("time") or "").strip()
    tz_name = (data.get("timezone") or current_app.config.get("DEFAULT_TIMEZONE", "Asia/Kolkata")).strip()
    raw_meet = (data.get("meetLink") or "").strip()
    notes = (data.get("notes") or "").strip()[:500]

    if not topic or len(topic) > 100:
        return fail("Session topic must be between 1 and 100 characters.")

    try:
        duration_minutes = int(data.get("durationMinutes", 60))
    except (TypeError, ValueError):
        return fail("Duration must be a number in minutes.")
    if duration_minutes < 15 or duration_minutes > 360:
        return fail("Duration must be between 15 and 360 minutes.")

    scheduled_utc, dt_err = parse_session_datetime(date_str, time_str, tz_name=tz_name, require_future=True)
    if dt_err:
        return fail(dt_err)

    meet_ok, meet_value = validate_google_meet_link(raw_meet)
    if not meet_ok:
        return fail(meet_value)

    active_agreement = (
        Agreement.query.filter_by(partnership_id=partnership_id, status="active")
        .order_by(Agreement.version.desc())
        .first()
    )
    session_obj = LearningSession(
        partnership_id=partnership_id,
        agreement_id=active_agreement.id if active_agreement else None,
        topic=topic,
        scheduled_at=scheduled_utc,
        date_str=date_str,
        time_str=time_str,
        timezone=tz_name,
        duration_minutes=duration_minutes,
        meet_link=meet_value,
        status="upcoming",
        notes=notes,
        created_by=me.id,
    )
    db.session.add(session_obj)
    db.session.flush()

    partner = partnership.partner_for(me.id)
    create_notification(
        user_id=partner.id,
        category="sessions",
        event_key=f"session:{session_obj.id}:created",
        title="New Learning Session Scheduled",
        message=f"{me.name} scheduled '{topic}' for {date_str} at {time_str}.",
        actor_name=me.name,
        action_url=f"exchange.html?partnershipId={partnership_id}",
        action_label="View Session",
    )
    db.session.commit()
    return ok({"session": session_obj.to_dict()}, status=201, message="Session scheduled.")


@workspace_bp.patch("/sessions/<session_id>")
@login_required
def update_session(partnership_id: str, session_id: str):
    me, partnership, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    session_obj = LearningSession.query.filter_by(id=session_id, partnership_id=partnership_id).first()
    if session_obj is None:
        return fail("Session not found.", status=404)

    data = get_json_body()
    if "topic" in data:
        topic = (data.get("topic") or "").strip()
        if not topic or len(topic) > 100:
            return fail("Session topic must be between 1 and 100 characters.")
        session_obj.topic = topic

    if "meetLink" in data:
        meet_ok, meet_value = validate_google_meet_link(data.get("meetLink") or "")
        if not meet_ok:
            return fail(meet_value)
        session_obj.meet_link = meet_value

    if "notes" in data:
        session_obj.notes = (data.get("notes") or "").strip()[:500]

    if "durationMinutes" in data:
        try:
            dur = int(data.get("durationMinutes"))
        except (TypeError, ValueError):
            return fail("Duration must be an integer.")
        if dur < 15 or dur > 360:
            return fail("Duration must be between 15 and 360 minutes.")
        session_obj.duration_minutes = dur

    rescheduled = False
    if "date" in data or "time" in data or "timezone" in data:
        new_date = (data.get("date") or session_obj.date_str).strip()
        new_time = (data.get("time") or session_obj.time_str).strip()
        new_tz = (data.get("timezone") or session_obj.timezone).strip()
        scheduled_utc, dt_err = parse_session_datetime(new_date, new_time, tz_name=new_tz, require_future=True)
        if dt_err:
            return fail(dt_err)
        session_obj.date_str = new_date
        session_obj.time_str = new_time
        session_obj.timezone = new_tz
        session_obj.scheduled_at = scheduled_utc
        rescheduled = True

    if "status" in data:
        new_status = (data.get("status") or "").strip().lower()
        if new_status not in {"upcoming", "completed", "cancelled", "rescheduled"}:
            return fail("Invalid session status.")
        session_obj.status = new_status
    elif rescheduled:
        session_obj.status = "rescheduled"

    partner = partnership.partner_for(me.id)
    create_notification(
        user_id=partner.id,
        category="sessions",
        event_key=f"session:{session_obj.id}:updated:{int(utcnow().timestamp())}",
        title="Learning Session Updated",
        message=f"{me.name} updated '{session_obj.topic}' ({session_obj.status}).",
        actor_name=me.name,
        action_url=f"exchange.html?partnershipId={partnership_id}",
        action_label="Open Workspace",
    )
    db.session.commit()
    return ok({"session": session_obj.to_dict()})


@workspace_bp.delete("/sessions/<session_id>")
@login_required
def delete_session(partnership_id: str, session_id: str):
    _, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    session_obj = LearningSession.query.filter_by(id=session_id, partnership_id=partnership_id).first()
    if session_obj is None:
        return fail("Session not found.", status=404)

    linked_credits = CreditTransaction.query.filter(
        CreditTransaction.session_id == session_id,
        CreditTransaction.status.in_(["pending", "completed", "disputed"]),
    ).first()
    if linked_credits is not None:
        return fail(
            "This session is linked to credit ledger entries and cannot be deleted. "
            "Cancel or complete the credit exchange, or mark the session cancelled instead.",
            status=409,
        )

    db.session.delete(session_obj)
    db.session.commit()
    return ok(message="Session deleted.")


# --- Shared Resources ---
@workspace_bp.post("/resources")
@login_required
def add_resource(partnership_id: str):
    me, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    data = get_json_body()
    title = (data.get("title") or "").strip()
    link = (data.get("link") or "").strip()
    if not title or len(title) > 100:
        return fail("Resource title must be between 1 and 100 characters.")
    if not is_valid_http_url(link):
        return fail("Resource link must start with http:// or https://")
    res = WorkspaceResource(partnership_id=partnership_id, title=title, link=link, created_by=me.id)
    db.session.add(res)
    db.session.commit()
    return ok({"resource": res.to_dict()}, status=201)


@workspace_bp.delete("/resources/<resource_id>")
@login_required
def delete_resource(partnership_id: str, resource_id: str):
    _, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    res = WorkspaceResource.query.filter_by(id=resource_id, partnership_id=partnership_id).first()
    if res is None:
        return fail("Resource not found.", status=404)
    db.session.delete(res)
    db.session.commit()
    return ok(message="Resource deleted.")


# --- Learning Journal ---
@workspace_bp.post("/journal")
@login_required
def add_journal(partnership_id: str):
    me, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    data = get_json_body()
    title = (data.get("title") or "").strip()
    content = (data.get("content") or "").strip()
    if not title or len(title) > 100:
        return fail("Journal title must be between 1 and 100 characters.")
    if not content or len(content) > 1000:
        return fail("Journal content must be between 1 and 1000 characters.")
    entry = JournalEntry(partnership_id=partnership_id, author_id=me.id, title=title, content=content)
    db.session.add(entry)
    db.session.commit()
    return ok({"entry": entry.to_dict()}, status=201)


@workspace_bp.patch("/journal/<entry_id>")
@login_required
def update_journal(partnership_id: str, entry_id: str):
    me, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    entry = JournalEntry.query.filter_by(id=entry_id, partnership_id=partnership_id).first()
    if entry is None:
        return fail("Journal entry not found.", status=404)
    if entry.author_id != me.id:
        return fail("Only the author can edit this journal entry.", status=403)
    data = get_json_body()
    if "title" in data:
        t = (data.get("title") or "").strip()
        if not t or len(t) > 100:
            return fail("Journal title must be between 1 and 100 characters.")
        entry.title = t
    if "content" in data:
        c = (data.get("content") or "").strip()
        if not c or len(c) > 1000:
            return fail("Journal content must be between 1 and 1000 characters.")
        entry.content = c
    db.session.commit()
    return ok({"entry": entry.to_dict()})


@workspace_bp.delete("/journal/<entry_id>")
@login_required
def delete_journal(partnership_id: str, entry_id: str):
    me, _, err = _get_authorized_partnership(partnership_id)
    if err:
        return err
    entry = JournalEntry.query.filter_by(id=entry_id, partnership_id=partnership_id).first()
    if entry is None:
        return fail("Journal entry not found.", status=404)
    if entry.author_id != me.id:
        return fail("Only the author can delete this journal entry.", status=403)
    db.session.delete(entry)
    db.session.commit()
    return ok(message="Journal entry deleted.")
