"""Safe file storage abstraction: local disk (dev) and S3 / Cloudflare R2 (prod)."""

import io
import logging
import mimetypes
import os
from pathlib import Path
import uuid

from flask import current_app, send_file
from werkzeug.utils import secure_filename

logger = logging.getLogger(__name__)

PHOTO_MIMES = {"image/png", "image/jpeg", "image/webp"}
EVIDENCE_MIMES = {"application/pdf", "image/png", "image/jpeg", "image/webp"}

OFFICE_OPENXML_MIMES = {
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

LEGACY_BINARY_OFFICE_EXTS = {".doc", ".ppt", ".xls"}

TEXT_CODE_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".csv", ".log", ".rtf",
    ".json", ".xml", ".yaml", ".yml", ".toml", ".ini",
    ".html", ".htm", ".css",
    ".py", ".js", ".mjs", ".ts", ".tsx", ".jsx",
    ".java", ".c", ".h", ".cpp", ".hpp", ".cs", ".go", ".rs", ".sql", ".sh",
}

EXT_TO_CANONICAL_MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".rtf": "application/rtf",
    ".json": "application/json",
    ".xml": "application/xml",
    ".yaml": "text/plain",
    ".yml": "text/plain",
    ".toml": "text/plain",
    ".ini": "text/plain",
    ".html": "text/html",
    ".htm": "text/html",
    ".css": "text/css",
    ".py": "text/x-python",
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".ts": "text/typescript",
    ".tsx": "text/typescript",
    ".jsx": "text/javascript",
    ".java": "text/x-java-source",
    ".c": "text/x-c",
    ".h": "text/x-c",
    ".cpp": "text/x-c++src",
    ".hpp": "text/x-c++src",
    ".cs": "text/plain",
    ".go": "text/plain",
    ".rs": "text/plain",
    ".sql": "application/sql",
    ".sh": "text/x-shellscript",
}

AI_TEXT_MIMES = {
    "text/plain",
    "text/csv",
    "text/markdown",
    "application/rtf",
    "text/rtf",
    "application/json",
    "application/xml",
    "text/xml",
    "text/html",
    "text/css",
    "text/x-python",
    "application/x-python-code",
    "text/javascript",
    "application/javascript",
    "text/typescript",
    "text/x-java-source",
    "text/x-c",
    "text/x-c++src",
    "application/sql",
    "text/x-shellscript",
}

AI_DOC_MIMES = {"application/pdf"} | OFFICE_OPENXML_MIMES | AI_TEXT_MIMES
AI_IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"}
AI_AUDIO_MIMES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-m4a"}


def _detect_magic_mime(header: bytes) -> str | None:
    if header.startswith(b"%PDF-"):
        return "application/pdf"
    if header.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return "application/zip"
    if header.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        return "application/x-ole-storage"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"GIF87a") or header.startswith(b"GIF89a"):
        return "image/gif"
    if header.startswith(b"BM"):
        return "image/bmp"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP":
        return "image/webp"
    if len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
        return "audio/wav"
    if header.startswith(b"OggS"):
        return "audio/ogg"
    if header.startswith(b"\x1a\x45\xdf\xa3"):
        return "audio/webm"
    if len(header) >= 12 and header[4:8] == b"ftyp":
        return "audio/mp4"
    if header.startswith(b"ID3") or (len(header) >= 2 and header[0] == 0xFF and (header[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    return None


def _inspect_image_dimensions(mime: str, data: bytes) -> tuple[int, int] | None:
    """Read (width, height) from image binary headers to detect corrupt files and pixel bombs."""
    try:
        if mime == "image/png" and len(data) >= 24:
            w = int.from_bytes(data[16:20], "big")
            h = int.from_bytes(data[20:24], "big")
            return (w, h) if w > 0 and h > 0 else None
        if mime == "image/gif" and len(data) >= 10:
            w = int.from_bytes(data[6:8], "little")
            h = int.from_bytes(data[8:10], "little")
            return (w, h) if w > 0 and h > 0 else None
        if mime == "image/bmp" and len(data) >= 26:
            w = int.from_bytes(data[18:22], "little", signed=True)
            h = abs(int.from_bytes(data[22:26], "little", signed=True))
            return (w, h) if w > 0 and h > 0 else None
        if mime == "image/webp" and len(data) >= 30:
            chunk = data[12:16]
            if chunk == b"VP8 " and len(data) >= 30:
                w = int.from_bytes(data[26:28], "little") & 0x3FFF
                h = int.from_bytes(data[28:30], "little") & 0x3FFF
                return (w, h) if w > 0 and h > 0 else None
            if chunk == b"VP8L" and len(data) >= 25:
                bits = int.from_bytes(data[21:25], "little")
                w = (bits & 0x3FFF) + 1
                h = ((bits >> 14) & 0x3FFF) + 1
                return (w, h)
            if chunk == b"VP8X" and len(data) >= 30:
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return (w, h)
        if mime == "image/jpeg":
            idx = 2
            n = len(data)
            while idx + 4 < n:
                if data[idx] != 0xFF:
                    idx += 1
                    continue
                while idx < n and data[idx] == 0xFF:
                    idx += 1
                if idx >= n:
                    break
                marker = data[idx]
                idx += 1
                if marker in (0xD8, 0xD9, 0x00) or (0xD0 <= marker <= 0xD7):
                    continue
                if idx + 2 > n:
                    break
                seg_len = int.from_bytes(data[idx : idx + 2], "big")
                if seg_len < 2:
                    break
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    if idx + 7 <= n:
                        h = int.from_bytes(data[idx + 3 : idx + 5], "big")
                        w = int.from_bytes(data[idx + 5 : idx + 7], "big")
                        return (w, h) if w > 0 and h > 0 else None
                    break
                idx += seg_len
    except Exception:
        return None
    return None


def _validate_text_bytes(data: bytes, allow_html: bool = False) -> str | None:
    """Ensure text/code/csv uploads are clean UTF-8 text, not binaries or disguised HTML scripts."""
    if b"\x00" in data:
        return "Text file contains binary data."
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "Text, code, and CSV files must be UTF-8 encoded."
    head = text.lstrip()[:250].lower()
    if not allow_html and head.startswith(("<!doctype html", "<html", "<script")):
        return "HTML/script content is not allowed in plain text or CSV uploads."
    return None


def validate_upload(file_storage, allowed_mimes: set[str], max_bytes: int) -> tuple[bytes | None, str | None, str | None]:
    """Read, size-check, and verify MIME type using magic bytes, extensions, and content checks."""
    if file_storage is None or not file_storage.filename:
        return None, None, "No file selected."

    ext = Path(file_storage.filename).suffix.lower()
    if ext in LEGACY_BINARY_OFFICE_EXTS:
        modern = {".doc": ".docx", ".ppt": ".pptx", ".xls": ".xlsx"}[ext]
        return None, None, (
            f"Legacy {ext} files are not supported directly. "
            f"Please save or export the file as {modern} or .pdf and upload it again."
        )

    data = file_storage.read(max_bytes + 1)
    if not data:
        return None, None, "Uploaded file is empty."
    if len(data) > max_bytes:
        mb = max_bytes / (1024 * 1024)
        return None, None, (
            f"File exceeds the current upload limit of {mb:g} MB. "
            "Please split the document or upload the relevant pages/sections."
        )

    claimed_mime = (file_storage.mimetype or "").split(";")[0].strip().lower()
    guessed_mime, _ = mimetypes.guess_type(file_storage.filename)
    ext_mime = EXT_TO_CANONICAL_MIME.get(ext, "")
    magic_mime = _detect_magic_mime(data[:64])

    strict_binary_mimes = {"application/pdf", "image/png", "image/jpeg", "image/webp", "image/gif", "image/bmp"}
    candidate_mime = ext_mime or claimed_mime or (guessed_mime or "")

    if magic_mime == "application/x-ole-storage":
        return None, None, "Legacy binary Office files (.doc/.ppt/.xls) are not supported. Please convert to .docx, .pptx, .xlsx, or .pdf."

    # For binary formats with unmistakable magic signatures, reject disguised files
    if candidate_mime in strict_binary_mimes and magic_mime != candidate_mime:
        return None, None, f"File content does not match expected type ({candidate_mime})."

    # OpenXML Office formats (.docx, .pptx, .xlsx) are ZIP containers
    if candidate_mime in OFFICE_OPENXML_MIMES:
        if magic_mime != "application/zip":
            return None, None, f"File content is not a valid {ext or 'Office'} archive."
        if candidate_mime not in allowed_mimes:
            return None, None, f"Unsupported document type ({candidate_mime})."
        return data, candidate_mime, None

    effective_mime = magic_mime or candidate_mime
    if effective_mime == "application/zip" and candidate_mime in OFFICE_OPENXML_MIMES:
        effective_mime = candidate_mime

    allowed_audio = set(allowed_mimes) & AI_AUDIO_MIMES

    if candidate_mime in AI_AUDIO_MIMES or (magic_mime in AI_AUDIO_MIMES and candidate_mime in AI_AUDIO_MIMES):
        if magic_mime not in AI_AUDIO_MIMES:
            return None, None, "File content is not a recognizable audio recording."
        mp4_family = {"audio/mp4", "audio/x-m4a"}
        if candidate_mime not in mp4_family and magic_mime != candidate_mime:
            return None, None, f"Audio content ({magic_mime}) does not match file type ({candidate_mime})."
        effective_mime = candidate_mime if candidate_mime in AI_AUDIO_MIMES else magic_mime
        if effective_mime not in allowed_audio:
            return None, None, f"Unsupported audio type ({effective_mime})."
        return data, effective_mime, None

    if effective_mime in AI_IMAGE_MIMES:
        if effective_mime not in allowed_mimes:
            return None, None, f"Unsupported image type ({effective_mime})."
        dims = _inspect_image_dimensions(effective_mime, data)
        if dims is not None:
            max_pixels = int(current_app.config.get("AI_MAX_IMAGE_PIXELS", 36_000_000))
            if dims[0] * dims[1] > max_pixels:
                return None, None, (
                    f"Image resolution ({dims[0]}x{dims[1]}) exceeds the maximum supported pixel limit. "
                    "Please resize or crop the image and try again."
                )
        return data, effective_mime, None

    if effective_mime in AI_TEXT_MIMES or (magic_mime is None and ext in TEXT_CODE_EXTENSIONS):
        if magic_mime is not None:
            return None, None, f"File content ({magic_mime}) does not match a text or code document."
        if effective_mime not in AI_TEXT_MIMES:
            effective_mime = ext_mime or "text/plain"
        allow_html = ext in {".html", ".htm"} and effective_mime == "text/html"
        text_err = _validate_text_bytes(data, allow_html=allow_html)
        if text_err:
            return None, None, text_err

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


def read_stored_bytes(stored_key: str) -> bytes | None:
    """Load raw bytes for an existing stored object (local or S3)."""
    if not stored_key:
        return None
    provider = current_app.config.get("STORAGE_PROVIDER", "local")
    try:
        if provider == "s3":
            client = _get_s3_client()
            obj = client.get_object(Bucket=current_app.config["S3_BUCKET"], Key=stored_key)
            return obj["Body"].read()
        upload_root = Path(current_app.config["LOCAL_UPLOAD_DIR"]).resolve()
        target = (upload_root / stored_key).resolve()
        if not target.is_relative_to(upload_root) or not target.exists():
            return None
        return target.read_bytes()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not read stored file from storage backend (%s).", type(exc).__name__)
        return None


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
    except Exception as exc:  # noqa: BLE001 - best-effort cleanup for OSError and S3 ClientError alike
        logger.warning("Could not delete stored file from storage backend (%s).", type(exc).__name__)
