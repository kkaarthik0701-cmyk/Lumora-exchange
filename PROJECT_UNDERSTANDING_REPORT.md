# Lumora Exchange — Complete Project Understanding Report

> Prepared after a full read-only inspection of the repository, frontend, backend, database, tests, Git history, and dependency/security scans.
> **Allowed statuses:** `COMPLETED`, `PARTIALLY COMPLETED`, `NOT STARTED`, `FAILED`, `NEEDS VERIFICATION`.
> **Baseline at inspection time (HEAD `6ffd75d`, branch `master`):**
> - 18/18 existing pytest tests passed (`test_backend.py`: 11, `test_isolation_concurrency.py`: 7).
> - Real SQLite DB (`backend/instance/lumora.db`) opened strictly read-only: 25 tables (24 domain tables + `alembic_version` with **0 rows**), 9 users (1 admin, 8 students), 18 skills, 14 user skills, 1 partnership / match request / agreement / learning session, 14 credit transactions, 21 notifications, 0 foreign-key violations. Live table/column names match model metadata 1:1.
> - `PRAGMA foreign_keys` is **OFF (0)** by default on raw sqlite3 and SQLAlchemy connections.
> - Bandit: **0 High, 0 Medium** (only test-assert / test-key Low findings). `pip-audit`: **0 vulnerabilities in application requirements**; 6 PYSEC advisories in the venv's own `pip==24.3.1` packaging tool. Git history scan: **0 real secrets committed**, `.env` and `*.db` never committed. `FZIP.zip` is a legacy, secret-free `localStorage` frontend snapshot (no `/api/` calls).
> - Frontend ↔ HTML cross-check across all 10 pages: **0 missing element IDs, 0 broken `.html`/`#` links, 0 unwired buttons** (except specific behavioral gaps below). No WebRTC anywhere. No `workspace.html` exists — Learning Workspace is `exchange.html` + `exchange.js`.

**Overall Project Status: `PARTIALLY COMPLETED`** — the application is impressively complete and functional on the surface, but several backend guarantees (credit overdraft prevention, AI attachment reading and honest errors, server-side session revocation, SQLite FK enforcement, admin KPI accuracy, Alembic migrations) are currently broken or incomplete and must be fixed and verified before pre-deployment approval.

---

## 1. Homepage & Navigation
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** LEGO-themed cream/brick/stud design, typography (Outfit/DM Sans), responsive navbar with mobile toggle, Modules `<details>` dropdown, skills grid loaded live from `GET /api/skills` with search/category filter/reset/empty state (12 static cards and 5 static filter buttons remain only as an offline/failure fallback), dynamic nav auth buttons (`navLoginLink`, `navSignupLink`, `navProfileLink`, `navLogoutBtn`), step-card click navigation, no inline scripts (CSP compatible).
- **Gaps found:**
  - Modules dropdown (`index.html:75-87`) omits Learning Workspace (`exchange.html`), AI Doubt Assistant (`doubt.html`), and Notifications (`notifications.html`).
  - Inconsistent cross-page navigation on `profile.html`, `matches.html`, `exchange.html`, `balance.html`, `doubt.html`, `notifications.html` (several pages lack links to Workspace, Agreement, Balance, AI, or Admin). `exchange.html` has no Admin link even for admin users.

## 2. Authentication & Session Management
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** Register (name/email/password rules matching UI, confirm password, terms), normalized lowercase emails, unique email constraint, hashed passwords (Werkzeug), login, logout, `/api/auth/me`, forgot-password (anti-enumeration generic message, hashed reset token, 30-min expiry, email provider abstraction), reset-password (single-use `consumed_at`, expiry check), OTP send/verify (hashed 6-digit code, 10-min expiry, max 5 attempts, 60s resend cooldown), per-IP rate limits on all auth endpoints, banned/suspended/inactive account blocking, `session.clear()` on login/signup/OTP (prevents session fixation), HttpOnly + SameSite=Lax session cookie.
- **Gaps found:**
  - **No server-side session revocation:** Flask signed-cookie sessions stay valid up to 30 days (`PERMANENT_SESSION_LIFETIME`) even after password reset (`auth.py:199-201`) or password change (`auth.py:313-314`), and logout only deletes the browser cookie. A stolen cookie survives a password reset.
  - **CSRF skipped before login:** `app.py:73` skips CSRF when `not session.get("user_id")`, leaving login/signup/OTP/forgot/reset exposed to login CSRF if `CORS_ORIGINS` is ever misconfigured with `*` or an untrusted origin. CSRF token is also not rotated on login.
  - Signup and OTP verify hardcode `remember_me=True` (30-day cookie); change-password has no stricter rate limit than global 300/min (relies on current-password check).
  - Seed/admin CLI fallback password is `"ChangeMe123!"` if `ADMIN_PASSWORD` env var is missing (safe for existing users because `seed.py` never resets existing passwords, but unsafe if run in production without `ADMIN_PASSWORD`).

## 3. Complete Student Profile
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** `GET/PUT /api/profile/me`, public profile view (`GET /api/profiles/<user_id>` restricted to active users, hides email/evidence), profile photo upload (PNG/JPEG/WebP magic-byte verified, 2 MB cap, old photo row & file cleaned up on replacement), education, year of study, location, bio, department/section, GitHub/portfolio/LinkedIn URL validation (`http(s)` only), interests list, projects add/delete (URL validated), evidence upload/delete (PDF/PNG/JPEG/WebP, 1 MB cap), completion percentage computed on backend including LinkedIn, `/api/files/<file_id>` access control (photos visible to logged-in members; evidence owner/admin only; `nosniff` + CSP headers).
- **Gaps found:**
  - `profile.html` `<form id="profileForm">` has **no submit listener** (`saveProfile` is a click handler). Pressing Enter in `#fullName`/`#headline`/`#education`/`#location`/`#bio` triggers a native GET form submission, **reloading the page and losing unsaved edits**.
  - `admin` can download any student's private evidence (`profile.py:335` `user.role != "admin"` exemption) — minor privacy consideration; evidence is academic proof so admin moderation access is documented behavior, but AI attachments should NOT follow this pattern.

## 4. Skills Management & Catalog
**Status:** `COMPLETED`

- **Verified working:** Global `Skill` catalog seeded with 18+ skills and categories, `GET /api/skills` with category/search filtering (tested), profile skill add/update/delete (`POST /api/profile/skills`, `DELETE /api/profile/skills/<id>`) with `teach`/`learn` direction, `Beginner`/`Intermediate`/`Advanced` proficiency validation, duplicate `(user, skill, direction)` handled by updating proficiency, slug normalization preserving C++/C#, admin skill CRUD with audit logs, `PRAGMA`/FK integrity on skill links.

## 5. Skill Matching & Partnerships
**Status:** `COMPLETED`

- **Verified working:** Discover (`GET /api/matches/discover`) matches real DB students (`role="student"`, `status="active"`, excluding self) by requested skill and optional proficiency level, requires reciprocal skill fit (`skills_match` exact-token subset + curated aliases — avoids `java` matching `javascript`), shows matched proficiency, pending direction, and partnership state. Match requests support send (duplicate pending both directions prevented, active partnership prevented), accept (atomic status transition creating `Partnership` with `student_a/b` correctly oriented), decline (receiver only), cancel (sender only), incoming/sent lists, partnership list with perspective-correct `partner`, `teachSkill`, `learnSkill` (`skills_for` verified). Covered by existing multi-user isolation tests.

## 6. Exchange Agreements
**Status:** `COMPLETED`

- **Verified working:** Terms validation (learning goals, duration label, `sessionsPerWeek` 1–5, `sessionLengthMinutes` in 30/45/60/90, all 5 expectation rules required), versioned per partnership (`uq_agreement_partnership_version`), both-party confirmation (`student_a_confirmed_at`, `student_b_confirmed_at`) → `active` status only when both confirm, lock after first confirmation (`is_locked`) prevents tampering while awaiting second signature (partner can cancel and create a new version — intentional anti-tamper workflow), cancel with reason/history (`cancelled_by`, `cancelled_at`, `cancel_reason`), list/get strictly scoped to partnership members, notifications and `action_url` values compatible with frontend whitelist.

## 7. Session Scheduling (Google Meet Only)
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** Google Meet URL validation (`https://meet.google.com/xxx-xxxx-xxx` strictly enforced; rejects `http`, root meet URLs, Zoom links — unit-tested), no WebRTC anywhere in repo, session create/update/cancel/complete/list/delete scoped to partnership members, timezone-aware scheduling (`ZoneInfo` via `parse_session_datetime`, rejects past dates), links `agreement_id` of active agreement when present, sends notifications to partner with valid `exchange.html?partnershipId=...` action URLs, session duration 15–360 minutes on backend.
- **Gaps found:**
  - `exchange.js` hardcodes `durationMinutes: 60` and `exchange.html` has no duration input, so users cannot schedule the 30/45/90-minute sessions allowed by agreements.
  - Deleting a learning session (`workspace.py:363`) sets `credit_transactions.session_id` to `NULL` (or would with FK ON), severing ledger-to-session provenance even for settled credit exchanges.

## 8. Learning Workspace (`exchange.html` + `exchange.js`)
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** Partnership selector, partnership overview, goals CRUD/complete, tasks CRUD/complete/assignee, shared resources (URL-validated), shared journal create/edit/delete, per-partnership data isolation verified by tests (`test_student_in_two_partnerships_has_isolated_workspaces_and_agreements`), strict outsider 403 via `_get_authorized_partnership` + child rows filtered by `partnership_id`. All 6 forms properly use `preventDefault`.
- **Gaps found:**
  - `_get_authorized_partnership` checks only `partnership.involves(me.id)` and does not enforce `partnership.status` for write operations (model supports `active`/`paused`/`ended`).
  - When user has **no accepted partnerships**, `exchange.js:204-223` returns early without updating `#activeAccount`, leaving static placeholder `"YOUR WORKSPACE"` instead of the signed-in user's name (unlike `agreement.js` and `matches.js` which do set it).
  - Workspace navigation gaps listed in Section 1.

## 9. AI Doubt Assistant
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** Server-side proxy keeps API keys out of frontend, per-user conversation CRUD/clear (owner-scoped queries), daily message quota (`AI_DAILY_MESSAGE_LIMIT`, default 50), 20/min rate limit on message send, max 10 attachments per message / 20 MB per file, upload allowlist + size checks, `AIActivityLog` stores only topic classification (never raw prompts — privacy-safe admin telemetry). Frontend `doubt.js` uses `textContent` (safe from XSS), disables send button while awaiting reply, and shows typing indicator.
- **Gaps found (critical honesty & security issues):**
  - **Backend never reads attachment content.** `routes/ai.py` saves bytes to disk/S3, then passes only `attachment_names` to `ai_service.generate_reply`, which appends `[Attached files: ...]` to the prompt string. PDFs, text files, and images are never parsed or sent as multimodal data.
  - **False claims & silent fake fallback:** `_demo_reply` states `"I received your attachment(s): ..."` even though it never read them, and `generate_reply` silently falls back to `_demo_reply` on missing API key, non-200 HTTP status, timeout, or empty completion. The user sees a plausible AI-sounding answer (or the canned fallback) as if the real provider answered.
  - **Gemini API key in URL query string:** `params={"key": api_key}` puts the secret in request URLs (proxy/browser/server access-log exposure risk). Non-200 handler logs `resp.text[:300]` (can echo request content or error details).
  - **Admin can download any student's private AI attachments:** `routes/ai.py:205` `if att.user_id != me.id and me.role != "admin"` contradicts the admin topic-only telemetry privacy design.
  - **Orphan uploaded files on AI failure:** attachment bytes are saved to storage before `generate_reply` runs with no cleanup on exception/rollback. `delete_stored_file` only catches `OSError` (uncaught `boto3` `ClientError` on S3 can 500 during cleanup).
  - **Office MIME types accepted without magic-byte validation or parser:** `.doc/.docx/.ppt/.pptx/.xls/.xlsx` are allowed in `AI_DOC_MIMES`, and `text/*` has no content check. Without Office parsers, accepting these files would just pretend to read them.
  - **Voice recording (`MediaRecorder` audio) is uploaded but never transcribed** — must either implement real transcription or explicitly tell the user audio transcription is unavailable in the current configuration.

## 10. Notifications
**Status:** `COMPLETED`

- **Verified working:** Per-user scoped list/mark-read/mark-all-read/dismiss/clear/export endpoints (every query filtered by `user_id=me.id`), category filters (`requests`, `partnerships`, `agreements`, `sessions`, `balance`, `system`) and read/unread/search/sort, user notification preferences respected via `ensure_preferences`, `event_key` deduplication prevents duplicate notifications on retries, safe `action_url` handling in `notifications.js` matches all backend-generated URLs, browser notification permission button is user-initiated, all events (welcome, match request/accept/decline, agreement, session create/update, credit pending/confirmed/disputed, admin broadcast) emit notifications.

## 11. Exchange Balance & Credit Ledger
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** Double-entry paired rows sharing `exchange_group_id`, CheckConstraints (`credits > 0`, direction in `earned/spent/bonus/adjustment/refund`, status in `pending/completed/disputed/cancelled`), dual confirmation (initiator cannot self-confirm), **atomic conditional `UPDATE ... WHERE status='pending'`** requiring `updated_count == 2` (proven by existing concurrency test `statuses == [200, 409]` and final balance check), partner-only confirmation/dispute, active-partnership requirement on create, CSV export with formula-injection escaping, starter bonus grant, admin positive adjustments with reason + audit log, server-side summary & pagination.
- **Gaps found (economy integrity):**
  - **Pending overdraft / overspending:** `get_available_balance` subtracts only `completed` `spent` rows and ignores `pending` outgoing reservations. A student with 10 LC can initiate unlimited pending spends (e.g., 5 × 10 LC) because balance is only re-checked at confirm time.
  - **Summary vs balance mismatch & double counting:** `get_wallet_summary` computes `available = max(0, earned + bonus_adj - spent_completed)` (ignores pending reservations and masks negatives with `max(0, ...)`), while `pendingCredits` sums `credits` of **both** pending `earned` and pending `spent` rows together (`r.status == "pending"` without checking direction — so a 4-credit pending exchange adds 8 to a user's `pendingCredits`!).
  - **Admin settings `creditsPer30Min` and `starterCredits` are dead settings:** `credit_service` only reads `current_app.config` env defaults; changing them in Admin Settings has zero effect on credit calculations. Frontend `balance.js:92` hardcodes `* 2`.
  - **No idempotency / double-submit protection on create:** double-clicking "Record" creates two separate exchanges. `Idempotency-Key` header ignored.
  - **`sessionId` not validated:** `create_exchange`/`initiate_exchange` accept any arbitrary `sessionId` string — with SQLite FKs OFF this inserts dangling FK references (with FKs ON it would raise FK errors or let users attach exchanges to someone else's session or reuse one session repeatedly).
  - **Confirm/dispute lack partnership-active check & atomic dispute update:** `dispute_pending_exchange` does read-then-set without a conditional UPDATE; stuck `disputed` exchanges have **no admin resolution path** and `pending` exchanges have **no participant cancel path**. `balance.js` also lacks a Cancel button for own pending initiations and a status filter for pending/disputed items.
  - Admin balance table doesn't display transaction status or allow filtering/resolving disputes.

## 12. Admin Dashboard & RBAC
**Status:** `PARTIALLY COMPLETED`

- **Verified working:** `admin_required` strictly checks `user.role == "admin"` (returns 401 unauthenticated, 403 for students); `admin.js` uses `requireAuth({ admin: true })`. Full backend coverage: overview KPIs, rolling 6-month activity, recent students, student CRUD/status moderation (`active/inactive/suspended/banned`), skills CRUD, matches, agreements, sessions, AI activity (topic-only logs + counts), admin's own notifications + broadcast to active students with per-recipient notifications and audit log, balance monitoring + positive adjustments, reports + CSV exports (students, transactions, report), feedback review/status/admin notes, platform settings + admin profile name, audit log listing. Strict audit trail on admin mutations. Previously suspected `/api/admin/notifications` IDOR was **disproven** (it correctly returns admin's own notifications).
- **Gaps found:**
  - **Overview KPIs clobbered by paginated student list:** `admin.js` `renderStudentStats` overwrites `#totalStudents` and `#activeStudents` using filtered/paginated `state.students` (`state.students.length` capped at 100 per page, or filtered search subset) instead of platform-wide overview KPIs.
  - `update_settings` (`admin.py:590`) writes **arbitrary keys and unvalidated types/values** into `PlatformSetting` (e.g. `creditsPer30Min: "abc"` or `-999`) — needs a whitelist + type/range validation.
  - `delete_student` relies on DB cascades while SQLite FKs are OFF → **leaves orphan rows** in `auth_tokens`, `match_requests`, `partnerships` (and everything hanging off partnerships: agreements, sessions, workspace items), `notifications`, `ai_conversations` (and messages/attachments), `credit_transactions` (partial), `ai_activity_logs`, etc. It also leaves physical uploaded files on disk/S3 and leaves dangling pending half-exchanges for the surviving partner.
  - Balance table has no `Status` column, no dispute filter, and no resolve/cancel dispute actions; disputed credits are invisible as disputes.
  - Chart.js 4.4.8 loaded from `https://cdn.jsdelivr.net` **without SRI `integrity`** and CSP `script-src` allows all of `https://cdn.jsdelivr.net`.
  - Adjustments only support positive credits (`adjustment`/`bonus`/`refund` add credits; cannot deduct erroneous bonuses) — documented consistent with UI, noted as a limitation.

## 13. Security, Backend Architecture & Database Integrity
**Status:** `PARTIALLY COMPLETED`

- **Verified strong:**
  - SQL injection: SQLAlchemy ORM parameterized queries throughout (no raw string-interpolated SQL on user input).
  - XSS: Jinja not used for untrusted templates; frontend renders untrusted strings with `textContent` or `escapeHTML` (consistent across modules; `statusBadge` escapes; `notifications.js` whitelists `action_url`). No `text/html` or SVG upload allowed, `nosniff` + `as_attachment=True` on AI attachments.
  - Path traversal: `secure_filename` + UUID storage keys, `Path.resolve()` + `is_relative_to` checks on save/serve/delete and static frontend serving (`test_static_serving_blocks_path_traversal` passes).
  - Headers/CSP: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `frame-ancestors 'none'`, `form-action 'self'`, `base-uri 'self'`, HSTS in production.
  - Secrets: `.env` gitignored and untracked; 0 secrets across all 5 Git commits; keys only from env; `FZIP.zip` clean.
  - Dependencies: `requirements.txt` 0 known CVEs via pip-audit. Bandit 0 High/Medium.
  - IDOR: verified protected on files (photos intentional member-visible, evidence owner/admin), AI conversations (except attachment admin download above), agreements, workspace, notifications, matches.
- **Gaps found:**
  - **SQLite foreign keys disabled** on every connection (`PRAGMA foreign_keys=0`), so declared `ON DELETE CASCADE` / `SET NULL` rules never execute on SQLite and FK constraints are not enforced (e.g. arbitrary `sessionId` on credits).
  - CSRF bypass on unauthenticated endpoints (Section 2); no server-side session revocation (Section 2).
  - `ENV` in `app.py` is taken from `FLASK_ENV` env var only (`config.py:28`), so calling `create_app("production")` without `FLASK_ENV=production` silently skips `ProxyFix` (wrong client IPs → broken per-IP rate limits and audit IPs) and HSTS.
  - Rate limits use `memory://` (per-worker) by default and Render config sets `memory://` — must run exactly 1 gunicorn worker (threads OK) unless Redis is configured. `Dockerfile` and `Procfile` use `--workers 2` (mismatch → split rate limits and split in-memory limiter state).
  - `CORS_ORIGINS` set to `*` with `supports_credentials=True` is dangerous; production validation should reject `*`.
  - Alembic migration chain is broken/unused (Section 14); `app.py` calls `db.create_all()` both at import (SQLite) and on every first request for non-SQLite (`ensure_schema`), bypassing Alembic versioning.

## 14. Deployment Readiness, Configuration & Dependencies
**Status:** `PARTIALLY COMPLETED`

- **Verified present:** `backend/render.yaml` blueprint (Python web service, 1 worker / 4 threads gunicorn, `/api/health` check, Postgres `DATABASE_URL` binding, Resend email, S3/R2 storage, Gemini AI, `memory://` limiter with comment explaining 1-worker reason), `backend/Dockerfile` (`python:3.12-slim`, installs `requirements-prod.txt` including `gunicorn`, `psycopg[binary]`, `boto3`), `backend/Procfile`, `requirements-prod.txt` referencing `requirements.txt`, `config.py` `_normalize_database_url` rewriting `postgres://` and `postgresql://` to `postgresql+psycopg://`, `ProductionConfig.validate()` enforcing strong `SECRET_KEY` (>=32 chars, non-dev).
- **Gaps found:**
  - **No Alembic revision files:** `backend/migrations/versions/` is **empty**. Real `lumora.db` has an `alembic_version` table with **0 rows** (stamped never). `db.create_all()` bypasses migration history; future schema changes on PostgreSQL cannot be applied safely via `flask db upgrade`.
  - Missing runtime dependencies: `pypdf` is not in `requirements.txt` (needed for real PDF text extraction; `psycopg` and `boto3` are in `requirements-prod.txt` only, which is fine for prod but worth noting).
  - Worker mismatch: `backend/Dockerfile` and `backend/Procfile` use `--workers 2` while `RATELIMIT_STORAGE_URI=memory://` is per-process (and `app.py` `ensure_schema` runs `db.create_all()` on first request).
  - Local `.env` (values never printed): `SECRET_KEY` is strong (64 chars), but `ADMIN_PASSWORD` is **only 12 characters** — flag for rotation before production. `AI_PROVIDER=demo`, `EMAIL_PROVIDER=console`, `STORAGE_PROVIDER=local`, all external API/SMTP/S3 keys empty — expected for local dev, must be set for production.
  - Render Postgres `plan: free` in `backend/render.yaml`: Render free PostgreSQL databases **expire after 30 days** — unsuitable for real production data without upgrading plan.
  - `APP_BASE_URL` must be set to the real public HTTPS domain in production (used in password-reset links). If frontend is ever hosted cross-origin with `window.LUMORA_API_BASE`, CSP `connect-src 'self'` and `SameSite=Lax` cookies would block it — recommend and document **same-origin deployment** (Flask already serves `frontend/` directly), keeping CSP strict.
  - PostgreSQL live execution: **NEEDS VERIFICATION** — no local `psql`/Docker server available in this environment. Code paths (naive/aware datetime handling, `with_for_update`, JSON columns, conditional `UPDATE`s, `IntegrityError` handling) will be reviewed/tested via SQL compilation and dialect checks, and a PostgreSQL test run before go-live is required.
  - Browser E2E automation: **NEEDS VERIFICATION** — Node v22.18.0 is available (`node --check` for syntax), but Playwright browsers are not installed locally. Full multi-account API integration tests on temp DBs + JS syntax/DOM checks will be run; live manual browser pass recommended.

---

## Priority Fix Plan (Executing Immediately After This Report)
1. **Database & user-delete integrity:** Enable `PRAGMA foreign_keys=ON` on every SQLite connection via a class-level SQLAlchemy `connect` listener; clean up user deletion (cancel user's pending/disputed credit groups so partners never hold half-orphaned pending rows, delete stored files after commit, verify `PRAGMA foreign_key_check` stays empty); block deleting sessions linked to active credit entries.
2. **Auth sessions & CSRF:** Store hashed session tokens (`purpose="session"`) in existing `AuthToken` table referenced by `session["sid"]`; enforce validation in `load_current_user`; revoke on logout, all on password reset, all-other-sessions on password change; enforce CSRF on all mutating `/api/` routes (including pre-login) with token rotation on login/logout; set `app.config["ENV"] = env_name` so `create_app("production")` always enables ProxyFix/HSTS; reject `CORS_ORIGINS=*` in production.
3. **AI honesty & real attachments:** Extract PDF text via `pypdf` (page & char caps), decode `text/plain`/`text/csv` safely, send real image bytes base64 to Gemini (`inline_data` + `x-goog-api-key` header, never URL query) and OpenAI (`image_url` data URI); attempt real audio transcription via Gemini audio `inline_data` / OpenAI transcription endpoint when provider configured, else return honest unsupported message; restrict Office types honestly (reject unsupported binary Office formats at upload rather than pretending to read them); remove silent fallback to `_demo_reply` on provider failure (clean up saved files and return honest error); label demo mode clearly and remove false "I received your attachment" claim; restrict AI attachment downloads to owner only (`att.user_id == me.id`); harden upload magic checks and S3 error handling.
4. **Credit ledger integrity:** Reserve pending outgoing spends in `get_available_balance` and make `get_wallet_summary` consistent (`pendingCredits` = net pending incoming or clear incoming/outgoing fields while keeping existing UI keys meaningful); read `creditsPer30Min`/`starterCredits` from validated `PlatformSetting` with config fallback and expose rate to frontend; validate `sessionId` (exists, belongs to partnership, not already claimed by non-cancelled exchange); `Idempotency-Key` support via deterministic `exchange_group_id` + `IntegrityError` re-fetch; session-linked deduplication; partnership-active check on confirm; atomic cancel (`pending` → `cancelled` by participant) and admin dispute resolution (`disputed` → `completed`/`cancelled` with audit log and notifications); ledger-safe concurrency for SQLite + Postgres.
5. **Admin, Workspace, Frontend & Config polish:** Fix `admin.js` KPI overwrite, whitelist/validate `update_settings`, add status column + dispute filter + dispute resolution UI in Admin Balance (reusing existing modal & classes, preserving LEGO theme), cancel button & dynamic rate & `Idempotency-Key` in `balance.js`, `profileForm` `preventDefault` (+ trigger save on Enter when appropriate without breaking skill inputs), `#activeAccount` fallback in `exchange.js`, session duration selector in Workspace, Workspace nav link in main menus, vendor Chart.js 4.4.8 locally from official npm tarball (SRI-verified) and tighten `script-src 'self'`, `seed.py` production guard against default `ChangeMe123!` admin password, gate `db.create_all()` behind non-production or explicit config flag once Alembic baseline exists, align `Dockerfile`/`Procfile` to 1 worker, create Alembic baseline revision (never run `upgrade` against real DB), add comprehensive new tests without weakening any existing test.

---

## Resumption & Verification Log — 29 Dec 2026

**Exact stopping point on resumption:** Priority Fix Plan items 1–5 were implemented in the unstaged working tree, `backend/tests/test_security_integrity_fixes.py` was added, but `pytest` had **39 passed / 1 failed** (`test_legacy_overdraft_guard_and_admin_adjust_validation`) and no live-server verification had been done after the fixes.

### Bug fixed in this session
- `backend/tests/test_security_integrity_fixes.py`: the last assertion in `test_legacy_overdraft_guard_and_admin_adjust_validation` expected `get_available_balance == 3`, contradicting its own comment ("disputed released"). Disputed rows are intentionally released from pending reservations and admin resolution re-checks payer balance before settling, so `10 + 5 − 8 = 7` is correct. Corrected the assertion to `7` and added a follow-up check that admin `resolve` with `action="complete"` succeeds once funds are sufficient and yields `3` with both rows `completed`. No production code or test weakening involved.

### COMPLETED AND VERIFIED (working tree, uncommitted as requested)
- Priority Fix Plan 1–5 implemented across `backend/extensions.py`, `app.py`, `config.py`, `seed.py`, `routes/{admin,auth,balance,ai,workspace,profile}.py`, `services/{ai_service,auth_helpers,credit_service,storage_service}.py`, `migrations/versions/51f49a85203f_baseline_schema.py`, `requirements.txt`, `Dockerfile`, `Procfile`, `render.yaml`, `.env.example`, `start.bat`, and `frontend/{admin,balance,doubt,exchange,index,profile}.{html,js}` + `frontend/vendor/chart.umd.js`.
- Added SRI hash on the local vendored Chart.js script in `frontend/admin.html`; added AI Assistant and Notifications links to the homepage Modules dropdown in `frontend/index.html` (additive, LEGO theme preserved).
- Updated `backend/README.md` and `README.md` to reflect Alembic baseline, revocable sessions, AI demo honesty, dispute resolution, and current test count.

### Additional security fixes after resumption
- `backend/services/credit_service.py`: replaced raw `text(f"UPDATE users SET id = id ...")` SQLite write-lock with an ORM `UPDATE`, removing a Bandit Medium-confidence B608 finding without changing locking semantics.
- `backend/requirements.txt` + `.venv`: upgraded `pypdf` from 6.21.4 to 7.4.2 (`>=7.2.0,<8.0`) to fix CVE-2026-150312; PDF extraction tests still pass.

### Tests executed
- `cd backend; .venv\Scripts\python.exe -m pytest -q` → **40 passed** (was 39 passed / 1 failed).
- `bandit -q -r app.py config.py extensions.py seed.py routes services models -ll` → **clean (0 High/Medium)**.
- `pip-audit -r requirements.txt` → **No known vulnerabilities found**.
- `node --check` on all `frontend/*.js` → clean.
- Fresh-DB full workflow smoke (`e2e_smoke.py`, temp SQLite DB) → **87/87 passed**.
- Live HTTP verification against `http://127.0.0.1:5000` (`live_verify.py`) → **38/38 passed**: health, all 10 static pages + `api.js` + local Chart.js, strict CSP (`script-src 'self'`), pre-login CSRF enforcement and rotation on login, session revocation on logout, RBAC 403, admin settings validation, dispute listing, audit logs, and explicitly labeled demo AI replies.

### Real-browser E2E findings & fixes (29 Dec 2026, continued)
Installed `playwright` in `backend/.venv` only (not app requirements) and drove the locally installed Chrome headless against an isolated temporary SQLite DB on port 5001.
- **Real bug fixed in `frontend/agreement.js`:** `confirmButton.disabled = iConfirmed || agreement.isLocked` prevented the *second* student from confirming because `isLocked` becomes true after the *first* confirmation (to freeze terms). Removed `|| agreement.isLocked` from the confirm button while keeping `setFormLocked(Boolean(agreement.isLocked))` for form fields; mutual confirmation now activates the agreement.
- **Additive UX fix in `frontend/profile.html`, `frontend/profile.js`, `frontend/profile.css`:** added a `.nav-actions` wrapper with an existing-styled `Log Out` button wired to `LumoraAPI.logout("index.html")` (all other student pages already had sign-out). Theme/palette unchanged.
- **File preservation:** tracked `FZIP.zip` disappeared from the working tree during this session (likely local/OneDrive sync); restored the exact committed copy from `HEAD` (`git restore -- FZIP.zip`).
- Real-browser multi-user walkthrough (`browser_smoke.py`) → **29/29 passed, 0 JS errors, 0 failed app requests**: admin dashboard + local Chart.js + KPIs; student profile read/save; all 6 module pages; AI demo reply; discovery → match request → Sophia accept → agreement create + mutual confirm → Google Meet session scheduling → Sophia notifications → live admin KPI refresh → logout.

### Production-readiness checks (`deploy_checks.py` — 15/15 passed)
- `create_app("production")` verified with `ENV=production`, `AUTO_CREATE_SCHEMA=False`, `SESSION_COOKIE_SECURE=True`, `ProxyFix`, and `Strict-Transport-Security: max-age=31536000; includeSubDomains`.
- Production guard rejects short `SECRET_KEY` and `CORS_ORIGINS=*` with `RuntimeError`.
- Alembic `flask db upgrade` on a **fresh temporary SQLite DB** created all 26 tables matching SQLAlchemy metadata and set `alembic_version=51f49a85203f`; `flask db stamp 51f49a85203f` also succeeded on a legacy `db.create_all()` temp DB. No migration was run against `backend/instance/lumora.db`.
- Real `backend/instance/lumora.db`: 26 tables, `PRAGMA foreign_key_check` = 0 violations (read-only).
- Static audit: no CDN `<script>` (CSP `script-src 'self'`), local Chart.js with SHA-384 SRI, no WebRTC peer-to-peer APIs, no hardcoded demo credentials, no `localStorage` demo store, no external secrets, Google Meet links validated server-side only, 0 secrets in Git-tracked files.
- `bandit -ll` → clean; `pip-audit -r requirements.txt` and `pip-audit -r requirements-prod.txt` → **No known vulnerabilities found**; `node --check` on all `frontend/*.js` → clean.

### Final verification matrix (all green)
| Check | Result |
| --- | --- |
| `pytest -q` | 40 passed |
| `e2e_smoke.py` (fresh temp DB, full API workflow) | 87/87 passed |
| `live_verify.py` (live HTTP on port 5000) | 38/38 passed |
| `browser_smoke.py` (headless Chrome, 3 users) | 29/29 passed |
| `deploy_checks.py` (production guards, Alembic on temp DB, static/security) | 15/15 passed |
| `bandit -ll`, `pip-audit` (dev + prod requirements), `node --check` | clean |

### Remaining / BLOCKED (not deployed, no credentials invented)
- `BLOCKED`: Live Gemini/OpenAI, SMTP/Resend email, and S3/R2 storage require user-supplied production credentials in `backend/.env` or host env vars. Local dev uses `AI_PROVIDER=demo`, `EMAIL_PROVIDER=console`, `STORAGE_PROVIDER=local`.
- `NEEDS VERIFICATION`: PostgreSQL live execution (no local Postgres server available). MySQL/Postgres-specific SQL paths are code-reviewed and covered by tests only on SQLite.
- `BLOCKED BY USER APPROVAL`: Git commit/push, deployment, and any migration against the existing `backend/instance/lumora.db` (unchanged).
- **Deployment checklist for user:** generate `SECRET_KEY` (≥32 chars), provision Postgres `DATABASE_URL`, set `APP_BASE_URL` and explicit `CORS_ORIGINS`, rotate `ADMIN_EMAIL`/`ADMIN_PASSWORD`, configure `EMAIL_PROVIDER` (SMTP or Resend), `STORAGE_PROVIDER=s3` + `S3_*`, `AI_PROVIDER=gemini|openai` + API key, run `flask db upgrade` on the fresh DB, then `flask seed-skills` + `flask seed-admin`; keep 1 gunicorn worker until Redis is configured for `RATELIMIT_STORAGE_URI`.
