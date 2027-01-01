"""AI Doubt Assistant routes: scoped conversations, validated attachments, daily quota."""

from datetime import datetime, timedelta, timezone
import logging

from flask import Blueprint, current_app, request

from extensions import db, limiter
from models.ai import AIActivityLog, AIAttachment, AIConversation, AIMessage
from models.base import utcnow
from services.ai_service import (
    AIServiceError,
    build_conversation_document_context,
    classify_topic,
    generate_reply,
    process_attachments,
)
from services.auth_helpers import fail, get_json_body, load_current_user, login_required, ok
from services.storage_service import (
    AI_AUDIO_MIMES,
    AI_DOC_MIMES,
    AI_IMAGE_MIMES,
    TEXT_CODE_EXTENSIONS,
    delete_stored_file,
    read_stored_bytes,
    save_bytes,
    serve_stored_file,
    validate_upload,
)

logger = logging.getLogger(__name__)

ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")

ALL_AI_MIMES = AI_DOC_MIMES | AI_IMAGE_MIMES | AI_AUDIO_MIMES


def _classify_attachment_kind(mime_type: str) -> str:
    if mime_type in AI_IMAGE_MIMES:
        return "image"
    if mime_type in AI_AUDIO_MIMES:
        return "audio"
    return "document"


@ai_bp.get("/capabilities")
@login_required
def get_capabilities():
    provider = (current_app.config.get("AI_PROVIDER") or "demo").strip().lower()
    doc_exts = sorted({".pdf", ".docx", ".pptx", ".xlsx"} | TEXT_CODE_EXTENSIONS)
    return ok(
        {
            "provider": provider,
            "demoMode": provider == "demo",
            "maxFileBytes": int(current_app.config.get("AI_ATTACHMENT_MAX_BYTES", 20 * 1024 * 1024)),
            "maxRequestBytes": int(current_app.config.get("MAX_CONTENT_LENGTH", 25 * 1024 * 1024)),
            "maxAttachments": int(current_app.config.get("AI_MAX_ATTACHMENTS", 10)),
            "maxPdfPages": int(current_app.config.get("AI_MAX_PDF_PAGES", 200)),
            "dailyMessageLimit": int(current_app.config.get("AI_DAILY_MESSAGE_LIMIT", 50)),
            "supportedDocuments": doc_exts,
            "supportedImages": [".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"],
            "supportedAudio": [".webm", ".ogg", ".m4a", ".mp4", ".mp3", ".wav"],
        }
    )


@ai_bp.get("/conversations")
@login_required
def list_conversations():
    me = load_current_user()
    convs = (
        AIConversation.query.filter_by(user_id=me.id)
        .order_by(AIConversation.updated_at.desc())
        .all()
    )
    return ok({"conversations": [c.to_dict(include_messages=False) for c in convs]})


@ai_bp.post("/conversations")
@login_required
def create_conversation():
    me = load_current_user()
    title = ((get_json_body().get("title") or "New conversation").strip())[:100]
    conv = AIConversation(user_id=me.id, title=title or "New conversation")
    db.session.add(conv)
    db.session.commit()
    return ok({"conversation": conv.to_dict(include_messages=True)}, status=201)


@ai_bp.get("/conversations/<conv_id>")
@login_required
def get_conversation(conv_id: str):
    me = load_current_user()
    conv = AIConversation.query.filter_by(id=conv_id, user_id=me.id).first()
    if conv is None:
        return fail("Conversation not found.", status=404)
    return ok({"conversation": conv.to_dict(include_messages=True)})


@ai_bp.delete("/conversations/<conv_id>")
@login_required
def delete_conversation(conv_id: str):
    me = load_current_user()
    conv = AIConversation.query.filter_by(id=conv_id, user_id=me.id).first()
    if conv is None:
        return fail("Conversation not found.", status=404)
    stored_keys = [att.stored_key for msg in conv.messages for att in msg.attachments]
    db.session.delete(conv)
    db.session.commit()
    for key in stored_keys:
        delete_stored_file(key)
    return ok(message="Conversation deleted.")


@ai_bp.delete("/conversations/<conv_id>/messages")
@login_required
def clear_messages(conv_id: str):
    me = load_current_user()
    conv = AIConversation.query.filter_by(id=conv_id, user_id=me.id).first()
    if conv is None:
        return fail("Conversation not found.", status=404)
    stored_keys = [att.stored_key for msg in conv.messages for att in msg.attachments]
    for msg in list(conv.messages):
        db.session.delete(msg)
    conv.title = "New conversation"
    conv.updated_at = utcnow()
    db.session.commit()
    for key in stored_keys:
        delete_stored_file(key)
    return ok({"conversation": conv.to_dict(include_messages=True)})


@ai_bp.post("/conversations/<conv_id>/messages")
@login_required
@limiter.limit("20 per minute")
def send_message(conv_id: str):
    me = load_current_user()
    conv = AIConversation.query.filter_by(id=conv_id, user_id=me.id).first()
    if conv is None:
        return fail("Conversation not found.", status=404)

    # Daily quota check
    day_start = datetime.now(timezone.utc) - timedelta(hours=24)
    recent_count = (
        AIMessage.query.join(AIConversation)
        .filter(AIConversation.user_id == me.id, AIMessage.role == "user", AIMessage.created_at >= day_start)
        .count()
    )
    daily_limit = current_app.config["AI_DAILY_MESSAGE_LIMIT"]
    if recent_count >= daily_limit:
        return fail(f"Daily AI message limit ({daily_limit}) reached. Try again tomorrow.", status=429)

    if request.content_type and "multipart/form-data" in request.content_type:
        content = (request.form.get("content") or "").strip()
        files = request.files.getlist("attachments") or request.files.getlist("files")
    else:
        body = get_json_body()
        content = (body.get("content") or "").strip()
        files = []

    if len(content) > 2000:
        return fail("Message must be 2000 characters or fewer.")

    max_files = current_app.config["AI_MAX_ATTACHMENTS"]
    if len(files) > max_files:
        return fail(f"You can attach at most {max_files} files per message.")

    if not content and not files:
        return fail("Please enter a question or attach at least one file.")

    # Validate all attachments before committing anything
    validated_files = []
    max_bytes = current_app.config["AI_ATTACHMENT_MAX_BYTES"]
    for fs in files:
        if not fs or not fs.filename:
            continue
        data, mime, err = validate_upload(fs, allowed_mimes=ALL_AI_MIMES, max_bytes=max_bytes)
        if err:
            return fail(f"{fs.filename}: {err}")
        validated_files.append((fs.filename[:255], mime, data))

    if not content:
        content = "Please help me with these attachments."

    # Extract text from documents locally BEFORE calling the model or saving anything.
    # Password-protected or corrupt files fail honestly here with zero side effects.
    try:
        processed = process_attachments(validated_files, query=content)
    except AIServiceError as exc:
        return fail(str(exc), status=exc.status_code)

    attachment_names = [fname for fname, _, _ in validated_files]
    history = [{"role": m.role, "content": m.content} for m in conv.messages]
    prior_attachments = [att for m in conv.messages for att in m.attachments]
    prior_context = build_conversation_document_context(
        prior_attachments,
        query=content,
        read_bytes_fn=read_stored_bytes,
    )

    # Call the AI provider BEFORE saving storage bytes or DB rows. On provider error we
    # never fall back to a fake demo answer and never leave orphan uploads behind.
    try:
        reply_text = generate_reply(
            content,
            history=history,
            attachment_names=attachment_names,
            processed=processed,
            prior_context=prior_context,
        )
    except AIServiceError as exc:
        db.session.rollback()
        return fail(str(exc), status=exc.status_code)
    except Exception as exc:  # noqa: BLE001 - never leak provider internals to clients
        logger.error("Unexpected AI provider failure (%s).", type(exc).__name__)
        db.session.rollback()
        return fail("The AI service is temporarily unavailable. Please try again shortly.", status=503)

    user_msg = AIMessage(conversation_id=conv.id, role="user", content=content)
    db.session.add(user_msg)
    db.session.flush()

    saved_keys = []
    try:
        for fname, mime, data in validated_files:
            stored_key = save_bytes(data, fname, folder="ai_attachments", mime_type=mime)
            saved_keys.append(stored_key)
            att = AIAttachment(
                message_id=user_msg.id,
                user_id=me.id,
                kind=_classify_attachment_kind(mime),
                original_name=fname,
                stored_key=stored_key,
                mime_type=mime,
                size_bytes=len(data),
            )
            db.session.add(att)

        if len(history) == 0:
            conv.title = (
                content[:35]
                if content != "Please help me with these attachments."
                else "Shared learning materials"
            )

        assistant_msg = AIMessage(conversation_id=conv.id, role="assistant", content=reply_text)
        db.session.add(assistant_msg)
        conv.updated_at = utcnow()

        # Privacy-safe telemetry for Admin Dashboard (topic only, NEVER raw prompt!)
        topic = classify_topic(content, has_attachments=bool(attachment_names))
        action_label = "Shared attachment for help" if attachment_names else "Asked a learning question"
        db.session.add(AIActivityLog(user_id=me.id, topic=topic, action_type=action_label))

        db.session.commit()
    except Exception as exc:  # noqa: BLE001 - rollback DB and remove every saved storage object
        logger.error("Failed to persist AI exchange (%s).", type(exc).__name__)
        db.session.rollback()
        for key in saved_keys:
            delete_stored_file(key)
        return fail("Could not save the AI conversation. Please try again.", status=500)

    return ok(
        {
            "userMessage": user_msg.to_dict(),
            "assistantMessage": assistant_msg.to_dict(),
            "conversationTitle": conv.title,
            "demoMode": (current_app.config.get("AI_PROVIDER") or "demo").strip().lower() == "demo",
        },
        status=201,
    )


@ai_bp.get("/attachments/<attachment_id>")
@login_required
def download_attachment(attachment_id: str):
    me = load_current_user()
    att = db.session.get(AIAttachment, attachment_id)
    if att is None:
        return fail("Attachment not found.", status=404)
    if att.user_id != me.id:
        return fail("Access denied.", status=403)
    resp = serve_stored_file(att.stored_key, att.mime_type, att.original_name, as_attachment=True)
    if resp is None:
        return fail("Stored file is missing.", status=404)
    return resp
