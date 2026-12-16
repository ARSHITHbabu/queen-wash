"""Recognition events -> visits: the core business flow (scenarios D, E, F, G, H)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select

from app.domain.enums import (
    EventMethod,
    EventProcessingStatus as P,
    Location,
    ProcessingMode,
    RecognitionMethod,
    ReviewKind,
    VisitFlag,
    VisitStatus,
)
from app.models import ReviewItem, Visit
from app.schemas.events import RecognitionEventIn
from app.services.customer_service import CustomerService
from app.services.recognition_service import RecognitionService
from app.services.visit_service import VisitService


def send(db, actor, source, plate, t, conf=0.95, agreement=1.0, mode=ProcessingMode.OPERATIONAL, uid=None, vehicle_type="CAR"):
    data = RecognitionEventIn(
        event_uid=uid or uuid.uuid4().hex,
        source_id=source.id,
        plate_raw=plate,
        ocr_confidence=conf if plate else None,
        agreement=agreement if plate else None,
        observations=3,
        vehicle_type=vehicle_type,
        captured_at=t,
        mode=mode,
    )
    ev, new = RecognitionService(db, actor).ingest(data)
    db.commit()
    return ev


def visits(db):
    return list(db.scalars(select(Visit).order_by(Visit.id)))


def test_new_vehicle_creates_visit_flagged_new(db, owner, sources, clock):
    ev = send(db, owner, sources["CAM-1"], "KL07AB1234", clock())
    assert ev.processing_status == P.APPLIED
    (v,) = visits(db)
    assert v.status == VisitStatus.ARRIVED and v.location == Location.WAITING_AREA
    assert v.plate_canonical == "KL07AB1234"
    assert v.has_flag(VisitFlag.NEW_VEHICLE) and v.has_flag(VisitFlag.UNREGISTERED)
    assert v.vehicle_id is None and v.customer_id is None


def test_returning_customer_is_linked(db, owner, counter, sources, clock):
    CustomerService(db, counter).register_walk_in(phone="9847012345", name="Anu", whatsapp_consent=True, plate="KL07AB1234", vehicle_type="CAR")
    db.commit()
    send(db, owner, sources["CAM-1"], "KL 07 AB 1234", clock())
    (v,) = visits(db)
    assert v.vehicle_id is not None and v.customer_id is not None
    assert not v.has_flag(VisitFlag.NEW_VEHICLE)


def test_duplicate_entry_within_window_is_suppressed(db, owner, sources, clock):
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock())
    ev2 = send(db, owner, sources["CAM-1"], "KL07AB1234", clock(30))
    assert ev2.processing_status == P.DUPLICATE
    assert len(visits(db)) == 1


def test_same_event_uid_is_idempotent(db, owner, sources, clock):
    t = clock()
    send(db, owner, sources["CAM-1"], "KL07AB1234", t, uid="edge-0001")
    data = RecognitionEventIn(event_uid="edge-0001", source_id=sources["CAM-1"].id, plate_raw="KL07AB1234", ocr_confidence=0.95, captured_at=t)
    ev, new = RecognitionService(db, owner).ingest(data)
    assert new is False
    assert len(visits(db)) == 1


def test_full_lifecycle_through_virtual_cameras(db, owner, sources, clock):
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock())
    send(db, owner, sources["CAM-2"], "KL07AB1234", clock(300))
    (v,) = visits(db)
    assert v.status == VisitStatus.WASH_STARTED and v.location == Location.BAY_1
    send(db, owner, sources["CAM-2B"], "KL07AB1234", clock(400))
    db.refresh(v)
    assert v.location == Location.BAY_2 and v.bay2_entered_at is not None
    send(db, owner, sources["CAM-3"], "KL07AB1234", clock(400))
    db.refresh(v)
    # ready delay defaults to 0 -> promoted straight to READY_FOR_PICKUP
    assert v.status in (VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP)
    VisitService(db, owner).promote_due_ready()
    db.commit()
    db.refresh(v)
    assert v.status == VisitStatus.READY_FOR_PICKUP
    assert v.arrived_at < v.wash_started_at < v.wash_completed_at


def test_multiple_active_vehicles_are_independent(db, owner, sources, clock):
    for p in ("KL07AB1234", "KL01BY8401", "KL54C892"):
        send(db, owner, sources["CAM-1"], p, clock(20))
    send(db, owner, sources["CAM-2"], "KL01BY8401", clock(60))
    by_plate = {v.plate_canonical: v for v in visits(db)}
    assert by_plate["KL01BY8401"].status == VisitStatus.WASH_STARTED
    assert by_plate["KL07AB1234"].status == VisitStatus.ARRIVED
    assert by_plate["KL54C892"].status == VisitStatus.ARRIVED


def test_low_confidence_creates_review_not_a_guess(db, owner, sources, clock):
    ev = send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), conf=0.40)
    assert ev.processing_status == P.NEEDS_REVIEW
    (v,) = visits(db)
    assert v.needs_review and v.has_flag(VisitFlag.NEEDS_REVIEW)
    kinds = [r.kind for r in db.scalars(select(ReviewItem))]
    assert ReviewKind.LOW_CONFIDENCE in kinds


def test_invalid_read_never_invents_a_plate(db, owner, sources, clock):
    ev = send(db, owner, sources["CAM-1"], "KL11K", clock(), conf=0.70)
    assert ev.processing_status == P.NEEDS_REVIEW
    (v,) = visits(db)
    assert v.plate_canonical is None  # the partial read is kept on the event, not invented into a plate
    assert ev.plate_raw == "KL11K"
    item = db.scalar(select(ReviewItem))
    assert item.kind == ReviewKind.INVALID_PLATE


def test_no_plate_creates_unidentified_visit(db, owner, sources, clock):
    ev = send(db, owner, sources["CAM-1"], None, clock())
    (v,) = visits(db)
    assert v.has_flag(VisitFlag.UNIDENTIFIED) and v.plate_canonical is None
    assert db.scalar(select(ReviewItem)).kind == ReviewKind.UNIDENTIFIED_VEHICLE
    assert ev.ocr_confidence is None  # no confidence fabricated when nothing was read


def test_recognition_only_mode_never_touches_visits(db, owner, sources, clock):
    ev = send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), mode=ProcessingMode.RECOGNITION_ONLY)
    assert ev.processing_status == P.IGNORED
    assert visits(db) == []


def test_diagnostic_source_never_touches_visits(db, owner, sources, clock):
    ev = send(db, owner, sources["TEST"], "KL07AB1234", clock())
    assert ev.processing_status == P.IGNORED
    assert visits(db) == []


def test_bay_read_without_entry_creates_retroactive_visit(db, owner, sources, clock):
    ev = send(db, owner, sources["CAM-2"], "KL07AB1234", clock())
    (v,) = visits(db)
    assert v.status == VisitStatus.WASH_STARTED
    assert v.has_flag(VisitFlag.RETROACTIVE)
    assert db.scalar(select(ReviewItem)).kind == ReviewKind.RETROACTIVE_VISIT
    assert ev.processing_status == P.APPLIED


def test_low_confidence_bay_read_does_not_change_status(db, owner, sources, clock):
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock())
    ev = send(db, owner, sources["CAM-2"], "KL07AB1284", clock(60), conf=0.5)  # one wrong digit, low confidence
    (v,) = visits(db)
    assert v.status == VisitStatus.ARRIVED
    assert ev.processing_status == P.NEEDS_REVIEW
    item = db.scalar(select(ReviewItem).where(ReviewItem.recognition_event_id == ev.id))
    assert any(s.get("visit_id") == v.id for s in item.suggestions)


def test_late_event_backfills_without_moving_backwards(db, owner, sources, clock):
    t0 = clock()
    send(db, owner, sources["CAM-1"], "KL07AB1234", t0)
    send(db, owner, sources["CAM-3"], "KL07AB1234", clock(900))  # wash completed (bay entry missed)
    (v,) = visits(db)
    completed_status = v.status
    send(db, owner, sources["CAM-2"], "KL07AB1234", clock(-600))  # bay-1 event arrives late
    db.refresh(v)
    assert v.status == completed_status  # not moved back
    assert v.wash_started_at is not None  # timestamp backfilled


def test_manual_event_works_with_ai_disabled(db, owner, counter, sources):
    from app.services.settings_service import SettingsService

    SettingsService(db, owner.branch_id).set_many({"recognition.enabled": False}, owner.user_id)
    db.commit()
    ev = RecognitionService(db, counter).manual_event(sources["CAM-1"].id, "KL07AB1234", "CAR")
    db.commit()
    assert ev.method == RecognitionMethod.MANUAL and ev.origin == EventMethod.MANUAL
    (v,) = visits(db)
    assert v.plate_canonical == "KL07AB1234"


def test_reentry_while_washing_flags_possible_duplicate(db, owner, sources, clock):
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock())
    send(db, owner, sources["CAM-2"], "KL07AB1234", clock(60))
    ev = send(db, owner, sources["CAM-1"], "KL07AB1234", clock(900))
    assert ev.processing_status == P.NEEDS_REVIEW
    assert db.scalar(select(func.count()).select_from(Visit)) == 1
    assert visits(db)[0].has_flag(VisitFlag.POSSIBLE_DUPLICATE)
