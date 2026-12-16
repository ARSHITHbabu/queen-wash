"""Every read endpoint returns 200 and valid JSON once there is data (catches serialisation gaps)."""

from __future__ import annotations

from datetime import datetime, timezone

from tests.test_api import H, client, login  # noqa: F401  (fixture)


def _seed(c):
    login(c, "owner")
    r = c.post("/api/v1/registrations", headers=H, json={"phone": "9847012345", "name": "Anu", "whatsapp_consent": True, "plate": "KL07AB1234", "vehicle_type": "CAR"})
    assert r.status_code == 201, r.text
    v = c.post("/api/v1/visits", headers=H, json={"plate": "KL07AB1234", "vehicle_type": "CAR"}).json()
    for s in ("WASH_STARTED", "WASH_COMPLETED", "READY_FOR_PICKUP"):
        assert c.post(f"/api/v1/visits/{v['id']}/status", headers=H, json={"status": s}).status_code == 200
    b = c.post("/api/v1/bills", headers=H, json={"visit_id": v["id"]}).json()
    assert c.post(f"/api/v1/bills/{b['id']}/pay", headers=H, json={"payment_mode": "UPI"}).status_code == 200
    srcs = {s["code"]: s for s in c.get("/api/v1/sources").json()}
    c.post("/api/v1/recognition/manual-event", headers=H, json={"source_id": srcs["CAM-1"]["id"], "plate": "KL01BY8401", "vehicle_type": "CAR"})
    edge = c.post("/api/v1/sources", headers=H, json={"code": "EDGE", "name": "Edge", "role": "ENTRY", "kind": "EXTERNAL"}).json()
    c.post(
        "/api/v1/ingest/events",
        headers={"X-API-Key": edge["api_key"]},
        json={"plate_raw": "KL11K", "ocr_confidence": 0.6, "captured_at": datetime.now(timezone.utc).isoformat()},
    )
    return v, b


def test_all_get_endpoints(client):
    v, b = _seed(client)
    customer_id = v["customer"]["id"]
    vehicle_id = v["vehicle"]["id"]
    urls = [
        "/api/v1/auth/me",
        "/api/v1/users",
        "/api/v1/customers",
        "/api/v1/customers?q=anu",
        "/api/v1/customers?q=KL07",
        f"/api/v1/customers/{customer_id}",
        f"/api/v1/customers/{customer_id}/export",
        "/api/v1/vehicles",
        f"/api/v1/vehicles/{vehicle_id}",
        "/api/v1/visits/board",
        "/api/v1/visits/rules",
        "/api/v1/visits",
        "/api/v1/visits?status=READY_FOR_PICKUP&q=KL07",
        f"/api/v1/visits/{v['id']}",
        f"/api/v1/visits/{v['id']}/bill-draft",
        "/api/v1/plates/analyse?text=KLO7AB1234",
        "/api/v1/review",
        "/api/v1/review/count",
        "/api/v1/recognition/jobs",
        "/api/v1/recognition/events",
        "/api/v1/recognition/models",
        "/api/v1/sources",
        "/api/v1/prices",
        "/api/v1/bills",
        f"/api/v1/bills/{b['id']}",
        f"/api/v1/bills/{b['id']}/receipt",
        "/api/v1/notifications",
        "/api/v1/templates",
        "/api/v1/analytics/live",
        "/api/v1/analytics/kpis",
        "/api/v1/analytics/charts",
        "/api/v1/settings",
        "/api/v1/branch",
        "/api/v1/audit",
        "/api/v1/alerts",
        "/api/v1/system/health",
        "/api/v1/system/logs",
    ]
    for u in urls:
        r = client.get(u)
        assert r.status_code == 200, (u, r.status_code, r.text[:300])
        r.json()
    items = client.get("/api/v1/review").json()["items"]
    assert items and client.get(f"/api/v1/review/{items[0]['id']}").status_code == 200
    n = client.get("/api/v1/notifications").json()["items"]
    assert n and client.get(f"/api/v1/notifications/{n[0]['id']}").status_code == 200
    assert all(x["is_simulated"] for x in n)
    for fmt in ("csv", "xlsx"):
        r = client.get(f"/api/v1/analytics/export?dataset=visits&fmt={fmt}")
        assert r.status_code == 200 and len(r.content) > 10
    r = client.get("/api/v1/analytics/export?dataset=bills&fmt=csv")
    assert r.status_code == 200


def test_customer_export_covers_all_personal_data_categories(client):
    """DPDP access request (security audit L5): the export lists every category the app holds."""
    v, _ = _seed(client)
    srcs = {s["code"]: s for s in client.get("/api/v1/sources").json()}
    client.post("/api/v1/recognition/manual-event", headers=H, json={"source_id": srcs["CAM-1"]["id"], "plate": "KL07AB1234", "vehicle_type": "CAR"})
    r = client.get(f"/api/v1/customers/{v['customer']['id']}/export")
    assert r.status_code == 200
    data = r.json()
    for key in ("customer", "consent_history", "vehicles", "vehicle_ownership_history", "visits", "bills", "messages", "messages_received", "camera_sightings", "image_media_ids"):
        assert key in data, key
    assert {"marketing_consent", "notes"} <= set(data["customer"])
    assert data["camera_sightings"], "the manual camera event for the customer's vehicle must be listed"
