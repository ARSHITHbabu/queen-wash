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


# ------------------------------------------------------------ duplicate-send protection
from datetime import timedelta  # noqa: E402

from app.core.clock import utcnow  # noqa: E402
from app.notifications.providers import MockProvider, SendResult  # noqa: E402


class _Recording(MockProvider):
    def __init__(self, result=None, crash=False):
        super().__init__()
        self.calls, self.result, self.crash = 0, result, crash

    def send_template(self, **kw):
        self.calls += 1
        if self.crash:
            raise KeyboardInterrupt("process killed during the provider call")
        return self.result or super().send_template(**kw)


def _svc(db, owner, provider):
    s = NotificationService(db, owner)
    s._provider = provider
    return s


def test_crash_during_send_is_not_resent_but_flagged_uncertain(db, counter, owner):
    from app.models import SystemAlert as Alert

    _ready_visit(db, counter)
    crashing = _Recording(crash=True)
    try:
        _svc(db, owner, crashing).dispatch_due(commit_each=True)
    except KeyboardInterrupt:
        db.rollback()  # the uncommitted outcome is lost, as in a real crash
    (n,) = _ready_msgs(db)
    db.refresh(n)
    assert n.status == NotificationStatus.SENDING and crashing.calls == 1  # the claim survived the crash

    later = _Recording()
    _svc(db, owner, later).dispatch_due(commit_each=True)  # soon after restart: claim not stale yet
    db.refresh(n)
    assert n.status == NotificationStatus.SENDING and later.calls == 0

    n.updated_at = utcnow() - timedelta(minutes=5)
    db.commit()
    _svc(db, owner, later).dispatch_due(commit_each=True)
    db.refresh(n)
    assert n.status == NotificationStatus.UNCERTAIN
    assert later.calls == 0  # never automatically re-sent
    assert db.scalar(select(Alert).where(Alert.entity == "notification", Alert.entity_id == n.id)) is not None


def test_ambiguous_provider_result_is_not_retried(db, counter, owner):
    _ready_visit(db, counter)
    p = _Recording(result=SendResult(ok=False, error="read timeout, outcome unknown", ambiguous=True))
    svc = _svc(db, owner, p)
    for _ in range(3):
        svc.dispatch_due(commit_each=True)
    (n,) = _ready_msgs(db)
    assert n.status == NotificationStatus.UNCERTAIN and p.calls == 1


def test_whatsapp_provider_classifies_network_errors(monkeypatch):
    import httpx

    from app.notifications.providers import WhatsAppCloudProvider

    class S:
        whatsapp_phone_number_id, whatsapp_access_token, whatsapp_app_secret, whatsapp_api_version = "1", "t", "s", "v21.0"

    prov = WhatsAppCloudProvider(S())
    kw = dict(to_e164="+919847012345", template_name="ready", language="en", params=[], preview="")

    def raiser(exc):
        def _post(*a, **k):
            raise exc

        return _post

    monkeypatch.setattr(httpx, "post", raiser(httpx.ConnectError("refused")))
    r = prov.send_template(**kw)
    assert not r.ok and not r.ambiguous  # nothing reached WhatsApp: safe to retry
    monkeypatch.setattr(httpx, "post", raiser(httpx.ReadTimeout("slow")))
    r = prov.send_template(**kw)
    assert not r.ok and r.ambiguous  # may have been sent: staff decide
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(503, text="unavailable"))
    assert prov.send_template(**kw).ambiguous


def test_erasure_removes_phone_from_status_payloads_and_unmatched_replies(db, counter, owner):
    import json

    from app.models import InboundMessage, NotificationEvent

    c, v = _ready_visit(db, counter)
    NotificationService(db, owner).dispatch_due()
    db.commit()
    (n,) = _ready_msgs(db)
    db.add(NotificationEvent(branch_id=c.branch_id, notification_id=n.id, status="DELIVERED", detail="webhook", payload={"recipient_id": "919847012345"}))
    db.add(InboundMessage(branch_id=c.branch_id, provider_message_id="x-unmatched", from_phone=c.phone, body="who is this?", matched_customer_id=None))
    db.commit()
    CustomerService(db, owner).anonymise(c.id, "customer request")
    db.commit()
    payloads = json.dumps([e.payload for e in db.scalars(select(NotificationEvent))])
    assert "9847012345" not in payloads
    assert all(m.from_phone is None for m in db.scalars(select(InboundMessage)))
