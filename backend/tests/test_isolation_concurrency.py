"""Multi-user isolation, multi-partnership separation, persistence, and concurrency tests."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from app import create_app
from extensions import db
from models.balance import CreditTransaction
from models.matching import MatchRequest, Partnership
from tests.conftest import signup_and_client


def _future_date(days: int = 5) -> str:
    return (datetime.now(timezone.utc) + timedelta(days=days)).strftime("%Y-%m-%d")


def _create_pair_partnership(client_a, user_a, client_b, user_b, offered: str, requested: str):
    req = client_a.post(
        "/api/matches/requests",
        json={
            "receiverId": user_b["id"],
            "offeredSkill": offered,
            "requestedSkill": requested,
            "requestedLevel": "Intermediate",
        },
    )
    assert req.status_code == 201, req.get_json()
    req_id = req.get_json()["data"]["request"]["id"]
    acc = client_b.post(f"/api/matches/requests/{req_id}/accept")
    assert acc.status_code == 200, acc.get_json()
    return acc.get_json()["data"]["partnership"]


def test_student_in_two_partnerships_has_isolated_workspaces_and_agreements(app):
    """Student A participates in BOTH A<->B (P1) and A<->C (P2); D is unrelated."""
    c_a, u_a = signup_and_client(app, "Student A", "pa@test.edu")
    c_b, u_b = signup_and_client(app, "Student B", "pb@test.edu")
    c_c, u_c = signup_and_client(app, "Student C", "pc@test.edu")
    c_d, _ = signup_and_client(app, "Student D", "pd@test.edu")

    p1 = _create_pair_partnership(c_a, u_a, c_b, u_b, "Python", "UI / UX Design")
    p2 = _create_pair_partnership(c_a, u_a, c_c, u_c, "JavaScript", "Figma")
    p1_id, p2_id = p1["id"], p2["id"]
    assert p1_id != p2_id

    # A sees both partnerships; B sees only P1; C sees only P2; D sees none
    assert {p["id"] for p in c_a.get("/api/partnerships").get_json()["data"]["partnerships"]} == {p1_id, p2_id}
    assert {p["id"] for p in c_b.get("/api/partnerships").get_json()["data"]["partnerships"]} == {p1_id}
    assert {p["id"] for p in c_c.get("/api/partnerships").get_json()["data"]["partnerships"]} == {p2_id}
    assert c_d.get("/api/partnerships").get_json()["data"]["partnerships"] == []

    # Populate distinct data in P1 (A<->B)
    g1 = c_b.post(f"/api/partnerships/{p1_id}/goals", json={"title": "P1 Secret Goal"}).get_json()["data"]["goal"]
    t1 = c_b.post(f"/api/partnerships/{p1_id}/tasks", json={"title": "P1 Task"}).get_json()["data"]["task"]
    s1 = c_b.post(
        f"/api/partnerships/{p1_id}/sessions",
        json={
            "topic": "P1 Meet Session",
            "date": _future_date(3),
            "time": "17:00",
            "durationMinutes": 60,
            "meetLink": "https://meet.google.com/aaa-bbbb-ccc",
        },
    ).get_json()["data"]["session"]
    r1 = c_b.post(
        f"/api/partnerships/{p1_id}/resources",
        json={"title": "P1 Guide", "link": "https://example.com/p1"},
    ).get_json()["data"]["resource"]
    j1 = c_b.post(
        f"/api/partnerships/{p1_id}/journal",
        json={"title": "P1 Journal", "content": "Private reflection between A and B."},
    ).get_json()["data"]["entry"]

    # Populate distinct data in P2 (A<->C)
    g2 = c_c.post(f"/api/partnerships/{p2_id}/goals", json={"title": "P2 Secret Goal"}).get_json()["data"]["goal"]
    assert g1["id"] != g2["id"]

    # B can ONLY see P1 items; C can ONLY see P2 items
    ws_b = c_b.get(f"/api/partnerships/{p1_id}/workspace").get_json()["data"]
    assert [g["title"] for g in ws_b["goals"]] == ["P1 Secret Goal"]
    ws_c = c_c.get(f"/api/partnerships/{p2_id}/workspace").get_json()["data"]
    assert [g["title"] for g in ws_c["goals"]] == ["P2 Secret Goal"]

    # Strict cross-partnership read & write blocks
    assert c_b.get(f"/api/partnerships/{p2_id}/workspace").status_code == 403
    assert c_c.get(f"/api/partnerships/{p1_id}/workspace").status_code == 403
    assert c_d.get(f"/api/partnerships/{p1_id}/workspace").status_code == 403
    assert c_d.get(f"/api/partnerships/{p2_id}/workspace").status_code == 403

    # Cross-partnership ID tampering: C tries to delete P1's objects via P2 URL
    assert c_c.delete(f"/api/partnerships/{p2_id}/goals/{g1['id']}").status_code == 404
    assert c_c.delete(f"/api/partnerships/{p2_id}/tasks/{t1['id']}").status_code == 404
    assert c_c.delete(f"/api/partnerships/{p2_id}/sessions/{s1['id']}").status_code == 404
    assert c_c.delete(f"/api/partnerships/{p2_id}/resources/{r1['id']}").status_code == 404
    assert c_c.delete(f"/api/partnerships/{p2_id}/journal/{j1['id']}").status_code == 404

    # Agreement isolation between P1 and P2
    ag_payload = {
        "learningGoals": "Goal for P1",
        "duration": "4 weeks",
        "sessionsPerWeek": 2,
        "sessionLength": "60 minutes",
        "rules": ["r1", "r2", "r3", "r4", "r5"],
    }
    ag1_id = c_b.post(f"/api/partnerships/{p1_id}/agreements", json=ag_payload).get_json()["data"]["agreement"]["id"]
    assert c_c.get(f"/api/agreements/{ag1_id}").status_code == 403
    assert c_d.get(f"/api/agreements/{ag1_id}").status_code == 403
    assert c_c.post(f"/api/agreements/{ag1_id}/confirm").status_code == 403
    assert c_a.get(f"/api/agreements/{ag1_id}").status_code == 200

    # A can confirm P1 without affecting P2
    assert c_a.post(f"/api/agreements/{ag1_id}/confirm").status_code == 200
    assert c_b.get(f"/api/agreements/{ag1_id}").status_code == 200


def test_duplicate_requests_partnerships_and_credit_guards(app):
    c_a, u_a = signup_and_client(app, "Dup A", "dupa@test.edu")
    c_b, u_b = signup_and_client(app, "Dup B", "dupb@test.edu")

    # Self request blocked
    assert c_a.post(
        "/api/matches/requests",
        json={"receiverId": u_a["id"], "offeredSkill": "Python", "requestedSkill": "Python"},
    ).status_code == 400

    # First pending request succeeds
    r1 = c_a.post(
        "/api/matches/requests",
        json={"receiverId": u_b["id"], "offeredSkill": "Python", "requestedSkill": "Figma"},
    )
    assert r1.status_code == 201
    req_id = r1.get_json()["data"]["request"]["id"]

    # Duplicate request in SAME direction blocked
    assert c_a.post(
        "/api/matches/requests",
        json={"receiverId": u_b["id"], "offeredSkill": "Python", "requestedSkill": "Figma"},
    ).status_code == 409

    # Duplicate request in REVERSE direction blocked
    assert c_b.post(
        "/api/matches/requests",
        json={"receiverId": u_a["id"], "offeredSkill": "Figma", "requestedSkill": "Python"},
    ).status_code == 409

    # Accept creates partnership; duplicate accept or new request blocked
    assert c_b.post(f"/api/matches/requests/{req_id}/accept").status_code == 200
    assert c_b.post(f"/api/matches/requests/{req_id}/accept").status_code == 409
    assert c_a.post(
        "/api/matches/requests",
        json={"receiverId": u_b["id"], "offeredSkill": "Python", "requestedSkill": "Figma"},
    ).status_code == 409

    # Credit exchange: cannot double-confirm
    ex = c_a.post(
        "/api/balance/exchanges",
        json={"partnerId": u_b["id"], "type": "teaching", "skill": "Python", "duration": 30, "completionConfirmed": True},
    )
    assert ex.status_code == 201
    group_id = ex.get_json()["data"]["exchangeId"]
    assert c_b.post(f"/api/balance/exchanges/{group_id}/confirm").status_code == 200
    assert c_b.post(f"/api/balance/exchanges/{group_id}/confirm").status_code == 409
    assert c_b.post(f"/api/balance/exchanges/{group_id}/dispute").status_code == 409

    # Only 2 settled rows exist for this exchange group (double-entry invariant)
    with app.app_context():
        rows = CreditTransaction.query.filter_by(exchange_group_id=group_id).all()
        assert len(rows) == 2
        assert {r.direction for r in rows} == {"earned", "spent"}
        assert all(r.status == "completed" for r in rows)


def test_persistence_across_app_restart(tmp_path):
    """Data written before restart must still exist when a fresh Flask app instance starts."""
    db_file = tmp_path / "persist_test.db"
    db_uri = f"sqlite:///{db_file.as_posix()}"

    app1 = create_app(
        "testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": db_uri,
            "LOCAL_UPLOAD_DIR": str(tmp_path / "uploads"),
        },
    )
    with app1.app_context():
        db.create_all()
        c_a, u_a = signup_and_client(app1, "Persist A", "pa1@test.edu")
        c_b, u_b = signup_and_client(app1, "Persist B", "pb1@test.edu")
        p = _create_pair_partnership(c_a, u_a, c_b, u_b, "Python", "CSS")
        p_id = p["id"]
        c_a.post(f"/api/partnerships/{p_id}/goals", json={"title": "Survive Restart Goal"})
        db.session.remove()
        db.engine.dispose()

    # Simulate complete backend restart with a brand-new app instance
    app2 = create_app(
        "testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": db_uri,
            "LOCAL_UPLOAD_DIR": str(tmp_path / "uploads"),
        },
    )
    with app2.app_context():
        c_check = app2.test_client()
        login = c_check.post("/api/auth/login", json={"email": "pa1@test.edu", "password": "StrongPass1!"})
        assert login.status_code == 200
        ws = c_check.get(f"/api/partnerships/{p_id}/workspace")
        assert ws.status_code == 200
        assert [g["title"] for g in ws.get_json()["data"]["goals"]] == ["Survive Restart Goal"]
        assert Partnership.query.count() == 1
        assert MatchRequest.query.count() == 1
        db.session.remove()
        db.engine.dispose()


def test_concurrent_credit_confirm_only_settles_once(tmp_path):
    """Two simultaneous confirm requests on the same exchange must settle only once."""
    db_file = tmp_path / "concurrency_test.db"
    db_uri = f"sqlite:///{db_file.as_posix()}"

    app = create_app(
        "testing",
        config_overrides={
            "SQLALCHEMY_DATABASE_URI": db_uri,
            "LOCAL_UPLOAD_DIR": str(tmp_path / "uploads"),
            "SQLALCHEMY_ENGINE_OPTIONS": {"connect_args": {"check_same_thread": False, "timeout": 15}},
        },
    )

    with app.app_context():
        db.create_all()
        c_a, u_a = signup_and_client(app, "Conc A", "ca@test.edu")
        c_b, u_b = signup_and_client(app, "Conc B", "cb@test.edu")
        _create_pair_partnership(c_a, u_a, c_b, u_b, "Python", "Figma")
        ex = c_a.post(
            "/api/balance/exchanges",
            json={"partnerId": u_b["id"], "type": "teaching", "skill": "Python", "duration": 60, "completionConfirmed": True},
        )
        assert ex.status_code == 201
        group_id = ex.get_json()["data"]["exchangeId"]
        db.session.remove()

    def confirm_attempt(_idx: int) -> int:
        with app.app_context():
            c = app.test_client()
            c.post("/api/auth/login", json={"email": "cb@test.edu", "password": "StrongPass1!"})
            resp = c.post(f"/api/balance/exchanges/{group_id}/confirm")
            db.session.remove()
            return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = sorted(pool.map(confirm_attempt, [1, 2]))

    # Exactly one request may succeed (200); the racing duplicate must fail (409)
    assert statuses == [200, 409], f"Unexpected concurrent confirm statuses: {statuses}"

    with app.app_context():
        c_a_check = app.test_client()
        c_a_check.post("/api/auth/login", json={"email": "ca@test.edu", "password": "StrongPass1!"})
        assert c_a_check.get("/api/balance/summary").get_json()["data"]["summary"]["available"] == 14
        db.session.remove()
        db.engine.dispose()


def test_admin_list_pagination(app):
    """Admin list endpoints support backward-compatible ?page=&perPage= pagination."""
    for idx in range(5):
        signup_and_client(app, f"Page Student {idx}", f"ps{idx}@test.edu")

    admin_c = app.test_client()
    assert admin_c.post("/api/auth/login", json={"email": "admin@lumora.demo", "password": "ChangeMe123!"}).status_code == 200

    p1 = admin_c.get("/api/admin/students?page=1&perPage=2").get_json()["data"]
    assert len(p1["students"]) == 2
    assert p1["page"] == 1
    assert p1["perPage"] == 2
    assert p1["totalFiltered"] == 5

    p3 = admin_c.get("/api/admin/students?page=3&perPage=2").get_json()["data"]
    assert len(p3["students"]) == 1

    # Invalid pagination parameters fall back gracefully instead of 500
    bad = admin_c.get("/api/admin/students?page=abc&perPage=-5")
    assert bad.status_code == 200
    assert len(bad.get_json()["data"]["students"]) == 1


def test_security_headers_present(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    csp = res.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "connect-src 'self'" in csp


