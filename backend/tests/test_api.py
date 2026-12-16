"""HTTP API: authentication, CSRF, RBAC, data minimisation, validation, ingest keys, persistence."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.jobs.runner import InlineJobRunner, set_runner
from app.storage.backend import set_storage

H = {"X-Requested-With": "queen-wash"}


def _fresh_app():
    db_file = get_settings().data_dir / "queen_wash.db"
    for suffix in ("", "-wal", "-shm"):
        p = db_file.with_name(db_file.name + suffix)
        if p.exists():
            p.unlink()
    set_storage(None)
    set_runner(InlineJobRunner())
    from app.main import app

    return app


@pytest.fixture()
def client():
    with TestClient(_fresh_app()) as c:
        yield c


def login(c: TestClient, who: str) -> None:
    pw = {"owner": "Owner@2026", "counter": "Counter@2026", "bay": "Bay@2026"}[who]
    r = c.post("/api/v1/auth/login", json={"login": f"{who}@queenwash.local", "password": pw})
    assert r.status_code == 200, r.text


def test_requires_login(client):
    r = client.get("/api/v1/visits/board")
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")


def test_wrong_password_is_generic(client):
    r = client.post("/api/v1/auth/login", json={"login": "owner@queenwash.local", "password": "nope"})
    r2 = client.post("/api/v1/auth/login", json={"login": "nobody@x.y", "password": "nope"})
    assert r.status_code == r2.status_code == 401
    assert r.json()["title"] == r2.json()["title"]


def test_lockout_after_repeated_failures(client):
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"login": "counter@queenwash.local", "password": "bad"})
    r = client.post("/api/v1/auth/login", json={"login": "counter@queenwash.local", "password": "Counter@2026"})
    assert r.status_code == 401 and "locked" in r.json()["title"].lower()


def test_session_cookie_flags(client):
    r = client.post("/api/v1/auth/login", json={"login": "owner@queenwash.local", "password": "Owner@2026"})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_csrf_header_required_for_cookie_writes(client):
    login(client, "counter")
    assert client.post("/api/v1/visits", json={"plate": "KL07AB1234", "vehicle_type": "CAR"}).status_code == 403
    assert client.post("/api/v1/visits", json={"plate": "KL07AB1234", "vehicle_type": "CAR"}, headers=H).status_code == 201


def test_logout_revokes_session(client):
    login(client, "counter")
    token = client.cookies.get("qw_session")
    client.post("/api/v1/auth/logout", headers=H)
    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


def test_role_permissions(client):
    login(client, "bay")
    assert client.get("/api/v1/visits/board").status_code == 200
    assert client.get("/api/v1/bills").status_code == 403
    assert client.get("/api/v1/customers").status_code == 403
    assert client.get("/api/v1/analytics/kpis").status_code == 403
    assert client.put("/api/v1/settings", json={"values": {}}, headers=H).status_code == 403
    assert client.get("/api/v1/users").status_code == 403
    login(client, "counter")
    assert client.get("/api/v1/bills").status_code == 200
    assert client.get("/api/v1/audit").status_code == 403
    assert client.post("/api/v1/sources", json={"code": "X", "name": "x", "role": "ENTRY"}, headers=H).status_code == 403


def test_bay_role_sees_no_customer_name_or_phone(client):
    login(client, "counter")
    r = client.post("/api/v1/registrations", headers=H, json={"phone": "9847012345", "name": "Anu", "whatsapp_consent": True, "plate": "KL07AB1234", "vehicle_type": "CAR"})
    assert r.status_code == 201
    client.post("/api/v1/visits", headers=H, json={"plate": "KL07AB1234", "vehicle_type": "CAR"})
    full = client.get("/api/v1/visits/board").json()["items"][0]["customer"]["phone"]
    assert full == "+919847012345"
    login(client, "bay")
    cust = client.get("/api/v1/visits/board").json()["items"][0]["customer"]
    assert cust["phone"] is None and cust["name"] is None and cust["id"]  # registered, but no personal data
    # Digit/name search must not act as an oracle for the phone number or name (audit H1).
    assert client.get("/api/v1/vehicles", params={"q": "2345"}).json()["total"] == 0
    assert client.get("/api/v1/vehicles", params={"q": "Anu"}).json()["total"] == 0
    found = client.get("/api/v1/vehicles", params={"q": "KL07AB"}).json()
    assert found["total"] == 1 and found["items"][0]["customer"]["phone"] is None
    vid = client.get("/api/v1/visits/board").json()["items"][0]["id"]
    detail = client.get(f"/api/v1/visits/{vid}").json()
    assert "9847012345" not in json.dumps(detail) and "Anu" not in json.dumps(detail)


def test_bay_visit_history_is_limited_to_today(client):
    login(client, "counter")
    client.post("/api/v1/visits", headers=H, json={"plate": "KL07AB1234", "vehicle_type": "CAR"})
    old_range = {"date_from": "2020-01-01", "date_to": "2020-01-02"}
    assert client.get("/api/v1/visits", params=old_range).json()["total"] == 0  # counter: filter honoured
    login(client, "bay")
    # BAY: the date range is replaced by today, so history cannot be browsed (today's visit is returned)
    assert client.get("/api/v1/visits", params=old_range).json()["total"] == 1


def test_validation_errors_are_readable(client):
    login(client, "counter")
    r = client.post("/api/v1/customers", headers=H, json={"phone": "12345", "name": "x"})
    assert r.status_code == 422
    assert "mobile" in r.json()["title"].lower()
    r = client.post("/api/v1/visits/1/status", headers=H, json={"status": "FLYING"})
    assert r.status_code == 422


def test_secrets_never_returned(client):
    login(client, "owner")
    r = client.post("/api/v1/sources", headers=H, json={"code": "GATE-RTSP", "name": "Gate", "role": "ENTRY", "kind": "RTSP", "stream_url": "rtsp://admin:secret123@10.0.0.5/stream1"})
    assert r.status_code == 201, r.text
    body = r.text
    assert "secret123" not in body and "stream_url_encrypted" not in body
    listing = client.get("/api/v1/sources").text
    assert "secret123" not in listing
    assert "password_hash" not in client.get("/api/v1/users").text


def test_external_ingest_with_api_key(client):
    login(client, "owner")
    r = client.post("/api/v1/sources", headers=H, json={"code": "EDGE-1", "name": "Edge box", "role": "ENTRY", "kind": "EXTERNAL"})
    key = r.json()["api_key"]
    assert key.startswith("qwk_")
    ev = {"event_uid": "edge-0001", "plate_raw": "KL07AB1234", "ocr_confidence": 0.97, "agreement": 1.0, "captured_at": datetime.now(timezone.utc).isoformat()}
    anon = TestClient(client.app)
    assert anon.post("/api/v1/ingest/events", json=ev).status_code == 401
    assert anon.post("/api/v1/ingest/events", json=ev, headers={"X-API-Key": "qwk_wrong"}).status_code == 401
    r1 = anon.post("/api/v1/ingest/events", json=ev, headers={"X-API-Key": key})
    assert r1.status_code == 200, r1.text
    assert r1.json()["processing_status"] == "APPLIED"
    r2 = anon.post("/api/v1/ingest/events", json=ev, headers={"X-API-Key": key})
    assert r2.json()["duplicate"] is True and r2.json()["id"] == r1.json()["id"]
    naive = {**ev, "event_uid": "edge-0002", "captured_at": "2026-01-01T10:00:00"}
    assert anon.post("/api/v1/ingest/events", json=naive, headers={"X-API-Key": key}).status_code == 422
    # A device cannot claim a staff (MANUAL) read to bypass the confidence policy.
    forged = {**ev, "event_uid": "edge-0003", "plate_raw": "KL07CD5678", "ocr_confidence": 0.40, "method": "MANUAL", "origin": "MANUAL"}
    r3 = anon.post("/api/v1/ingest/events", json=forged, headers={"X-API-Key": key})
    assert r3.status_code == 200, r3.text
    assert r3.json()["processing_status"] != "APPLIED"
    from datetime import timedelta

    future = {**ev, "event_uid": "edge-0004", "captured_at": (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()}
    assert anon.post("/api/v1/ingest/events", json=future, headers={"X-API-Key": key}).status_code == 422
    # Heartbeats cannot disable/idle a source; only health statuses are accepted.
    anon.post("/api/v1/ingest/heartbeat", json={"status": "DISABLED"}, headers={"X-API-Key": key})
    login(client, "owner")
    edge = next(x for x in client.get("/api/v1/sources").json() if x["code"] == "EDGE-1")
    assert edge["status"] == "ONLINE"


def test_media_requires_auth_and_rejects_fake_images(client):
    login(client, "counter")
    r = client.post("/api/v1/recognition/jobs", headers=H, files={"file": ("x.jpg", b"not really an image", "image/jpeg")}, data={"mode": "RECOGNITION_ONLY"})
    assert r.status_code == 422
    anon = TestClient(client.app)
    assert anon.get("/api/v1/media/1").status_code == 401


def test_operational_upload_needs_a_source(client):
    login(client, "counter")
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f"
        b"\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    r = client.post("/api/v1/recognition/jobs", headers=H, files={"file": ("a.png", png, "image/png")}, data={"mode": "OPERATIONAL"})
    assert r.status_code == 422


def test_security_headers(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_data_persists_across_restart():
    app = _fresh_app()
    with TestClient(app) as c:
        login(c, "counter")
        r = c.post("/api/v1/visits", headers=H, json={"plate": "KL07AB1234", "vehicle_type": "CAR"})
        visit_no = r.json()["visit_no"]
    # Second start on the same database file (no wipe).
    set_runner(InlineJobRunner())
    with TestClient(app) as c2:
        login(c2, "counter")
        board = c2.get("/api/v1/visits/board").json()["items"]
        assert [v["visit_no"] for v in board] == [visit_no]


def test_websocket_requires_session(client):
    from starlette.websockets import WebSocketDisconnect

    anon = TestClient(client.app)
    with pytest.raises(WebSocketDisconnect):
        with anon.websocket_connect("/api/v1/ws") as ws:
            ws.receive_json()
    login(client, "counter")
    with client.websocket_connect("/api/v1/ws") as ws:
        assert ws.receive_json()["topic"] == "hello"
        client.post("/api/v1/visits", headers=H, json={"plate": "KL07AB1234", "vehicle_type": "CAR"})
        topics = set()
        for _ in range(10):
            msg = ws.receive_json()
            topics.add(msg["topic"])
            if msg["topic"].startswith("visit."):
                break
        assert any(t.startswith("visit.") for t in topics)


def test_changed_base_price_needs_and_accepts_a_note(client):
    """Regression: the API model used to drop `note`, so a changed price was always rejected."""
    login(client, "counter")
    v = client.post("/api/v1/visits", headers=H, json={"plate": "KL07AB1234", "vehicle_type": "CAR"}).json()
    for st in ("WASH_STARTED", "WASH_COMPLETED"):
        r = client.post(f"/api/v1/visits/{v['id']}/status", headers=H, json={"status": st})
        assert r.status_code == 200, r.text
    line = {"kind": "BASE", "description": "Car wash", "quantity": 1, "unit_paise": 35_000}
    r = client.post("/api/v1/bills", headers=H, json={"visit_id": v["id"], "lines": [line]})
    assert r.status_code == 422, r.text
    r = client.post("/api/v1/bills", headers=H, json={"visit_id": v["id"], "lines": [{**line, "note": "Loyal customer rate"}]})
    assert r.status_code == 201, r.text
    assert r.json()["lines"][0]["note"] == "Loyal customer rate"


def test_password_change_revokes_other_sessions(client):
    other = client.post("/api/v1/auth/login", json={"login": "counter@queenwash.local", "password": "Counter@2026", "return_token": True}).json()["token"]
    login(client, "counter")  # this client's cookie session
    r = client.post("/api/v1/auth/password", headers=H, json={"current_password": "wrong-pass1", "new_password": "NewPass2027"})
    assert r.status_code == 422
    r = client.post("/api/v1/auth/password", headers=H, json={"current_password": "Counter@2026", "new_password": "NewPass2027"})
    assert r.status_code == 200, r.text
    assert client.get("/api/v1/auth/me").status_code == 200  # current session kept
    client.cookies.clear()
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401
    r = client.post("/api/v1/auth/login", json={"login": "counter@queenwash.local", "password": "NewPass2027"})
    assert r.status_code == 200


def test_reads_and_websocket_not_blocked_by_a_long_write(client):
    """Regression: every request used to take SQLite's write lock (BEGIN IMMEDIATE), so one slow
    writer (e.g. a recognition job) stalled all page loads and the WebSocket handshake."""
    import threading
    import time

    from sqlalchemy import text

    from app.core.db import session_factory

    login(client, "counter")
    held, release = threading.Event(), threading.Event()

    def writer():
        s = session_factory()()
        s.execute(text("UPDATE branches SET name = name"))  # takes the write lock
        held.set()
        release.wait(10)
        s.rollback()
        s.close()

    t = threading.Thread(target=writer)
    t.start()
    try:
        assert held.wait(5)
        t0 = time.perf_counter()
        for path in ("/api/v1/visits/board", "/api/v1/settings", "/api/v1/analytics/live", "/api/v1/auth/me"):
            assert client.get(path).status_code == 200, path
        with client.websocket_connect("/api/v1/ws") as ws:
            assert ws.receive_json()["topic"] == "hello"
        assert time.perf_counter() - t0 < 3, "reads waited for the writer"
    finally:
        release.set()
        t.join()


def test_whatsapp_webhook_requires_valid_signature_and_applies_stop(client, monkeypatch):
    import hashlib
    import hmac
    import json

    from app.core.db import session_factory
    from app.models import Customer
    from app.notifications import providers

    class S:
        whatsapp_phone_number_id, whatsapp_access_token, whatsapp_app_secret, whatsapp_api_version = "1", "t", "test-secret", "v21.0"

    monkeypatch.setattr(providers, "_provider", providers.WhatsAppCloudProvider(S()))
    login(client, "counter")
    r = client.post(
        "/api/v1/registrations",
        json={"phone": "9847055555", "name": "Webhook", "whatsapp_consent": True, "plate": "KL07AB5555", "vehicle_type": "CAR"},
        headers=H,
    )
    assert r.status_code in (200, 201), r.text
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"id": "wamid.1", "from": "919847055555", "text": {"body": "STOP"}}]}}]}]}).encode()
    good = "sha256=" + hmac.new(b"test-secret", body, hashlib.sha256).hexdigest()
    url = "/api/v1/webhooks/whatsapp"
    ctype = {"content-type": "application/json"}
    assert client.post(url, content=body, headers=ctype).status_code == 403  # unsigned
    assert client.post(url, content=body, headers={**ctype, "x-hub-signature-256": "sha256=" + "0" * 64}).status_code == 403
    tampered = body.replace(b"STOP", b"STAR")
    assert client.post(url, content=tampered, headers={**ctype, "x-hub-signature-256": good}).status_code == 403
    with session_factory()() as s:
        assert s.query(Customer).filter_by(name="Webhook").one().whatsapp_consent is True  # nothing applied yet
    r = client.post(url, content=body, headers={**ctype, "x-hub-signature-256": good})
    assert r.status_code == 200, r.text
    with session_factory()() as s:
        assert s.query(Customer).filter_by(name="Webhook").one().whatsapp_consent is False


def test_login_failures_are_indistinguishable_and_throttled_per_ip(client):
    def attempt(login, pw):
        return client.post("/api/v1/auth/login", json={"login": login, "password": pw})

    unknown = attempt("nobody@x.y", "nope")
    wrong = attempt("owner@queenwash.local", "nope")
    for _ in range(5):
        attempt("bay@queenwash.local", "nope")
    locked = attempt("bay@queenwash.local", "Bay@2026")  # correct password, but locked
    assert unknown.status_code == wrong.status_code == locked.status_code == 401
    assert unknown.json()["title"] == wrong.json()["title"] == locked.json()["title"]  # no account enumeration
    for _ in range(20):
        attempt(f"spray{_}@x.y", "nope")
    r = attempt("owner@queenwash.local", "Owner@2026")
    assert r.status_code == 429  # password spraying from one address is cut off


def test_owner_password_reset_unlocks_a_locked_account(client):
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"login": "bay@queenwash.local", "password": "nope"})
    assert client.post("/api/v1/auth/login", json={"login": "bay@queenwash.local", "password": "Bay@2026"}).status_code == 401
    login(client, "owner")
    bay_id = next(u["id"] for u in client.get("/api/v1/users").json() if u["email"] == "bay@queenwash.local")
    assert client.patch(f"/api/v1/users/{bay_id}", headers=H, json={"password": "NewBay@20261"}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"login": "bay@queenwash.local", "password": "NewBay@20261"}).status_code == 200


def test_request_body_limits_apply_before_parsing_and_auth(client):
    big_json = b'{"login": "' + b"a" * (2 << 20) + b'", "password": "x"}'
    r = client.post("/api/v1/auth/login", content=big_json, headers={"content-type": "application/json"})
    assert r.status_code == 413
    # Upload route without any credential is refused before the body is read.
    r = client.post("/api/v1/recognition/jobs", files={"file": ("a.jpg", b"x" * 1000, "image/jpeg")})
    assert r.status_code == 401

    def chunks():  # no Content-Length: limit enforced while streaming
        for _ in range(3):
            yield b"z" * (1 << 20)

    r = client.post("/api/v1/auth/login", content=chunks(), headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_image_decompression_bomb_is_refused_before_decoding():
    import io

    from PIL import Image

    from app.services.media_service import check_image_header

    buf = io.BytesIO()
    Image.new("1", (10000, 10000)).save(buf, "PNG")  # 100 Mpx, tiny file
    data = buf.getvalue()
    assert len(data) < 200_000
    with pytest.raises(ValueError, match="too large"):
        check_image_header(data)
    ok = io.BytesIO()
    Image.new("RGB", (640, 480)).save(ok, "JPEG")
    assert check_image_header(ok.getvalue()) == (640, 480)


def test_websocket_closes_after_logout(client, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    from app.api import ws as ws_mod

    monkeypatch.setattr(ws_mod, "REVALIDATE_SECONDS", 0.0)
    login(client, "counter")
    with client.websocket_connect("/api/v1/ws") as ws:
        assert ws.receive_json()["topic"] == "hello"
        ws.send_text("ping")
        assert ws.receive_json()["topic"] == "pong"
        other = TestClient(client.app)
        other.cookies.update(client.cookies)
        assert other.post("/api/v1/auth/logout", headers=H).status_code == 200
        ws.send_text("ping")
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
        assert e.value.code == 4401
