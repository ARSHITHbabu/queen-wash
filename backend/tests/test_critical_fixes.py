"""Regression tests for the critical-issue fixes (docs/CRITICAL_ISSUE_RESOLUTION_REPORT.md).

Every test names the defect it guards. Recognition events are posted through the real
RecognitionService (the same path as cameras/video jobs); no model is mocked away except where a
test is explicitly about the pure selection logic.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select

from app.core.errors import Conflict
from app.domain import plates
from app.domain.enums import (
    BillStatus,
    EventProcessingStatus as P,
    ProcessingMode,
    ReviewKind,
    VehicleTypeSource as SRC,
    VehicleTypeStatus as CS,
    VisitStatus,
)
from app.models import AuditLog, Bill, ReviewItem, Vehicle, Visit
from app.schemas.events import RecognitionEventIn
from app.services.billing_service import BillingService
from app.services.customer_service import CustomerService
from app.services.recognition_service import RecognitionService
from app.services.settings_service import SettingsService
from app.services.visit_service import VisitService
from app.vision.ocr_selection import select as select_reading
from app.vision.types import OcrResult


def send(db, actor, source, plate, t, *, vehicle_type="CAR", vehicle_class=None, det=0.9, conf=0.95, support=2, agreement=1.0, track="T1", uid=None):
    data = RecognitionEventIn(
        event_uid=uid or uuid.uuid4().hex,
        source_id=source.id,
        plate_raw=plate,
        ocr_confidence=conf if plate else None,
        agreement=agreement if plate else None,
        support=support if plate else None,
        observations=3,
        vehicle_type=vehicle_type,
        vehicle_class=vehicle_class,
        detection_confidence=det if vehicle_type else None,
        track_id=track,
        captured_at=t,
        mode=ProcessingMode.OPERATIONAL,
    )
    ev, _ = RecognitionService(db, actor).ingest(data)
    db.commit()
    return ev


def walk(db, actor, v, *statuses):
    svc = VisitService(db, actor)
    for s in statuses:
        svc.staff_set_status(v.id, s)
        db.commit()
    db.refresh(v)
    return v


# --------------------------------------------------------------------------- category & billing


def test_ai_truck_is_only_a_suggestion_and_blocks_billing(db, owner, counter, sources, clock):
    """Critical 1/2: an auto/van typed LORRY by the detector must not silently get the lorry price."""
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type="LORRY", vehicle_class="truck", det=0.97)
    v = db.scalar(select(Visit))
    assert (v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source) == ("LORRY", CS.SUGGESTED, SRC.AI)
    assert (v.ai_vehicle_class, v.ai_vehicle_type) == ("truck", "LORRY")
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    bs = BillingService(db, counter)
    d = bs.draft(v)
    assert d["price_pending"] is True and "AI suggestion" in d["pending_reason"]
    with pytest.raises(Conflict) as e:
        bs.create(v.id)
    assert e.value.code == "vehicle_type_unconfirmed"
    assert db.scalar(select(func.count()).select_from(Bill)) == 0


def test_confirm_while_billing_prices_the_confirmed_category(db, owner, counter, sources, clock):
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type="LORRY", vehicle_class="truck")
    v = db.scalar(select(Visit))
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    b = BillingService(db, counter).create(v.id, confirm_vehicle_type="AUTO")
    db.commit()
    assert b.total_paise == 25000 and b.vehicle_type_snapshot == "AUTO"  # AUTO default price, not LORRY 900
    db.refresh(v)
    assert (v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source) == ("AUTO", CS.CONFIRMED, SRC.STAFF)
    assert db.scalar(select(AuditLog).where(AuditLog.action == "visit.category_confirmed")) is not None


def test_unknown_category_never_silently_billed_as_other(db, owner, counter, sources, clock):
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type=None)
    v = db.scalar(select(Visit))
    assert v.vehicle_type is None and v.vehicle_type_status == CS.UNKNOWN
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    d = BillingService(db, counter).draft(v)
    assert d["price_pending"] and d["lines"] == []
    with pytest.raises(Conflict):
        BillingService(db, counter).create(v.id)


@pytest.mark.parametrize("vt,price", [("CAR", 40000), ("BIKE", 15000), ("LORRY", 90000), ("AUTO", 25000), ("BUS", 120000), ("VAN", 50000), ("OTHER", 40000)])
def test_billing_every_confirmed_category(db, counter, vt, price):
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type=vt, notes=None)
    assert v.vehicle_type_status == CS.CONFIRMED  # staff chose it at check-in
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    b = BillingService(db, counter).create(v.id)
    assert b.total_paise == price and b.vehicle_type_snapshot == vt


def test_returning_vehicle_keeps_confirmed_category_over_ai(db, owner, counter, sources, clock):
    CustomerService(db, counter).register_walk_in(phone="9847012345", name="Anu", whatsapp_consent=True, plate="KL07AB1234", vehicle_type="AUTO")
    db.commit()
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type="LORRY", vehicle_class="truck", det=0.99)
    v = db.scalar(select(Visit))
    assert (v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source) == ("AUTO", CS.CONFIRMED, SRC.VEHICLE_RECORD)
    assert v.ai_vehicle_type == "LORRY"  # raw evidence kept for diagnostics
    # A later duplicate event with an even stronger truck detection still does not overwrite it.
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(5), vehicle_type="LORRY", vehicle_class="truck", det=1.0)
    db.refresh(v)
    assert v.vehicle_type == "AUTO"


def test_confirmation_propagates_to_vehicle_record_and_reprices_unpaid_bill(db, owner, counter, sources, clock):
    CustomerService(db, counter).register_walk_in(phone="9847012345", name="Anu", whatsapp_consent=True, plate="KL07AB1234", vehicle_type="CAR")
    db.commit()
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type=None, notes=None)
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    b = BillingService(db, counter).create(v.id)
    db.commit()
    assert b.total_paise == 40000
    VisitService(db, counter).update_details(v.id, vehicle_type="VAN", reason="it is a van")
    db.commit()
    db.refresh(b)
    assert b.total_paise == 50000 and b.lines[0].description == "Van wash"
    assert db.scalar(select(Vehicle)).vehicle_type == "VAN"
    assert db.scalar(select(AuditLog).where(AuditLog.action == "bill.reprice")) is not None


def test_paid_bill_category_change_needs_owner_and_never_edits_the_bill(db, owner, counter):
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    b = BillingService(db, counter).create(v.id)
    BillingService(db, counter).pay(b.id, "CASH")
    db.commit()
    with pytest.raises(Conflict) as e:
        VisitService(db, counter).update_details(v.id, vehicle_type="BUS")
    assert e.value.code == "bill_paid"
    db.rollback()
    VisitService(db, owner).update_details(v.id, vehicle_type="BUS", reason="was a minibus")
    db.commit()
    db.refresh(b)
    assert b.status == BillStatus.PAID and b.total_paise == 40000 and b.vehicle_type_snapshot == "CAR"


def test_vehicle_record_update_flows_to_open_visit(db, counter):
    cs = CustomerService(db, counter)
    _c, veh, _ = cs.register_walk_in(phone="9847012345", name="Anu", whatsapp_consent=True, plate="KL07AB1234", vehicle_type="CAR")
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type=None, notes=None)
    db.commit()
    cs.update_vehicle(veh.id, {"vehicle_type": "AUTO"})
    db.commit()
    db.refresh(v)
    assert (v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source) == ("AUTO", CS.CONFIRMED, SRC.VEHICLE_RECORD)


def test_ai_auto_confirm_setting_is_opt_in(db, owner, sources, clock):
    SettingsService(db, owner.branch_id).set_many({"vehicle_category.ai_auto_confirm_types": ["CAR"]}, owner.user_id)
    db.commit()
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type="CAR", vehicle_class="car")
    send(db, owner, sources["CAM-1"], "KL07AB1235", clock(30), vehicle_type="LORRY", vehicle_class="truck")
    a, b = db.scalars(select(Visit).order_by(Visit.id)).all()
    assert a.vehicle_type_status == CS.CONFIRMED and b.vehicle_type_status == CS.SUGGESTED


def test_concurrent_bill_creation_yields_one_bill(db, counter):
    """Duplicate billing requests cannot create two active bills (DB partial unique index)."""
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    BillingService(db, counter).create(v.id)
    db.commit()
    with pytest.raises(Conflict):
        BillingService(db, counter).create(v.id)


# --------------------------------------------------------------------------- duplicates & enrichment


def test_duplicate_event_enriches_missing_category_bus_video_regression(db, owner, sources, clock):
    """Critical 3/4 (KURTC bus video): a plate-only fragment created the visit without a type; the
    later full BUS track was suppressed as a duplicate and the BUS category was lost."""
    t0 = clock()
    ev1 = send(db, owner, sources["CAM-1"], "KL15A9914", t0, vehicle_type=None, track="T7")
    v = db.get(Visit, ev1.visit_id)
    assert v.vehicle_type is None and v.vehicle_type_status == CS.UNKNOWN
    ev2 = send(db, owner, sources["CAM-1"], "KL15A9914", clock(4), vehicle_type="BUS", vehicle_class="bus", det=0.93, track="T1")
    assert ev2.processing_status == P.DUPLICATE and ev2.visit_id == v.id
    assert "enriched" in ev2.outcome
    db.refresh(v)
    assert (v.vehicle_type, v.vehicle_type_status, v.ai_vehicle_class) == ("BUS", CS.SUGGESTED, "bus")
    assert db.scalar(select(func.count()).select_from(Visit)) == 1
    assert db.scalar(select(AuditLog).where(AuditLog.action == "visit.category_suggested")) is not None


def test_enrichment_never_overrides_staff_confirmation(db, owner, counter, sources, clock):
    ev1 = send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type="LORRY", vehicle_class="truck", det=0.6)
    VisitService(db, counter).update_details(ev1.visit_id, vehicle_type="AUTO")
    db.commit()
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(3), vehicle_type="BUS", vehicle_class="bus", det=0.99)
    v = db.get(Visit, ev1.visit_id)
    assert (v.vehicle_type, v.vehicle_type_source) == ("AUTO", SRC.STAFF)


def test_plate_only_invalid_text_creates_no_visit(db, owner, sources, clock):
    """Critical 3: the '1175' fragment of the bus video created a false unidentified visit."""
    ev = send(db, owner, sources["CAM-1"], "1175", clock(), vehicle_type=None, conf=0.87, track="T6")
    assert ev.processing_status == P.NEEDS_REVIEW and ev.visit_id is None
    assert db.scalar(select(func.count()).select_from(Visit)) == 0
    item = db.scalar(select(ReviewItem))
    assert item.kind == ReviewKind.PLATE_ONLY_READ and item.visit_id is None


def test_invalid_text_with_a_vehicle_still_creates_reviewable_visit(db, owner, sources, clock):
    ev = send(db, owner, sources["CAM-1"], "1175", clock(), vehicle_type="CAR", conf=0.87)
    assert ev.visit_id is not None  # a vehicle was seen: the wash must not be blocked


def test_same_event_uid_is_idempotent(db, owner, sources, clock):
    t = clock()
    send(db, owner, sources["CAM-1"], "KL07AB1234", t, uid="cam1-reconnect-42")
    send(db, owner, sources["CAM-1"], "KL07AB1234", t, uid="cam1-reconnect-42")
    assert db.scalar(select(func.count()).select_from(Visit)) == 1


def test_returning_after_completed_visit_is_a_new_visit(db, owner, counter, sources, clock):
    ev = send(db, owner, sources["CAM-1"], "KL07AB1234", clock())
    v = db.get(Visit, ev.visit_id)
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    b = BillingService(db, counter).create(v.id, confirm_vehicle_type="CAR")
    BillingService(db, counter).pay(b.id, "CASH")
    db.commit()
    VisitService(db, counter).staff_set_status(v.id, VisitStatus.DELIVERED)
    db.commit()
    ev2 = send(db, owner, sources["CAM-1"], "KL07AB1234", clock(3600 * 3))
    assert ev2.visit_id != v.id and db.scalar(select(func.count()).select_from(Visit)) == 2


# --------------------------------------------------------------------------- OCR selection


def r(text, conf, engine, variant="original"):
    return OcrResult(text=text, confidence=conf, engine=engine, variant=variant)


def test_selection_prefers_agreement_over_a_lone_confident_read_commons4_regression():
    """High 8: 3 of 4 readings said KL38E5180; the enhanced pass's 'KL38E51_0' (0.98) won on confidence."""
    sel = select_reading([r("KL38E5180", 0.94, "fast_plate_ocr"), r("KL38E5180", 0.90, "rapidocr"), r("KL38E51_0", 0.98, "fast_plate_ocr", "enhanced"), r("KL38E5180", 0.91, "rapidocr", "enhanced")])
    assert plates.analyse(sel.best.text).canonical == "KL38E5180"
    assert sel.best.variant == "original"
    assert sel.candidates[0].engines == {"fast_plate_ocr", "rapidocr"}


def test_selection_prefers_complete_over_truncated_commons31_regression():
    """rapidocr read MH04CG1161; fast-plate-ocr's truncated MH04CG116 won on confidence."""
    sel = select_reading([r("MH04CG116", 0.99, "fast_plate_ocr"), r("MH04CG1161", 0.93, "rapidocr"), r("MH04CG116", 0.99, "fast_plate_ocr", "enhanced"), r("MH04CG1161", 0.92, "rapidocr", "enhanced")])
    assert plates.analyse(sel.best.text).canonical == "MH04CG1161"
    assert "complete" in sel.reason


def test_selection_variants_of_one_crop_are_not_independent_engines():
    sel = select_reading([r("KL07AB1234", 0.9, "rapidocr"), r("KL07AB1234", 0.9, "rapidocr", "enhanced"), r("KL07AB1284", 0.8, "fast_plate_ocr")])
    top = sel.candidates[0]
    assert len(top.engines) == 1 and len(top.readings) == 2


def test_selection_shows_most_plate_like_text_when_nothing_is_valid():
    sel = select_reading([r("IND", 0.99, "rapidocr"), r("IND", 0.99, "rapidocr", "enhanced"), r("AP07088", 0.6, "fast_plate_ocr")])
    assert sel.best.text == "AP07088"


# --------------------------------------------------------------------------- plate validation


def test_series_less_registration_is_valid_with_accurate_reason():
    a = plates.analyse("KL159051")
    assert a.is_valid and a.registration_form == "SERIES_LESS" and a.canonical == "KL159051"
    assert a.auto_accept_issue == plates.SERIES_LESS_ISSUE
    assert plates.analyse("KL07AB1234").registration_form == "STANDARD"
    assert plates.analyse("22BH1234AB").registration_form == "BH"
    assert plates.analyse("KL71234").registration_form == "AMBIGUOUS"
    assert plates.analyse("KL07AB123").auto_accept_issue.startswith("registration number has fewer than 4 digits")


def test_ocr_text_is_never_substituted():
    a = plates.analyse("KL07AB12O4")
    assert a.canonical is None and a.raw == "KL07AB12O4"  # O/0 only offered as a candidate
    assert any(c.canonical == "KL07AB1204" for c in a.candidates)


def test_series_less_known_vehicle_acceptance_is_off_by_default(db, owner, counter, sources, clock):
    CustomerService(db, counter).register_walk_in(phone="9847012345", name="KSRTC depot", whatsapp_consent=False, plate="KL159051", vehicle_type="BUS")
    db.commit()
    ev = send(db, owner, sources["CAM-1"], "KL159051", clock(), vehicle_type="BUS")
    assert ev.processing_status == P.NEEDS_REVIEW


def test_series_less_known_vehicle_acceptance_when_enabled(db, owner, counter, sources, clock):
    SettingsService(db, owner.branch_id).set_many({"recognition.accept_series_less_registered": True}, owner.user_id)
    cs = CustomerService(db, counter)
    cs.register_walk_in(phone="9847012345", name="KSRTC depot", whatsapp_consent=False, plate="KL159051", vehicle_type="BUS")
    db.commit()
    ev = send(db, owner, sources["CAM-1"], "KL159051", clock(), vehicle_type="BUS")
    assert ev.processing_status == P.APPLIED
    # Unregistered series-less read: still review.
    ev2 = send(db, owner, sources["CAM-1"], "KL159052", clock(30), vehicle_type="BUS")
    assert ev2.processing_status == P.NEEDS_REVIEW


def test_series_less_not_accepted_when_a_lookalike_with_series_is_registered(db, owner, counter, sources, clock):
    SettingsService(db, owner.branch_id).set_many({"recognition.accept_series_less_registered": True}, owner.user_id)
    cs = CustomerService(db, counter)
    cs.register_walk_in(phone="9847012345", name="A", whatsapp_consent=False, plate="AP135409", vehicle_type="CAR")
    cs.register_walk_in(phone="9847012346", name="B", whatsapp_consent=False, plate="AP13K5409", vehicle_type="CAR")
    db.commit()
    ev = send(db, owner, sources["CAM-1"], "AP135409", clock())
    assert ev.processing_status == P.NEEDS_REVIEW


# ---------------------------------------------------------------- downstream consumers of the category
def test_analytics_count_only_confirmed_categories(db, owner, counter, sources, clock):
    """An AI 'LORRY' guess for an auto must not appear as a lorry wash in analytics."""
    from app.services.analytics_service import AnalyticsService  # noqa: PLC0415

    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type="LORRY", vehicle_class="truck")
    send(db, owner, sources["CAM-1"], "KL07AB5678", clock(60), vehicle_type="CAR", vehicle_class="car")
    a, b = db.scalars(select(Visit).order_by(Visit.id)).all()
    walk(db, counter, a, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    walk(db, counter, b, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    VisitService(db, counter).category.confirm(b, "CAR")
    db.commit()
    an = AnalyticsService(db, owner.branch_id)
    day = a.arrived_at.astimezone(an.zone).date()
    assert an.kpis(day, day)["washed_by_type"] == {"UNCONFIRMED": 1, "CAR": 1}
    rows = an.visits_rows(day, day)
    assert {r["vehicle_type_status"] for r in rows} == {"SUGGESTED", "CONFIRMED"}


def test_customer_message_never_states_an_unconfirmed_type(db, owner, sources, clock):
    from app.models import Customer  # noqa: PLC0415
    from app.services.notification_service import NotificationService  # noqa: PLC0415

    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), vehicle_type="LORRY", vehicle_class="truck")
    v = db.scalar(select(Visit))
    vals = NotificationService(db, owner)._values("READY", v, Customer(name="Anu"), None)
    assert vals["vehicle_type"] == "vehicle"


def test_bay_conflict_review_acknowledge_clears_flags(db, owner, counter, sources, clock):
    from app.domain.enums import VisitFlag  # noqa: PLC0415
    from app.services.review_service import ReviewService  # noqa: PLC0415

    send(db, owner, sources["CAM-1"], "KL07AB1234", clock())
    send(db, owner, sources["CAM-1"], "KL07AB5678", clock(5))
    send(db, owner, sources["CAM-2"], "KL07AB1234", clock(10))
    send(db, owner, sources["CAM-2"], "KL07AB5678", clock(10))  # Bay 1 already occupied -> held, conflict
    item = db.scalar(select(ReviewItem).where(ReviewItem.kind == ReviewKind.BAY_CONFLICT))
    assert item is not None
    ReviewService(db, counter).approve(item.id, "positions checked")
    db.commit()
    assert not any(v.has_flag(VisitFlag.BAY_CONFLICT) for v in db.scalars(select(Visit)))


def test_registering_customer_after_arrival_confirms_open_visit_category(db, owner, counter, sources, clock):
    """Browser-test regression: camera visit (AI suggestion) -> staff register the customer with type CAR
    -> the open visit's category is CONFIRMED from the vehicle record and the bill is no longer pending."""
    send(db, owner, sources["CAM-1"], "KL07BB1234", clock(), vehicle_type="LORRY", vehicle_class="truck")
    v = db.scalar(select(Visit))
    assert v.vehicle_type_status == CS.SUGGESTED
    CustomerService(db, counter).register_walk_in(phone="9847012345", name="Anu", whatsapp_consent=True, plate="KL07BB1234", vehicle_type="CAR")
    db.commit()
    db.refresh(v)
    assert (v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source) == ("CAR", CS.CONFIRMED, SRC.VEHICLE_RECORD)
    walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    assert BillingService(db, counter).draft(v)["price_pending"] is False
