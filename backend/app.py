"""Lumora Exchange backend application factory and entry point."""

import os
from pathlib import Path
import secrets

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory, session
from flask_cors import CORS
from sqlalchemy import text
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

from config import CONFIG_MAP  # noqa: E402
from extensions import db, limiter, migrate  # noqa: E402
import models  # noqa: E402, F401  (ensure all models are registered before create_all/migrate)
from routes import ALL_BLUEPRINTS  # noqa: E402


def create_app(config_name: str | None = None, config_overrides: dict | None = None) -> Flask:
    env_name = (config_name or os.getenv("FLASK_ENV") or "development").lower()
    config_cls = CONFIG_MAP.get(env_name, CONFIG_MAP["development"])
    if hasattr(config_cls, "validate"):
        config_cls.validate()

    app = Flask(__name__, static_folder=None)
    app.config.from_object(config_cls)
    if config_overrides:
        app.config.update(config_overrides)

    # Trust reverse proxy headers (X-Forwarded-For / X-Forwarded-Proto) in production
    if app.config.get("ENV") == "production":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    # Ensure local instance & upload directories exist
    (BASE_DIR / "instance").mkdir(parents=True, exist_ok=True)
    Path(app.config["LOCAL_UPLOAD_DIR"]).mkdir(parents=True, exist_ok=True)

    # Extensions
    db.init_app(app)
    migrate.init_app(app, db)
    limiter.init_app(app)
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}}, supports_credentials=True)

    # Register all API blueprints
    for bp in ALL_BLUEPRINTS:
        app.register_blueprint(bp)

    # Health check (used by Render / Railway / Docker uptime monitors)
    @app.get("/api/health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        status = 200 if db_ok else 503
        return jsonify({"ok": db_ok, "service": "lumora-exchange-api", "database": "connected" if db_ok else "error"}), status

    # CSRF check for cookie-authenticated state-changing API requests
    @app.before_request
    def csrf_protect():
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if request.method in {"GET", "HEAD", "OPTIONS"}:
            return None
        if not request.path.startswith("/api/"):
            return None
        # Only require CSRF header when an active browser session cookie is present
        if not session.get("user_id"):
            return None
        cookie_token = request.cookies.get(app.config["CSRF_COOKIE_NAME"])
        header_token = request.headers.get(app.config["CSRF_HEADER_NAME"])
        if not cookie_token or not header_token or not secrets.compare_digest(cookie_token, header_token):
            return jsonify({"ok": False, "error": "Invalid or missing CSRF token."}), 403
        return None

    # Security headers + double-submit CSRF cookie
    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob:; "
            "media-src 'self' blob:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'",
        )
        if app.config.get("ENV") == "production":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")

        if app.config.get("CSRF_ENABLED", True) and not request.cookies.get(app.config["CSRF_COOKIE_NAME"]):
            response.set_cookie(
                app.config["CSRF_COOKIE_NAME"],
                secrets.token_urlsafe(32),
                httponly=False,  # readable by frontend JS to echo in X-CSRF-Token header
                samesite=app.config["SESSION_COOKIE_SAMESITE"],
                secure=app.config["SESSION_COOKIE_SECURE"],
            )
        return response

    # Serve untouched existing frontend files from ../frontend
    frontend_dir = app.config["FRONTEND_DIR"]

    @app.get("/")
    def serve_index():
        return send_from_directory(frontend_dir, "index.html")

    @app.get("/<path:filename>")
    def serve_frontend(filename: str):
        if filename.startswith("api/"):
            return jsonify({"ok": False, "error": "API endpoint not found."}), 404
        target = (Path(frontend_dir) / filename).resolve()
        root = Path(frontend_dir).resolve()
        if target.is_relative_to(root) and target.is_file():
            return send_from_directory(frontend_dir, filename)
        return jsonify({"ok": False, "error": "Page not found."}), 404

    # Clean JSON error handlers (never leak stack traces in production)
    @app.errorhandler(413)
    def handle_too_large(_err):
        return jsonify({"ok": False, "error": "Uploaded file exceeds the maximum allowed size."}), 413

    @app.errorhandler(429)
    def handle_rate_limit(_err):
        return jsonify({"ok": False, "error": "Too many requests. Please slow down and try again shortly."}), 429

    @app.errorhandler(HTTPException)
    def handle_http_error(err: HTTPException):
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": err.description}), err.code
        return err

    @app.errorhandler(Exception)
    def handle_unexpected_error(err: Exception):
        app.logger.exception("Unhandled error: %s", err)
        db.session.rollback()
        if request.path.startswith("/api/"):
            return jsonify({"ok": False, "error": "An unexpected server error occurred."}), 500
        return "Internal Server Error", 500

    # Register seed CLI commands
    from seed import register_cli_commands

    register_cli_commands(app)

    # Convenience for first-run local dev (creates the SQLite file + schema immediately)
    app._schema_ready = False
    with app.app_context():
        if app.config.get("SQLALCHEMY_DATABASE_URI", "").startswith("sqlite"):
            db.create_all()
            app._schema_ready = True

    # Production (PostgreSQL / Alembic-free deployments): ensure tables exist once
    # the database becomes reachable, without crashing worker startup if it boots first.
    @app.before_request
    def ensure_schema():
        if app._schema_ready or app.config.get("TESTING"):
            return None
        try:
            db.create_all()
            app._schema_ready = True
        except Exception:
            app.logger.warning("Database not ready for schema initialization yet.")
        return None

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=app.config.get("DEBUG", False),
    )
