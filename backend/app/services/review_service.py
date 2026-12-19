"""Manual review queue (VIS-05, PRD 4.4, AC-3): create items and resolve them with one tap."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import Conflict, NotFound, ValidationFailed
from app.core.events import emit
from app.domain.enums import ReviewKind, ReviewStatus, SourceRole, VisitFlag, VisitStatus
from app.models import RecognitionEvent, ReviewItem, Visit
from app.services import audit_service
from app.services.context import Actor

PRIORITY = {
    ReviewKind.UNIDENTIFIED_VEHICLE: 1,
    ReviewKind.LOW_CONFIDENCE: 1,
    ReviewKind.INVALID_PLATE: 1,
    ReviewKind.AMBIGUOUS_PLATE: 1,
    ReviewKind.NEAR_MATCH: 1,
    ReviewKind.UNMATCHED_BAY_EVENT: 2,
    ReviewKind.RETROACTIVE_VISIT: 2,
    ReviewKind.POSSIBLE_DUPLICATE_VISIT: 2,
    ReviewKind.CONFLICTING_READS: 2,
}


class ReviewService:
    def __init__(self, db: Session, actor: Actor) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id

    def create(
        self,
        kind: ReviewKind,
        summary: str,
        *,
        visit: Visit | None = None,
        event: RecognitionEvent | None = None,
        related_visit: Visit | None = None,
        suggestions: list[dict[str, Any]] | None = None,
        details: dict[str, Any] | None = None,
    ) -> ReviewItem:
        item = ReviewItem(
            branch_id=self.branch_id,
            kind=kind,
            priority=PRIORITY.get(kind, 2),
            visit_id=visit.id if visit else None,
            recognition_event_id=event.id if event else None,
            related_visit_id=related_visit.id if related_visit else None,
            summary=summary,
            suggestions=suggestions or [],
            details=details or {},
        )
        self.db.add(item)
        self.db.flush()
        emit(self.db, "review.created", {"id": item.id, "kind": kind, "visit_id": item.visit_id}, self.branch_id)
        return item

    def get(self, item_id: int) -> ReviewItem:
        r = self.db.get(ReviewItem, item_id)
        if not r or r.branch_id != self.branch_id:
            raise NotFound("Review item not found")
        return r

    def list(self, status: str | None = ReviewStatus.OPEN, kind: str | None = None, limit: int = 100, offset: int = 0) -> tuple[list[ReviewItem], int]:
        stmt = select(ReviewItem).where(ReviewItem.branch_id == self.branch_id)
        if status:
            stmt = stmt.where(ReviewItem.status == status)
        if kind:
            stmt = stmt.where(ReviewItem.kind == kind)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = list(self.db.scalars(stmt.order_by(ReviewItem.priority, ReviewItem.created_at.desc()).limit(limit).offset(offset)))
        return rows, total

    def open_count(self) -> int:
        return self.db.scalar(select(func.count()).where(ReviewItem.branch_id == self.branch_id, ReviewItem.status == ReviewStatus.OPEN)) or 0

    def _close(self, item: ReviewItem, status: ReviewStatus, resolution: str) -> None:
        if item.status != ReviewStatus.OPEN:
            raise Conflict("This review item is already closed")
        item.status, item.resolution, item.resolved_by, item.resolved_at = status, resolution, self.actor.user_id, utcnow()
        emit(self.db, "review.resolved", {"id": item.id, "visit_id": item.visit_id}, self.branch_id)

    def _refresh_visit_flag(self, visit_id: int | None) -> None:
        if not visit_id:
            return
        v = self.db.get(Visit, visit_id)
        if v is None:
            return
        still_open = self.db.scalar(
            select(func.count()).where(ReviewItem.visit_id == visit_id, ReviewItem.status == ReviewStatus.OPEN)
        )
        if not still_open and v.has_flag(VisitFlag.NEEDS_REVIEW) and v.plate_canonical:
            v.remove_flag(VisitFlag.NEEDS_REVIEW)
            v.needs_review = False
            v.version += 1
            emit(self.db, "visit.updated", {"id": v.id}, self.branch_id)
            from app.services.notification_service import NotificationService

            ns = NotificationService(self.db, self.actor)
            if v.status == VisitStatus.READY_FOR_PICKUP:
                ns.on_visit_ready(v)

    # ------------------------------------------------------------------ actions
    def confirm_plate(self, item_id: int, plate: str, reason: str | None = None) -> ReviewItem:
        """Confirm the read or type the correct plate. Links vehicle/customer; logs the correction."""
        from app.services.visit_service import VisitService

        item = self.get(item_id)
        if item.status != ReviewStatus.OPEN:
            raise Conflict("This review item is already closed")
        vs = VisitService(self.db, self.actor)
        event = self.db.get(RecognitionEvent, item.recognition_event_id) if item.recognition_event_id else None
        if item.visit_id:
            visit = vs.correct_plate(item.visit_id, plate, reason=reason or f"review: {item.kind}", recognition_event_id=event.id if event else None)
        elif event is not None:
            # Bay event without a visit: find the open visit for the confirmed plate and apply the event.
            from app.domain import plates as P

            a = P.analyse(plate, allow_other=True)
            if not a.canonical:
                raise ValidationFailed("Plate is not in a recognised format")
            visit = vs.open_visit_for_plate(a.canonical)
            if visit is None:
                raise Conflict(f"No open visit for {a.display}. Create the visit first or assign the event to a visit.")
            self._apply_event_to_visit(event, visit, corrected_plate=a.canonical)
        else:
            raise ValidationFailed("Nothing to correct for this item")
        self._close(item, ReviewStatus.RESOLVED, f"plate confirmed as {visit.plate_canonical}")
        audit_service.record(self.db, self.actor, "review.confirm_plate", "review_item", item.id, new={"plate": visit.plate_canonical, "visit_id": visit.id}, reason=reason)
        self._refresh_visit_flag(visit.id)
        return item

    def assign_to_visit(self, item_id: int, visit_id: int, reason: str | None = None) -> ReviewItem:
        """Attach an unmatched/near-match event to an existing visit (one tap)."""
        from app.services.visit_service import VisitService

        item = self.get(item_id)
        if item.status != ReviewStatus.OPEN:
            raise Conflict("This review item is already closed")
        vs = VisitService(self.db, self.actor)
        target = vs.get(visit_id)
        event = self.db.get(RecognitionEvent, item.recognition_event_id) if item.recognition_event_id else None
        if item.visit_id and item.visit_id != target.id:
            # The event created its own (retroactive/unidentified) visit: fold it into the chosen one.
            own = vs.get(item.visit_id)
            if own.status not in (VisitStatus.CANCELLED, VisitStatus.DELIVERED):
                vs.merge(target.id, own.id, reason or f"review: {item.kind}")
        elif event is not None:
            self._apply_event_to_visit(event, target, corrected_plate=target.plate_canonical)
        self._close(item, ReviewStatus.RESOLVED, f"assigned to visit {target.visit_no}")
        audit_service.record(self.db, self.actor, "review.assign", "review_item", item.id, new={"visit_id": target.id}, reason=reason)
        self._refresh_visit_flag(target.id)
        return item

    def _apply_event_to_visit(self, event: RecognitionEvent, visit: Visit, corrected_plate: str | None) -> None:
        from app.domain.enums import EventMethod
        from app.services.visit_service import VisitService

        vs = VisitService(self.db, self.actor)
        outcome = vs.camera_observed(
            visit,
            SourceRole(event.source_role),
            event.captured_at,
            origin=EventMethod(event.origin),
            source_id=event.source_id,
            recognition_event_id=event.id,
            snapshot_media_id=event.snapshot_media_id,
        )
        event.visit_id = visit.id
        event.processing_status = "APPLIED"
        event.outcome = f"applied after review: {outcome}"
        if corrected_plate and corrected_plate != event.plate_canonical:
            event.corrected_plate, event.corrected_by, event.corrected_at = corrected_plate, self.actor.user_id, utcnow()

    def merge_visits(self, item_id: int, keep_visit_id: int, remove_visit_id: int, reason: str | None = None) -> ReviewItem:
        from app.services.visit_service import VisitService

        item = self.get(item_id)
        VisitService(self.db, self.actor).merge(keep_visit_id, remove_visit_id, reason or f"review: {item.kind}")
        if item.status == ReviewStatus.OPEN:
            self._close(item, ReviewStatus.RESOLVED, "visits merged")
        self._refresh_visit_flag(keep_visit_id)
        return item

    def approve(self, item_id: int, note: str | None = None) -> ReviewItem:
        """Accept as-is (e.g. retroactive visit is correct, duplicate warning is a false alarm)."""
        item = self.get(item_id)
        if item.kind in (ReviewKind.UNIDENTIFIED_VEHICLE, ReviewKind.INVALID_PLATE) and item.visit_id:
            v = self.db.get(Visit, item.visit_id)
            if v and not v.plate_canonical:
                raise ValidationFailed("Enter the plate number to resolve an unidentified vehicle")
        if item.visit_id:
            v = self.db.get(Visit, item.visit_id)
            if v:
                v.remove_flag(VisitFlag.POSSIBLE_DUPLICATE)
        if item.kind == ReviewKind.BAY_CONFLICT:
            # Staff acknowledged the physical situation; occupancy still shows any over-capacity bay.
            for vid in (item.visit_id, item.related_visit_id):
                v = self.db.get(Visit, vid) if vid else None
                if v:
                    v.remove_flag(VisitFlag.BAY_CONFLICT)
        self._close(item, ReviewStatus.RESOLVED, note or "approved")
        audit_service.record(self.db, self.actor, "review.approve", "review_item", item.id, reason=note)
        self._refresh_visit_flag(item.visit_id)
        return item

    def reject(self, item_id: int, reason: str, cancel_visit: bool = False) -> ReviewItem:
        """False detection: discard the event and optionally cancel the visit it created."""
        from app.services.visit_service import VisitService

        if not reason:
            raise ValidationFailed("A reason is required")
        item = self.get(item_id)
        if item.recognition_event_id:
            ev = self.db.get(RecognitionEvent, item.recognition_event_id)
            if ev:
                ev.processing_status, ev.outcome = "IGNORED", f"rejected in review: {reason}"
        if cancel_visit and item.visit_id:
            v = self.db.get(Visit, item.visit_id)
            if v and v.status not in (VisitStatus.CANCELLED, VisitStatus.DELIVERED):
                VisitService(self.db, self.actor).staff_set_status(v.id, VisitStatus.CANCELLED, reason=f"False detection: {reason}")
        self._close(item, ReviewStatus.REJECTED, reason)
        audit_service.record(self.db, self.actor, "review.reject", "review_item", item.id, new={"cancel_visit": cancel_visit}, reason=reason)
        return item
