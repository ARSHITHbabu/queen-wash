"""Notification business rules (NOT-01..07, AC-6/7/8).

Rows are inserted in the same transaction as the business change that caused them
(transactional outbox) and delivered by the scheduler's dispatch loop, so a crash
between commit and send loses nothing and a rollback sends nothing.
"""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import tz, utcnow
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.events import emit
from app.domain.enums import (
    NOTIFICATION_STATUS_RANK,
    AlertKind,
    ConsentAction,
    ConsentMethod,
    ConsentPurpose,
    NotificationStatus,
    NotificationTemplate,
    VisitFlag,
    VisitStatus,
)
from app.domain.phone import normalise_indian_mobile
from app.models import (
    Bill,
    Branch,
    ConsentRecord,
    Customer,
    InboundMessage,
    MessageTemplate,
    Notification,
    NotificationEvent,
    Vehicle,
    Visit,
)
from app.notifications.providers import MockProvider, NotificationProvider, get_provider
from app.services import audit_service
from app.services.context import Actor
from app.services.settings_service import SettingsService

log = logging.getLogger(__name__)

VEHICLE_WORDS = {"CAR": "car", "BIKE": "bike", "LORRY": "lorry", "AUTO": "auto", "BUS": "bus", "VAN": "van", "OTHER": "vehicle"}

DEFAULT_TEMPLATES: list[dict[str, Any]] = [
    {
        "code": NotificationTemplate.CHECK_IN,
        "provider_template_name": "checkin_v1",
        "body": "Hi {{name}}, your {{vehicle_type}} {{plate}} has been checked in at Queen Wash at {{time}}. "
        "We'll message you when it's ready. Reply STOP to stop these updates.",
        "params": ["name", "vehicle_type", "plate", "time"],
    },
    {
        "code": NotificationTemplate.READY,
        "provider_template_name": "ready_v1",
        "body": "Hi {{name}}, your {{vehicle_type}} {{plate}} is washed and ready for pickup at Queen Wash. Thank you! "
        "Reply STOP to stop these updates.",
        "params": ["name", "vehicle_type", "plate"],
    },
    {
        "code": NotificationTemplate.RECEIPT,
        "provider_template_name": "receipt_v1",
        "body": "Queen Wash receipt {{bill_no}} for {{plate}}: Rs {{amount}} paid by {{mode}} on {{date}}. Thank you for visiting.",
        "params": ["bill_no", "plate", "amount", "mode", "date"],
    },
    {
        "code": NotificationTemplate.OPT_OUT_CONFIRM,
        "provider_template_name": "optout_confirm_v1",
        "body": "You will not receive updates from Queen Wash. Reply START to rejoin.",
        "params": [],
    },
]

STOP_WORDS = {"STOP", "UNSUBSCRIBE", "STOP ALL", "OPT OUT", "OPTOUT"}
START_WORDS = {"START", "SUBSCRIBE", "UNSTOP"}


def render(body: str, values: dict[str, str]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values.get(m.group(1), ""), body)


class NotificationService:
    def __init__(self, db: Session, actor: Actor, provider: NotificationProvider | None = None) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id
        self.settings = SettingsService(db, actor.branch_id)
        self._provider = provider

    @property
    def provider(self) -> NotificationProvider:
        return self._provider or get_provider()

    # ------------------------------------------------------------------ templates
    def template(self, code: str, language: str) -> MessageTemplate | None:
        t = self.db.scalar(
            select(MessageTemplate).where(MessageTemplate.branch_id == self.branch_id, MessageTemplate.code == code, MessageTemplate.language == language)
        )
        if t is None and language != "en":
            t = self.template(code, "en")
        return t

    def ensure_default_templates(self) -> None:
        for d in DEFAULT_TEMPLATES:
            if not self.template(d["code"], "en"):
                self.db.add(MessageTemplate(branch_id=self.branch_id, language="en", **d))

    # ------------------------------------------------------------------ gates
    def eligibility(self, customer: Customer | None, visit: Visit | None, code: str) -> str | None:
        """Return a reason the message must NOT be sent, or None if allowed (NOT-02, AC-8)."""
        if customer is None:
            return "vehicle is not registered to a customer"
        if customer.anonymised_at:
            return "customer data erased"
        if not customer.phone:
            return "customer has no phone number"
        if not customer.whatsapp_consent or customer.opted_out_at:
            return "customer has not consented to WhatsApp messages"
        if visit is not None and code in (NotificationTemplate.READY, NotificationTemplate.CHECK_IN):
            if visit.has_flag(VisitFlag.NEEDS_REVIEW) or visit.has_flag(VisitFlag.UNIDENTIFIED):
                return "visit needs review (plate not confirmed)"
            if visit.status == VisitStatus.CANCELLED:
                return "visit cancelled"
            if code == NotificationTemplate.READY and visit.status != VisitStatus.READY_FOR_PICKUP:
                return f"visit is {visit.status}, not ready"
        return None

    def _values(self, code: str, visit: Visit | None, customer: Customer, bill: Bill | None) -> dict[str, str]:
        branch = self.db.get(Branch, self.branch_id)
        zone = tz(branch.timezone if branch else None)
        vt = visit.vehicle_type if visit else (bill.vehicle_type_snapshot if bill else None)
        if visit and visit.vehicle_type_status != "CONFIRMED":
            vt = None  # never tell a customer an unconfirmed AI guess ("your lorry"); say "vehicle"
        if visit and visit.vehicle_id:
            v = self.db.get(Vehicle, visit.vehicle_id)
            vt = v.vehicle_type if v else vt
        values = {
            "name": customer.name or "there",
            "vehicle_type": VEHICLE_WORDS.get(vt or "OTHER", "vehicle"),
            "plate": (visit.plate_display if visit else None) or (bill.plate_snapshot if bill else "") or "",
            "time": (visit.arrived_at or utcnow()).astimezone(zone).strftime("%I:%M %p") if visit else "",
        }
        if bill:
            values.update(
                bill_no=bill.bill_no,
                plate=bill.plate_snapshot or values["plate"],
                amount=f"{bill.total_paise / 100:,.2f}",
                mode=(bill.payment_mode or "").title() or "-",
                date=(bill.paid_at or bill.created_at).astimezone(zone).strftime("%d %b %Y"),
            )
        return values

    def enqueue(
        self,
        code: str,
        *,
        visit: Visit | None = None,
        customer: Customer | None = None,
        bill: Bill | None = None,
        manual: bool = False,
    ) -> tuple[Notification | None, str | None]:
        if customer is None and visit is not None and visit.customer_id:
            customer = self.db.get(Customer, visit.customer_id)
        if customer is None and bill is not None and bill.customer_id:
            customer = self.db.get(Customer, bill.customer_id)
        reason = self.eligibility(customer, visit, code)
        if reason:
            log.info("notification %s skipped: %s", code, reason)
            return None, reason
        assert customer is not None
        language = self.settings.get("notifications.language")
        tmpl = self.template(code, language)
        if tmpl is None or not tmpl.enabled:
            return None, "template disabled"
        anchor = f"visit:{visit.id}" if visit is not None else f"bill:{bill.id}" if bill is not None else f"customer:{customer.id}"
        if bill is not None and code == NotificationTemplate.RECEIPT:
            anchor = f"bill:{bill.id}"
        existing_groups = self.db.scalar(
            select(func.max(Notification.send_group)).where(Notification.dedup_key.like(f"{anchor}:{code}:g%"))
        )
        if existing_groups and not manual:
            # NOT-05: never send the same message twice automatically.
            return None, "already sent for this visit"
        group = (existing_groups or 0) + 1
        values = self._values(code, visit, customer, bill)
        n = Notification(
            branch_id=self.branch_id,
            visit_id=visit.id if visit else (bill.visit_id if bill else None),
            customer_id=customer.id,
            bill_id=bill.id if bill else None,
            template_code=code,
            language=tmpl.language,
            to_phone=customer.phone,
            params=[values.get(p, "") for p in tmpl.params],
            rendered_body=render(tmpl.body, values),
            provider=self.provider.name,
            is_simulated=self.provider.is_simulated,
            status=NotificationStatus.QUEUED,
            max_attempts=int(self.settings.get("notifications.max_attempts")),
            next_attempt_at=utcnow(),
            send_group=group,
            dedup_key=f"{anchor}:{code}:g{group}",
            created_by=self.actor.user_id,
        )
        self.db.add(n)
        try:
            with self.db.begin_nested():
                self.db.flush()
        except IntegrityError:
            return None, "duplicate"
        self._event(n, NotificationStatus.QUEUED, "queued" + (" (manual resend)" if manual else ""))
        emit(self.db, "notification.created", {"id": n.id, "visit_id": n.visit_id, "status": n.status}, self.branch_id)
        return n, None

    # ------------------------------------------------------------------ triggers
    def on_visit_arrived(self, visit: Visit) -> None:
        if self.settings.get("notifications.checkin_enabled"):
            self.enqueue(NotificationTemplate.CHECK_IN, visit=visit)

    def on_visit_ready(self, visit: Visit) -> None:
        if self.settings.get("notifications.ready_enabled"):
            self.enqueue(NotificationTemplate.READY, visit=visit)

    def on_bill_paid(self, bill: Bill) -> None:
        if self.settings.get("notifications.receipt_enabled"):
            self.enqueue(NotificationTemplate.RECEIPT, bill=bill)

    def cancel_queued_for_visit(self, visit_id: int, reason: str) -> None:
        for n in self.db.scalars(select(Notification).where(Notification.visit_id == visit_id, Notification.status == NotificationStatus.QUEUED)):
            n.status, n.error = NotificationStatus.CANCELLED, reason
            self._event(n, NotificationStatus.CANCELLED, reason)

    # ------------------------------------------------------------------ manual actions
    def resend(self, notification_id: int) -> Notification:
        old = self.get(notification_id)
        visit = self.db.get(Visit, old.visit_id) if old.visit_id else None
        bill = self.db.get(Bill, old.bill_id) if old.bill_id else None
        customer = self.db.get(Customer, old.customer_id) if old.customer_id else None
        n, reason = self.enqueue(old.template_code, visit=visit, customer=customer, bill=bill, manual=True)
        if n is None:
            raise Conflict(f"Cannot resend: {reason}")
        audit_service.record(self.db, self.actor, "notification.resend", "notification", n.id, old={"from": old.id})
        return n

    def send_receipt(self, bill: Bill) -> Notification:
        n, reason = self.enqueue(NotificationTemplate.RECEIPT, bill=bill, manual=True)
        if n is None:
            raise Conflict(f"Cannot send receipt: {reason}")
        audit_service.record(self.db, self.actor, "notification.receipt", "bill", bill.id)
        return n

    def get(self, notification_id: int) -> Notification:
        n = self.db.get(Notification, notification_id)
        if not n or n.branch_id != self.branch_id:
            raise NotFound("Notification not found")
        return n

    # ------------------------------------------------------------------ delivery
    def _event(self, n: Notification, status: str, detail: str | None = None, payload: dict | None = None) -> None:
        self.db.add(NotificationEvent(branch_id=n.branch_id, notification_id=n.id, status=status, detail=detail, payload=payload))

    # A SENDING claim older than this was interrupted (crash / kill during the provider call).
    STALE_SENDING = timedelta(minutes=2)

    def dispatch_due(self, limit: int = 20, *, commit_each: bool = False) -> int:
        """Send queued messages whose time has come. Called by the scheduler.

        Delivery is at-most-once from this service's side, not exactly-once: with ``commit_each``
        (the scheduler) each message is claimed as SENDING and committed *before* the provider
        call. If the process dies during the call the claim stays SENDING; the next run marks it
        UNCERTAIN and alerts staff instead of resending it (which could duplicate the message).
        Ambiguous provider outcomes (timeouts after the request was sent, HTTP 5xx) are handled
        the same way. Only failures where nothing can have been sent are retried."""
        now = utcnow()
        self._expire_stale_claims(now)
        due = list(
            self.db.scalars(
                select(Notification)
                .where(Notification.branch_id == self.branch_id, Notification.status == NotificationStatus.QUEUED, Notification.next_attempt_at <= now)
                .order_by(Notification.next_attempt_at)
                .limit(limit)
            )
        )
        for n in due:
            self._deliver(n, commit_claim=commit_each)
            if commit_each:
                self.db.commit()
        return len(due)

    def _expire_stale_claims(self, now) -> None:
        stale = self.db.scalars(
            select(Notification).where(
                Notification.branch_id == self.branch_id,
                Notification.status == NotificationStatus.SENDING,
                Notification.updated_at <= now - self.STALE_SENDING,
            )
        ).all()
        for n in stale:
            self._mark_uncertain(n, "interrupted while sending (process stopped during the provider call); it may or may not have been sent")

    def _mark_uncertain(self, n: Notification, why: str) -> None:
        n.status, n.error = NotificationStatus.UNCERTAIN, why
        self._event(n, NotificationStatus.UNCERTAIN, why)
        from app.services.alert_service import AlertService

        AlertService(self.db, self.branch_id).raise_alert(
            AlertKind.NOTIFICATION_FAILED,
            f"WhatsApp {n.template_code} message to the customer may not have been sent ({why}). Check with the customer; use Resend only if needed.",
            entity="notification",
            entity_id=n.id,
            dedup_key=f"notif-uncertain:{n.id}",
        )
        emit(self.db, "notification.updated", {"id": n.id, "visit_id": n.visit_id, "status": n.status}, self.branch_id)

    def _deliver(self, n: Notification, *, commit_claim: bool = False) -> None:
        customer = self.db.get(Customer, n.customer_id) if n.customer_id else None
        visit = self.db.get(Visit, n.visit_id) if n.visit_id and n.template_code != NotificationTemplate.RECEIPT else None
        # Gates re-checked right before sending (consent may have been withdrawn meanwhile).
        if n.template_code != NotificationTemplate.OPT_OUT_CONFIRM:
            reason = self.eligibility(customer, visit, n.template_code)
            if reason:
                n.status, n.error = NotificationStatus.CANCELLED, f"not sent: {reason}"
                self._event(n, NotificationStatus.CANCELLED, n.error)
                emit(self.db, "notification.updated", {"id": n.id, "status": n.status}, self.branch_id)
                return
        if not n.to_phone:
            n.status, n.error = NotificationStatus.CANCELLED, "no phone number"
            return
        tmpl = self.template(n.template_code, n.language)
        provider = self.provider
        if isinstance(provider, MockProvider):
            provider.fail_suffix = self.settings.get("notifications.mock_failure_phone_suffix") or None
        n.attempts += 1
        n.status = NotificationStatus.SENDING
        n.updated_at = utcnow()
        if commit_claim:
            self.db.commit()  # claim is durable before anything leaves the building
        res = provider.send_template(
            to_e164=n.to_phone,
            template_name=tmpl.provider_template_name if tmpl else n.template_code.lower(),
            language=n.language,
            params=n.params,
            preview=n.rendered_body,
        )
        now = utcnow()
        if res.ok:
            n.status, n.sent_at, n.provider_message_id, n.error = NotificationStatus.SENT, now, res.message_id, None
            self._event(n, NotificationStatus.SENT, "accepted by provider" + (" (SIMULATED)" if provider.is_simulated else ""))
            if res.simulated_delivery:
                n.status, n.delivered_at = NotificationStatus.DELIVERED, now
                self._event(n, NotificationStatus.DELIVERED, "SIMULATED delivery receipt from mock provider")
        elif res.ambiguous:
            self._mark_uncertain(n, res.error or "outcome unknown")
            return
        else:
            n.status = NotificationStatus.QUEUED
            n.error, n.error_permanent = res.error, res.permanent
            if res.permanent or n.attempts >= n.max_attempts:
                n.status, n.failed_at = NotificationStatus.FAILED, now
                self._event(n, NotificationStatus.FAILED, res.error)
                self._raise_failure_alert(n)
            else:
                backoff = self.settings.get("notifications.retry_backoff_seconds") or [30]
                delay = backoff[min(n.attempts - 1, len(backoff) - 1)]
                n.next_attempt_at = now + timedelta(seconds=int(delay))
                self._event(n, "RETRY_SCHEDULED", f"attempt {n.attempts} failed: {res.error}")
        emit(self.db, "notification.updated", {"id": n.id, "visit_id": n.visit_id, "status": n.status}, self.branch_id)

    def _raise_failure_alert(self, n: Notification) -> None:
        from app.services.alert_service import AlertService

        AlertService(self.db, self.branch_id).raise_alert(
            AlertKind.NOTIFICATION_FAILED,
            f"WhatsApp {n.template_code} message failed after {n.attempts} attempt(s): {n.error}",
            entity="notification",
            entity_id=n.id,
            dedup_key=f"notif-failed:{n.id}",
        )

    # ------------------------------------------------------------------ webhooks
    def apply_status_update(self, provider_message_id: str, status: str, error: str | None = None, payload: dict | None = None) -> bool:
        n = self.db.scalar(select(Notification).where(Notification.provider_message_id == provider_message_id))
        if n is None:
            return False
        status = status.upper()
        now = utcnow()
        if status == NotificationStatus.FAILED:
            n.status, n.failed_at, n.error = NotificationStatus.FAILED, now, error or "failed (webhook)"
            self._raise_failure_alert(n)
        elif status in NOTIFICATION_STATUS_RANK:
            # Status only moves forward: QUEUED -> SENT -> DELIVERED -> READ.
            if NOTIFICATION_STATUS_RANK[NotificationStatus(status)] > NOTIFICATION_STATUS_RANK.get(NotificationStatus(n.status), -1):
                n.status = status
                if status == NotificationStatus.DELIVERED:
                    n.delivered_at = now
                elif status == NotificationStatus.READ:
                    n.read_at = now
                    n.delivered_at = n.delivered_at or now
        self._event(n, status, error, payload)
        emit(self.db, "notification.updated", {"id": n.id, "visit_id": n.visit_id, "status": n.status}, self.branch_id)
        return True

    def handle_inbound(self, *, provider_message_id: str, from_phone: str, body: str, simulated: bool = False) -> InboundMessage:
        """NOT-06: STOP withdraws consent and stops all messages; START re-grants."""
        existing = self.db.scalar(select(InboundMessage).where(InboundMessage.provider_message_id == provider_message_id))
        if existing:
            return existing
        e164 = normalise_indian_mobile(from_phone) or from_phone
        customer = self.db.scalar(select(Customer).where(Customer.branch_id == self.branch_id, Customer.phone == e164))
        text = (body or "").strip().upper()
        action = "NONE"
        if customer and text in STOP_WORDS:
            action = "OPT_OUT"
            if customer.whatsapp_consent:
                self._consent(customer, ConsentAction.WITHDRAW, ConsentMethod.WHATSAPP_STOP)
                # One confirmation reply is allowed (service message in response to the user).
                self._enqueue_optout_confirm(customer)
        elif customer and text in START_WORDS:
            action = "OPT_IN"
            if not customer.whatsapp_consent:
                self._consent(customer, ConsentAction.GRANT, ConsentMethod.WHATSAPP_START)
        msg = InboundMessage(
            branch_id=self.branch_id,
            provider_message_id=provider_message_id,
            from_phone=e164,
            body=body,
            matched_customer_id=customer.id if customer else None,
            action=action,
            is_simulated=simulated,
        )
        self.db.add(msg)
        if customer and action != "NONE":
            audit_service.record(self.db, Actor.system(self.branch_id, "whatsapp"), f"customer.{action.lower()}", "customer", customer.id, new={"via": "whatsapp reply"})
            emit(self.db, "customer.updated", {"id": customer.id}, self.branch_id)
        return msg

    def _consent(self, c: Customer, action: ConsentAction, method: ConsentMethod) -> None:
        now = utcnow()
        self.db.add(ConsentRecord(branch_id=c.branch_id, customer_id=c.id, purpose=ConsentPurpose.WHATSAPP_SERVICE, action=action, method=method, created_at=now))
        if action == ConsentAction.WITHDRAW:
            c.whatsapp_consent, c.opted_out_at = False, now
            for n in self.db.scalars(select(Notification).where(Notification.customer_id == c.id, Notification.status == NotificationStatus.QUEUED)):
                n.status, n.error = NotificationStatus.CANCELLED, "customer replied STOP"
                self._event(n, NotificationStatus.CANCELLED, n.error)
        else:
            c.whatsapp_consent, c.consent_at, c.consent_source, c.opted_out_at = True, now, method, None

    def _enqueue_optout_confirm(self, customer: Customer) -> None:
        tmpl = self.template(NotificationTemplate.OPT_OUT_CONFIRM, "en")
        if not tmpl or not tmpl.enabled or not customer.phone:
            return
        count = self.db.scalar(select(func.count()).where(Notification.dedup_key.like(f"customer:{customer.id}:OPT_OUT_CONFIRM:%"))) or 0
        n = Notification(
            branch_id=self.branch_id,
            customer_id=customer.id,
            template_code=NotificationTemplate.OPT_OUT_CONFIRM,
            language="en",
            to_phone=customer.phone,
            params=[],
            rendered_body=tmpl.body,
            provider=self.provider.name,
            is_simulated=self.provider.is_simulated,
            status=NotificationStatus.QUEUED,
            next_attempt_at=utcnow(),
            send_group=count + 1,
            dedup_key=f"customer:{customer.id}:OPT_OUT_CONFIRM:g{count + 1}",
        )
        self.db.add(n)

    # ------------------------------------------------------------------ queries
    def list(self, *, status: str | None = None, visit_id: int | None = None, customer_id: int | None = None, limit: int = 100, offset: int = 0):
        stmt = select(Notification).where(Notification.branch_id == self.branch_id)
        if status:
            stmt = stmt.where(Notification.status == status)
        if visit_id:
            stmt = stmt.where(Notification.visit_id == visit_id)
        if customer_id:
            stmt = stmt.where(Notification.customer_id == customer_id)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        return list(self.db.scalars(stmt.order_by(Notification.created_at.desc()).limit(limit).offset(offset))), total

    def events(self, notification_id: int) -> list[NotificationEvent]:
        self.get(notification_id)
        return list(self.db.scalars(select(NotificationEvent).where(NotificationEvent.notification_id == notification_id).order_by(NotificationEvent.created_at)))

    def update_template(self, template_id: int, updates: dict[str, Any]) -> MessageTemplate:
        t = self.db.get(MessageTemplate, template_id)
        if not t or t.branch_id != self.branch_id:
            raise NotFound("Template not found")
        if "body" in updates:
            missing = [p for p in (updates.get("params") or t.params) if "{{" + p + "}}" not in updates["body"]]
            if missing:
                raise ValidationFailed(f"Template body must use variables: {', '.join(missing)}")
        old, new = audit_service.diff(t, ["body", "provider_template_name", "enabled", "params"], updates)
        for k, v in new.items():
            setattr(t, k, v)
        if new:
            audit_service.record(self.db, self.actor, "template.update", "message_template", t.id, old=old, new=new)
        return t

    def create_template(self, data: dict[str, Any]) -> MessageTemplate:
        if self.template(data["code"], data["language"]) and self.template(data["code"], data["language"]).language == data["language"]:
            raise Conflict("Template for this code and language already exists")
        t = MessageTemplate(branch_id=self.branch_id, **data)
        self.db.add(t)
        self.db.flush()
        audit_service.record(self.db, self.actor, "template.create", "message_template", t.id, new=data)
        return t
