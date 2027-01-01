# Lumora Exchange

Peer skill-exchange platform with a vanilla HTML/CSS/JS frontend and a Flask + SQLAlchemy REST API.

## Quick Start (Local)

Double-click `start.bat`, or run manually in PowerShell:

```powershell
cd "C:\Users\Kaarthik\OneDrive\Desktop\Lumora Exchange\backend"
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\flask.exe seed-demo
.\.venv\Scripts\python.exe app.py
```

Open **http://localhost:5000** — Flask serves both the frontend and the API from one origin.

Demo accounts (created by `seed-demo`):

| Role   | Email               | Password       |
| ------ | ------------------- | -------------- |
| Student | `alex@lumora.demo`   | `DemoPass123!` |
| Student | `sophia@lumora.demo` | `DemoPass123!` |
| Admin   | `admin@lumora.demo`  | `ChangeMe123!` |

> Change `ADMIN_PASSWORD` in `backend/.env` before any non-local deployment.

## Architecture

- `frontend/` — 10 modules (`index`, `auth`, `profile`, `matches`, `agreement`, `balance`, `exchange`, `doubt`, `notifications`, `admin`) sharing `api.js`.
- `frontend/api.js` — single API client: same-origin session cookies (`lumora_session`), double-submit CSRF (`lumora_csrf` cookie → `X-CSRF-Token` header), JSON error handling, and automatic unwrapping of `{"ok": true, "data": ...}`.
- `backend/app.py` — Flask app factory, blueprints, static frontend serving, CSRF/security headers, JSON error handlers, health check, and idempotent schema initialization.
- `backend/models/` — SQLAlchemy models for users, profiles, skills, matches, partnerships, agreements, workspace, credit ledger, AI conversations, notifications, and admin audit logs.
- `backend/routes/` & `backend/services/` — REST endpoints and business logic (auth, matching, agreements, Google Meet session validation, double-entry credits, AI proxy, uploads, email, CSV exports).
- `backend/instance/lumora.db` — local SQLite database (auto-created on first run; ignored by Git).

## API Overview

All endpoints live under `/api/` and return `{"ok": true, "data": ..., "message": ...}` or `{"ok": false, "error": ...}`.

- Auth: `/api/auth/signup`, `login`, `logout`, `me`, `otp/send`, `otp/verify`, `forgot-password`, `reset-password`, `change-password`
- Skills & profiles: `/api/skills`, `/api/skills/categories`, `/api/profile/me`, `/api/profile/skills`, `/api/profile/projects`, `/api/profile/photo`, `/api/profile/evidence`, `/api/profiles/<id>`
- Matching & agreements: `/api/matches/discover`, `/api/matches/requests`, `/api/partnerships`, `/api/agreements`
- Workspace: `/api/partnerships/<id>/workspace`, `/goals`, `/tasks`, `/sessions`, `/resources`, `/journal`
- Credits: `/api/balance/summary`, `/api/balance/transactions`, `/api/balance/exchanges`, `/exchanges/<id>/confirm|dispute|cancel`, `/api/balance/export`
- AI assistant: `/api/ai/conversations`, `/messages`, `/api/ai/attachments/<id>`
- Notifications & feedback: `/api/notifications`, `/api/notifications/preferences`, `/api/feedback`
- Admin: `/api/admin/overview`, `/students`, `/skills`, `/sessions`, `/matches`, `/agreements`, `/feedback`, `/balance`, `/balance/disputes/<id>/resolve`, `/balance/adjust`, `/audit-logs`, `/ai-activity`, `/reports`, `/settings`, `/exports/<resource>`
- Health: `/api/health`

Session scheduling uses Google Meet links only (no WebRTC). Alembic baseline migration lives in `backend/migrations/versions/`.

## Tests & Verification

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

Current suite: 40 passed.

## Deployment

See `backend/README.md` for Docker, Render Blueprint (`backend/render.yaml`), and production environment variables (`backend/.env.example`).
