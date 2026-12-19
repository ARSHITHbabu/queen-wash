"""Sequential wash bays with concurrent vehicles (docs/WASH_BAY_WORKFLOW_AND_CONCURRENCY.md).

Bay 1 -> Bay 2 is the path of ONE vehicle; different vehicles occupy different bays at the same time.
Scenarios A-J of the critical-issue brief, plus restart recovery, concurrent events and notifications.
Camera events go through RecognitionService exactly like live cameras; staff actions through VisitService.
"""

from __future__ import annotations

import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.core.db import dispose_engine, init_engine, session_factory
from app.core.errors import Conflict
from app.domain.enums import EventProcessingStatus as P, Location, ProcessingMode, ReviewKind, VisitFlag, VisitStatus as S
from app.models import Notification, ReviewItem, Visit
from app.schemas.events import RecognitionEventIn
from app.services.billing_service import BillingService
from app.services.context import Actor
from app.services.customer_service import CustomerService
from app.services.recognition_service import RecognitionService
from app.services.settings_service import SettingsService
from app.services.visit_service import VisitService


def cam(db, actor, source, plate, t, *, vehicle_type="CAR", uid=None):
    ev, _ = RecognitionService(db, actor).ingest(
        RecognitionEventIn(
            event_uid=uid or uuid.uuid4().hex,
            source_id=source.id,
            plate_raw=plate,
            ocr_confidence=0.97,
            agreement=1.0,
            support=3,
            observations=4,
            vehicle_type=vehicle_type,
            captured_at=t,
            mode=ProcessingMode.OPERATIONAL,
        )
    )
    db.commit()
    return ev


def get(db, plate) -> Visit:
    v = db.scalar(select(Visit).where(Visit.plate_canonical == plate).order_by(Visit.id.desc()))
    db.refresh(v)
    return v


def occ(db, actor):
    o = VisitService(db, actor).occupancy()
    return {b["bay"]: b["occupants"] for b in o["bays"]}, o


A, B, C = "KL07AA1111", "KL07BB2222", "KL07CC3333"


def test_scenario_a_normal_concurrent_operation(db, owner, sources, clock):
    for p in (A, B, C):
        cam(db, owner, sources["CAM-1"], p, clock(10))
    cam(db, owner, sources["CAM-2"], A, clock(30))  # A -> Bay 1
    cam(db, owner, sources["CAM-2B"], A, clock(300))  # A -> Bay 2
    cam(db, owner, sources["CAM-2"], B, clock(20))  # B -> Bay 1 while A is in Bay 2
    bays, _ = occ(db, owner)
    a, b = get(db, A), get(db, B)
    assert bays == {"BAY_1": [b.id], "BAY_2": [a.id]}
    assert a.status == b.status == S.WASH_STARTED
    assert a.bay1_entered_at and a.bay1_completed_at and a.bay2_entered_at
    cam(db, owner, sources["CAM-3"], A, clock(300))  # A completes Bay 2
    cam(db, owner, sources["CAM-2B"], B, clock(20))  # B -> Bay 2
    cam(db, owner, sources["CAM-2"], C, clock(20))  # C -> Bay 1
    bays, _ = occ(db, owner)
    a, b, c = get(db, A), get(db, B), get(db, C)
    assert bays == {"BAY_1": [c.id], "BAY_2": [b.id]}
    assert a.status == S.READY_FOR_PICKUP and a.bay2_completed_at is not None and not a.has_flag(VisitFlag.MISSING_STEP)
    cam(db, owner, sources["CAM-3"], B, clock(300))
    cam(db, owner, sources["CAM-2B"], C, clock(20))
    cam(db, owner, sources["CAM-3"], C, clock(300))
    for p in (A, B, C):
        v = get(db, p)
        assert v.status == S.READY_FOR_PICKUP and v.bay1_entered_at < v.bay2_entered_at < v.bay2_completed_at
        assert not v.has_flag(VisitFlag.BAY_CONFLICT)
    assert occ(db, owner)[0] == {"BAY_1": [], "BAY_2": []}


def test_scenario_b_bay2_occupied_vehicle_waits_in_bay1(db, owner, counter, sources, clock):
    for p in (A, B):
        cam(db, owner, sources["CAM-1"], p, clock(10))
    cam(db, owner, sources["CAM-2"], A, clock(10))
    cam(db, owner, sources["CAM-2B"], A, clock(200))
    cam(db, owner, sources["CAM-2"], B, clock(10))
    VisitService(db, counter).mark_bay_done(get(db, B).id, Location.BAY_1)
    db.commit()
    b = get(db, B)
    bays, o = occ(db, owner)
    assert b.location == Location.BAY_1 and b.bay1_completed_at is not None and b.bay2_entered_at is None
    assert o["waiting_to_transfer"] == [b.id] and bays["BAY_2"] == [get(db, A).id]
    # Staff try to move B into the occupied Bay 2: refused, nothing changes.
    with pytest.raises(Conflict) as e:
        VisitService(db, counter).staff_set_location(b.id, Location.BAY_2)
    assert e.value.code == "bay_occupied"
    db.rollback()
    assert get(db, B).location == Location.BAY_1
    # Camera reports B crossing into Bay 2 while A is still there: held, conflict for review, A untouched.
    ev = cam(db, owner, sources["CAM-2B"], B, clock(30))
    assert "held" in ev.outcome
    assert get(db, B).location == Location.BAY_1 and get(db, A).location == Location.BAY_2
    assert get(db, B).has_flag(VisitFlag.BAY_CONFLICT)
    assert db.scalar(select(ReviewItem).where(ReviewItem.kind == ReviewKind.BAY_CONFLICT)) is not None
    # A leaves; B can now transfer (staff confirm) and the conflict flag clears when it leaves Bay 2 later.
    cam(db, owner, sources["CAM-3"], A, clock(30))
    VisitService(db, counter).staff_set_location(get(db, B).id, Location.BAY_2)
    db.commit()
    assert occ(db, owner)[0] == {"BAY_1": [], "BAY_2": [get(db, B).id]}


def test_scenario_c_duplicate_bay_events_do_not_reset_timestamps(db, owner, sources, clock):
    cam(db, owner, sources["CAM-1"], A, clock())
    cam(db, owner, sources["CAM-2"], A, clock(20))
    first = get(db, A).bay1_entered_at
    ev = cam(db, owner, sources["CAM-2"], A, clock(5))  # inside debounce window
    assert ev.processing_status == P.DUPLICATE
    cam(db, owner, sources["CAM-2"], A, clock(600))  # outside window: reaches the visit, no change
    cam(db, owner, sources["CAM-2B"], A, clock(30))
    ev = cam(db, owner, sources["CAM-2"], A, clock(600))  # a late Bay-1 read while in Bay 2
    v = get(db, A)
    assert v.bay1_entered_at == first and v.location == Location.BAY_2
    assert ev.processing_status in (P.DUPLICATE, P.IGNORED)
    assert occ(db, owner)[0] == {"BAY_1": [], "BAY_2": [v.id]}


def test_scenario_d_missing_bay1_event_is_flagged(db, owner, sources, clock):
    cam(db, owner, sources["CAM-1"], A, clock())
    ev = cam(db, owner, sources["CAM-2B"], A, clock(60))  # seen at Bay 2 without Bay 1 entry
    v = get(db, A)
    assert v.location == Location.BAY_2 and v.status == S.WASH_STARTED
    assert v.has_flag(VisitFlag.MISSING_STEP) and v.bay1_entered_at is None
    assert "Bay 1 entry not observed" in ev.outcome


def test_scenario_e_simultaneous_events_two_vehicles_threads(db, db_url, owner, sources, clock):
    """Two vehicles' camera events processed concurrently in separate sessions/threads."""
    t = clock()
    sid = sources["CAM-1"].id
    errors: list[Exception] = []
    db.commit()  # release the fixture session's write transaction before the workers start

    def worker(plate):
        s = session_factory()()
        try:
            RecognitionService(s, Actor.system(owner.branch_id, "camera:CAM-1")).ingest(
                RecognitionEventIn(event_uid=uuid.uuid4().hex, source_id=sid, plate_raw=plate, ocr_confidence=0.97, agreement=1.0, support=3, observations=3, vehicle_type="CAR", captured_at=t, mode=ProcessingMode.OPERATIONAL)
            )
            s.commit()
        except Exception as e:  # pragma: no cover - reported below
            errors.append(e)
        finally:
            s.close()

    ths = [threading.Thread(target=worker, args=(p,)) for p in (A, B, A, B)]
    for th in ths:
        th.start()
    for th in ths:
        th.join()
    assert not errors
    db.expire_all()
    plates_open = sorted(db.scalars(select(Visit.plate_canonical).where(Visit.status == S.ARRIVED)))
    assert plates_open == [A, B]  # one visit per vehicle, no duplicate, no lost visit


def test_scenario_f_manual_correction_keeps_occupancy_consistent(db, owner, counter, sources, clock):
    cam(db, owner, sources["CAM-1"], A, clock())
    cam(db, owner, sources["CAM-2"], A, clock(30))
    # Staff: it actually went straight to Bay 2 (correction)
    VisitService(db, counter).staff_set_location(get(db, A).id, Location.BAY_2, reason="camera missed transfer")
    db.commit()
    v = get(db, A)
    assert occ(db, owner)[0] == {"BAY_1": [], "BAY_2": [v.id]}
    tl = VisitService(db, counter).timeline(v.id)
    assert any(i["kind"] == "location" and i["to"] == "BAY_2" and i["source"] == "STAFF" for i in tl)
    # Staff move it back to Bay 1 (correction) - allowed for staff, camera could not do it.
    VisitService(db, counter).staff_set_location(v.id, Location.BAY_1, reason="it was still in bay 1")
    db.commit()
    assert occ(db, owner)[0] == {"BAY_1": [v.id], "BAY_2": []}


def test_scenario_g_restart_recovers_occupancy(db, db_url, owner, sources, clock):
    cam(db, owner, sources["CAM-1"], A, clock())
    cam(db, owner, sources["CAM-1"], B, clock(5))
    cam(db, owner, sources["CAM-2"], A, clock(10))
    cam(db, owner, sources["CAM-2B"], A, clock(200))
    cam(db, owner, sources["CAM-2"], B, clock(10))
    before = occ(db, owner)[0]
    db.close()
    dispose_engine()  # simulated application restart: all in-memory state gone
    init_engine(db_url)
    s = session_factory()()
    try:
        after = {b["bay"]: b["occupants"] for b in VisitService(s, owner).occupancy()["bays"]}
        assert after == before and all(after.values())
        # Work continues after restart.
        ev = cam(s, owner, sources["CAM-3"], A, clock(300))
        assert ev.processing_status == P.APPLIED
    finally:
        s.close()


def test_scenario_h_mixed_categories_independent(db, owner, counter, sources, clock):
    cam(db, owner, sources["CAM-1"], A, clock(), vehicle_type="BUS")
    cam(db, owner, sources["CAM-1"], B, clock(5), vehicle_type="BIKE")
    cam(db, owner, sources["CAM-2"], A, clock(10), vehicle_type="BUS")
    cam(db, owner, sources["CAM-2B"], A, clock(200), vehicle_type="BUS")
    cam(db, owner, sources["CAM-2"], B, clock(10), vehicle_type="BIKE")
    assert occ(db, owner)[0] == {"BAY_1": [get(db, B).id], "BAY_2": [get(db, A).id]}
    cam(db, owner, sources["CAM-3"], A, clock(300), vehicle_type="BUS")
    bs = BillingService(db, counter)
    bus_bill = bs.create(get(db, A).id, confirm_vehicle_type="BUS")
    db.commit()
    assert bus_bill.total_paise == 120000
    b = get(db, B)
    assert b.status == S.WASH_STARTED and b.location == Location.BAY_1 and b.vehicle_type == "BIKE"
    with pytest.raises(Conflict):  # bike not finished: not billable yet
        bs.create(b.id, confirm_vehicle_type="BIKE")


def test_scenario_i_two_vehicles_one_bay_conflict(db, owner, counter, sources, clock):
    cam(db, owner, sources["CAM-1"], A, clock())
    cam(db, owner, sources["CAM-1"], B, clock(5))
    cam(db, owner, sources["CAM-2"], A, clock(10))
    ev = cam(db, owner, sources["CAM-2"], B, clock(10))  # B reported entering occupied Bay 1
    a, b = get(db, A), get(db, B)
    assert "held" in ev.outcome
    assert a.location == Location.BAY_1 and b.location == Location.WAITING_AREA and b.status == S.ARRIVED
    assert a.has_flag(VisitFlag.BAY_CONFLICT) and b.has_flag(VisitFlag.BAY_CONFLICT)
    assert occ(db, owner)[1]["conflicts"] == sorted([a.id, b.id])
    # Staff force (physical reality) - allowed with a reason, occupant NOT evicted, still flagged.
    with pytest.raises(Exception):
        VisitService(db, counter).staff_set_location(b.id, Location.BAY_1, force=True)  # no reason
    db.rollback()
    VisitService(db, counter).staff_set_location(b.id, Location.BAY_1, reason="both in bay (long bay)", force=True)
    db.commit()
    bays, o = occ(db, owner)
    assert sorted(bays["BAY_1"]) == sorted([a.id, b.id])
    assert next(x for x in o["bays"] if x["bay"] == "BAY_1")["over_capacity"] is True


def test_bay_capacity_is_configurable(db, owner, counter, sources, clock):
    SettingsService(db, owner.branch_id).set_many({"workflow.bay_capacity": {"BAY_1": 2, "BAY_2": 1}}, owner.user_id)
    db.commit()
    for p in (A, B):
        cam(db, owner, sources["CAM-1"], p, clock(5))
        cam(db, owner, sources["CAM-2"], p, clock(5))
    assert sorted(occ(db, owner)[0]["BAY_1"]) == sorted([get(db, A).id, get(db, B).id])
    with pytest.raises(Exception):
        SettingsService(db, owner.branch_id).set_many({"workflow.bay_capacity": {"BAY_1": 0, "BAY_2": 1}}, owner.user_id)


@pytest.mark.parametrize("allowed,flag", [(True, VisitFlag.SKIPPED_BAY), (False, VisitFlag.MISSING_STEP)])
def test_scenario_j_bay1_only(db, owner, counter, allowed, flag):
    SettingsService(db, owner.branch_id).set_many({"workflow.allow_bay_skip": allowed}, owner.user_id)
    svc = VisitService(db, counter)
    v = svc.create_manual(plate=A, vehicle_type="CAR", notes=None)
    svc.staff_set_status(v.id, S.WASH_STARTED)
    svc.staff_set_status(v.id, S.WASH_COMPLETED)
    db.commit()
    db.refresh(v)
    assert v.has_flag(flag) and v.bay2_entered_at is None and v.bay1_completed_at is not None
    assert occ(db, owner)[0] == {"BAY_1": [], "BAY_2": []}


def test_ready_notification_only_after_full_wash_and_once(db, owner, counter, sources, clock):
    CustomerService(db, counter).register_walk_in(phone="9847012345", name="Anu", whatsapp_consent=True, plate=A, vehicle_type="CAR")
    db.commit()
    cam(db, owner, sources["CAM-1"], A, clock())
    cam(db, owner, sources["CAM-2"], A, clock(10))
    VisitService(db, counter).mark_bay_done(get(db, A).id, Location.BAY_1)
    db.commit()
    cam(db, owner, sources["CAM-2B"], A, clock(100))
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.template_code == "READY")) == 0
    cam(db, owner, sources["CAM-3"], A, clock(200))
    cam(db, owner, sources["CAM-3"], A, clock(10))  # duplicate completion (debounced)
    cam(db, owner, sources["CAM-3"], A, clock(900))  # duplicate completion (outside window)
    assert db.scalar(select(func.count()).select_from(Notification).where(Notification.template_code == "READY")) == 1


def test_rewash_resets_bay_stages(db, owner, counter):
    svc = VisitService(db, counter)
    v = svc.create_manual(plate=A, vehicle_type="CAR", notes=None)
    svc.staff_set_status(v.id, S.WASH_STARTED)
    svc.staff_set_location(v.id, Location.BAY_2)
    svc.staff_set_status(v.id, S.WASH_COMPLETED)
    db.commit()
    VisitService(db, owner).staff_set_status(v.id, S.WASH_STARTED, reason="Re-wash requested", override=True)
    db.commit()
    db.refresh(v)
    assert v.location == Location.BAY_1 and v.bay2_entered_at is None and v.bay2_completed_at is None and v.bay1_entered_at is not None


def test_retroactive_visit_into_full_bay_is_not_double_booked(db, owner, sources, clock):
    cam(db, owner, sources["CAM-1"], A, clock())
    cam(db, owner, sources["CAM-2"], A, clock(10))
    cam(db, owner, sources["CAM-2"], B, clock(10))  # B never seen at the entry; Bay 1 occupied by A
    b = get(db, B)
    assert b.location == Location.UNKNOWN and b.has_flag(VisitFlag.BAY_CONFLICT)
    assert occ(db, owner)[0]["BAY_1"] == [get(db, A).id]


def test_occupancy_endpoint():
    """API: /bays/occupancy reflects a visit moved into Bay 1 by staff (uses the app's own database)."""
    from fastapi.testclient import TestClient  # noqa: PLC0415

    from tests.test_api import H, _fresh_app  # noqa: PLC0415

    with TestClient(_fresh_app()) as c:
        r = c.post("/api/v1/auth/login", json={"login": "counter@queenwash.local", "password": "Counter@2026"})
        assert r.status_code == 200, r.text
        v = c.post("/api/v1/visits", headers=H, json={"plate": A, "vehicle_type": "CAR"}).json()
        r = c.post(f"/api/v1/visits/{v['id']}/status", headers=H, json={"status": "WASH_STARTED"})
        assert r.status_code == 200, r.text
        r = c.get("/api/v1/bays/occupancy", headers=H)
        assert r.status_code == 200, r.text
        d = r.json()
        bay1 = next(b for b in d["bays"] if b["bay"] == "BAY_1")
        assert d["logical"] is True and bay1["occupants"] == [v["id"]]
        assert str(v["id"]) in {str(k) for k in d["visits"]}


def _unused(t):  # keep timedelta import used for readability of clock maths
    return t + timedelta(0)
