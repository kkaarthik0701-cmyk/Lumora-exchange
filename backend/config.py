"""Environment-based configuration for Lumora Exchange."""

from datetime import timedelta
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = BASE_DIR.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"


def _normalize_database_url(url: str) -> str:
    """Normalize provider URLs (e.g. Render/Heroku postgres://) for SQLAlchemy."""
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+psycopg://", 1)
    if url.startswith("postgresql://") and "+psycopg" not in url and "+psycopg2" not in url:
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class BaseConfig:
    ENV = os.getenv("FLASK_ENV", "development").lower()
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-insecure-secret-change-me")

    raw_db_url = os.getenv("DATABASE_URL", f"sqlite:///{(BASE_DIR / 'instance' / 'lumora.db').as_posix()}")
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(raw_db_url)
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
    }

    # Sessions & cookies (HttpOnly protects against XSS token theft)
    SESSION_COOKIE_NAME = "lumora_session"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False  # True in ProductionConfig
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)
    SESSION_TOKEN_HOURS = int(os.getenv("SESSION_TOKEN_HOURS", "24"))

    # Automatic table creation via db.create_all() (disable in production to use Alembic)
    AUTO_CREATE_SCHEMA = _as_bool(os.getenv("AUTO_CREATE_SCHEMA"), default=True)

    # CSRF protection (double-submit cookie + header check on state-changing API calls)
    CSRF_COOKIE_NAME = "lumora_csrf"
    CSRF_HEADER_NAME = "X-CSRF-Token"
    CSRF_ENABLED = True

    # CORS (needed only when frontend is hosted on a different origin)
    CORS_ORIGINS = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:5000,http://127.0.0.1:5000").split(",")
        if origin.strip()
    ]

    APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:5000").rstrip("/")
    DEFAULT_TIMEZONE = os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata")
    FRONTEND_DIR = str(FRONTEND_DIR)

    # Upload limits (hard cap protects memory/disk)
    MAX_CONTENT_LENGTH = 25 * 1024 * 1024  # 25 MB request cap (allows 20 MB attachment + overhead)
    PROFILE_PHOTO_MAX_BYTES = 2 * 1024 * 1024  # 2 MB
    EVIDENCE_FILE_MAX_BYTES = 1 * 1024 * 1024  # 1 MB
    AI_ATTACHMENT_MAX_BYTES = 20 * 1024 * 1024  # 20 MB
    AI_MAX_ATTACHMENTS = 10

    STORAGE_PROVIDER = os.getenv("STORAGE_PROVIDER", "local").lower()
    LOCAL_UPLOAD_DIR = str(BASE_DIR / os.getenv("LOCAL_UPLOAD_DIR", "uploads"))
    S3_BUCKET = os.getenv("S3_BUCKET", "")
    S3_REGION = os.getenv("S3_REGION", "auto")
    S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL", "")
    S3_ACCESS_KEY_ID = os.getenv("S3_ACCESS_KEY_ID", "")
    S3_SECRET_ACCESS_KEY = os.getenv("S3_SECRET_ACCESS_KEY", "")

    # Email settings
    EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "console").lower()
    EMAIL_FROM = os.getenv("EMAIL_FROM", "noreply@lumoraexchange.com")
    SMTP_HOST = os.getenv("SMTP_HOST", "")
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    SMTP_USE_TLS = _as_bool(os.getenv("SMTP_USE_TLS"), default=True)
    RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")

    # AI Doubt Assistant settings
    AI_PROVIDER = os.getenv("AI_PROVIDER", "demo").lower()
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    AI_DAILY_MESSAGE_LIMIT = int(os.getenv("AI_DAILY_MESSAGE_LIMIT", "50"))
    AI_MAX_PDF_PAGES = int(os.getenv("AI_MAX_PDF_PAGES", "200"))
    AI_MAX_SCANNED_PDF_BYTES = int(os.getenv("AI_MAX_SCANNED_PDF_BYTES", str(10 * 1024 * 1024)))
    AI_MAX_ATTACHMENT_TEXT_CHARS = int(os.getenv("AI_MAX_ATTACHMENT_TEXT_CHARS", "30000"))
    AI_MAX_ARCHIVE_UNCOMPRESSED_BYTES = int(os.getenv("AI_MAX_ARCHIVE_UNCOMPRESSED_BYTES", str(30 * 1024 * 1024)))
    AI_MAX_IMAGE_PIXELS = int(os.getenv("AI_MAX_IMAGE_PIXELS", str(36_000_000)))
    AI_REQUEST_TIMEOUT = int(os.getenv("AI_REQUEST_TIMEOUT", "45"))

    # Credit economy defaults
    CREDITS_PER_30_MINUTES = int(os.getenv("CREDITS_PER_30_MINUTES", "2"))
    STARTER_CREDITS = int(os.getenv("STARTER_CREDITS", "10"))

    # Auth token lifetimes
    OTP_EXPIRY_MINUTES = 10
    OTP_MAX_ATTEMPTS = 5
    OTP_RESEND_COOLDOWN_SECONDS = 60
    RESET_TOKEN_EXPIRY_MINUTES = 30

    # Rate limiting
    RATELIMIT_STORAGE_URI = os.getenv("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_ENABLED = True
    RATELIMIT_HEADERS_ENABLED = True


class DevelopmentConfig(BaseConfig):
    ENV = "development"
    DEBUG = True
    SESSION_COOKIE_SECURE = False


class TestingConfig(BaseConfig):
    ENV = "testing"
    TESTING = True
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    EMAIL_PROVIDER = "console"
    AI_PROVIDER = "demo"
    STORAGE_PROVIDER = "local"
    SECRET_KEY = "test-secret-key"


class ProductionConfig(BaseConfig):
    ENV = "production"
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    SESSION_COOKIE_SAMESITE = "Lax"
    AUTO_CREATE_SCHEMA = _as_bool(os.getenv("AUTO_CREATE_SCHEMA"), default=False)

    @classmethod
    def validate(cls) -> None:
        import logging

        logger = logging.getLogger(__name__)
        if not os.getenv("SECRET_KEY") or cls.SECRET_KEY.startswith("dev-only") or len(cls.SECRET_KEY) < 32:
            raise RuntimeError(
                "SECRET_KEY must be set to a random string of at least 32 characters in production."
            )
        if "*" in cls.CORS_ORIGINS:
            raise RuntimeError("CORS_ORIGINS must list explicit origins in production, never '*'.")
        if cls.STORAGE_PROVIDER == "local":
            logger.warning("SECURITY: STORAGE_PROVIDER=local uses ephemeral disk in cloud hosting. Switch to s3/R2 for production.")
        if cls.EMAIL_PROVIDER == "console":
            logger.warning("SECURITY: EMAIL_PROVIDER=console logs OTP/reset links to stdout. Switch to resend/smtp for production.")
        if cls.RATELIMIT_STORAGE_URI.startswith("memory://"):
            logger.warning("OPS: RATELIMIT_STORAGE_URI=memory:// is per-worker only. Use Redis or 1 worker for production.")
        if cls.AI_PROVIDER == "demo":
            logger.warning("OPS: AI_PROVIDER=demo is running built-in demo replies, not a live AI model.")
        elif cls.AI_PROVIDER == "gemini" and not cls.GEMINI_API_KEY:
            logger.warning("SECURITY: AI_PROVIDER=gemini but GEMINI_API_KEY is empty; AI requests will fail cleanly.")
        elif cls.AI_PROVIDER == "openai" and not cls.OPENAI_API_KEY:
            logger.warning("SECURITY: AI_PROVIDER=openai but OPENAI_API_KEY is empty; AI requests will fail cleanly.")


CONFIG_MAP = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
