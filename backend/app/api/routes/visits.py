from __future__ import annotations

from datetime import date, datetime, timezone

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, BaseModel, Field

from app.api.deps import DB, AnyStaff, CounterUp
from app.api.serialize import visit_out, visits_out
from app.core.clock import range_bounds_utc, today
from app.domain import plates
from app.domain.enums import OPEN_STATUSES, Location, Role, VisitStatus
from app.domain.visit_rules import CANCEL_REASONS, OVERRIDE_REASONS, TRANSITIONS
from app.services.visit_service import VisitService

router = APIRouter(tags=["visits"])


class ManualVisitIn(BaseModel):
    plate: str | None = Field(default=None, max_length=24)
    vehicle_type: str | None = None
    notes: str | None = Field(default=None, max_length=2000)
    occurred_at: AwareDatetime | None = None


class StatusIn(BaseModel):
    status: VisitStatus
    reason: str | None = Field(default=None, max_length=500)
    override: bool = False
    expected_version: int | None = None


class LocationIn(BaseModel):
    location: Location
    reason: str | None = Field(default=None, max_length=500)
    force: bool = Field(default=False, description="Move into an occupied bay anyway (reason required). The occupant is not evicted; both are flagged BAY_CONFLICT and a review item is created.")
    expected_version: int | None = None


class BayDoneIn(BaseModel):
    bay: Location = Location.BAY_1
    reason: str | None = Field(default=None, max_length=500)


class CategoryIn(BaseModel):
    vehicle_type: str = Field(min_length=2, max_length=16)
    reason: str | None = Field(default=None, max_length=500)


class PlateIn(BaseModel):
    plate: str = Field(min_length=2, max_length=24)
    reason: str | None = Field(default=None, max_length=500)


class DetailsIn(BaseModel):
    vehicle_type: str | None = Field(default=None, description="Setting it CONFIRMS the vehicle category (staff decision)")
    notes: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=500)


class MergeIn(BaseModel):
    keep_id: int
    remove_id: int
    reason: str = Field(min_length=3, max_length=500)


@router.get("/visits/board")
def board(cur: AnyStaff, db: DB):
    """Live tracking board: every open visit, oldest first."""
    visits = VisitService(db, cur.actor).open_visits()
    return {"items": visits_out(db, visits, cur.role), "statuses": list(OPEN_STATUSES), "server_time": datetime.now(timezone.utc).isoformat()}


@router.get("/visits/rules")
def rules(cur: AnyStaff):
    return {
        "transitions": {k: {t: d for t, d in v.items()} for k, v in TRANSITIONS.items()},
        "override_reasons": OVERRIDE_REASONS,
        "cancel_reasons": CANCEL_REASONS,
    }


@router.get("/visits")
def list_visits(
    cur: AnyStaff,
    db: DB,
    status: list[str] | None = Query(None),
    q: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    needs_review: bool | None = None,
    flag: str | None = None,
    customer_id: int | None = None,
    vehicle_id: int | None = None,
    vehicle_type: str | None = None,
    limit: int = Query(50, le=500),
    offset: int = 0,
):
    if cur.role == Role.BAY:
        # Data minimisation: bay staff work on today's vehicles; they do not browse visit history
        # or a customer's/vehicle's past visits (security audit H1 follow-up).
        date_from = date_to = today()
        customer_id = vehicle_id = None
    start = end = None
    if date_from or date_to:
        start, end = range_bounds_utc(date_from or date_to, date_to or date_from)
    items, total = VisitService(db, cur.actor).list(
        status=status, q=q, date_from=start, date_to=end, needs_review=needs_review, flag=flag,
        customer_id=customer_id, vehicle_id=vehicle_id, vehicle_type=vehicle_type, limit=limit, offset=offset,
    )
    return {"items": visits_out(db, items, cur.role), "total": total}


@router.post("/visits", status_code=201)
def create_manual(body: ManualVisitIn, cur: AnyStaff, db: DB):
    """Manual check-in: works whether or not AI recognition is enabled."""
    v = VisitService(db, cur.actor).create_manual(plate=body.plate, vehicle_type=body.vehicle_type, notes=body.notes, occurred_at=body.occurred_at)
    db.commit()
    return visit_out(db, v, cur.role)


@router.get("/visits/{visit_id}")
def get_visit(visit_id: int, cur: AnyStaff, db: DB):
    svc = VisitService(db, cur.actor)
    v = svc.get(visit_id)
    return {**visit_out(db, v, cur.role), "timeline": svc.timeline(v.id)}


@router.post("/visits/{visit_id}/status")
def set_status(visit_id: int, body: StatusIn, cur: AnyStaff, db: DB):
    v = VisitService(db, cur.actor).staff_set_status(visit_id, body.status, reason=body.reason, override=body.override, expected_version=body.expected_version)
    db.commit()
    return visit_out(db, v, cur.role)


@router.post("/visits/{visit_id}/location")
def set_location(visit_id: int, body: LocationIn, cur: AnyStaff, db: DB):
    v = VisitService(db, cur.actor).staff_set_location(visit_id, body.location, body.reason, force=body.force, expected_version=body.expected_version)
    db.commit()
    return visit_out(db, v, cur.role)


@router.post("/visits/{visit_id}/plate")
def correct_plate(visit_id: int, body: PlateIn, cur: AnyStaff, db: DB):
    v = VisitService(db, cur.actor).correct_plate(visit_id, body.plate, reason=body.reason)
    db.commit()
    return visit_out(db, v, cur.role)


@router.patch("/visits/{visit_id}")
def update_details(visit_id: int, body: DetailsIn, cur: AnyStaff, db: DB):
    v = VisitService(db, cur.actor).update_details(visit_id, vehicle_type=body.vehicle_type, notes=body.notes, reason=body.reason)
    db.commit()
    return visit_out(db, v, cur.role)


@router.post("/visits/{visit_id}/category")
def confirm_category(visit_id: int, body: CategoryIn, cur: AnyStaff, db: DB):
    """Confirm or correct the vehicle category. Updates the registered vehicle, its other open visits
    and an unpaid draft bill; a paid bill is never changed (owner only, with a reason)."""
    svc = VisitService(db, cur.actor)
    v = svc.category.confirm(svc.get(visit_id), body.vehicle_type, reason=body.reason)
    db.commit()
    return visit_out(db, v, cur.role)


@router.post("/visits/{visit_id}/bay-done")
def bay_done(visit_id: int, body: BayDoneIn, cur: AnyStaff, db: DB):
    """Bay 1 work finished: the vehicle still occupies Bay 1 and is shown as waiting to transfer."""
    v = VisitService(db, cur.actor).mark_bay_done(visit_id, body.bay, body.reason)
    db.commit()
    return visit_out(db, v, cur.role)


@router.get("/bays/occupancy")
def bay_occupancy(cur: AnyStaff, db: DB):
    """Logical occupancy of the sequential bays, queue and conflicts (derived from visit state;
    not camera-verified presence). Visit ids index into ``visits``."""
    svc = VisitService(db, cur.actor)
    occ = svc.occupancy()
    rows = svc.open_visits()
    return {**occ, "visits": {d["id"]: d for d in visits_out(db, rows, cur.role)}, "logical": True}


@router.post("/visits/merge")
def merge(body: MergeIn, cur: CounterUp, db: DB):
    v = VisitService(db, cur.actor).merge(body.keep_id, body.remove_id, body.reason)
    db.commit()
    return visit_out(db, v, cur.role)


@router.get("/plates/analyse")
def analyse_plate(cur: AnyStaff, text: str = Query(..., max_length=40), allow_other: bool = True):
    """Validate a typed plate for instant UI feedback. Candidates are suggestions only."""
    a = plates.analyse(text, allow_other=allow_other)
    return {
        "canonical": a.canonical, "display": a.display, "format": a.format, "is_valid": a.is_valid,
        "is_ambiguous": a.is_ambiguous, "issues": a.issues,
        "candidates": [{"canonical": c.canonical, "display": c.display, "fixes": c.fixes, "note": c.note} for c in a.candidates],
    }
