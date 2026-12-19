from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import DB, CounterUp, Owner
from app.api.serialize import bill_out, cols, visit_out
from app.core.clock import range_bounds_utc
from app.domain.enums import PaymentMode
from app.services.billing_service import BillingService
from app.services.visit_service import VisitService

router = APIRouter(tags=["billing"])


class LineIn(BaseModel):
    kind: str = "BASE"
    description: str = Field(min_length=1, max_length=200)
    quantity: int = Field(default=1, ge=1, le=100)
    unit_paise: int = Field(ge=-10_000_000, le=10_000_000, description="Only ADJUSTMENT lines may be negative (discounts)")
    from_price_list: bool | None = None
    note: str | None = Field(default=None, max_length=500, description="Required when a BASE price differs from the price list")


class BillIn(BaseModel):
    visit_id: int
    lines: list[LineIn] | None = None
    notes: str | None = Field(default=None, max_length=1000)
    confirm_vehicle_type: str | None = Field(default=None, max_length=16, description="Confirm the vehicle category in the same step (required while it is only an AI suggestion)")


class LinesIn(BaseModel):
    lines: list[LineIn] = Field(min_length=1)
    notes: str | None = Field(default=None, max_length=1000)


class PayIn(BaseModel):
    payment_mode: PaymentMode
    send_receipt: bool | None = None


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class PriceIn(BaseModel):
    vehicle_type: str
    amount_paise: int = Field(ge=0, le=10_000_000)
    note: str | None = Field(default=None, max_length=500)


@router.get("/prices")
def prices(cur: CounterUp, db: DB):
    svc = BillingService(db, cur.actor)
    return {"current": {k: cols(v) for k, v in svc.current_prices().items()}, "history": [cols(p) for p in svc.price_history()]}


@router.post("/prices", status_code=201)
def set_price(body: PriceIn, cur: Owner, db: DB):
    p = BillingService(db, cur.actor).set_price(body.vehicle_type, body.amount_paise, body.note)
    db.commit()
    return cols(p)


@router.get("/visits/{visit_id}/bill-draft")
def bill_draft(visit_id: int, cur: CounterUp, db: DB):
    """Suggested lines from the price list, plus any existing active bill."""
    v = VisitService(db, cur.actor).get(visit_id)
    svc = BillingService(db, cur.actor)
    existing = svc.active_bill_for_visit(v.id)
    d = svc.draft(v)
    return {"visit": visit_out(db, v, cur.role), **d, "existing": bill_out(existing, existing.lines) if existing else None}


@router.post("/bills", status_code=201)
def create_bill(body: BillIn, cur: CounterUp, db: DB):
    b = BillingService(db, cur.actor).create(
        body.visit_id, [line.model_dump() for line in body.lines] if body.lines else None, body.notes, confirm_vehicle_type=body.confirm_vehicle_type
    )
    db.commit()
    return bill_out(b, b.lines)


@router.get("/bills")
def list_bills(
    cur: CounterUp, db: DB, status: str | None = None, q: str | None = None, date_from: date | None = None, date_to: date | None = None,
    payment_mode: str | None = None, limit: int = Query(50, le=500), offset: int = 0,
):
    start = end = None
    if date_from or date_to:
        start, end = range_bounds_utc(date_from or date_to, date_to or date_from)
    items, total = BillingService(db, cur.actor).list(status=status, q=q, date_from=start, date_to=end, payment_mode=payment_mode, limit=limit, offset=offset)
    return {"items": [bill_out(b) for b in items], "total": total}


@router.get("/bills/{bill_id}")
def get_bill(bill_id: int, cur: CounterUp, db: DB):
    b = BillingService(db, cur.actor).get(bill_id)
    return bill_out(b, b.lines)


@router.put("/bills/{bill_id}/lines")
def update_lines(bill_id: int, body: LinesIn, cur: CounterUp, db: DB):
    b = BillingService(db, cur.actor).update_lines(bill_id, [line.model_dump() for line in body.lines], body.notes)
    db.commit()
    return bill_out(b, b.lines)


@router.post("/bills/{bill_id}/pay")
def pay(bill_id: int, body: PayIn, cur: CounterUp, db: DB):
    b = BillingService(db, cur.actor).pay(bill_id, body.payment_mode, send_receipt=body.send_receipt)
    db.commit()
    return bill_out(b, b.lines)


@router.post("/bills/{bill_id}/cancel")
def cancel(bill_id: int, body: CancelIn, cur: CounterUp, db: DB):
    b = BillingService(db, cur.actor).cancel(bill_id, body.reason)
    db.commit()
    return bill_out(b, b.lines)


@router.get("/bills/{bill_id}/receipt")
def receipt(bill_id: int, cur: CounterUp, db: DB):
    r = BillingService(db, cur.actor).receipt(bill_id)
    b = r["bill"]
    return {**r, "bill": bill_out(b, b.lines)}
