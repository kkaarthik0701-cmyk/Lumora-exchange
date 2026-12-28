"""Comprehensive test suite covering every Lumora Exchange backend module."""

from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import re

from app import create_app
from extensions import db
from models.ai import AIActivityLog
from models.user import AuthToken, User
from services.meet_validator import validate_google_meet_link
from tests.conftest import signup_and_client


def _future_date_str(days: int = 3) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%d")


def _make_partnership(app):
    alex_client, alex = signup_and_client(app, "Alex Morgan", "alex@test.edu")
    sophia_client, sophia = signup_and_client(app, "Sophia Williams", "sophia@test.edu")

    # Alex teaches Python, wants UI/UX
    alex_client.post("/api/profile/skills", json={"name": "Python", "direction": "teach", "proficiency": "Intermediate"})
    alex_client.post("/api/profile/skills", json={"name": "HTML", "direction": "teach", "proficiency": "Advanced"})
    alex_client.post("/api/profile/skills", json={"name": "UI / UX Design", "direction": "learn"})

    # Sophia teaches UI/UX, wants Python + Web Development
    sophia_client.post("/api/profile/skills", json={"name": "UI / UX Design", "direction": "teach", "proficiency": "Advanced"})
    sophia_client.post("/api/profile/skills", json={"name": "Python", "direction": "learn"})
    sophia_client.post("/api/profile/skills", json={"name": "Web Development", "direction": "learn"})

    req_resp = alex_client.post(
        "/api/matches/requests",
        json={
            "receiverId": sophia["id"],
            "requestedSkill": "UI / UX Design",
            "offeredSkill": "Python",
            "requestedLevel": "Advanced",
        },
    )
    assert req_resp.status_code == 201
    req_id = req_resp.get_json()["data"]["request"]["id"]

    acc_resp = sophia_client.post(f"/api/matches/requests/{req_id}/accept")
    assert acc_resp.status_code == 200
    partnership = acc_resp.get_json()["data"]["partnership"]
    return alex_client, alex, sophia_client, sophia, partnership


def test_health_and_frontend_serving(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.get_json()["database"] == "connected"

    # Untouched existing frontend files are served directly
    home = client.get("/")
    assert home.status_code == 200
    assert b"Lumora" in home.data

    css = client.get("/style.css")
    assert css.status_code == 200

    missing_api = client.get("/api/does-not-exist")
    assert missing_api.status_code == 404
    assert missing_api.get_json()["ok"] is False

    # Path traversal outside frontend/ is blocked
    assert client.get("/../backend/config.py").status_code == 404
    assert client.get("/../frontend_extra/secret.txt").status_code == 404


def test_auth_signup_login_logout_and_password_rules(app, client):
    weak = client.post(
        "/api/auth/signup",
        json={"name": "Bad Pw", "email": "bad@test.edu", "password": "weak", "acceptedTerms": True},
    )
    assert weak.status_code == 400
    assert "passwordErrors" in weak.get_json()["details"]

    ok_res = client.post(
        "/api/auth/signup",
        json={
            "name": "Test User",
            "email": "TEST@TEST.EDU",
            "password": "StrongPassword1!",
            "confirmPassword": "StrongPassword1!",
            "acceptedTerms": True,
        },
    )
    assert ok_res.status_code == 201

    # Duplicate email (trimmed & case-insensitive) rejected
    dup = client.post(
        "/api/auth/signup",
        json={
            "name": "Other",
            "email": " test@test.edu ",
            "password": "StrongPassword1!",
            "acceptedTerms": True,
        },
    )
    assert dup.status_code == 409

    # Starter bonus recorded as real ledger entry
    bal = client.get("/api/balance/summary").get_json()["data"]["summary"]
    assert bal["available"] == 10

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").get_json()["data"]["authenticated"] is False

    login_bad = client.post("/api/auth/login", json={"email": "test@test.edu", "password": "WrongPassword1!"})
    assert login_bad.status_code == 401

    login_ok = client.post("/api/auth/login", json={"email": "test@test.edu", "password": "StrongPassword1!", "rememberMe": True})
    assert login_ok.status_code == 200
    assert client.get("/api/auth/me").get_json()["data"]["authenticated"] is True


def test_otp_and_reset_token_flows(app, client):
    import re
    import routes.auth as auth_routes

    signup_and_client(app, "OTP User", "otp@test.edu")
    sent_emails = []
    original_send_email = auth_routes.send_email

    def capture_email(**kwargs):
        sent_emails.append(kwargs)
        return True

    auth_routes.send_email = capture_email
    try:
        send_res = client.post("/api/auth/otp/send", json={"email": "otp@test.edu", "purpose": "login"})
        assert send_res.status_code == 200

        # Immediate resend blocked by cooldown
        cooldown_res = client.post("/api/auth/otp/send", json={"email": "otp@test.edu", "purpose": "login"})
        assert cooldown_res.status_code == 429

        otp = re.search(r"verification code is: (\d{6})", sent_emails[-1]["text_body"]).group(1)
        wrong = client.post(
            "/api/auth/otp/verify",
            json={"email": "otp@test.edu", "code": otp, "purpose": "login"},
        )
        assert wrong.status_code == 200
        assert wrong.get_json()["data"]["user"]["isVerified"] is True

        # Password reset endpoint returns generic success even for unknown emails
        assert client.post("/api/auth/forgot-password", json={"email": "nobody@test.edu"}).status_code == 200
        assert client.post("/api/auth/forgot-password", json={"email": "otp@test.edu"}).status_code == 200
        with app.app_context():
            user = User.query.filter_by(email="otp@test.edu").first()
            tok = AuthToken.query.filter_by(user_id=user.id, purpose="password_reset").first()
            assert tok is not None
            assert tok.token_hash != ""  # stored hashed

        reset_token = re.search(r"token=([^&\s]+)", sent_emails[-1]["text_body"]).group(1)
        reset_res = client.post(
            "/api/auth/reset-password",
            json={
                "email": "otp@test.edu",
                "token": reset_token,
                "password": "ResetPass99!",
                "confirmPassword": "ResetPass99!",
            },
        )
        assert reset_res.status_code == 200
        assert client.post("/api/auth/logout").status_code == 200
        assert client.post(
            "/api/auth/login", json={"email": "otp@test.edu", "password": "ResetPass99!"}
        ).status_code == 200
    finally:
        auth_routes.send_email = original_send_email


def test_skills_catalog_and_profile_uploads(app):
    res = app.test_client().get("/api/skills?category=technology&q=python")
    assert res.status_code == 200
    names = [s["name"] for s in res.get_json()["data"]["skills"]]
    assert "Python" in names

    c, _ = signup_and_client(app, "Priya Patel", "priya@test.edu")
    other_c, _ = signup_and_client(app, "Other User", "other@test.edu")

    # LinkedIn counts toward completion percentage
    upd = c.put(
        "/api/profile/me",
        json={"headline": "CS Student", "linkedin": "https://linkedin.com/in/priya"},
    )
    assert upd.status_code == 200
    assert upd.get_json()["data"]["profile"]["completionPercent"] > 0

    # Invalid URL rejected
    bad_url = c.put("/api/profile/me", json={"github": "javascript:alert(1)"})
    assert bad_url.status_code == 400

    # Valid PDF evidence upload (magic bytes)
    pdf_bytes = b"%PDF-1.4\n%fake-test-pdf\n%%EOF"
    ev = c.post(
        "/api/profile/evidence",
        data={"file": (io.BytesIO(pdf_bytes), "cert.pdf")},
        content_type="multipart/form-data",
    )
    assert ev.status_code == 201
    file_id = ev.get_json()["data"]["evidence"]["id"]

    # Owner can download, unrelated student cannot (403)
    assert c.get(f"/api/files/{file_id}").status_code == 200
    assert other_c.get(f"/api/files/{file_id}").status_code == 403

    # Fake executable disguised as .pdf rejected by magic bytes
    fake = c.post(
        "/api/profile/evidence",
        data={"file": (io.BytesIO(b"MZ-not-a-pdf"), "evil.pdf")},
        content_type="multipart/form-data",
    )
    assert fake.status_code == 400


def test_matching_avoids_prefix_false_positives_and_creates_partnership(app):
    alex_c, _ = signup_and_client(app, "Alex M", "a@test.edu")
    sara_c, sara = signup_and_client(app, "Sara K", "s@test.edu")

    alex_c.post("/api/profile/skills", json={"name": "Python", "direction": "teach"})
    alex_c.post("/api/profile/skills", json={"name": "JavaScript", "direction": "learn"})
    sara_c.post("/api/profile/skills", json={"name": "JavaScript", "direction": "teach", "proficiency": "Advanced"})
    sara_c.post("/api/profile/skills", json={"name": "Python", "direction": "learn"})

    # Searching "jav" must NOT match "JavaScript"
    bad_match = alex_c.get("/api/matches/discover?skill=jav&level=Any")
    assert bad_match.status_code == 200
    assert bad_match.get_json()["data"]["total"] == 0

    # Searching "JavaScript" returns Sara as reciprocal match
    good_match = alex_c.get("/api/matches/discover?skill=JavaScript&level=Advanced")
    assert good_match.status_code == 200
    assert good_match.get_json()["data"]["total"] == 1
    assert good_match.get_json()["data"]["matches"][0]["student"]["id"] == sara["id"]


def test_agreement_locking_and_versioned_recreation_after_cancel(app):
    alex_c, _, sophia_c, _, p = _make_partnership(app)
    pid = p["id"]
    payload = {
        "learningGoals": "Master Python basics and Figma components",
        "duration": "4 weeks",
        "sessionsPerWeek": 2,
        "sessionLength": "60 minutes",
        "rules": ["r1", "r2", "r3", "r4", "r5"],
        "additionalNotes": "Weekends work best",
    }

    ag_res = alex_c.post(f"/api/partnerships/{pid}/agreements", json=payload)
    assert ag_res.status_code == 201
    ag_id = ag_res.get_json()["data"]["agreement"]["id"]

    # Editable before any confirmation
    assert alex_c.put(f"/api/agreements/{ag_id}", json={**payload, "duration": "6 weeks"}).status_code == 200

    # First confirmation locks editing
    assert alex_c.post(f"/api/agreements/{ag_id}/confirm").status_code == 200
    assert sophia_c.put(f"/api/agreements/{ag_id}", json=payload).status_code == 409

    # Second confirmation activates
    act = sophia_c.post(f"/api/agreements/{ag_id}/confirm")
    assert act.status_code == 200
    assert act.get_json()["data"]["agreement"]["status"] == "active"

    # Cancel -> allowed to create version 2 (fixes agreement.js bug!)
    assert alex_c.post(f"/api/agreements/{ag_id}/cancel", json={"reason": "Schedule change"}).status_code == 200
    ag2 = sophia_c.post(f"/api/partnerships/{pid}/agreements", json=payload)
    assert ag2.status_code == 201
    assert ag2.get_json()["data"]["agreement"]["version"] == 2


def test_google_meet_validation_and_workspace_isolation(app):
    # Pure validator checks
    assert validate_google_meet_link("https://meet.google.com/abc-defg-hij")[0] is True
    assert validate_google_meet_link("")[0] is True
    assert validate_google_meet_link("http://meet.google.com/abc-defg-hij")[0] is False
    assert validate_google_meet_link("https://meet.google.com/")[0] is False
    assert validate_google_meet_link("https://zoom.us/j/123456")[0] is False
    assert validate_google_meet_link("https://meet.google.com/not-a-valid-code!")[0] is False

    alex_c, _, sophia_c, _, p = _make_partnership(app)
    outsider_c, _ = signup_and_client(app, "Eve Outsider", "eve@test.edu")
    pid = p["id"]

    # Outsider strictly blocked
    assert outsider_c.get(f"/api/partnerships/{pid}/workspace").status_code == 403

    # Past date rejected
    past = alex_c.post(
        f"/api/partnerships/{pid}/sessions",
        json={"topic": "Past Session", "date": "2020-01-01", "time": "10:00", "meetLink": "https://meet.google.com/abc-defg-hij"},
    )
    assert past.status_code == 400

    # Valid future session with Google Meet link succeeds
    fut = _future_date_str(3)
    sess = alex_c.post(
        f"/api/partnerships/{pid}/sessions",
        json={"topic": "Python Basics", "date": fut, "time": "18:00", "durationMinutes": 60, "meetLink": "https://meet.google.com/abc-defg-hij"},
    )
    assert sess.status_code == 201
    sess_id = sess.get_json()["data"]["session"]["id"]

    # Both partners share the exact same workspace
    ws = sophia_c.get(f"/api/partnerships/{pid}/workspace").get_json()["data"]
    assert len(ws["sessions"]) == 1
    assert ws["sessions"][0]["id"] == sess_id

    # Arbitrary IANA timezones work (requires tzdata on Windows)
    ny_sess = sophia_c.post(
        f"/api/partnerships/{pid}/sessions",
        json={
            "topic": "Timezone Check",
            "date": _future_date_str(4),
            "time": "09:00",
            "timezone": "America/New_York",
            "meetLink": "https://meet.google.com/abc-defg-hij",
        },
    )
    assert ny_sess.status_code == 201, ny_sess.get_json()
    assert ny_sess.get_json()["data"]["session"]["timezone"] == "America/New_York"

    # Mark task + goal + journal work
    assert alex_c.post(f"/api/partnerships/{pid}/goals", json={"title": "Learn decorators"}).status_code == 201
    t = alex_c.post(f"/api/partnerships/{pid}/tasks", json={"title": "Read Ch 1"}).get_json()["data"]["task"]
    assert sophia_c.patch(f"/api/partnerships/{pid}/tasks/{t['id']}", json={"completed": True}).status_code == 200
    assert sophia_c.post(f"/api/partnerships/{pid}/journal", json={"title": "Day 1", "content": "Great session!"}).status_code == 201


def test_double_entry_credits_dual_confirmation_and_csv_safety(app):
    alex_c, alex, sophia_c, sophia, _ = _make_partnership(app)

    # Alex logs teaching Sophia 60 min (= 4 LC) -> starts PENDING
    ex = alex_c.post(
        "/api/balance/exchanges",
        json={
            "partnerId": sophia["id"],
            "type": "teaching",
            "skill": "=Python",  # tests CSV formula injection escaping
            "duration": 60,
            "completionConfirmed": True,
        },
    )
    assert ex.status_code == 201
    group_id = ex.get_json()["data"]["exchangeId"]

    # Balances unchanged until partner confirms; shows in pendingCredits
    assert alex_c.get("/api/balance/summary").get_json()["data"]["summary"]["available"] == 10
    assert alex_c.get("/api/balance/summary").get_json()["data"]["summary"]["pendingCredits"] == 4

    # Initiator CANNOT self-confirm!
    assert alex_c.post(f"/api/balance/exchanges/{group_id}/confirm").status_code == 403

    # Sophia confirms -> atomic settlement!
    assert sophia_c.post(f"/api/balance/exchanges/{group_id}/confirm").status_code == 200
    assert alex_c.get("/api/balance/summary").get_json()["data"]["summary"]["available"] == 14
    assert sophia_c.get("/api/balance/summary").get_json()["data"]["summary"]["available"] == 6

    # CSV neutralizes leading '=' with single quote
    csv_res = alex_c.get("/api/balance/export")
    assert csv_res.status_code == 200
    assert "'=Python" in csv_res.data.decode("utf-8-sig")

    # Overdraft blocked (Sophia only has 6 LC, 180 min costs 12 LC)
    over = sophia_c.post(
        "/api/balance/exchanges",
        json={
            "partnerId": alex["id"],
            "type": "learning",
            "skill": "Python",
            "duration": 180,
            "completionConfirmed": True,
        },
    )
    assert over.status_code == 400


def test_ai_assistant_isolation_and_privacy_safe_telemetry(app):
    alex_c, _ = signup_and_client(app, "Alex AI", "alexai@test.edu")
    bob_c, _ = signup_and_client(app, "Bob AI", "bobai@test.edu")

    conv_id = alex_c.post("/api/ai/conversations", json={}).get_json()["data"]["conversation"]["id"]

    # Bob cannot read Alex's private conversation
    assert bob_c.get(f"/api/ai/conversations/{conv_id}").status_code == 404

    # "Which" must NOT falsely trigger the "hi" greeting reply
    msg = alex_c.post(
        f"/api/ai/conversations/{conv_id}/messages",
        json={"content": "Which language should I pick for backend basics?"},
    )
    assert msg.status_code == 201
    reply = msg.get_json()["data"]["assistantMessage"]["content"]
    assert not reply.startswith("Hi!")

    # Admin AI telemetry stores topic only, NEVER raw student prompt
    with app.app_context():
        log = AIActivityLog.query.first()
        assert log is not None
        assert "Which language" not in log.topic
        assert "Which language" not in log.action_type


def test_admin_rbac_and_audit_logs(app):
    student_c, _ = signup_and_client(app, "Normal Student", "normal@test.edu")
    # Student blocked from every admin endpoint
    assert student_c.get("/api/admin/overview").status_code == 403
    assert student_c.get("/api/admin/students").status_code == 403

    # Admin signs in with seeded credentials
    admin_c = app.test_client()
    assert admin_c.post("/api/auth/login", json={"email": "admin@lumora.demo", "password": "ChangeMe123!"}).status_code == 200

    ov = admin_c.get("/api/admin/overview")
    assert ov.status_code == 200
    assert len(ov.get_json()["data"]["activitySeries"]) == 6

    # Broadcast notification reaches student
    bc = admin_c.post("/api/admin/notifications/broadcast", json={"title": "Welcome!", "message": "Semester kickoff!"})
    assert bc.status_code == 201
    notes = student_c.get("/api/notifications").get_json()["data"]["notifications"]
    assert any(n["title"] == "Welcome!" for n in notes)

    # Audit log recorded broadcast
    logs = admin_c.get("/api/admin/audit-logs").get_json()["data"]["logs"]
    assert any(l["action"] == "notification.broadcast" for l in logs)

    # Admin CSV export works
    assert admin_c.get("/api/admin/exports/students").status_code == 200

    # Admin-created student receives a usable temporary password privately by email
    sent_emails = []
    import routes.admin as admin_routes

    original_send_email = admin_routes.send_email

    def capture_email(**kwargs):
        sent_emails.append(kwargs)
        return True

    admin_routes.send_email = capture_email
    try:
        created = admin_c.post(
            "/api/admin/students",
            json={"name": "New Student", "email": "new.student@test.edu", "department": "CSE"},
        )
    finally:
        admin_routes.send_email = original_send_email
    assert created.status_code == 201
    assert "Temporary password:" in sent_emails[0]["text_body"]
    assert "temporaryPassword" not in created.get_json()["data"]
    temp_pw = sent_emails[0]["text_body"].split("Temporary password: ")[1].splitlines()[0].strip()
    fresh_client = app.test_client()
    assert fresh_client.post(
        "/api/auth/login", json={"email": "new.student@test.edu", "password": temp_pw}
    ).status_code == 200


def test_csrf_protection_enforced_when_enabled():
    # Use the isolated in-memory testing DB so pytest never touches instance/lumora.db
    app = create_app("testing")
    app.config["CSRF_ENABLED"] = True
    with app.app_context():
        db.create_all()
        c = app.test_client()
        # Signup works without session cookie yet & sets CSRF cookie
        res = c.post(
            "/api/auth/signup",
            json={"name": "CSRF User", "email": "csrf@test.edu", "password": "StrongPassword1!", "acceptedTerms": True},
        )
        assert res.status_code == 201

        # Authenticated mutation WITHOUT X-CSRF-Token is blocked (403)
        blocked = c.put("/api/profile/me", json={"headline": "Sneaky"})
        assert blocked.status_code == 403

        # Reading CSRF cookie and sending X-CSRF-Token succeeds
        csrf_cookie = c.get_cookie("lumora_csrf")
        assert csrf_cookie is not None
        allowed = c.put("/api/profile/me", json={"headline": "Safe!"}, headers={"X-CSRF-Token": csrf_cookie.value})
        assert allowed.status_code == 200
        db.drop_all()


def _extract_js_call_arg(text: str, start: int) -> str:
    """Extract the first argument of a JS call starting at `start`."""
    depth, i, in_str = 0, start, None
    while i < len(text):
        ch = text[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
        else:
            if ch in "\"'`":
                in_str = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                if depth == 0:
                    return text[start:i]
                depth -= 1
            elif ch == "," and depth == 0:
                return text[start:i]
        i += 1
    return text[start:start + 300]


def _normalize_js_api_path(arg: str) -> str:
    """Turn a JS path expression into a concrete sample path for route matching."""
    if "URLSearchParams" in arg:
        arg = arg[:arg.index("URLSearchParams")]
    string_literal = r'"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\''
    out = ""
    for part in re.split(f"({string_literal})", arg):
        if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'":
            out += part[1:-1]
        elif part.strip():
            out += "<var>"
    out = out.split("?")[0]
    out = re.sub(r"(<var>)+", "<var>", out)
    return out.rstrip("/").replace("<var>", "sample-id")


def test_every_frontend_api_call_matches_a_backend_route(app):
    """Guard the module-by-module frontend↔backend integration contract."""
    rules = []
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue
        parts = [
            "[^/]+" if part.startswith("<") else re.escape(part)
            for part in rule.rule.strip("/").split("/")
        ]
        rules.append((re.compile("^/" + "/".join(parts) + "/?$"), set(rule.methods or set())))

    frontend_dir = Path(app.config["FRONTEND_DIR"])
    method_map = {
        "get": "GET",
        "post": "POST",
        "put": "PUT",
        "patch": "PATCH",
        "delete": "DELETE",
        "upload": "POST",
    }
    checked = 0
    unmatched = []

    for js_file in sorted(frontend_dir.glob("*.js")):
        text = js_file.read_text(encoding="utf-8", errors="ignore")
        for match in re.finditer(r"LumoraAPI\.(get|post|put|patch|delete|upload)\s*\(\s*", text):
            arg = _extract_js_call_arg(text, match.end())
            if "/api/" not in arg:
                continue
            path = _normalize_js_api_path(arg)
            method = method_map[match.group(1)]
            checked += 1
            if not any(pat.match(path) and method in methods for pat, methods in rules):
                unmatched.append((js_file.name, method, path))

        # Direct browser navigation to CSV/export endpoints
        for path in re.findall(r'location\.(?:assign|href)\s*=?\s*\(?\s*["\'](/api/[^"\']+)', text):
            path = _normalize_js_api_path('"' + path.split("?")[0] + '"')
            checked += 1
            if not any(pat.match(path) and "GET" in methods for pat, methods in rules):
                unmatched.append((js_file.name, "GET", path))

    # exchange.js builds workspace URLs via workspaceUrl("/...") helpers
    for suffix in (
        "/workspace", "/goals", "/tasks", "/sessions", "/resources", "/journal"
    ):
        path = "/api/partnerships/sample-id" + suffix
        checked += 1
        method = "GET" if suffix == "/workspace" else "POST"
        if not any(pat.match(path) and method in methods for pat, methods in rules):
            unmatched.append(("exchange.js", method, path))

    assert not unmatched, f"Frontend API calls with no matching backend route: {unmatched}"
    assert checked >= 60
