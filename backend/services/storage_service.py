"""Safe file storage abstraction: local disk (dev) and S3 / Cloudflare R2 (prod)."""

import io
import mimetypes
import os
from pathlib import Path
import uuid

from flask import current_app, send_file
from werkzeug.utils import secure_filename

PHOTO_MIMES = {"image/png", "image/jpeg", "image/webp"}
EVIDENCE_MIMES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}
AI_DOC_MIMES = {
    "application/pdf",
    "text/plain",
    "text/csv",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
AI_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
AI_AUDIO_MIMES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-m4a"}


def _detect_magic_mime(header: bytes) -> str | None:
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"GIF87a") or header.startswith(b"GIF89a"):
        return "image/gif"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return "audio/wav"
    if header.startswith(b"OggS"):
        return "audio/ogg"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    return None


def validate_upload(file_storage, allowed_mimes: set[str], max_bytes: int) -> tuple[bytes | None, str | None, str | None]:
    """Read, size-check, and verify MIME type using header magic bytes where applicable."""
    if file_storage is None or not file_storage.filename:
        return None, None, "No file selected."

    data = file_storage.read(max_bytes + 1)
    if not data:
        return None, None, "Uploaded file is empty."
    if len(data) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        return None, None, f"File exceeds the maximum allowed size of {mb:g} MB."

    claimed_mime = (file_storage.mimetype or "").split(";")[0].strip().lower()
    guessed_mime, _ = mimetypes.guess_type(file_storage.filename)
    magic_mime = _detect_magic_mime(data[:16])

    strict_binary_mimes = {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/gif"}
    candidate_mime = claimed_mime or (guessed_mime or "")

    # For binary formats with unmistakable magic signatures, reject disguised files
    if candidate_mime in strict_binary_mimes and magic_mime != candidate_mime:
        return None, None, f"File content does not match expected type ({candidate_mime})."

    effective_mime = magic_mime or candidate_mime
    if effective_mime not in allowed_mimes:
        return None, None, f"Unsupported file type ({effective_mime or 'unknown'})."

    return data, effective_mime, None


def _get_s3_client():
    import boto3

    kwargs = {
        "region_name": current_app.config.get("S3_REGION", "auto"),
        "aws_access_key_id": current_app.config.get("S3_ACCESS_KEY_ID"),
        "aws_secret_access_key": current_app.config.get("S3_SECRET_ACCESS_KEY"),
    }
    endpoint = current_app.config.get("S3_ENDPOINT_URL")
    if endpoint:
        kwargs["endpoint_url"] = endpoint
    return boto3.client("s3", **kwargs)


def save_bytes(data: bytes, original_name: str, folder: str, mime_type: str) -> str:
    """Save bytes to configured storage provider and return an opaque stored_key."""
    safe_name = secure_filename(original_name) or "file"
    ext = Path(safe_name).suffix[:12].lower()
    stored_key = f"{folder}/{uuid.uuid4().hex}{ext}"

    provider = current_app.config.get("STORAGE_PROVIDER", "local")
    if provider == "s3":
        client = _get_s3_client()
        bucket = current_app.config["S3_BUCKET"]
        client.put_object(Bucket=bucket, Key=stored_key, Body=data, ContentType=mime_type)
        return stored_key

    upload_root = Path(current_app.config["LOCAL_UPLOAD_DIR"]).resolve()
    target = (upload_root / stored_key).resolve()
    if not target.is_relative_to(upload_root):
        raise ValueError("Invalid storage path.")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return stored_key


def serve_stored_file(stored_key: str, mime_type: str, download_name: str, as_attachment: bool = False):
    provider = current_app.config.get("STORAGE_PROVIDER", "local")
    if provider == "s3":
        client = _get_s3_client()
        bucket = current_app.config["S3_BUCKET"]
        obj = client.get_object(Bucket=bucket, Key=stored_key)
        return send_file(
            io.BytesIO(obj["Body"].read()),
            mimetype=mime_type,
            download_name=download_name,
            as_attachment=as_attachment,
        )

    upload_root = Path(current_app.config["LOCAL_UPLOAD_DIR"]).resolve()
    target = (upload_root / stored_key).resolve()
    if not target.is_relative_to(upload_root) or not target.exists():
        return None
    return send_file(target, mimetype=mime_type, download_name=download_name, as_attachment=as_attachment)


def delete_stored_file(stored_key: str) -> None:
    if not stored_key:
        return
    provider = current_app.config.get("STORAGE_PROVIDER", "local")
    try:
        if provider == "s3":
            client = _get_s3_client()
            client.delete_object(Bucket=current_app.config["S3_BUCKET"], Key=stored_key)
            return
        upload_root = Path(current_app.config["LOCAL_UPLOAD_DIR"]).resolve()
        target = (upload_root / stored_key).resolve()
        if target.is_relative_to(upload_root) and target.exists():
            os.remove(target)
    except OSError:
        pass
