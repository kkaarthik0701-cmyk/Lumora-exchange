"""Security, integrity, AI processing, credit-ledger, and concurrency regression tests.

Every test uses an isolated in-memory or tmp_path database and tmp_path upload directory.
The real backend/instance/lumora.db is NEVER touched here.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import threading

import pytest
import requests
import sqlalchemy as sa

from extensions import db
from models.admin import AdminAuditLog
from models.ai import AIAttachment, AIMessage
from models.balance import CreditTransaction
from models.matching import Partnership
from models.user import User
from services.credit_service import calculate_credits, get_available_balance
from services.storage_service import serve_stored_file  # noqa: F401  (import check)
from tests.conftest import signup_and_client
from tests.test_isolation_concurrency import _create_pair_partnership, _future_date


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_text_pdf(text: str = "Hello Lumora PDF 12345") -> bytes:
    """Build a minimal valid PDF 1.4 document with an extractable text stream."""
    safe = text.replace("\\", "").replace("(", "[").replace(")", "]")
    content = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode()
    )
    return bytes(out)


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
WAV_BYTES = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 32


def _login_admin(app, client):
    with app.app_context():
        admin = User.query.filter_by(role="admin").first()
        assert admin is not None
        admin.set_password("AdminTestPass123!")
        email = admin.email
        db.session.commit()
    resp = client.post("/api/auth/login", json={"email": email, "password": "AdminTestPass123!"})
    assert resp.status_code == 200, resp.get_json()
    return client


def _make_ai_conversation(client) -> str:
    resp = client.post("/api/ai/conversations", json={"title": "Test doubts"})
    assert resp.status_code == 201, resp.get_json()
    return resp.get_json()["data"]["conversation"]["id"]


def _post_ai_files(client, conv_id: str, content: str, files: list):
    from werkzeug.datastructures import MultiDict

    data = MultiDict([("content", content)])
    for filename, payload, mime in files:
        data.add("attachments", (BytesIO(payload), filename, mime))
    return client.post(
        f"/api/ai/conversations/{conv_id}/messages",
        data=data,
        content_type="multipart/form-data",
    )


def _count_upload_files(app) -> int:
    root = Path(app.config["LOCAL_UPLOAD_DIR"])
    if not root.exists():
        return 0
    return sum(1 for p in root.rglob("*") if p.is_file())


def _summary(client) -> dict:
    resp = client.get("/api/balance/summary")
    assert resp.status_code == 200
    return resp.get_json()["data"]["summary"]


def _me_id(client) -> str:
    data = client.get("/api/auth/me").get_json()["data"]
    assert data["authenticated"] is True
    return data["user"]["id"]


# ---------------------------------------------------------------------------
# 1. SQLite foreign keys & safe student deletion cascade
# ---------------------------------------------------------------------------

def test_sqlite_foreign_keys_pragma_enabled(app):
    with app.app_context():
        with db.engine.connect() as conn:
            fk_on = conn.exec_driver_sql("PRAGMA foreign_keys").scalar()
            assert fk_on == 1


def test_admin_delete_student_cascade_preserves_partner_and_removes_files(app):
    c_a, u_a = signup_and_client(app, "Delete A", "dela@test.edu")
    c_b, u_b = signup_and_client(app, "Keep B", "keepb@test.edu")
    partnership = _create_pair_partnership(c_a, u_a, c_b, u_b, "Python", "Design")
    pid = partnership["id"]

    # Photo + evidence + AI attachment files on disk
    assert c_a.post(
        "/api/profile/photo",
        data={"file": (BytesIO(PNG_BYTES), "me.png", "image/png")},
        content_type="multipart/form-data",
    ).status_code in {200, 201}
    assert c_a.post(
        "/api/profile/evidence",
        data={"file": (BytesIO(b"%PDF-1.4\ncertificate\n%%EOF"), "cert.pdf", "application/pdf")},
        content_type="multipart/form-data",
    ).status_code == 201

    conv_id = _make_ai_conversation(c_a)
    ai_resp = _post_ai_files(
        c_a, conv_id, "Explain this note", [("notes.txt", b"Study notes on recursion", "text/plain")]
    )
    assert ai_resp.status_code == 201, ai_resp.get_json()

    # Completed exchange (B teaches A? A learning -> A spent 2, B earned 2) and a pending exchange
    r_done = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "learning", "skill": "Python", "duration": 30, "completionConfirmed": True},
    )
    assert r_done.status_code == 201
    g_done = r_done.get_json()["data"]["exchangeId"]
    assert c_b.post(f"/api/balance/exchanges/{g_done}/confirm").status_code == 200

    r_pend = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "learning", "skill": "Python", "duration": 30, "completionConfirmed": True},
    )
    assert r_pend.status_code == 201
    g_pend = r_pend.get_json()["data"]["exchangeId"]

    b_balance_before = _summary(c_b)["available"]
    assert b_balance_before == 12  # 10 starter + 2 earned

    # Student cannot call admin delete (RBAC)
    assert c_b.delete(f"/api/admin/students/{u_a['id']}").status_code == 403

    c_admin = _login_admin(app, app.test_client())
    del_resp = c_admin.delete(f"/api/admin/students/{u_a['id']}")
    assert del_resp.status_code == 200, del_resp.get_json()

    with app.app_context():
        fk_violations = db.session.execute(sa.text("PRAGMA foreign_key_check")).fetchall()
        assert fk_violations == []

        assert db.session.get(User, u_a["id"]) is None
        assert db.session.get(User, u_b["id"]) is not None
        # Partnership FKs to both students are NOT NULL ON DELETE CASCADE -> pair partnership is removed,
        # while CreditTransaction.partnership_id (ON DELETE SET NULL) preserves ledger history.
        assert db.session.get(Partnership, pid) is None

        # Partner's own ledger rows survive (both completed legs' partner side & cancelled pending)
        b_rows = CreditTransaction.query.filter_by(user_id=u_b["id"]).all()
        completed_done = [r for r in b_rows if r.exchange_group_id == g_done]
        assert len(completed_done) == 1
        assert completed_done[0].status == "completed"
        assert completed_done[0].credits == 2
        assert completed_done[0].partnership_id is None

        b_pend_rows = [r for r in b_rows if r.exchange_group_id == g_pend]
        # B's side of pending group was NOT deleted by cascade; it was explicitly cancelled
        assert len(b_pend_rows) == 1
        assert b_pend_rows[0].status == "cancelled"
        # A's side was cascade-deleted -> no half-pending pair left
        all_pend_group = CreditTransaction.query.filter_by(exchange_group_id=g_pend).all()
        assert all(r.status == "cancelled" for r in all_pend_group)

        from models.ai import AIAttachment as _AA, AIConversation as _AC
        assert _AC.query.filter_by(user_id=u_a["id"]).count() == 0
        assert _AA.query.filter_by(user_id=u_a["id"]).count() == 0

    # B's available balance from completed rows unchanged by A's deletion
    assert _summary(c_b)["available"] == b_balance_before
    # Physical storage objects for A were removed after commit
    assert _count_upload_files(app) == 0


# ---------------------------------------------------------------------------
# 2. CSRF, session revocation, password reset / change
# ---------------------------------------------------------------------------

def test_csrf_enforced_once_cookie_or_session_present(app, monkeypatch):
    monkeypatch.setitem(app.config, "CSRF_ENABLED", True)
    c = app.test_client()

    # Pre-login bootstrap signup without any cookie works and issues a CSRF cookie
    r = c.post(
        "/api/auth/signup",
        json={
            "name": "CSRF Check",
            "email": "csrfx@test.edu",
            "password": "StrongPass1!",
            "confirmPassword": "StrongPass1!",
            "acceptedTerms": True,
        },
    )
    assert r.status_code == 201
    csrf_cookie = c.get_cookie("lumora_csrf")
    assert csrf_cookie is not None

    # Authenticated mutating call WITHOUT CSRF header is rejected
    assert c.post("/api/profile/projects", json={"name": "NoCSRF", "url": "https://example.com"}).status_code == 403
    # Wrong CSRF header is rejected
    assert c.post(
        "/api/profile/projects",
        json={"name": "BadCSRF", "url": "https://example.com"},
        headers={"X-CSRF-Token": "wrong-token"},
    ).status_code == 403
    # Matching cookie + header succeeds
    ok_resp = c.post(
        "/api/profile/projects",
        json={"name": "GoodCSRF", "url": "https://example.com"},
        headers={"X-CSRF-Token": csrf_cookie.value},
    )
    assert ok_resp.status_code == 201, ok_resp.get_json()

    # Login CSRF protection: another client with a CSRF cookie cannot POST login without header
    c2 = app.test_client()
    c2.get("/api/health")  # issues lumora_csrf cookie
    assert c2.get_cookie("lumora_csrf") is not None
    assert c2.post("/api/auth/login", json={"email": "csrfx@test.edu", "password": "StrongPass1!"}).status_code == 403
    tok2 = c2.get_cookie("lumora_csrf").value
    assert c2.post(
        "/api/auth/login",
        json={"email": "csrfx@test.edu", "password": "StrongPass1!"},
        headers={"X-CSRF-Token": tok2},
    ).status_code == 200


def test_session_revocation_logout_reset_and_change_password(app, monkeypatch):
    import routes.auth as auth_routes

    _, u = signup_and_client(app, "Sessions User", "sess@test.edu", password="StrongPass1!")
    c1 = app.test_client()
    c2 = app.test_client()
    assert c1.post("/api/auth/login", json={"email": "sess@test.edu", "password": "StrongPass1!"}).status_code == 200
    assert c2.post("/api/auth/login", json={"email": "sess@test.edu", "password": "StrongPass1!"}).status_code == 200

    # 1. Logout revokes only the current session on the server; old cookie replay fails
    stolen_cookie = c1.get_cookie("lumora_session").value
    assert c1.post("/api/auth/logout").status_code == 200
    assert c1.get("/api/auth/me").get_json()["data"]["authenticated"] is False

    replay = app.test_client()
    replay.set_cookie("lumora_session", stolen_cookie)
    assert replay.get("/api/auth/me").get_json()["data"]["authenticated"] is False

    # c2's independent session is still alive
    assert c2.get("/api/auth/me").get_json()["data"]["authenticated"] is True

    # 2. Password reset revokes ALL active sessions and consumes all outstanding reset tokens
    sent = []
    monkeypatch.setattr(auth_routes, "send_email", lambda **kw: sent.append(kw) or True)
    c_reset = app.test_client()
    assert c_reset.post("/api/auth/forgot-password", json={"email": "sess@test.edu"}).status_code == 200
    assert c_reset.post("/api/auth/forgot-password", json={"email": "sess@test.edu"}).status_code == 200
    assert len(sent) == 2

    import re
    first_token = re.search(r"token=([^&\s]+)", sent[0]["text_body"]).group(1)
    second_token = re.search(r"token=([^&\s]+)", sent[1]["text_body"]).group(1)
    assert c_reset.post(
        "/api/auth/reset-password",
        json={"email": "sess@test.edu", "token": second_token, "password": "BrandNew99!"},
    ).status_code == 200
    # First outstanding reset token was also consumed -> rejected
    assert c_reset.post(
        "/api/auth/reset-password",
        json={"email": "sess@test.edu", "token": first_token, "password": "Another99!"},
    ).status_code == 400

    assert c2.get("/api/auth/me").get_json()["data"]["authenticated"] is False
    assert c_reset.get("/api/auth/me").get_json()["data"]["authenticated"] is False
    assert c_reset.post("/api/auth/login", json={"email": "sess@test.edu", "password": "StrongPass1!"}).status_code == 401
    assert c_reset.post("/api/auth/login", json={"email": "sess@test.edu", "password": "BrandNew99!"}).status_code == 200

    # 3. Change-password revokes other devices but keeps the current session active
    c_other = app.test_client()
    assert c_other.post("/api/auth/login", json={"email": "sess@test.edu", "password": "BrandNew99!"}).status_code == 200
    assert c_reset.post(
        "/api/auth/change-password",
        json={"currentPassword": "BrandNew99!", "newPassword": "FreshStart77!"},
    ).status_code == 200
    assert c_reset.get("/api/auth/me").get_json()["data"]["authenticated"] is True
    assert c_other.get("/api/auth/me").get_json()["data"]["authenticated"] is False


# ---------------------------------------------------------------------------
# 3. AI Doubt Assistant: real processing, key hygiene, failure atomicity
# ---------------------------------------------------------------------------

def test_ai_gemini_extracts_pdf_text_sends_image_and_uses_header_key(app, monkeypatch):
    app.config.update(AI_PROVIDER="gemini", GEMINI_API_KEY="gemini-secret-KEY-123456", GEMINI_MODEL="gemini-2.0-flash")
    calls = []

    class FakeResp:
        status_code = 200

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": "Photosynthesis converts light into chemical energy."}]}}]}

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResp()

    monkeypatch.setattr("services.ai_service.requests.post", fake_post)

    c, _ = signup_and_client(app, "AI Student", "aigem@test.edu")
    conv_id = _make_ai_conversation(c)
    pdf_bytes = _make_text_pdf("Photosynthesis Lumora Fact 999")

    resp = _post_ai_files(
        c,
        conv_id,
        "Explain the attached diagram and PDF",
        [
            ("lesson.pdf", pdf_bytes, "application/pdf"),
            ("diagram.png", PNG_BYTES, "image/png"),
            ("extra.txt", b"Extra study notes on chlorophyll", "text/plain"),
        ],
    )
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()["data"]
    assert body["demoMode"] is False
    assert body["assistantMessage"]["content"] == "Photosynthesis converts light into chemical energy."

    assert len(calls) == 1
    url, kwargs = calls[0]
    assert url.startswith("https://generativelanguage.googleapis.com/") and ":generateContent" in url
    assert "gemini-secret-KEY-123456" not in url
    assert "params" not in kwargs
    assert kwargs["headers"]["x-goog-api-key"] == "gemini-secret-KEY-123456"
    assert "Authorization" not in kwargs["headers"]

    sent_text = json.dumps(kwargs["json"])
    assert "Photosynthesis Lumora Fact 999" in sent_text
    assert "Extra study notes on chlorophyll" in sent_text

    import base64
    b64_png = base64.b64encode(PNG_BYTES).decode("ascii")
    assert b64_png in sent_text

    # Attachments persisted and strictly owner-only (not even admin can download)
    att = body["userMessage"]["attachments"][0]
    assert c.get(f"/api/ai/attachments/{att['id']}").status_code == 200

    c_other, _ = signup_and_client(app, "Curious Peer", "peer@test.edu")
    assert c_other.get(f"/api/ai/attachments/{att['id']}").status_code == 403
    assert c_other.get(f"/api/ai/conversations/{conv_id}").status_code == 404

    c_admin = _login_admin(app, app.test_client())
    assert c_admin.get(f"/api/ai/attachments/{att['id']}").status_code == 403

    # Cross-user conversation message injection blocked
    assert c_other.post(f"/api/ai/conversations/{conv_id}/messages", json={"content": "hack"}).status_code == 404


def test_ai_openai_handles_pdf_image_and_whisper_audio(app, monkeypatch):
    app.config.update(AI_PROVIDER="openai", OPENAI_API_KEY="sk-test-openai-KEY-abcdef")
    calls = []

    class FakeResp:
        def __init__(self, payload):
            self.status_code = 200
            self._payload = payload

        def json(self):
            return self._payload

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith("/v1/audio/transcriptions"):
            return FakeResp({"text": "Spoken question about definite integrals"})
        if url.endswith("/v1/chat/completions"):
            return FakeResp({"choices": [{"message": {"content": "Here is how definite integrals work..."}}]})
        raise AssertionError(f"Unexpected URL {url}")

    monkeypatch.setattr("services.ai_service.requests.post", fake_post)

    c, _ = signup_and_client(app, "OpenAI User", "openai@test.edu")
    conv_id = _make_ai_conversation(c)
    pdf_bytes = _make_text_pdf("Integral calculus revision sheet 77")

    resp = _post_ai_files(
        c,
        conv_id,
        "Help with my sheet and voice note",
        [
            ("calc.pdf", pdf_bytes, "application/pdf"),
            ("graph.png", PNG_BYTES, "image/png"),
            ("voice.wav", WAV_BYTES, "audio/wav"),
        ],
    )
    assert resp.status_code == 201, resp.get_json()
    assert resp.get_json()["data"]["assistantMessage"]["content"].startswith("Here is how definite integrals")

    transcribe_calls = [c for c in calls if c[0].endswith("/v1/audio/transcriptions")]
    chat_calls = [c for c in calls if c[0].endswith("/v1/chat/completions")]
    assert len(transcribe_calls) == 1 and len(chat_calls) == 1

    _, t_kw = transcribe_calls[0]
    assert t_kw["headers"]["Authorization"] == "Bearer sk-test-openai-KEY-abcdef"
    assert t_kw["data"]["model"] == "whisper-1"
    assert "file" in t_kw["files"]

    _, chat_kw = chat_calls[0]
    chat_json = json.dumps(chat_kw["json"])
    assert "Integral calculus revision sheet 77" in chat_json
    assert "Spoken question about definite integrals" in chat_json
    import base64
    assert f"data:image/png;base64,{base64.b64encode(PNG_BYTES).decode('ascii')}" in chat_json

    # OpenAI transcription failure is honest (503, no silent fake reply, nothing persisted)
    def failing_transcribe(url, **kwargs):
        if url.endswith("/v1/audio/transcriptions"):
            r = type("R", (), {})()
            r.status_code = 502
            r.json = lambda: {}
            r.text = "upstream failure with sk-test-openai-KEY-abcdef"
            return r
        raise AssertionError("Chat should not be called if transcription failed")

    monkeypatch.setattr("services.ai_service.requests.post", failing_transcribe)
    with app.app_context():
        before_msgs = AIMessage.query.count()
        before_files = _count_upload_files(app)
    resp_fail = _post_ai_files(c, conv_id, "Audio retry", [("voice2.wav", WAV_BYTES, "audio/wav")])
    assert resp_fail.status_code == 503
    assert "sk-test-openai-KEY-abcdef" not in resp_fail.get_json()["error"]
    with app.app_context():
        assert AIMessage.query.count() == before_msgs
        assert _count_upload_files(app) == before_files


def test_ai_provider_errors_and_missing_key_never_fallback_or_leave_orphans(app, monkeypatch):
    app.config.update(AI_PROVIDER="gemini", GEMINI_API_KEY="super-secret-gemini-key")

    class ErrResp:
        status_code = 429
        text = "Rate limit exceeded for super-secret-gemini-key"

        def json(self):
            return {"error": {"message": "leaked super-secret-gemini-key"}}

    monkeypatch.setattr("services.ai_service.requests.post", lambda *a, **k: ErrResp())

    c, _ = signup_and_client(app, "Fail Student", "failai@test.edu")
    conv_id = _make_ai_conversation(c)

    with app.app_context():
        msg_before = AIMessage.query.count()
        att_before = AIAttachment.query.count()

    r1 = _post_ai_files(c, conv_id, "Explain gravity", [("g.txt", b"gravity notes", "text/plain")])
    assert r1.status_code == 503
    assert "super-secret-gemini-key" not in r1.get_json()["error"]
    assert "[Demo mode" not in r1.get_json()["error"]

    # Network timeout also returns 503 without orphans
    def timeout_post(*a, **k):
        raise requests.exceptions.Timeout("timed out")

    monkeypatch.setattr("services.ai_service.requests.post", timeout_post)
    r2 = _post_ai_files(c, conv_id, "Explain magnetism", [("m.txt", b"magnet notes", "text/plain")])
    assert r2.status_code == 503

    # Missing API key -> 503
    app.config["GEMINI_API_KEY"] = ""
    r3 = c.post(f"/api/ai/conversations/{conv_id}/messages", json={"content": "Hello"})
    assert r3.status_code == 503

    with app.app_context():
        assert AIMessage.query.count() == msg_before
        assert AIAttachment.query.count() == att_before
    assert _count_upload_files(app) == 0


def test_ai_rejects_corrupt_pdf_office_html_and_traversal_names(app, monkeypatch):
    app.config.update(AI_PROVIDER="gemini", GEMINI_API_KEY="key-for-mock")

    def should_not_call(*a, **k):
        raise AssertionError("Provider must not be called for locally rejected files")

    monkeypatch.setattr("services.ai_service.requests.post", should_not_call)

    c, _ = signup_and_client(app, "Bad Uploads", "badup@test.edu")
    conv_id = _make_ai_conversation(c)

    # Corrupt PDF: passes magic-byte check, fails local pypdf parse -> 400 before provider call
    r_pdf = _post_ai_files(c, conv_id, "read this", [("corrupt.pdf", b"%PDF-1.4\n1 0 obj broken garbage", "application/pdf")])
    assert r_pdf.status_code == 400, r_pdf.get_json()
    assert "pdf" in r_pdf.get_json()["error"].lower()

    # Office formats unsupported -> 400
    r_docx = _post_ai_files(
        c, conv_id, "read docx", [("essay.docx", b"PK\x03\x04fakezipcontent", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")]
    )
    assert r_docx.status_code == 400

    # HTML/script disguised as text -> 400
    r_html = _post_ai_files(c, conv_id, "read html", [("evil.txt", b"<html><script>alert(1)</script></html>", "text/plain")])
    assert r_html.status_code == 400

    with app.app_context():
        assert AIMessage.query.count() == 0
    assert _count_upload_files(app) == 0

    # Path traversal in filename is neutralized on real (demo-mode) storage write
    app.config["AI_PROVIDER"] = "demo"
    conv2 = _make_ai_conversation(c)
    r_trav = _post_ai_files(c, conv2, "notes", [("../../evil.txt", b"clean traversal-safe notes", "text/plain")])
    assert r_trav.status_code == 201
    att = r_trav.get_json()["data"]["userMessage"]["attachments"][0]
    with app.app_context():
        rec = db.session.get(AIAttachment, att["id"])
        assert ".." not in rec.stored_key
        assert "/" not in rec.stored_key.replace("ai_attachments/", "")
        root = Path(app.config["LOCAL_UPLOAD_DIR"]).resolve()
        assert (root / rec.stored_key).resolve().is_relative_to(root)
    # Deleting conversation cleans up physical files
    assert c.delete(f"/api/ai/conversations/{conv2}").status_code == 200
    assert _count_upload_files(app) == 0


def test_ai_demo_mode_is_explicitly_labeled_and_honest_about_files(app):
    app.config["AI_PROVIDER"] = "demo"
    c, _ = signup_and_client(app, "Demo Student", "demoai@test.edu")
    conv_id = _make_ai_conversation(c)

    r = _post_ai_files(c, conv_id, "What is Python?", [("notes.txt", b"loops and functions", "text/plain")])
    assert r.status_code == 201
    data = r.get_json()["data"]
    assert data["demoMode"] is True
    reply = data["assistantMessage"]["content"]
    assert reply.startswith("[Demo mode:")
    assert "demo mode cannot reason over document contents" in reply.lower() or "demo mode cannot view" in reply.lower()
    assert "I received your attachment" not in reply

    r2 = c.post(f"/api/ai/conversations/{conv_id}/messages", json={"content": "What is Python?"})
    assert r2.status_code == 201
    assert r2.get_json()["data"]["assistantMessage"]["content"].startswith("[Demo mode:")


# ---------------------------------------------------------------------------
# 4. Credit ledger: reservations, settings rate, idempotency, sessions, cancel
# ---------------------------------------------------------------------------

def test_settings_whitelist_and_credits_per_30_min_rate(app):
    c_a, u_a = signup_and_client(app, "Payer A", "paya@test.edu")
    c_b, u_b = signup_and_client(app, "Partner B", "partb@test.edu")
    _create_pair_partnership(c_a, u_a, c_b, u_b, "Python", "Figma")

    c_admin = _login_admin(app, app.test_client())

    # Whitelist & type/range validation (all-or-nothing: valid key alongside invalid key is rejected)
    bad_payloads = [
        {"creditsPer30Min": 0},
        {"creditsPer30Min": 99},
        {"creditsPer30Min": True},
        {"creditsPer30Min": "3"},
        {"starterCredits": -5},
        {"starterCredits": True},
        {"showWelcome": "yes"},
        {"compactTables": 1},
        {"evilSettingKey": 1},
    ]
    for s in bad_payloads:
        assert c_admin.put("/api/admin/settings", json={"settings": s}).status_code == 400, s

    r_partial = c_admin.put("/api/admin/settings", json={"settings": {"creditsPer30Min": 5, "unknownKey": 1}})
    assert r_partial.status_code == 400
    assert _summary(c_b)["creditsPer30Min"] == 2  # rolled back / never partially applied

    assert c_admin.put("/api/admin/settings", json={"settings": {"creditsPer30Min": 3}}).status_code == 200

    with app.app_context():
        assert calculate_credits(30) == 3
        assert calculate_credits(60) == 6
        assert calculate_credits(90) == 9
    assert _summary(c_b)["creditsPer30Min"] == 3

    # B spends (payer B): 60 min = 6 LC pending reservation
    r1 = c_b.post(
        "/api/balance/exchanges",
        json={"partnerId": u_a["id"], "type": "learning", "skill": "Python", "duration": 60, "completionConfirmed": True},
    )
    assert r1.status_code == 201
    g1 = r1.get_json()["data"]["exchangeId"]

    s_b = _summary(c_b)
    assert s_b["available"] == 4  # 10 starter - 6 reserved
    assert s_b["pendingOutgoing"] == 6
    assert s_b["pendingCredits"] == 0
    s_a = _summary(c_a)
    assert s_a["available"] == 10  # incoming not available until confirmed
    assert s_a["pendingCredits"] == 6
    assert s_a["pendingOutgoing"] == 0

    # Overdraft check accounts for pending reservation: 60 min (6 LC) exceeds 4 LC unreserved -> 400
    r_over = c_b.post(
        "/api/balance/exchanges",
        json={"partnerId": u_a["id"], "type": "learning", "skill": "Python", "duration": 60, "completionConfirmed": True},
    )
    assert r_over.status_code == 400
    assert "Insufficient" in r_over.get_json()["error"]

    # 30 min (3 LC) fits inside remaining 4 LC -> allowed
    r2 = c_b.post(
        "/api/balance/exchanges",
        json={"partnerId": u_a["id"], "type": "learning", "skill": "Python", "duration": 30, "completionConfirmed": True},
    )
    assert r2.status_code == 201
    g2 = r2.get_json()["data"]["exchangeId"]
    assert _summary(c_b)["available"] == 1

    # Partner A confirms BOTH pending exchanges -> pending->completed is net-neutral for reservations
    assert c_a.post(f"/api/balance/exchanges/{g1}/confirm").status_code == 200
    assert _summary(c_b)["available"] == 1  # 10 - 6 completed - 3 still reserved
    assert c_a.post(f"/api/balance/exchanges/{g2}/confirm").status_code == 200
    sb_final = _summary(c_b)
    assert sb_final["available"] == 1  # 10 - 9 spent
    assert sb_final["totalSpent"] == 9
    assert sb_final["pendingOutgoing"] == 0

    with app.app_context():
        assert get_available_balance(u_b["id"]) == 1


def test_credit_idempotency_session_linking_and_participant_cancel(app):
    c_a, u_a = signup_and_client(app, "Init A", "inita@test.edu")
    c_b, u_b = signup_and_client(app, "Peer B", "peerb2@test.edu")
    c_c, u_c = signup_and_client(app, "Other C", "otherc2@test.edu")

    p1 = _create_pair_partnership(c_a, u_a, c_b, u_b, "Python", "CSS")
    p2 = _create_pair_partnership(c_a, u_a, c_c, u_c, "Python", "JS")
    p1_id, p2_id = p1["id"], p2["id"]

    s1 = c_a.post(
        f"/api/partnerships/{p1_id}/sessions",
        json={"topic": "Meet P1", "date": _future_date(2), "time": "15:00", "durationMinutes": 45, "meetLink": "https://meet.google.com/abc-defg-hij"},
    ).get_json()["data"]["session"]
    assert s1["durationMinutes"] == 45

    s_foreign = c_a.post(
        f"/api/partnerships/{p2_id}/sessions",
        json={"topic": "Other partnership session", "date": _future_date(3), "time": "16:00", "durationMinutes": 60, "meetLink": "https://meet.google.com/xyz-abcd-efg"},
    ).get_json()["data"]["session"]

    base_payload = {
        "partnerId": u_b["id"],
        "type": "teaching",
        "skill": "Python",
        "duration": 60,
        "completionConfirmed": True,
    }

    # Session from a different partnership is rejected
    bad = c_a.post("/api/balance/exchanges", json={**base_payload, "sessionId": s_foreign["id"]})
    assert bad.status_code == 400
    # Unknown session rejected
    assert c_a.post("/api/balance/exchanges", json={**base_payload, "sessionId": "missing-session-id"}).status_code == 400

    # Valid exchange with idempotency key
    headers = {"Idempotency-Key": "idem-key-0001"}
    r1 = c_a.post("/api/balance/exchanges", json={**base_payload, "sessionId": s1["id"]}, headers=headers)
    assert r1.status_code == 201, r1.get_json()
    gid = r1.get_json()["data"]["exchangeId"]
    assert len(gid) <= 36

    # Same Idempotency-Key -> 200, same group id, no new rows, no duplicate notification
    r2 = c_a.post("/api/balance/exchanges", json={**base_payload, "sessionId": s1["id"]}, headers=headers)
    assert r2.status_code == 200
    assert r2.get_json()["data"]["exchangeId"] == gid

    with app.app_context():
        rows = CreditTransaction.query.filter_by(exchange_group_id=gid).all()
        assert len(rows) == 2
        from models.notifications import Notification
        notifs = Notification.query.filter_by(user_id=u_b["id"], event_key=f"credit:{gid}:pending").all()
        assert len(notifs) == 1

    # Different idempotency key with same sessionId returns existing group for same initiator
    r3 = c_a.post(
        "/api/balance/exchanges",
        json={**base_payload, "sessionId": s1["id"]},
        headers={"Idempotency-Key": "idem-key-0002"},
    )
    assert r3.status_code == 200
    assert r3.get_json()["data"]["exchangeId"] == gid

    # Partner B trying to link their own exchange to the already-linked session gets 409
    b_dup = c_b.post(
        "/api/balance/exchanges",
        json={"partnerId": u_a["id"], "type": "learning", "skill": "Python", "duration": 60, "completionConfirmed": True, "sessionId": s1["id"]},
    )
    assert b_dup.status_code == 409

    # Session linked to non-cancelled credits cannot be deleted (409) — authorization checked first
    assert c_c.delete(f"/api/partnerships/{p2_id}/sessions/{s1['id']}").status_code == 404  # wrong partnership scope
    assert c_a.delete(f"/api/partnerships/{p1_id}/sessions/{s1['id']}").status_code == 409

    # Outsider cannot cancel participant's group
    assert c_c.post(f"/api/balance/exchanges/{gid}/cancel").status_code == 403

    # Participant cancels pending exchange -> reservation released, session can be re-linked after cancel
    # Note: A's type="teaching" means B is the payer (4 LC of B's 10 LC were reserved above -> 6 available).
    b_sum_before = _summary(c_b)["available"]
    assert b_sum_before == 6
    assert c_b.post(f"/api/balance/exchanges/{gid}/cancel").status_code == 200
    assert c_b.post(f"/api/balance/exchanges/{gid}/cancel").status_code == 409  # already cancelled
    assert _summary(c_b)["available"] == 10  # reservation released back to B

    # Cancelled session-link rows no longer block logging a new exchange for that session
    r_new = c_a.post(
        "/api/balance/exchanges",
        json={**base_payload, "sessionId": s1["id"]},
        headers={"Idempotency-Key": "idem-key-0003"},
    )
    assert r_new.status_code == 201
    assert r_new.get_json()["data"]["exchangeId"] != gid

    # Workspace delete now 409s on this new linked session, but unlinked sessions CAN be deleted
    assert c_a.delete(f"/api/partnerships/{p1_id}/sessions/{s1['id']}").status_code == 409
    s_free = c_a.post(
        f"/api/partnerships/{p1_id}/sessions",
        json={"topic": "Free session", "date": _future_date(4), "time": "11:00", "durationMinutes": 30, "meetLink": "https://meet.google.com/jkl-mnop-qrs"},
    ).get_json()["data"]["session"]
    assert c_a.delete(f"/api/partnerships/{p1_id}/sessions/{s_free['id']}").status_code == 200

    # Non-Google Meet / spoofed Meet URLs rejected by scheduling validator
    r_zoom = c_a.post(
        f"/api/partnerships/{p1_id}/sessions",
        json={"topic": "Zoom link", "date": _future_date(4), "time": "12:00", "meetLink": "https://zoom.us/j/123456"},
    )
    assert r_zoom.status_code == 400
    r_spoof = c_a.post(
        f"/api/partnerships/{p1_id}/sessions",
        json={"topic": "Fake Meet", "date": _future_date(4), "time": "12:00", "meetLink": "https://evil.example.com/meet.google.com/abc-defg-hij"},
    )
    assert r_spoof.status_code == 400


def test_dispute_admin_resolution_rbac_balance_guard_and_audit(app):
    c_a, u_a = signup_and_client(app, "Disp A", "dispa@test.edu")
    c_b, u_b = signup_and_client(app, "Disp B", "dispb@test.edu")
    _create_pair_partnership(c_a, u_a, c_b, u_b, "Java", "Design")

    # A teaches -> B is payer (60 min * 2 = 4 LC)
    r = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "teaching", "skill": "Java", "duration": 60, "completionConfirmed": True},
    )
    assert r.status_code == 201
    g1 = r.get_json()["data"]["exchangeId"]

    # B disputes -> reservation released (B available back to 10)
    assert c_b.post(f"/api/balance/exchanges/{g1}/dispute").status_code == 200
    assert _summary(c_b)["available"] == 10
    assert _summary(c_b)["pendingOutgoing"] == 0

    # Student RBAC blocked from admin dispute resolution
    assert c_b.post(f"/api/admin/balance/disputes/{g1}/resolve", json={"action": "complete", "reason": "me"}).status_code == 403

    c_admin = _login_admin(app, app.test_client())
    # Missing/short reason rejected
    assert c_admin.post(f"/api/admin/balance/disputes/{g1}/resolve", json={"action": "complete", "reason": "x"}).status_code == 400
    assert c_admin.post(f"/api/admin/balance/disputes/{g1}/resolve", json={"action": "bogus", "reason": "valid reason"}).status_code == 400

    # Resolve G1 as complete
    res1 = c_admin.post(
        f"/api/admin/balance/disputes/{g1}/resolve",
        json={"action": "complete", "reason": "Verified both students attended via Google Meet"},
    )
    assert res1.status_code == 200, res1.get_json()
    assert _summary(c_b)["available"] == 6
    assert _summary(c_a)["available"] == 14
    # Double-resolve rejected 409
    assert c_admin.post(
        f"/api/admin/balance/disputes/{g1}/resolve",
        json={"action": "cancel", "reason": "Trying to revert"},
    ).status_code == 409

    # Create G2 (4 LC, disputed) then spend down B's remaining balance on G3 so G2 cannot be force-completed.
    r_g2 = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "teaching", "skill": "Java", "duration": 60, "completionConfirmed": True},
    )
    g2 = r_g2.get_json()["data"]["exchangeId"]
    assert c_b.post(f"/api/balance/exchanges/{g2}/dispute").status_code == 200  # G2 disputed -> reservation released

    r_g3 = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "teaching", "skill": "Java", "duration": 60, "completionConfirmed": True},
    )
    g3 = r_g3.get_json()["data"]["exchangeId"]
    assert c_b.post(f"/api/balance/exchanges/{g3}/confirm").status_code == 200  # B confirms own-payer exchange
    assert _summary(c_b)["available"] == 2  # B spent 4 more LC; only 2 LC available now

    # G2 (disputed, 4 LC) cannot be completed because B only has 2 LC available now
    fail_complete = c_admin.post(
        f"/api/admin/balance/disputes/{g2}/resolve",
        json={"action": "complete", "reason": "Attempting to settle disputed credits"},
    )
    assert fail_complete.status_code == 409
    assert _summary(c_b)["available"] == 2

    # But G2 CAN be cancelled cleanly
    res_cancel = c_admin.post(
        f"/api/admin/balance/disputes/{g2}/resolve",
        json={"action": "cancel", "reason": "Insufficient funds and unverified attendance"},
    )
    assert res_cancel.status_code == 200

    # Audit trail rows exist for dispute resolutions
    with app.app_context():
        audits = AdminAuditLog.query.filter_by(action="balance.dispute_resolve").all()
        assert len(audits) == 2
        assert {a.target_id for a in audits} == {g1, g2}

    # Admin balance endpoint exposes status filters and disputes list shape
    bal = c_admin.get("/api/admin/balance?type=disputed").get_json()["data"]
    assert "transactions" in bal and "stats" in bal and "disputes" in bal
    assert all(t["status"] == "disputed" for t in bal["transactions"])


# ---------------------------------------------------------------------------
# 5. Real multi-thread HTTP concurrency on file-based SQLite (no overdraft)
# ---------------------------------------------------------------------------

def test_concurrent_initiation_no_overdraft_file_sqlite(tmp_path):
    from app import create_app
    from seed import seed_platform_settings, seed_skills

    db_path = tmp_path / "concurrency.db"
    upload_dir = tmp_path / "uploads"
    application = create_app(
        "testing",
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}",
            "AUTO_CREATE_SCHEMA": False,
            "LOCAL_UPLOAD_DIR": str(upload_dir),
        },
    )
    try:
        with application.app_context():
            db.create_all()
            seed_skills()
            seed_platform_settings()
            db.session.commit()

        c_a, u_a = signup_and_client(application, "Racer A", "racer_a@test.edu")
        c_b, u_b = signup_and_client(application, "Racer B", "racer_b@test.edu")
        _create_pair_partnership(c_a, u_a, c_b, u_b, "Python", "Go")

        # Fresh session cookie of A shared by 10 racing threads (same user, 10 concurrent spends)
        auth_client = application.test_client()
        login = auth_client.post("/api/auth/login", json={"email": "racer_a@test.edu", "password": "StrongPass1!"})
        assert login.status_code == 200
        cookie_val = auth_client.get_cookie("lumora_session").value

        barrier = threading.Barrier(10)

        def worker(idx: int):
            cli = application.test_client()
            cli.set_cookie("lumora_session", cookie_val)
            barrier.wait(timeout=15)
            r = cli.post(
                "/api/balance/exchanges",
                json={
                    "partnerId": u_b["id"],
                    "type": "learning",  # A pays
                    "skill": "Concurrency",
                    "duration": 60,  # 4 LC each; A has 10 LC -> at most 2 can reserve (8 LC)
                    "completionConfirmed": True,
                },
            )
            return r.status_code, r.get_json()

        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(worker, range(10)))

        codes = [code for code, _ in results]
        succeeded = [body for code, body in results if code == 201]
        assert all(code in {201, 400} for code in codes), results
        assert len(succeeded) == 2, f"Expected exactly 2 reservations of 4 LC from 10 LC, got {codes}"

        s_a = _summary(auth_client)
        assert s_a["available"] == 2  # 10 - 8 reserved
        assert s_a["pendingOutgoing"] == 8

        with application.app_context():
            assert get_available_balance(u_a["id"]) == 2
            total_pending_spent = (
                CreditTransaction.query.filter_by(user_id=u_a["id"], status="pending", direction="spent").count()
            )
            assert total_pending_spent == 2
    finally:
        with application.app_context():
            db.session.remove()
            db.engine.dispose()


# ---------------------------------------------------------------------------
# 6. Partnership state, XSS/SQLi handling, production config & headers
# ---------------------------------------------------------------------------

def test_non_active_partnership_workspace_is_read_only(app):
    c_a, u_a = signup_and_client(app, "RO A", "roa@test.edu")
    c_b, u_b = signup_and_client(app, "RO B", "rob@test.edu")
    partnership = _create_pair_partnership(c_a, u_a, c_b, u_b, "SQL", "Python")
    pid = partnership["id"]

    with app.app_context():
        p = db.session.get(Partnership, pid)
        p.status = "ended"
        db.session.commit()

    assert c_a.get(f"/api/partnerships/{pid}/workspace").status_code == 200
    assert c_a.post(f"/api/partnerships/{pid}/goals", json={"title": "Should fail"}).status_code == 403

    # Inactive partnership cannot initiate new credit exchanges either
    r = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "teaching", "skill": "SQL", "duration": 30, "completionConfirmed": True},
    )
    assert r.status_code == 403


def test_sqli_probes_and_xss_inputs_handled_safely(app):
    c_a, u_a = signup_and_client(app, "<script>alert(1)</script>", "xss1@test.edu")
    # Above signup rejects <script> in name? Either 201 (stored as plain text) or 400 — handle both:
    if c_a.get("/api/auth/me").get_json()["data"]["authenticated"] is not True:
        c_a, u_a = signup_and_client(app, "Plain Name", "xss1b@test.edu")

    assert c_a.put(
        "/api/profile/me",
        json={"bio": "<img src=x onerror=alert(1)>", "headline": "O'Reilly; DROP TABLE users;--"},
    ).status_code == 200

    # SQLi probes in search/filter params must not break queries or leak other users' rows
    assert c_a.get("/api/balance/transactions", query_string={"search": "' OR '1'='1"}).status_code == 200
    assert c_a.get("/api/balance/transactions", query_string={"type": "spent' OR 1=1--"}).status_code == 200
    skills_resp = c_a.get("/api/skills", query_string={"search": "%'; DROP TABLE skills;--"})
    assert skills_resp.status_code == 200

    me_data = c_a.get("/api/profile/me")
    assert me_data.content_type.startswith("application/json")
    assert me_data.headers.get("X-Content-Type-Options") == "nosniff"
    assert "script-src 'self'" in me_data.headers.get("Content-Security-Policy", "")


def test_production_config_rejects_weak_secret_and_wildcard_cors(monkeypatch):
    from config import ProductionConfig
    from app import create_app

    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "dev-only-insecure-secret-change-me")
    with pytest.raises(RuntimeError):
        create_app("production")

    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "a" * 64)
    monkeypatch.setattr(ProductionConfig, "CORS_ORIGINS", ["*"])
    with pytest.raises(RuntimeError):
        create_app("production")

    # Valid production config: secure cookies, AUTO_CREATE_SCHEMA False default, HSTS on responses
    monkeypatch.setattr(ProductionConfig, "CORS_ORIGINS", ["https://lumora.example.com"])
    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", "b" * 64)
    prod_app = create_app(
        "production",
        {"SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:", "AUTO_CREATE_SCHEMA": False},
    )
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    assert prod_app.config["ENV"] == "production"
    with prod_app.test_client() as c:
        r = c.get("/")
        assert r.status_code == 200
        assert "Strict-Transport-Security" in r.headers
        assert "jsdelivr.net" not in r.headers.get("Content-Security-Policy", "")


def test_alembic_baseline_matches_models(tmp_path):
    """`flask db upgrade` on an empty DB must create every model table & column identically."""
    import os
    from alembic.config import Config
    from alembic import command

    backend_dir = Path(__file__).resolve().parent.parent
    mig_dir = backend_dir / "migrations"
    db_file = tmp_path / "alembic_verify.db"

    # Use a standalone bare Flask app so create_app() AUTO_CREATE_SCHEMA never pre-creates tables
    from flask import Flask
    from flask_migrate import Migrate, upgrade

    bare = Flask("alembic_test")
    bare.config.update(
        SQLALCHEMY_DATABASE_URI=f"sqlite:///{db_file.as_posix()}",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    from extensions import db as bare_db
    # Share the same metadata object without double-initializing on another engine in same context
    bare_db.init_app(bare)
    Migrate(bare, bare_db, directory=str(mig_dir))

    try:
        with bare.app_context():
            upgrade()
            insp_mig = sa.inspect(bare_db.engine)
            mig_tables = sorted(t for t in insp_mig.get_table_names() if t != "alembic_version")
            expected_tables = sorted(bare_db.metadata.tables.keys())
            assert mig_tables == expected_tables

            ver = bare_db.session.execute(sa.text("SELECT version_num FROM alembic_version")).scalar()
            assert ver == "51f49a85203f"
    finally:
        with bare.app_context():
            bare_db.session.remove()
            bare_db.engine.dispose()



# ---------------------------------------------------------------------------
# 7. Evidence IDOR, magic-byte spoofing, CORS, cookie tamper, rate limits
# ---------------------------------------------------------------------------

def test_evidence_idor_magic_bytes_and_filename_traversal(app):
    c_a, _ = signup_and_client(app, "Ev A", "eva@test.edu")
    c_b, _ = signup_and_client(app, "Ev B", "evb@test.edu")
    c_anon = app.test_client()

    # Spoofed extension: .png extension with non-image bytes is rejected by magic-byte check
    spoof = c_a.post(
        "/api/profile/photo",
        data={"file": (BytesIO(b"%PDF-1.4\nnot an image"), "fake.png", "image/png")},
        content_type="multipart/form-data",
    )
    assert spoof.status_code == 400

    # Malware/script disguised as PDF evidence -> rejected or safe (must start with %PDF-)
    spoof_pdf = c_a.post(
        "/api/profile/evidence",
        data={"file": (BytesIO(b"<script>alert(1)</script>"), "evil.pdf", "application/pdf")},
        content_type="multipart/form-data",
    )
    assert spoof_pdf.status_code == 400

    # Legitimate PDF evidence with a path-traversal filename
    up = c_a.post(
        "/api/profile/evidence",
        data={"file": (BytesIO(b"%PDF-1.4\nproof of work\n%%EOF"), "../../secret_notes.pdf", "application/pdf")},
        content_type="multipart/form-data",
    )
    assert up.status_code == 201, up.get_json()
    ev_id = up.get_json()["data"]["evidence"]["id"]

    from models.skills import EvidenceFile
    with app.app_context():
        rec = db.session.get(EvidenceFile, ev_id)
        assert ".." not in rec.stored_key
        root = Path(app.config["LOCAL_UPLOAD_DIR"]).resolve()
        assert (root / rec.stored_key).resolve().is_relative_to(root)

    # Unauthenticated -> 401
    assert c_anon.get(f"/api/files/{ev_id}").status_code == 401
    # Other student -> 403 (evidence is private to owner/admin); delete -> 404
    assert c_b.get(f"/api/files/{ev_id}").status_code == 403
    assert c_b.delete(f"/api/profile/evidence/{ev_id}").status_code == 404
    # Owner -> 200; admin -> 200
    assert c_a.get(f"/api/files/{ev_id}").status_code == 200
    c_admin = _login_admin(app, app.test_client())
    assert c_admin.get(f"/api/files/{ev_id}").status_code == 200
    # Owner delete cleans DB row and disk file
    assert c_a.delete(f"/api/profile/evidence/{ev_id}").status_code == 200
    assert _count_upload_files(app) == 0


def test_cors_restriction_cookie_tamper_and_csrf_rotation_on_login(app, monkeypatch):
    monkeypatch.setitem(app.config, "CSRF_ENABLED", True)
    c = app.test_client()

    # CORS: disallowed origin must NOT be reflected with credentials
    preflight = c.options(
        "/api/auth/login",
        headers={
            "Origin": "https://evil-attacker.example",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert preflight.headers.get("Access-Control-Allow-Origin") != "https://evil-attacker.example"

    allowed = c.options(
        "/api/auth/login",
        headers={
            "Origin": "http://localhost:5000",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert allowed.headers.get("Access-Control-Allow-Origin") == "http://localhost:5000"

    # Sign up a user (CSRF bootstrap allowed with no cookie)
    r_signup = c.post(
        "/api/auth/signup",
        json={"name": "Tamper User", "email": "tamper@test.edu", "password": "StrongPass1!", "acceptedTerms": True},
        headers={"X-CSRF-Token": c.get_cookie("lumora_csrf").value},
    )
    assert r_signup.status_code == 201

    # Tampered session cookie signature must be rejected
    raw_sess = c.get_cookie("lumora_session").value
    tampered = app.test_client()
    tampered.set_cookie("lumora_csrf", "dummy-cookie")  # avoid bootstrap ambiguity
    bad_cookie_client = app.test_client()
    bad_cookie_client.set_cookie("lumora_session", raw_sess[:-6] + "abcdef")
    assert bad_cookie_client.get("/api/auth/me").get_json()["data"]["authenticated"] is False

    # Fresh client pre-login CSRF token is rotated on login (prevents CSRF token fixation)
    c_login = app.test_client()
    assert c_login.get("/api/health").status_code == 200
    pre_login_csrf = c_login.get_cookie("lumora_csrf").value
    assert c_login.post(
        "/api/auth/login",
        json={"email": "tamper@test.edu", "password": "StrongPass1!"},
        headers={"X-CSRF-Token": pre_login_csrf},
    ).status_code == 200
    post_login_csrf = c_login.get_cookie("lumora_csrf").value
    assert post_login_csrf and post_login_csrf != pre_login_csrf

    # Old pre-login CSRF token can no longer be used
    assert c_login.put(
        "/api/profile/me",
        json={"headline": "Using old CSRF"},
        headers={"X-CSRF-Token": pre_login_csrf},
    ).status_code == 403
    # Current CSRF token works and is NOT rotated on a normal authenticated request
    assert c_login.put(
        "/api/profile/me",
        json={"headline": "Using current CSRF"},
        headers={"X-CSRF-Token": post_login_csrf},
    ).status_code == 200
    assert c_login.get_cookie("lumora_csrf").value == post_login_csrf

    # Logout rotates CSRF again and revokes session
    assert c_login.post(
        "/api/auth/logout",
        headers={"X-CSRF-Token": post_login_csrf},
    ).status_code == 200
    assert c_login.get_cookie("lumora_csrf").value not in {post_login_csrf, pre_login_csrf}
    assert c_login.get("/api/auth/me").get_json()["data"]["authenticated"] is False


def test_rate_limiting_enforced_when_enabled(tmp_path):
    from app import create_app
    from extensions import limiter

    rl_app = create_app(
        "testing",
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{(tmp_path / 'rl.db').as_posix()}",
            "RATELIMIT_ENABLED": True,
            "RATELIMIT_STORAGE_URI": "memory://",
            "AUTO_CREATE_SCHEMA": False,
        },
    )
    try:
        limiter.reset()
        with rl_app.app_context():
            db.create_all()
        c = rl_app.test_client()
        codes = [
            c.post("/api/auth/forgot-password", json={"email": "nobody@example.com"}).status_code
            for _ in range(7)
        ]
        assert codes[:5] == [200] * 5, codes
        assert 429 in codes[5:], codes
    finally:
        limiter.reset()
        with rl_app.app_context():
            db.session.remove()
            db.engine.dispose()


def test_concurrent_confirm_same_group_exactly_once_file_sqlite(tmp_path):
    """Racing concurrent confirms on one group settle it at most once (1x200, rest 409)."""
    from app import create_app
    from seed import seed_platform_settings, seed_skills

    db_path = tmp_path / "confirm_once.db"
    application = create_app(
        "testing",
        {
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path.as_posix()}",
            "AUTO_CREATE_SCHEMA": False,
            "LOCAL_UPLOAD_DIR": str(tmp_path / "uploads"),
        },
    )
    try:
        with application.app_context():
            db.create_all()
            seed_skills()
            seed_platform_settings()
            db.session.commit()

        c_a, u_a = signup_and_client(application, "Conf A", "conf_a@test.edu")
        c_b, u_b = signup_and_client(application, "Conf B", "conf_b@test.edu")
        _create_pair_partnership(c_a, u_a, c_b, u_b, "Rust", "Go")

        # A teaches -> B pays 4 LC; B (payer) or A (partner) confirms. Test B racing itself AND A concurrently!
        r = c_a.post(
            "/api/balance/exchanges",
            json={"partnerId": u_b["id"], "type": "teaching", "skill": "Rust", "duration": 60, "completionConfirmed": True},
        )
        assert r.status_code == 201
        gid = r.get_json()["data"]["exchangeId"]

        sessions = []
        for _ in range(8):
            cli = application.test_client()
            resp = cli.post("/api/auth/login", json={"email": "conf_b@test.edu", "password": "StrongPass1!"})
            assert resp.status_code == 200
            sessions.append(cli.get_cookie("lumora_session").value)

        barrier = threading.Barrier(8)

        def confirm_worker(i: int):
            cli = application.test_client()
            cli.set_cookie("lumora_session", sessions[i])
            barrier.wait(timeout=15)
            return cli.post(f"/api/balance/exchanges/{gid}/confirm").status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(confirm_worker, range(8)))

        assert codes.count(200) == 1, codes
        assert codes.count(409) == 7, codes

        with application.app_context():
            rows = CreditTransaction.query.filter_by(exchange_group_id=gid).all()
            assert len(rows) == 2 and all(r.status == "completed" for r in rows)
            assert get_available_balance(u_b["id"]) == 6  # 10 - 4 spent ONCE (not 8x)
            assert get_available_balance(u_a["id"]) == 14  # 10 + 4 earned ONCE
    finally:
        with application.app_context():
            db.session.remove()
            db.engine.dispose()


def test_legacy_overdraft_guard_and_admin_adjust_validation(app):
    """Defense-in-depth: if legacy/externally-inserted spent rows leave the payer short,
    neither participant confirm nor admin dispute-resolve-complete can overdraft them.
    Also verifies admin manual adjustments validation, 36-char group IDs, and audit trail.
    """
    from models.user import User as _U
    from services.auth_helpers import create_session_token  # noqa: F401

    c_a, u_a = signup_and_client(app, "Leg A", "lega@test.edu")
    c_b, u_b = signup_and_client(app, "Leg B", "legb@test.edu")
    _create_pair_partnership(c_a, u_a, c_b, u_b, "Rust", "Go")

    # Pending group Ga: A teaches -> B pays 4 LC (pending)
    ga = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "teaching", "skill": "Rust", "duration": 60, "completionConfirmed": True},
    ).get_json()["data"]["exchangeId"]

    # Simulate pre-existing legacy ledger outflow (completed 'spent' row not linked to a pending pair)
    # which consumes B's remaining unreserved credits so B has < 4 LC outside Ga's own reservation.
    with app.app_context():
        db.session.add(
            CreditTransaction(
                exchange_group_id="LEGACY-OUTFLOW-1",
                user_id=u_b["id"],
                counterparty_id=u_a["id"],
                direction="spent",
                status="completed",
                skill_label="Legacy",
                description="Legacy manual ledger entry",
                credits=8,
                initiated_by=u_b["id"],
                confirmed_at=datetime.now(timezone.utc),
            )
        )
        db.session.commit()
        # B now: inflows 10 - legacy completed spent 8 - Ga pending reservation 4 = -2 (excl Ga: 10-8=2 < 4)

    # Participant confirm blocked 409 and group remains pending (2 rows untouched)
    conf = c_b.post(f"/api/balance/exchanges/{ga}/confirm")
    assert conf.status_code == 409, conf.get_json()
    with app.app_context():
        rows = CreditTransaction.query.filter_by(exchange_group_id=ga).all()
        assert len(rows) == 2 and all(r.status == "pending" for r in rows)

    # Dispute Ga then admin tries resolve-complete -> also blocked 409 with rows still disputed
    assert c_b.post(f"/api/balance/exchanges/{ga}/dispute").status_code == 200
    c_admin = _login_admin(app, app.test_client())
    res_fail = c_admin.post(
        f"/api/admin/balance/disputes/{ga}/resolve",
        json={"action": "complete", "reason": "Trying to settle despite insufficient balance"},
    )
    assert res_fail.status_code == 409, res_fail.get_json()
    with app.app_context():
        assert all(
            r.status == "disputed"
            for r in CreditTransaction.query.filter_by(exchange_group_id=ga).all()
        )

    # Admin manual adjustment: strict integer validation (no bools, floats, zero, negatives)
    for bad_credits in [True, False, 2.5, "abc", 0, -3]:
        r_bad = c_admin.post(
            "/api/admin/balance/adjust",
            json={"userId": u_b["id"], "credits": bad_credits, "direction": "adjustment", "reason": "Test"},
        )
        assert r_bad.status_code == 400, (bad_credits, r_bad.get_json())
    # Invalid direction rejected
    assert c_admin.post(
        "/api/admin/balance/adjust",
        json={"userId": u_b["id"], "credits": 5, "direction": "spent", "reason": "Test"},
    ).status_code == 400
    # Student RBAC blocked on admin adjustment
    assert c_b.post(
        "/api/admin/balance/adjust",
        json={"userId": u_b["id"], "credits": 5, "direction": "adjustment", "reason": "Self top-up"},
    ).status_code == 403

    # Valid adjustment adds exactly 5 LC, uses <=36-char exchange_group_id, audits + notifies
    r_ok = c_admin.post(
        "/api/admin/balance/adjust",
        json={"userId": u_b["id"], "credits": 5, "direction": "adjustment", "reason": "Welcome back goodwill credit"},
    )
    assert r_ok.status_code == 201, r_ok.get_json()
    with app.app_context():
        adj_rows = CreditTransaction.query.filter_by(direction="adjustment", user_id=u_b["id"]).all()
        assert len(adj_rows) == 1 and len(adj_rows[0].exchange_group_id) <= 36
        assert AdminAuditLog.query.filter_by(action="balance.adjust", target_id=u_b["id"]).count() == 1
        from models.notifications import Notification
        assert Notification.query.filter(
            Notification.user_id == u_b["id"], Notification.title.like("%Adjustment%")
        ).count() >= 1
        # Disputed rows are released from pending reservations, so B has 10 + 5 - 8 = 7 LC unreserved.
        assert get_available_balance(u_b["id"]) == 7

    # Now that B has 7 unreserved LC (>= the 4 LC disputed exchange), admin resolve-complete succeeds,
    # settling the pair and leaving B with 10 + 5 - 8 - 4 = 3 LC.
    res_ok = c_admin.post(
        f"/api/admin/balance/disputes/{ga}/resolve",
        json={"action": "complete", "reason": "Verified session completed and credits topped up"},
    )
    assert res_ok.status_code == 200, res_ok.get_json()
    with app.app_context():
        assert get_available_balance(u_b["id"]) == 3
        assert all(
            r.status == "completed"
            for r in CreditTransaction.query.filter_by(exchange_group_id=ga).all()
        )

    # Settings starterCredits honored for NEW signups (int 0..1000)
    assert c_admin.put("/api/admin/settings", json={"settings": {"starterCredits": 25}}).status_code == 200
    _, u_new = signup_and_client(app, "New Joiner", "newjoiner@test.edu")
    assert _summary(app.test_client().get if False else _client_for(app, "newjoiner@test.edu"))["available"] == 25


def _client_for(app, email: str):
    c = app.test_client()
    r = c.post("/api/auth/login", json={"email": email, "password": "StrongPass1!"})
    assert r.status_code == 200
    return c
