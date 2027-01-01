# Lumora Exchange — Backend

Flask REST API powering all 10 LEGO-themed frontend modules of **Lumora Exchange**. Flask serves both `frontend/` and `/api/` from one origin, so the browser uses `HttpOnly` session cookies plus a double-submit CSRF token (`lumora_csrf` cookie → `X-CSRF-Token` header) handled automatically by `frontend/api.js`.

## Quick Local Start (Windows PowerShell)

```powershell
cd "c:\Users\Kaarthik\OneDrive\Desktop\Lumora Exchange\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit .env and replace SECRET_KEY with a fresh 64-character random value:
# python -c "import secrets; print(secrets.token_hex(32))"
.\.venv\Scripts\flask.exe seed-demo
.\.venv\Scripts\python.exe app.py
```

Or double-click `start.bat` from the project root. Open `http://localhost:5000`.

- Health check: `http://localhost:5000/api/health`
- Skills API: `http://localhost:5000/api/skills`

Demo accounts created by `flask seed-demo` (local development only):

| Role | Email | Password |
| ---- | ----- | -------- |
| Student | `alex@lumora.demo` | `DemoPass123!` |
| Student | `sophia@lumora.demo` | `DemoPass123!` |
| Admin | `admin@lumora.demo` | `ADMIN_PASSWORD` from `.env` (default `ChangeMe123!`) |

Dev emails (OTP codes, password-reset links, admin-created student temporary passwords) are printed to the server console when `EMAIL_PROVIDER=console`; they are never returned in API responses.

## Run Automated Tests

```powershell
cd "c:\Users\Kaarthik\OneDrive\Desktop\Lumora Exchange\backend"
.\.venv\Scripts\python.exe -m pytest -v
```

Suite covers auth/OTP/reset, CSRF and session revocation, RBAC, profile and upload validation, matching and partnership isolation, exchange agreements, Google Meet validation, workspace isolation, double-entry credit concurrency and overdraft protection, AI attachment/provider honesty, admin settings validation, SQLite foreign-key enforcement, and frontend ↔ backend route contracts. Tests use temporary SQLite databases and never touch `instance/lumora.db`.

## Key Features & Security Controls

- **Auth & sessions:** scrypt password hashing, `HttpOnly` + `SameSite=Lax` cookies, hashed server-side session tokens in `auth_tokens` (`SESSION_TOKEN_HOURS`, default 24) revocable on logout, password reset, and password change, per-IP rate limiting, hashed expiring OTP/reset tokens, CSRF enforced on all state-changing `/api/` calls once a cookie exists and rotated on login/logout.
- **Database integrity:** SQLite connections enable `PRAGMA foreign_keys=ON` and `busy_timeout=15000`; PostgreSQL uses ordered `FOR UPDATE` row locks; credit confirmations use conditional atomic `UPDATE` and re-check payer balance. Pending outgoing credits are reserved so users cannot overspend.
- **Google Meet scheduling only (no WebRTC):** validates `https://meet.google.com/xxx-xxxx-xxx` links and timezone-aware future datetimes. Sessions can be 30/45/60/90/120/180 minutes.
- **Double-entry credit ledger:** paired rows per `exchange_group_id`, starter bonus, dual-party confirmation (initiator cannot self-confirm), participant cancel of pending exchanges, admin dispute resolution (`complete`/`cancel`) with notifications and audit trail, idempotent `Idempotency-Key` submission, formula-injection-safe CSV export.
- **AI Doubt Assistant:** server-side proxy keeps API keys out of the frontend. `AI_PROVIDER=demo` is explicitly labeled as built-in templates and never claims to analyze files; `gemini`/`openai` extract PDF/TXT/CSV text, send image bytes as multimodal input, and can transcribe audio when configured. Provider errors return an honest error (503) instead of a fake reply, and uploaded files are cleaned up on failure. Admin telemetry stores only topic classifications, never raw prompts; attachments are owner-only.
- **File uploads:** magic-byte validated PNG/JPEG/WebP photos and PDF/image/text evidence with per-type size caps; local `uploads/` in dev, S3 / Cloudflare R2 in production via `STORAGE_PROVIDER=s3`.
- **Admin dashboard API:** platform-wide KPIs, 6-month activity analytics, student/skill/session/feedback management, notification broadcasts, validated platform settings (`creditsPer30Min`, `starterCredits`, `showWelcome`, `compactTables`), audit logs, and CSV exports.

## Migrations & Production Preparation

Alembic is initialized with a baseline revision at `backend/migrations/versions/51f49a85203f_baseline_schema.py` matching all SQLAlchemy models.

- **Fresh database (PostgreSQL):** `AUTO_CREATE_SCHEMA=false`, then run `flask --app app.py db upgrade` and `flask --app app.py seed-skills` + `seed-admin`.
- **Existing local SQLite DB created by `db.create_all()`:** back up the database first, then stamp the baseline once with `flask --app app.py db stamp 51f49a85203f` (do not run `upgrade` on an already-current legacy schema).
- **Never deploy with default credentials:** `ProductionConfig.validate()` rejects short `SECRET_KEY`, wildcard `CORS_ORIGINS`, and `seed_admin()` refuses to create an admin with the default `ChangeMe123!` password when `ENV=production`.

Environment variables are documented in `backend/.env.example`; Render Blueprint in `backend/render.yaml`; Docker in `backend/Dockerfile`. Keep `RATELIMIT_STORAGE_URI=memory://` with **1 gunicorn worker** (4 threads) unless you configure Redis. For production, supply real `SECRET_KEY`, `DATABASE_URL`, `APP_BASE_URL`, `CORS_ORIGINS`, `ADMIN_EMAIL`/`ADMIN_PASSWORD`, `EMAIL_PROVIDER` credentials, `STORAGE_PROVIDER=s3` credentials, and `AI_PROVIDER` API key. Flask serves the frontend from the same origin; keep `script-src 'self'` (Chart.js is vendored locally in `frontend/vendor/`).
