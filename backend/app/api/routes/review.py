"""Manual review queue: uncertain reads, unmatched bay events, possible duplicates."""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import DB, AnyStaff, CounterUp
from app.api.serialize import review_out, visits_out
from app.models import RecognitionEvent, Visit
from app.services.review_service import ReviewService

router = APIRouter(tags=["review"])


class ConfirmIn(BaseModel):
    plate: str = Field(min_length=2, max_length=24)
    reason: str | None = Field(default=None, max_length=500)


class AssignIn(BaseModel):
    visit_id: int
    reason: str | None = Field(default=None, max_length=500)


class MergeIn(BaseModel):
    keep_visit_id: int
    remove_visit_id: int
    reason: str | None = Field(default=None, max_length=500)


class ApproveIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class RejectIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)
    cancel_visit: bool = False


def _views(db, items, role) -> list[dict]:
    ev_ids = {i.recognition_event_id for i in items if i.recognition_event_id}
    events = {e.id: e for e in db.query(RecognitionEvent).filter(RecognitionEvent.id.in_(ev_ids))} if ev_ids else {}
    v_ids = {i.visit_id for i in items if i.visit_id} | {i.related_visit_id for i in items if i.related_visit_id}
    visits = db.query(Visit).filter(Visit.id.in_(v_ids)).all() if v_ids else []
    vmap = {d["id"]: d for d in visits_out(db, visits, role)}
    out = []
    for i in items:
        d = review_out(i, events.get(i.recognition_event_id), vmap.get(i.visit_id))
        d["related_visit"] = vmap.get(i.related_visit_id)
        out.append(d)
    return out


@router.get("/review")
def list_review(cur: AnyStaff, db: DB, status: str | None = "OPEN", kind: str | None = None, limit: int = Query(100, le=500), offset: int = 0):
    items, total = ReviewService(db, cur.actor).list(status or None, kind, limit, offset)
    return {"items": _views(db, items, cur.role), "total": total}


@router.get("/review/count")
def open_count(cur: AnyStaff, db: DB):
    return {"open": ReviewService(db, cur.actor).open_count()}


@router.get("/review/{item_id}")
def get_item(item_id: int, cur: AnyStaff, db: DB):
    return _views(db, [ReviewService(db, cur.actor).get(item_id)], cur.role)[0]


def _done(db, cur, item):
    db.commit()
    return _views(db, [item], cur.role)[0]


@router.post("/review/{item_id}/confirm-plate")
def confirm_plate(item_id: int, body: ConfirmIn, cur: AnyStaff, db: DB):
    return _done(db, cur, ReviewService(db, cur.actor).confirm_plate(item_id, body.plate, body.reason))


@router.post("/review/{item_id}/assign")
def assign(item_id: int, body: AssignIn, cur: AnyStaff, db: DB):
    return _done(db, cur, ReviewService(db, cur.actor).assign_to_visit(item_id, body.visit_id, body.reason))


@router.post("/review/{item_id}/merge")
def merge(item_id: int, body: MergeIn, cur: CounterUp, db: DB):
    return _done(db, cur, ReviewService(db, cur.actor).merge_visits(item_id, body.keep_visit_id, body.remove_visit_id, body.reason))


@router.post("/review/{item_id}/approve")
def approve(item_id: int, body: ApproveIn, cur: AnyStaff, db: DB):
    return _done(db, cur, ReviewService(db, cur.actor).approve(item_id, body.note))


@router.post("/review/{item_id}/reject")
def reject(item_id: int, body: RejectIn, cur: AnyStaff, db: DB):
    return _done(db, cur, ReviewService(db, cur.actor).reject(item_id, body.reason, body.cancel_visit))
