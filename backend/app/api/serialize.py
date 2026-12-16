"""ORM -> JSON views. Secrets (password hashes, encrypted URLs, API key hashes) never leave here.

Bay-role users see masked phone numbers (data minimisation, PRD 6.5).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.enums import BillStatus, Role
from app.domain.phone import mask_phone
from app.models import Bill, Customer, InputSource, Vehicle, Visit

NEVER = {"password_hash", "stream_url_encrypted", "api_key_hash", "branch_id"}


def media_url(media_id: int | None) -> str | None:
    return f"/api/v1/media/{media_id}" if media_id else None


def cols(obj: Any, exclude: Iterable[str] = ()) -> dict[str, Any]:
    skip = NEVER | set(exclude)
    out: dict[str, Any] = {}
    for c in obj.__table__.columns:
        if c.key in skip:
            continue
        v = getattr(obj, c.key)
        out[c.key] = v.isoformat() if isinstance(v, datetime) else v
    return out


def phone_for(role: Role | str | None, phone: str | None) -> str | None:
    # BAY (wash-bay tablets) get no phone at all. A partially masked number (last 4 digits) plus
    # any phone-digit search lets the full number be rebuilt one digit at a time (audit H1).
    if phone is None or role == Role.BAY:
        return None
    return phone


def name_for(role: Role | str | None, name: str | None) -> str | None:
    """Customer names are personal data the bay does not need to wash a car (data minimisation)."""
    return None if role == Role.BAY else name


def user_out(u) -> dict[str, Any]:
    return cols(u, exclude=("failed_logins",))


def customer_out(c: Customer, role, extra: dict | None = None) -> dict[str, Any]:
    d = cols(c)
    d["phone"] = phone_for(role, c.phone)
    d["anonymised"] = c.anonymised_at is not None
    if extra:
        d.update(extra)
    return d


def vehicle_out(v: Vehicle, role=None, customer: Customer | None = None) -> dict[str, Any]:
    d = cols(v)
    if customer is not None:
        d["customer"] = {"id": customer.id, "name": name_for(role, customer.name), "phone": phone_for(role, customer.phone)}
    return d


def visits_out(db: Session, visits: list[Visit], role) -> list[dict[str, Any]]:
    cust_ids = {v.customer_id for v in visits if v.customer_id}
    customers = {c.id: c for c in db.scalars(select(Customer).where(Customer.id.in_(cust_ids)))} if cust_ids else {}
    veh_ids = {v.vehicle_id for v in visits if v.vehicle_id}
    vehicles = {x.id: x for x in db.scalars(select(Vehicle).where(Vehicle.id.in_(veh_ids)))} if veh_ids else {}
    visit_ids = [v.id for v in visits]
    bills: dict[int, Bill] = {}
    if visit_ids:
        for b in db.scalars(select(Bill).where(Bill.visit_id.in_(visit_ids), Bill.status != BillStatus.CANCELLED)):
            bills[b.visit_id] = b
    src_ids = {v.entry_source_id for v in visits if v.entry_source_id}
    sources = {s.id: s.code for s in db.scalars(select(InputSource).where(InputSource.id.in_(src_ids)))} if src_ids else {}
    out = []
    for v in visits:
        d = cols(v)
        c = customers.get(v.customer_id) if v.customer_id else None
        veh = vehicles.get(v.vehicle_id) if v.vehicle_id else None
        d["customer"] = {"id": c.id, "name": name_for(role, c.name), "phone": phone_for(role, c.phone), "whatsapp_consent": c.whatsapp_consent} if c else None
        d["vehicle"] = {"id": veh.id, "make": veh.make, "model": veh.model, "colour": veh.colour} if veh else None
        b = bills.get(v.id)
        d["bill"] = {"id": b.id, "bill_no": b.bill_no, "status": b.status, "total_paise": b.total_paise} if b and role != Role.BAY else None
        d["entry_source_code"] = sources.get(v.entry_source_id)
        d["snapshot_url"] = media_url(v.latest_snapshot_media_id or v.snapshot_media_id)
        d["plate_crop_url"] = media_url(v.plate_crop_media_id)
        out.append(d)
    return out


def visit_out(db: Session, v: Visit, role) -> dict[str, Any]:
    return visits_out(db, [v], role)[0]


def event_out(e) -> dict[str, Any]:
    d = cols(e)
    d["snapshot_url"] = media_url(e.snapshot_media_id)
    d["plate_crop_url"] = media_url(e.plate_crop_media_id)
    return d


def review_out(r, event=None, visit: dict | None = None) -> dict[str, Any]:
    d = cols(r)
    d["event"] = event_out(event) if event is not None else None
    d["visit"] = visit
    return d


def job_out(j) -> dict[str, Any]:
    d = cols(j)
    d["media_url"] = media_url(j.media_id)
    d["annotated_url"] = media_url(j.annotated_media_id)
    return d


def source_out(s: InputSource, masked_url: str | None = None, extra: dict | None = None) -> dict[str, Any]:
    d = cols(s)
    d["stream_url_masked"] = masked_url
    d["has_api_key"] = bool(s.api_key_hash)
    if extra:
        d.update(extra)
    return d


def notification_out(n, role=None) -> dict[str, Any]:
    d = cols(n)
    d["to_phone"] = phone_for(role, n.to_phone)
    # Make the simulation explicit in every API view: never present it as a real delivery.
    d["delivery_label"] = f"SIMULATED {n.status}" if n.is_simulated else n.status
    return d


def bill_out(b: Bill, lines=None) -> dict[str, Any]:
    d = cols(b)
    if lines is not None:
        d["lines"] = [cols(x) for x in lines]
    return d
