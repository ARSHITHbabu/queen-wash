"""Staff status changes, manual corrections, review resolution, billing rules."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.core.errors import Conflict, Forbidden, InvalidTransition, ValidationFailed
from app.domain.enums import PaymentMode, ReviewStatus, VisitFlag, VisitStatus
from app.models import Bill, ReviewItem, VisitStatusEvent
from app.services.billing_service import BillingService
from app.services.customer_service import CustomerService
from app.services.review_service import ReviewService
from app.services.visit_service import VisitService
from tests.test_recognition_flow import send, visits


def _walk(db, actor, v, *statuses):
    svc = VisitService(db, actor)
    for s in statuses:
        svc.staff_set_status(v.id, s)
        db.commit()
    db.refresh(v)
    return v


def test_manual_visit_and_normal_transitions(db, counter):
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    v = _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP)
    assert v.status == VisitStatus.READY_FOR_PICKUP
    hist = list(db.scalars(select(VisitStatusEvent).where(VisitStatusEvent.visit_id == v.id)))
    assert [h.to_status for h in hist][-3:] == ["WASH_STARTED", "WASH_COMPLETED", "READY_FOR_PICKUP"]
    assert all(h.user_id == counter.user_id for h in hist)


def test_manual_visit_without_plate_is_allowed(db, counter):
    v = VisitService(db, counter).create_manual(plate=None, vehicle_type="BIKE", notes="plate covered in mud")
    db.commit()
    assert v.plate_canonical is None and v.has_flag(VisitFlag.UNIDENTIFIED)


def test_skip_step_is_flagged(db, counter):
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    v = _walk(db, counter, v, VisitStatus.WASH_COMPLETED)
    assert v.has_flag(VisitFlag.MISSING_STEP)


def test_backward_move_requires_override_reason(db, counter):
    svc = VisitService(db, counter)
    v = svc.create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    with pytest.raises((InvalidTransition, ValidationFailed)):
        svc.staff_set_status(v.id, VisitStatus.WASH_STARTED)
    db.rollback()
    svc.staff_set_status(v.id, VisitStatus.WASH_STARTED, override=True, reason="Re-wash requested")
    db.commit()
    db.refresh(v)
    assert v.status == VisitStatus.WASH_STARTED and v.has_flag(VisitFlag.OVERRIDDEN)


def test_optimistic_concurrency(db, counter):
    svc = VisitService(db, counter)
    v = svc.create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    stale = v.version
    svc.staff_set_status(v.id, VisitStatus.WASH_STARTED, expected_version=stale)
    db.commit()
    with pytest.raises(Conflict):
        svc.staff_set_status(v.id, VisitStatus.WASH_COMPLETED, expected_version=stale)


def test_bay_staff_cannot_deliver(db, bay, counter):
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP)
    with pytest.raises((Forbidden, InvalidTransition)):
        VisitService(db, bay).staff_set_status(v.id, VisitStatus.DELIVERED)


def test_delivery_requires_paid_bill(db, counter):
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP)
    with pytest.raises((Conflict, InvalidTransition, ValidationFailed)):
        VisitService(db, counter).staff_set_status(v.id, VisitStatus.DELIVERED)
    db.rollback()
    bills = BillingService(db, counter)
    b = bills.create(v.id)
    bills.pay(b.id, PaymentMode.UPI)
    db.commit()
    _walk(db, counter, v, VisitStatus.DELIVERED)
    assert v.status == VisitStatus.DELIVERED and v.location == "EXITED" or v.delivered_at is not None


def test_bill_totals_sequence_and_gst(db, owner, counter):
    from app.services.settings_service import SettingsService

    svc = VisitService(db, counter)
    v1 = svc.create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    v2 = svc.create_manual(plate="KL01BY8401", vehicle_type="BIKE", notes=None)
    db.commit()
    for v in (v1, v2):
        _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    bills = BillingService(db, counter)
    b1 = bills.create(v1.id)
    db.commit()
    assert b1.subtotal_paise == 40000 and b1.tax_paise == 0 and b1.total_paise == 40000
    SettingsService(db, owner.branch_id).set_many({"billing.gst_enabled": True}, owner.user_id)
    db.commit()
    bills = BillingService(db, counter)  # settings are read per service instance (per request)
    b2 = bills.create(v2.id, [{"kind": "BASE", "description": "Bike wash", "quantity": 1, "unit_paise": 15000}, {"kind": "EXTRA", "description": "Polish", "quantity": 2, "unit_paise": 5000}])
    db.commit()
    assert b2.subtotal_paise == 25000
    assert b2.tax_paise == 4500 and b2.total_paise == 29500  # 18% GST
    r = bills.receipt(b2.id)
    assert r["cgst_paise"] + r["sgst_paise"] == 4500
    assert b2.sequence == b1.sequence + 1
    assert b1.bill_no.startswith("QW/") and b1.bill_no.endswith(f"{b1.sequence:06d}")


def test_one_active_bill_per_visit_and_cancel_needs_reason(db, counter):
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    bills = BillingService(db, counter)
    b = bills.create(v.id)
    db.commit()
    with pytest.raises(Conflict):
        bills.create(v.id)
    db.rollback()
    with pytest.raises(ValidationFailed):
        bills.cancel(b.id, "")
    db.rollback()
    bills.cancel(b.id, "wrong vehicle type")
    db.commit()
    b_new = bills.create(v.id)
    db.commit()
    assert b_new.id != b.id
    assert db.scalar(select(Bill).where(Bill.id == b.id)).status == "CANCELLED"


def test_review_confirm_plate_resolves_and_links(db, owner, counter, sources, clock):
    CustomerService(db, counter).register_walk_in(phone="9847012345", name="Anu", whatsapp_consent=True, plate="KL07AB1234", vehicle_type="CAR")
    db.commit()
    send(db, owner, sources["CAM-1"], "KL07AB1234", clock(), conf=0.4)
    item = db.scalar(select(ReviewItem))
    ReviewService(db, counter).confirm_plate(item.id, "KL07AB1234", "checked by eye")
    db.commit()
    db.refresh(item)
    (v,) = visits(db)
    assert item.status == ReviewStatus.RESOLVED
    assert v.customer_id is not None and not v.needs_review


def test_correct_plate_records_audit(db, counter):
    from app.models import AuditLog

    svc = VisitService(db, counter)
    v = svc.create_manual(plate="KL07AB1284", vehicle_type="CAR", notes=None)
    db.commit()
    svc.correct_plate(v.id, "KL07AB1234", reason="typo")
    db.commit()
    assert v.plate_canonical == "KL07AB1234"
    assert db.scalar(select(AuditLog).where(AuditLog.action.like("visit.%plate%")))


def test_visit_numbers_follow_the_visit_day_not_the_insert_day(db, counter):
    """Back-dated visits (uploaded footage) are numbered within their own local day."""
    from datetime import datetime, timedelta, timezone

    svc = VisitService(db, counter)
    now = datetime.now(timezone.utc)
    yesterday = now - timedelta(days=1)
    a = svc.create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None, occurred_at=yesterday)
    b = svc.create_manual(plate="KL01BY8401", vehicle_type="CAR", notes=None, occurred_at=now)
    db.commit()
    assert a.visit_no.endswith("-001") and b.visit_no.endswith("-001")
    assert a.visit_no != b.visit_no


@pytest.mark.parametrize("allowed, flag", [(True, VisitFlag.SKIPPED_BAY), (False, VisitFlag.MISSING_STEP)])
def test_bay1_only_wash_follows_allow_bay_skip_setting(db, counter, allowed, flag):
    from app.services.settings_service import SettingsService

    SettingsService(db, counter.branch_id).set_many({"workflow.allow_bay_skip": allowed}, None)
    db.commit()
    v = VisitService(db, counter).create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    v = _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    assert v.has_flag(flag)


def test_discounts_need_a_reason_and_counter_limit(db, owner, counter):
    svc = VisitService(db, counter)
    v = svc.create_manual(plate="KL07AB4444", vehicle_type="CAR", notes=None)
    db.commit()
    _walk(db, counter, v, VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED)
    base = {"kind": "BASE", "description": "Car wash", "quantity": 1, "unit_paise": 40000, "from_price_list": True}
    bills = BillingService(db, counter)
    with pytest.raises(ValidationFailed):  # discount without a reason
        bills.create(v.id, [base, {"kind": "ADJUSTMENT", "description": "Discount", "quantity": 1, "unit_paise": -4000}])
    db.rollback()
    with pytest.raises(Forbidden):  # zeroing the bill is beyond counter authority (audit M6)
        bills.create(v.id, [base, {"kind": "ADJUSTMENT", "description": "Discount", "quantity": 1, "unit_paise": -40000, "note": "friend"}])
    db.rollback()
    with pytest.raises(Forbidden):  # same, by cutting the BASE price and claiming it is from the price list
        bills.create(v.id, [{**base, "unit_paise": 100, "note": "regular"}])
    db.rollback()
    b = bills.create(v.id, [base, {"kind": "ADJUSTMENT", "description": "Loyalty", "quantity": 1, "unit_paise": -4000, "note": "10% loyalty"}])
    db.commit()
    assert b.total_paise == 36000
    assert [ln.from_price_list for ln in b.lines] == [True, False]
    BillingService(db, owner).update_lines(b.id, [base, {"kind": "ADJUSTMENT", "description": "Owner waiver", "quantity": 1, "unit_paise": -40000, "note": "complaint"}])
    db.commit()
    assert b.total_paise == 0  # the owner can
