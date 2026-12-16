"""WhatsApp notifications: outbox list, resend, templates, simulated inbound, Cloud API webhook."""

from __future__ import annotations

import json
import logging
import uuid

from starlette.concurrency import run_in_threadpool
from fastapi import APIRouter, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB, CounterUp, Owner
from app.api.serialize import cols, notification_out
from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden
from app.core.security import constant_time_equals
from app.models import Branch, MessageTemplate
from app.notifications.providers import WhatsAppCloudProvider, get_provider
from app.services.context import Actor
from app.services.notification_service import NotificationService

log = logging.getLogger(__name__)
router = APIRouter(tags=["notifications"])


@router.get("/notifications")
def list_notifications(
    cur: CounterUp, db: DB, status: str | None = None, visit_id: int | None = None, customer_id: int | None = None,
    limit: int = Query(100, le=500), offset: int = 0,
):
    items, total = NotificationService(db, cur.actor).list(status=status, visit_id=visit_id, customer_id=customer_id, limit=limit, offset=offset)
    p = get_provider()
    return {
        "items": [notification_out(n, cur.role) for n in items],
        "total": total,
        "provider": {"name": getattr(p, "name", type(p).__name__), "is_simulated": bool(getattr(p, "is_simulated", False))},
    }


@router.get("/notifications/{notification_id}")
def get_notification(notification_id: int, cur: CounterUp, db: DB):
    svc = NotificationService(db, cur.actor)
    n = svc.get(notification_id)
    return {**notification_out(n, cur.role), "events": [cols(e) for e in svc.events(n.id)]}


@router.post("/notifications/{notification_id}/resend", status_code=201)
def resend(notification_id: int, cur: CounterUp, db: DB):
    n = NotificationService(db, cur.actor).resend(notification_id)
    db.commit()
    return notification_out(n, cur.role)


class InboundIn(BaseModel):
    phone: str = Field(max_length=20)
    body: str = Field(min_length=1, max_length=500)


@router.post("/notifications/simulate-inbound")
def simulate_inbound(body: InboundIn, cur: Owner, db: DB):
    """Mock provider only: simulate a customer replying STOP/START to test opt-out handling."""
    if not getattr(get_provider(), "is_simulated", False):
        raise Conflict("Inbound simulation is only available with the mock provider")
    m = NotificationService(db, cur.actor).handle_inbound(provider_message_id=f"sim-{uuid.uuid4().hex}", from_phone=body.phone, body=body.body, simulated=True)
    db.commit()
    return cols(m)


# ----------------------------------------------------------------------------- templates
class TemplateIn(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    language: str = Field(default="en", max_length=10)
    provider_template_name: str = Field(min_length=2, max_length=100)
    category: str = Field(default="UTILITY", max_length=20)
    body: str = Field(min_length=1, max_length=1024)
    params: list[str] = []
    enabled: bool = True


class TemplatePatch(BaseModel):
    provider_template_name: str | None = Field(default=None, max_length=100)
    body: str | None = Field(default=None, max_length=1024)
    params: list[str] | None = None
    enabled: bool | None = None


@router.get("/templates")
def templates(cur: CounterUp, db: DB):
    return [cols(t) for t in db.scalars(select(MessageTemplate).where(MessageTemplate.branch_id == cur.actor.branch_id).order_by(MessageTemplate.code, MessageTemplate.language))]


@router.post("/templates", status_code=201)
def create_template(body: TemplateIn, cur: Owner, db: DB):
    t = NotificationService(db, cur.actor).create_template(body.model_dump())
    db.commit()
    return cols(t)


@router.patch("/templates/{template_id}")
def update_template(template_id: int, body: TemplatePatch, cur: Owner, db: DB):
    t = NotificationService(db, cur.actor).update_template(template_id, body.model_dump(exclude_unset=True))
    db.commit()
    return cols(t)


# ----------------------------------------------------------------------------- WhatsApp Cloud webhook
@router.get("/webhooks/whatsapp", response_class=PlainTextResponse)
def whatsapp_verify(
    hub_mode: str | None = Query(None, alias="hub.mode"),
    hub_verify_token: str | None = Query(None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(None, alias="hub.challenge"),
):
    token = get_settings().whatsapp_verify_token
    if hub_mode == "subscribe" and token and hub_verify_token and constant_time_equals(hub_verify_token, token):
        return hub_challenge or ""
    raise Forbidden("Verification failed")


@router.post("/webhooks/whatsapp")
async def whatsapp_webhook(request: Request, db: DB):
    provider = get_provider()
    raw = await request.body()
    if not isinstance(provider, WhatsAppCloudProvider):
        raise Conflict("WhatsApp Cloud provider is not configured")
    if not provider.verify_signature(raw, request.headers.get("x-hub-signature-256")):
        raise Forbidden("Invalid signature")
    payload = json.loads(raw or b"{}")
    # Signature checked on the event loop; the blocking DB work runs in the thread pool.
    return await run_in_threadpool(_apply_webhook, db, provider, payload)


def _apply_webhook(db, provider, payload: dict) -> dict:
    branch_id = db.scalar(select(Branch.id).order_by(Branch.id).limit(1))
    svc = NotificationService(db, Actor.system(branch_id, "whatsapp-webhook"))
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for st in value.get("statuses", []):
                err = "; ".join(f"{e.get('code')}: {e.get('title')}" for e in st.get("errors", [])) or None
                svc.apply_status_update(st.get("id", ""), st.get("status", ""), err, st)
            for msg in value.get("messages", []):
                text = (msg.get("text") or {}).get("body") or (msg.get("button") or {}).get("text") or ""
                svc.handle_inbound(provider_message_id=msg.get("id", ""), from_phone=msg.get("from", ""), body=text)
    db.commit()
    return {"ok": True}
