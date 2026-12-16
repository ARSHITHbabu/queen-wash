from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import DB, AnyStaff, CounterUp, Owner, WriteDB
from app.api.serialize import cols, customer_out, vehicle_out, visits_out
from app.domain.enums import ConsentMethod
from app.models import Customer
from app.services.customer_service import CustomerService
from app.services.visit_service import VisitService

router = APIRouter(tags=["customers"])


class CustomerIn(BaseModel):
    phone: str = Field(max_length=20)
    name: str | None = Field(default=None, max_length=120)
    whatsapp_consent: bool = False
    notes: str | None = Field(default=None, max_length=2000)


class CustomerPatch(BaseModel):
    phone: str | None = Field(default=None, max_length=20)
    name: str | None = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=2000)


class ConsentIn(BaseModel):
    granted: bool
    # Staff record consent given at the counter; the other methods are system-generated.
    method: Literal[ConsentMethod.COUNTER_VERBAL, ConsentMethod.COUNTER_WRITTEN] = ConsentMethod.COUNTER_VERBAL
    reason: str | None = Field(default=None, max_length=500)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.get("/customers")
def search_customers(cur: CounterUp, db: DB, q: str | None = None, inactive_days: int | None = Query(None, ge=1), limit: int = Query(50, le=200), offset: int = 0):
    rows, total = CustomerService(db, cur.actor).search(q, inactive_days=inactive_days, limit=limit, offset=offset)
    items = []
    for r in rows:
        c = r["customer"]
        items.append(
            customer_out(
                c,
                cur.role,
                {
                    "visit_count": r["visit_count"],
                    "last_visit_at": r["last_visit_at"].isoformat() if hasattr(r["last_visit_at"], "isoformat") else r["last_visit_at"],
                    "total_spend_paise": r["total_spend_paise"],
                    "plates": [v.plate_display for v in c.vehicles],
                    "vehicle_count": len(c.vehicles),
                },
            )
        )
    return {"items": items, "total": total}


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, cur: CounterUp, db: DB):
    c = CustomerService(db, cur.actor).create(phone=body.phone, name=body.name, whatsapp_consent=body.whatsapp_consent, notes=body.notes)
    db.commit()
    return customer_out(c, cur.role)


@router.get("/customers/{customer_id}")
def get_customer(customer_id: int, cur: CounterUp, db: DB):
    svc = CustomerService(db, cur.actor)
    c = svc.get(customer_id)
    visits, total = VisitService(db, cur.actor).list(customer_id=c.id, limit=100)
    return {
        **customer_out(c, cur.role),
        "vehicles": [vehicle_out(v) for v in c.vehicles],
        "visits": visits_out(db, visits, cur.role),
        "visit_count": total,
        "consent_history": [cols(r) for r in svc.consent_history(c.id)],
    }


@router.patch("/customers/{customer_id}")
def update_customer(customer_id: int, body: CustomerPatch, cur: CounterUp, db: DB):
    c = CustomerService(db, cur.actor).update(customer_id, body.model_dump(exclude_unset=True))
    db.commit()
    return customer_out(c, cur.role)


@router.post("/customers/{customer_id}/consent")
def set_consent(customer_id: int, body: ConsentIn, cur: CounterUp, db: DB):
    c = CustomerService(db, cur.actor).set_consent(customer_id, body.granted, body.method, body.reason)
    db.commit()
    return customer_out(c, cur.role)


@router.post("/customers/{customer_id}/anonymise")
def anonymise(customer_id: int, body: ReasonIn, cur: Owner, db: DB):
    c = CustomerService(db, cur.actor).anonymise(customer_id, body.reason)
    db.commit()
    return customer_out(c, cur.role)


@router.get("/customers/{customer_id}/export")
def export_customer(customer_id: int, cur: Owner, db: WriteDB):
    data = CustomerService(db, cur.actor).export_data(customer_id)
    db.commit()  # export is audited
    return data


# ----------------------------------------------------------------------------- vehicles
class VehicleIn(BaseModel):
    plate: str = Field(min_length=2, max_length=24)
    vehicle_type: str
    customer_id: int | None = None
    make: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=60)
    colour: str | None = Field(default=None, max_length=30)
    plate_colour: str | None = Field(default=None, max_length=20)


class VehiclePatch(BaseModel):
    plate: str | None = Field(default=None, max_length=24)
    vehicle_type: str | None = None
    make: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=60)
    colour: str | None = Field(default=None, max_length=30)
    plate_colour: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)


class TransferIn(BaseModel):
    customer_id: int
    reason: str = Field(min_length=3, max_length=500)


class WalkInIn(BaseModel):
    phone: str = Field(max_length=20)
    name: str | None = Field(default=None, max_length=120)
    whatsapp_consent: bool = False
    plate: str = Field(min_length=2, max_length=24)
    vehicle_type: str
    make: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=60)
    colour: str | None = Field(default=None, max_length=30)


@router.get("/vehicles")
def search_vehicles(cur: AnyStaff, db: DB, q: str | None = None, vehicle_type: str | None = None, limit: int = Query(50, le=200), offset: int = 0):
    items, total = CustomerService(db, cur.actor).search_vehicles(q, vehicle_type, limit, offset)
    custs = {c.id: c for c in db.query(Customer).filter(Customer.id.in_({v.customer_id for v in items if v.customer_id}))} if items else {}
    return {"items": [vehicle_out(v, cur.role, custs.get(v.customer_id)) for v in items], "total": total}


@router.post("/vehicles", status_code=201)
def register_vehicle(body: VehicleIn, cur: CounterUp, db: DB):
    v = CustomerService(db, cur.actor).register_vehicle(**body.model_dump())
    db.commit()
    return vehicle_out(v)


@router.post("/registrations", status_code=201)
def register_walk_in(body: WalkInIn, cur: CounterUp, db: DB):
    """Single-screen customer + vehicle registration from the counter."""
    c, v, created = CustomerService(db, cur.actor).register_walk_in(**body.model_dump())
    db.commit()
    return {"customer": customer_out(c, cur.role), "vehicle": vehicle_out(v), "customer_created": created}


@router.get("/vehicles/{vehicle_id}")
def get_vehicle(vehicle_id: int, cur: AnyStaff, db: DB):
    svc = CustomerService(db, cur.actor)
    v = svc.get_vehicle(vehicle_id)
    visits, total = VisitService(db, cur.actor).list(vehicle_id=v.id, limit=100)
    return {
        **vehicle_out(v, cur.role, v.customer),
        "visits": visits_out(db, visits, cur.role),
        "visit_count": total,
        "ownership_history": [cols(o) for o in svc.ownership_history(v.id)],
    }


@router.patch("/vehicles/{vehicle_id}")
def update_vehicle(vehicle_id: int, body: VehiclePatch, cur: CounterUp, db: DB):
    v = CustomerService(db, cur.actor).update_vehicle(vehicle_id, body.model_dump(exclude_unset=True))
    db.commit()
    return vehicle_out(v)


@router.post("/vehicles/{vehicle_id}/transfer")
def transfer_vehicle(vehicle_id: int, body: TransferIn, cur: CounterUp, db: DB):
    v = CustomerService(db, cur.actor).transfer_vehicle(vehicle_id, body.customer_id, body.reason)
    db.commit()
    return vehicle_out(v)
