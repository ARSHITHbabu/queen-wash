"""Retention (inactive-customer erasure, unregistered images) and KPI values checked against hand-computed numbers."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.clock import utcnow
from app.core.errors import Forbidden
from app.domain.enums import PaymentMode, VisitStatus
from app.models import AuditLog, Customer
from app.services.analytics_service import AnalyticsService
from app.services.billing_service import BillingService
from app.services.context import Actor
from app.services.customer_service import CustomerService
from app.services.retention_service import RetentionService
from app.services.visit_service import VisitService

IST = timezone(timedelta(hours=5, minutes=30))


def _customer(db, counter, phone, plate):
    c, _veh, _ = CustomerService(db, counter).register_walk_in(phone=phone, name="Test", whatsapp_consent=True, plate=plate, vehicle_type="CAR")
    db.commit()
    return c


def _age(db, customer, years: float):
    customer.created_at = utcnow() - timedelta(days=int(365 * years))
    db.commit()


# ------------------------------------------------------------------ inactive customers


def test_inactive_customers_are_erased_by_retention_and_audited(db, counter):
    old = _customer(db, counter, "9847000001", "KL07AB0001")
    recent = _customer(db, counter, "9847000002", "KL07AB0002")
    _age(db, old, 4)  # default retention.inactive_customer_years = 3
    _age(db, recent, 1)
    result = RetentionService(db, counter.branch_id).run()
    db.commit()
    db.refresh(old)
    db.refresh(recent)
    assert result["inactive_customers_erased"] == 1
    assert old.anonymised_at is not None and old.phone is None and old.name is None
    assert recent.anonymised_at is None and recent.phone
    log = db.scalar(select(AuditLog).where(AuditLog.action == "customer.anonymise", AuditLog.entity_id == str(old.id)))
    assert log is not None and "retention" in (log.reason or "")


def test_recent_visit_keeps_an_old_customer(db, counter):
    c = _customer(db, counter, "9847000003", "KL07AB0003")
    _age(db, c, 5)
    v = VisitService(db, counter).create_manual(plate="KL07AB0003", vehicle_type="CAR", notes=None)
    db.commit()
    assert v.customer_id == c.id
    _walk_to_delivered(db, counter, v)
    RetentionService(db, counter.branch_id).run()
    db.commit()
    db.refresh(c)
    assert c.anonymised_at is None  # visited today


def _walk_to_delivered(db, counter, v):
    svc = VisitService(db, counter)
    for s in (VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP):
        svc.staff_set_status(v.id, s)
        db.commit()
    bills = BillingService(db, counter)
    bills.pay(bills.create(v.id).id, PaymentMode.CASH)
    db.commit()
    svc.staff_set_status(v.id, VisitStatus.DELIVERED)
    db.commit()


def test_customer_with_open_visit_is_never_erased(db, counter):
    c = _customer(db, counter, "9847000004", "KL07AB0004")
    v = VisitService(db, counter).create_manual(plate="KL07AB0004", vehicle_type="CAR", notes=None)
    db.commit()
    # Make both the registration and the (still open) visit look ancient.
    _age(db, c, 6)
    v.arrived_at = utcnow() - timedelta(days=365 * 6)
    db.commit()
    assert CustomerService(db, Actor.system(counter.branch_id, "retention")).purge_inactive(3) == 0
    db.refresh(c)
    assert c.anonymised_at is None


def test_purge_inactive_refuses_human_actors(db, owner):
    with pytest.raises(Forbidden):
        CustomerService(db, owner).purge_inactive(3)


def test_retention_is_idempotent(db, counter):
    c = _customer(db, counter, "9847000005", "KL07AB0005")
    _age(db, c, 4)
    first = RetentionService(db, counter.branch_id).run()
    db.commit()
    second = RetentionService(db, counter.branch_id).run()
    db.commit()
    assert first["inactive_customers_erased"] == 1 and second["inactive_customers_erased"] == 0
    assert db.scalar(select(Customer).where(Customer.id == c.id)).anonymised_at is not None


# ------------------------------------------------------------------ KPI values


def _visit_at(db, counter, plate, vtype, arrive: datetime, start_min: int, done_min: int, ready_min: int, deliver_min: int, pay_paise: int | None):
    svc = VisitService(db, counter)
    v = svc.create_manual(plate=plate, vehicle_type=vtype, notes=None)
    db.commit()
    for s in (VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP):
        svc.staff_set_status(v.id, s)
        db.commit()
    if pay_paise is not None:
        bills = BillingService(db, counter)
        b = bills.create(v.id, [{"kind": "BASE", "description": "wash", "quantity": 1, "unit_paise": pay_paise}])
        bills.pay(b.id, PaymentMode.UPI)
        db.commit()
        b.paid_at = arrive + timedelta(minutes=deliver_min)
        svc.staff_set_status(v.id, VisitStatus.DELIVERED)
        db.commit()
    a = arrive.astimezone(timezone.utc)
    v.arrived_at = a
    v.wash_started_at = a + timedelta(minutes=start_min)
    v.wash_completed_at = a + timedelta(minutes=done_min)
    v.ready_at = a + timedelta(minutes=ready_min)
    if pay_paise is not None:
        v.delivered_at = a + timedelta(minutes=deliver_min)
    db.commit()
    return v


def test_kpis_match_hand_computed_values(db, counter):
    day = date(2026, 12, 10)  # a Thursday, opening hours 07:00-20:00 IST by default (780 min)
    t = datetime(2026, 12, 10, 9, 0, tzinfo=IST)
    # Visit A: wait 10, wash 20 (09:10-09:30), ready 09:35, delivered 09:50, paid Rs 400
    _visit_at(db, counter, "KL07AB1001", "CAR", t, 10, 30, 35, 50, 40000)
    # Visit B: wait 30, wash 40 (10:30-11:10), ready 11:15, delivered 11:40, paid Rs 250
    # (critical-fixes: was "SUV" - not a business category - which is not a business category; unknown categories are now rejected)
    _visit_at(db, counter, "KL07AB1002", "AUTO", t + timedelta(hours=1), 30, 70, 75, 100, 25000)
    # Visit C: wait 0, wash 26 (12:00-12:26), ready, not delivered, not paid
    _visit_at(db, counter, "KL07AB1003", "CAR", t + timedelta(hours=3), 0, 26, 30, 0, None)
    k = AnalyticsService(db, counter.branch_id).kpis(day, day)
    assert k["arrivals"] == 3 and k["cancelled"] == 0
    assert k["vehicles_washed"] == 3
    assert k["washed_by_type"] == {"CAR": 2, "AUTO": 1}
    assert k["delivered"] == 2
    assert k["revenue_paise"] == 65000 and k["bills_paid"] == 2 and k["avg_bill_paise"] == 32500
    assert k["wash_minutes"] == {"avg": 28.7, "median": 26.0, "n": 3}  # (20+40+26)/3
    assert k["wait_minutes"] == {"avg": 13.3, "median": 10.0, "n": 3}  # (10+30+0)/3
    assert k["on_site_minutes"]["n"] == 2 and k["on_site_minutes"]["avg"] == 75.0  # (50+100)/2
    assert k["ready_to_pickup_minutes"]["avg"] == 20.0  # (15+25)/2
    assert k["utilisation"]["opening_minutes"] == 780
    assert k["utilisation"]["wash_line_pct"] == round(100 * 86 / 780, 1)  # 11.0
    # Visits outside the range are not counted.
    assert AnalyticsService(db, counter.branch_id).kpis(date(2026, 12, 11), date(2026, 12, 11))["arrivals"] == 0


def test_passerby_plate_text_is_removed_after_the_retention_period(db, counter, sources):
    from app.models import RecognitionEvent

    old = RecognitionEvent(
        branch_id=counter.branch_id, event_uid="t-passerby-1", source_id=sources["CAM-1"].id, source_role="ENTRY", event_type="PLATE", method="ANPR",
        origin="AUTOMATIC", plate_raw="KL07ZZ9999", plate_canonical="KL07ZZ9999", captured_at=utcnow() - timedelta(days=40),
        received_at=utcnow() - timedelta(days=40), processing_status="IGNORED", outcome="ignored KL07ZZ9999",
    )
    recent = RecognitionEvent(
        branch_id=counter.branch_id, event_uid="t-passerby-2", source_id=sources["CAM-1"].id, source_role="ENTRY", event_type="PLATE", method="ANPR",
        origin="AUTOMATIC", plate_raw="KL07ZZ8888", plate_canonical="KL07ZZ8888", captured_at=utcnow(), received_at=utcnow(), processing_status="IGNORED",
    )
    db.add_all([old, recent])
    db.commit()
    res = RetentionService(db, counter.branch_id).run()  # default unregistered_read_days = 30
    db.commit()
    db.refresh(old)
    db.refresh(recent)
    assert res["passerby_plates"] == 1
    assert old.plate_raw is None and old.plate_canonical is None and "KL07ZZ9999" not in (old.outcome or "")
    assert recent.plate_canonical == "KL07ZZ8888"
