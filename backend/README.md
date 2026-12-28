# Lumora Exchange — Backend

Production-ready Flask REST API powering all 10 existing frontend modules of **Lumora Exchange** while keeping every HTML, CSS, and LEGO-themed asset intact.

## Quick Local Start (Windows PowerShell)

```powershell
cd "c:\Users\Kaarthik\OneDrive\Desktop\Lumora Exchange\backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
flask seed-demo
python app.py
```

Open `http://localhost:5000` in your browser.

- Health check: `http://localhost:5000/api/health`
- Skills API: `http://localhost:5000/api/skills`

> Demo accounts created by `flask seed-demo`:
> - Student A: `alex@lumora.demo` / `DemoPass123!`
> - Student B: `sophia@lumora.demo` / `DemoPass123!`
> - Admin: uses `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env` (default `admin@lumora.demo` / `ChangeMe123!`)

## Run Automated Tests

```powershell
cd "c:\Users\Kaarthik\OneDrive\Desktop\Lumora Exchange\backend"
pytest -v
```

## Key Features Included
- **Auth & Security:** scrypt password hashing, `HttpOnly` + `SameSite` session cookies, double-submit CSRF protection, rate limiting, expiring hashed OTP & password reset tokens, strict RBAC (`student` vs `admin`).
- **Google Meet Scheduling (no WebRTC):** validates official `https://meet.google.com/abc-defg-hij` links and timezone-aware future datetimes.
- **Double-Entry Skill Credits:** append-only ledger with starter bonus entry and **dual-party confirmation** (pending → partner confirms → completed).
- **AI Doubt Assistant:** server-side Gemini/OpenAI proxy with built-in demo fallback, max 10 files / 20 MB per attachment validation, daily quota, and privacy-safe admin telemetry (never exposes raw prompts).
- **File Uploads:** local `uploads/` folder in dev, S3 / Cloudflare R2 in production via `STORAGE_PROVIDER=s3`.
- **Admin Dashboard API:** rolling 6-month activity analytics, student/skill/session/feedback management, broadcasts, audit logs, and formula-injection-safe CSV exports.

## Deploying to Production (Render Example)
1. Push the project to GitHub (`.env`, `*.db`, and `uploads/` are already ignored by `.gitignore`).
2. In Render, choose **New → Blueprint** and select this repo (`backend/render.yaml` provisions the Web Service + PostgreSQL automatically).
3. Add your real environment variables in Render Dashboard:
   - `APP_BASE_URL` (your live `https://...` URL)
   - `CORS_ORIGINS` (your live `https://...` URL)
   - `RESEND_API_KEY` + `EMAIL_FROM` (or SMTP credentials with `EMAIL_PROVIDER=smtp`)
   - `S3_BUCKET`, `S3_ENDPOINT_URL`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` (Cloudflare R2 or AWS S3)
   - `GEMINI_API_KEY` (or `OPENAI_API_KEY` with `AI_PROVIDER=openai`)
   - `ADMIN_EMAIL` + strong `ADMIN_PASSWORD`
4. Run database initialization once in Render Shell:
   ```bash
   cd backend
   flask db init   # only if migrations/ doesn't exist yet
   flask db migrate -m "initial"
   flask db upgrade
   flask seed-skills
   flask seed-admin
   ```
5. Verify `https://your-app.onrender.com/api/health` returns `{"ok": true, "database": "connected"}`.
