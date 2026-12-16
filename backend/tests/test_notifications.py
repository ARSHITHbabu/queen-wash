"""WhatsApp notification rules with the mock provider (scenario I).

The mock provider never delivers anything; its statuses are flagged ``is_simulated``.
"""

from __future__ import annotations

from sqlalchemy import select

from app.domain.enums import NotificationStatus, VisitStatus
from app.models import Customer, Notification
from app.services.customer_service import CustomerService
from app.services.notification_service import NotificationService
from app.services.visit_service import VisitService


def _ready_visit(db, counter, consent=True, phone="9847012345"):
    c, veh, _ = CustomerService(db, counter).register_walk_in(phone=phone, name="Anu", whatsapp_consent=consent, plate="KL07AB1234", vehicle_type="CAR")
    db.commit()
    svc = VisitService(db, counter)
    v = svc.create_manual(plate="KL07AB1234", vehicle_type="CAR", notes=None)
    db.commit()
    for s in (VisitStatus.WASH_STARTED, VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP):
        svc.staff_set_status(v.id, s)
        db.commit()
    return c, v


def _ready_msgs(db):
    return list(db.scalars(select(Notification).where(Notification.template_code == "READY")))


def test_ready_message_queued_once_and_simulated(db, counter, owner):
    c, v = _ready_visit(db, counter)
    msgs = _ready_msgs(db)
    assert len(msgs) == 1
    n = msgs[0]
    assert n.status == NotificationStatus.QUEUED
    NotificationService(db, owner).dispatch_due()
    db.commit()
    db.refresh(n)
    assert n.is_simulated is True  # mock provider: never a real delivery
    assert n.status in (NotificationStatus.SENT, NotificationStatus.DELIVERED)
    assert n.provider == "mock"


def test_no_message_without_consent(db, counter):
    _ready_visit(db, counter, consent=False)
    assert _ready_msgs(db) == []


def test_stop_reply_withdraws_consent_and_cancels_queue(db, counter, owner):
    c, v = _ready_visit(db, counter)
    svc = NotificationService(db, owner)
    svc.handle_inbound(provider_message_id="sim-1", from_phone="+919847012345", body="STOP", simulated=True)
    db.commit()
    db.refresh(c)
    assert c.whatsapp_consent is False
    assert all(n.status == NotificationStatus.CANCELLED for n in _ready_msgs(db))


def test_mock_failure_suffix_records_failure(db, counter, owner):
    _ready_visit(db, counter, phone="9847010000")  # numbers ending 0000 simulate a failure
    svc = NotificationService(db, owner)
    for _ in range(5):
        svc.dispatch_due()
        db.commit()
        for n in _ready_msgs(db):
            n.next_attempt_at = None  # skip back-off for the test
        db.commit()
    (n,) = _ready_msgs(db)
    assert n.status in (NotificationStatus.FAILED, NotificationStatus.QUEUED)
    assert n.attempts >= 1 and n.error


def test_anonymised_customer_not_messaged(db, counter, owner):
    c, v = _ready_visit(db, counter)
    CustomerService(db, owner).anonymise(c.id, "customer request")
    db.commit()
    NotificationService(db, owner).dispatch_due()
    db.commit()
    c2 = db.get(Customer, c.id)
    assert c2.phone is None
    assert all(n.status != NotificationStatus.SENT for n in _ready_msgs(db))


def test_anonymise_erases_personal_data_from_audit_log(db, counter, owner):
    import json

    from app.models import AuditLog

    c, _ = _ready_visit(db, counter)
    CustomerService(db, counter).update(c.id, {"name": "Anu Thomas", "phone": "9847099999"})
    db.commit()
    CustomerService(db, owner).anonymise(c.id, "customer request")
    db.commit()
    dump = json.dumps([[r.old_value, r.new_value] for r in db.scalars(select(AuditLog))])
    for secret in ("Anu", "9847012345", "9847099999"):
        assert secret not in dump, secret
    assert db.scalar(select(AuditLog).where(AuditLog.action == "customer.update")) is not None  # history kept
