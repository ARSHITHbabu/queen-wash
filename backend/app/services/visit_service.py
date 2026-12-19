"""Visit lifecycle: creation, status/location changes from cameras and staff, overrides,
cancellation, merging, plate correction, ready-delay promotion and overstay alerts.

This is the only module that mutates visit status; every change writes a
VisitStatusEvent (source of truth) and copies the timestamp onto the visit.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import local_date, utcnow
from app.core.errors import Conflict, Forbidden, InvalidTransition, NotFound, ValidationFailed
from app.core.events import emit
from app.domain import plates
from app.domain.enums import (
    OPEN_STATUSES,
    AlertKind,
    BillStatus,
    EventMethod,
    EventSource,
    Location,
    ReviewKind,
    ReviewStatus,
    Role,
    SourceRole,
    VehicleTypeSource,
    VehicleTypeStatus,
    VisitFlag,
    VisitStatus,
)
from app.domain.visit_rules import (
    DEFAULT_LOCATION,
    SOURCE_ROLE_LOCATION,
    SOURCE_ROLE_STATUS,
    STATUS_RANK,
    TIMESTAMP_FIELD,
    TransitionKind,
    check_camera_transition,
    check_staff_transition,
)
from app.models import (
    Bill,
    Branch,
    Customer,
    Notification,
    RecognitionEvent,
    ReviewItem,
    Vehicle,
    Visit,
    VisitLocationEvent,
    VisitStatusEvent,
)
from app.services import audit_service
from app.services.alert_service import AlertService
from app.services.context import Actor
from app.services.notification_service import NotificationService
from app.services.settings_service import SettingsService
from app.services.vehicle_category_service import VehicleCategoryService

log = logging.getLogger(__name__)

S = VisitStatus

BAYS = (Location.BAY_1, Location.BAY_2)
# Physical order of locations. Camera evidence never moves a vehicle backwards along it
# (a late/duplicate Bay 1 read of a vehicle already in Bay 2 must not pull it back); staff can.
LOCATION_RANK = {Location.WAITING_AREA: 0, Location.UNKNOWN: 0, Location.BAY_1: 1, Location.BAY_2: 2, Location.PICKUP_AREA: 3, Location.EXITED: 4}


class BayOccupied(Exception):
    """A move into a bay that already holds its configured number of vehicles."""

    def __init__(self, bay: Location, occupants: list[Visit]) -> None:
        super().__init__(f"{bay.value} occupied")
        self.bay = bay
        self.occupants = occupants

    def describe(self) -> str:
        who = ", ".join(o.plate_display or o.visit_no for o in self.occupants)
        return f"{self.bay.value.replace('_', ' ').title()} is occupied by {who}"


def visit_event_payload(v: Visit) -> dict[str, Any]:
    return {"id": v.id, "visit_no": v.visit_no, "status": v.status, "location": v.location, "plate": v.plate_display}


class VisitService:
    def __init__(self, db: Session, actor: Actor) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id
        self.settings = SettingsService(db, actor.branch_id)
        self.notifications = NotificationService(db, actor)
        self.category = VehicleCategoryService(db, actor)

    # ------------------------------------------------------------------ lookups
    def get(self, visit_id: int) -> Visit:
        v = self.db.get(Visit, visit_id)
        if not v or v.branch_id != self.branch_id:
            raise NotFound("Visit not found")
        return v

    def open_visit_for_plate(self, canonical: str) -> Visit | None:
        return self.db.scalar(
            select(Visit).where(Visit.branch_id == self.branch_id, Visit.plate_canonical == canonical, Visit.status.in_(OPEN_STATUSES))
        )

    def open_visits(self, statuses: tuple[str, ...] = OPEN_STATUSES) -> list[Visit]:
        return list(
            self.db.scalars(select(Visit).where(Visit.branch_id == self.branch_id, Visit.status.in_(statuses)).order_by(Visit.arrived_at.asc().nulls_last(), Visit.id))
        )

    def _tz(self) -> str:
        b = self.db.get(Branch, self.branch_id)
        return b.timezone if b else "Asia/Kolkata"

    def _next_visit_no(self, at: datetime) -> str:
        # Numbered by the visit's own (local) day - which for uploaded/back-dated footage is not
        # the day the row is created - so count existing numbers with the same day prefix.
        d = local_date(at, self._tz())
        prefix = f"V-{d:%y%m%d}-"
        n = self.db.scalar(select(func.count()).where(Visit.branch_id == self.branch_id, Visit.visit_no.startswith(prefix))) or 0
        while True:
            n += 1
            no = f"{prefix}{n:03d}"
            if not self.db.scalar(select(Visit.id).where(Visit.branch_id == self.branch_id, Visit.visit_no == no)):
                return no

    def _sync_review_flag(self, v: Visit) -> None:
        v.needs_review = v.has_flag(VisitFlag.NEEDS_REVIEW)

    # ------------------------------------------------------------------ creation
    def create_visit(
        self,
        *,
        plate_canonical: str | None,
        plate_display: str | None,
        vehicle_type: str | None,
        occurred_at: datetime,
        source: EventSource,
        origin: EventMethod,
        initial_status: VisitStatus = S.ARRIVED,
        flags: list[str] | None = None,
        source_id: int | None = None,
        recognition_event_id: int | None = None,
        snapshot_media_id: int | None = None,
        plate_crop_media_id: int | None = None,
        reason: str | None = None,
        notes: str | None = None,
        location: Location | None = None,
        ai_vehicle_class: str | None = None,
        ai_vehicle_confidence: float | None = None,
    ) -> Visit:
        vehicle = customer = None
        flags = list(flags or [])
        if plate_canonical:
            vehicle = self.db.scalar(select(Vehicle).where(Vehicle.branch_id == self.branch_id, Vehicle.plate_canonical == plate_canonical))
            if vehicle is None:
                flags += [VisitFlag.NEW_VEHICLE, VisitFlag.UNREGISTERED]
            else:
                plate_display = vehicle.plate_display
                if vehicle.customer_id:
                    customer = self.db.get(Customer, vehicle.customer_id)
                if customer is None or customer.anonymised_at:
                    customer = None
                    flags.append(VisitFlag.UNREGISTERED)
        else:
            flags += [VisitFlag.UNIDENTIFIED, VisitFlag.NEEDS_REVIEW]
        if initial_status != S.ARRIVED:
            flags.append(VisitFlag.RETROACTIVE)
        category = self.category.initial(
            vehicle=vehicle,
            requested_type=vehicle_type,
            staff=source == EventSource.STAFF,
            ai_class=ai_vehicle_class,
            ai_confidence=ai_vehicle_confidence,
        )
        loc = location or DEFAULT_LOCATION[initial_status]
        held: BayOccupied | None = None
        if loc in BAYS:
            occupants = self._bay_occupants(loc)
            if occupants:
                # Retroactive camera visit into a full bay: do not double-book the bay; place the
                # vehicle at an unknown location and ask staff (resolved below once the row exists).
                held, loc = BayOccupied(loc, occupants), Location.UNKNOWN
                flags.append(VisitFlag.BAY_CONFLICT)
        v = Visit(
            branch_id=self.branch_id,
            visit_no=self._next_visit_no(occurred_at),
            vehicle_id=vehicle.id if vehicle else None,
            customer_id=customer.id if customer else None,
            plate_canonical=plate_canonical,
            plate_display=plate_display or plate_canonical,
            **category,
            status=initial_status,
            location=loc,
            status_changed_at=occurred_at,
            location_changed_at=occurred_at,
            flags=list(dict.fromkeys(flags)),
            created_via=source,
            origin=origin,
            entry_source_id=source_id,
            entry_event_id=recognition_event_id,
            snapshot_media_id=snapshot_media_id,
            plate_crop_media_id=plate_crop_media_id,
            latest_snapshot_media_id=snapshot_media_id,
            notes=notes,
            created_by=self.actor.user_id,
        )
        if initial_status == S.ARRIVED:
            v.arrived_at = occurred_at
        else:
            setattr(v, TIMESTAMP_FIELD[initial_status], occurred_at)
        if loc == Location.BAY_1:
            v.bay1_entered_at = occurred_at
        elif loc == Location.BAY_2:
            v.bay2_entered_at = occurred_at
        self._sync_review_flag(v)
        self.db.add(v)
        self.db.flush()
        self._status_event(v, None, initial_status, source, origin, occurred_at, source_id=source_id, recognition_event_id=recognition_event_id, reason=reason)
        self._location_event(v, None, v.location, source, origin, occurred_at, source_id=source_id, recognition_event_id=recognition_event_id)
        if not self.actor.is_system:
            audit_service.record(self.db, self.actor, "visit.create", "visit", v.id, new={"plate": plate_canonical, "status": initial_status}, reason=reason)
        if held is not None:
            self._raise_bay_conflict(v, held, source_id=source_id, recognition_event_id=recognition_event_id, occurred_at=occurred_at)
        if initial_status == S.ARRIVED:
            self.notifications.on_visit_arrived(v)
        elif initial_status == S.WASH_COMPLETED:
            self._schedule_ready(v, occurred_at, source, origin)
        emit(self.db, "visit.created", visit_event_payload(v) | {"new_vehicle": v.has_flag(VisitFlag.NEW_VEHICLE)}, self.branch_id)
        return v

    def create_manual(self, *, plate: str | None, vehicle_type: str | None, notes: str | None, occurred_at: datetime | None = None) -> Visit:
        """VIS-01 fallback: counter staff creates the visit (camera down or AI disabled)."""
        canonical = display = None
        flags: list[str] = []
        if plate:
            a = plates.analyse(plate, allow_other=True)
            if not a.is_valid:
                raise ValidationFailed("Plate is not in a recognised format: " + "; ".join(a.issues), details={"field": "plate", "candidates": [c.canonical for c in a.candidates]})
            if a.is_ambiguous and not a.canonical:
                raise ValidationFailed("Plate is ambiguous; choose one of the suggestions", details={"field": "plate", "candidates": [c.canonical for c in a.candidates]})
            canonical, display = a.canonical, a.display
            existing = self.open_visit_for_plate(canonical)
            if existing:
                raise Conflict(f"{display} already has an open visit ({existing.visit_no})", code="open_visit_exists", details={"visit_id": existing.id})
        v = self.create_visit(
            plate_canonical=canonical,
            plate_display=display,
            vehicle_type=vehicle_type,
            occurred_at=occurred_at or utcnow(),
            source=EventSource.STAFF,
            origin=EventMethod.MANUAL,
            flags=flags,
            notes=notes,
            reason="manual check-in",
        )
        return v

    # ------------------------------------------------------------------ events
    def _status_event(self, v, frm, to, source, origin, occurred_at, *, user_id=None, reason=None, is_override=False, is_backfill=False, source_id=None, recognition_event_id=None, details=None):
        self.db.add(
            VisitStatusEvent(
                branch_id=self.branch_id,
                visit_id=v.id,
                from_status=frm,
                to_status=to,
                source=source,
                origin=origin,
                is_override=is_override,
                is_backfill=is_backfill,
                source_id=source_id,
                recognition_event_id=recognition_event_id,
                user_id=user_id if user_id is not None else self.actor.user_id,
                reason=reason,
                occurred_at=occurred_at,
                details=details,
            )
        )

    def _location_event(self, v, frm, to, source, origin, occurred_at, *, reason=None, source_id=None, recognition_event_id=None):
        self.db.add(
            VisitLocationEvent(
                branch_id=self.branch_id,
                visit_id=v.id,
                from_location=frm,
                to_location=to,
                source=source,
                origin=origin,
                source_id=source_id,
                recognition_event_id=recognition_event_id,
                user_id=self.actor.user_id,
                reason=reason,
                occurred_at=occurred_at,
            )
        )

    # ------------------------------------------------------------------ bays
    def bay_capacity(self, bay: Location) -> int:
        caps = self.settings.get("workflow.bay_capacity") or {}
        return max(1, int(caps.get(bay.value, 1)))

    def _bay_occupants(self, bay: Location, exclude_id: int | None = None) -> list[Visit]:
        """Open visits occupying a bay if it is FULL (else []). Logical occupancy derived from visit
        locations (the event history), not camera-verified presence."""
        # Serialise bay moves: a row lock on the branch (no-op on SQLite, whose writers are already
        # serialised by BEGIN IMMEDIATE; real on PostgreSQL).
        self.db.flush()  # sessions do not autoflush: make same-transaction moves visible
        self.db.scalar(select(Branch.id).where(Branch.id == self.branch_id).with_for_update())
        rows = list(
            self.db.scalars(
                select(Visit).where(Visit.branch_id == self.branch_id, Visit.location == bay, Visit.status.in_(OPEN_STATUSES)).order_by(Visit.location_changed_at)
            )
        )
        rows = [r for r in rows if r.id != exclude_id]
        return rows if len(rows) >= self.bay_capacity(bay) else []

    def _guard_bay(self, v: Visit, loc: Location | None) -> None:
        if loc in BAYS and v.location != loc:
            occupants = self._bay_occupants(loc, exclude_id=v.id)
            if occupants:
                raise BayOccupied(loc, occupants)

    def _raise_bay_conflict(self, v: Visit, exc: BayOccupied, *, source_id=None, recognition_event_id=None, occurred_at=None, staff_forced: bool = False) -> None:
        from app.services.review_service import ReviewService  # noqa: PLC0415 (circular)

        v.add_flag(VisitFlag.BAY_CONFLICT)
        for o in exc.occupants:
            o.add_flag(VisitFlag.BAY_CONFLICT)
            emit(self.db, "visit.updated", visit_event_payload(o), self.branch_id)
        what = "was moved by staff into" if staff_forced else "was reported entering"
        ReviewService(self.db, self.actor).create(
            ReviewKind.BAY_CONFLICT,
            f"{v.plate_display or v.visit_no} {what} {exc.bay.value.replace('_', ' ').title()}, which already holds {', '.join(o.plate_display or o.visit_no for o in exc.occupants)}",
            visit=v,
            event=self.db.get(RecognitionEvent, recognition_event_id) if recognition_event_id else None,
            related_visit=exc.occupants[0],
            suggestions=[{"type": "occupant", "visit_id": o.id, "visit_no": o.visit_no, "plate": o.plate_canonical, "status": o.status, "location": o.location} for o in exc.occupants],
            details={"bay": exc.bay.value, "capacity": self.bay_capacity(exc.bay), "occurred_at": occurred_at.isoformat() if occurred_at else None, "staff_forced": staff_forced},
        )
        emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)

    def _move_location(self, v: Visit, loc: Location, source, origin, occurred_at, *, reason=None, source_id=None, recognition_event_id=None, force: bool = False) -> bool:
        if v.location == loc:
            return False
        if occurred_at < v.location_changed_at and source == EventSource.CAMERA:
            # Out-of-order camera event: keep history but don't move the vehicle backwards.
            v.add_flag(VisitFlag.LATE_EVENTS)
            return False
        if not force:
            self._guard_bay(v, loc)
        frm = Location(v.location) if v.location in Location.__members__ else None
        self._location_event(v, v.location, loc, source, origin, occurred_at, reason=reason, source_id=source_id, recognition_event_id=recognition_event_id)
        v.location, v.location_changed_at = loc, occurred_at
        # Per-bay timestamps: first entry wins (duplicates never reset them).
        if loc == Location.BAY_1 and v.bay1_entered_at is None:
            v.bay1_entered_at = occurred_at
        if loc == Location.BAY_2:
            if v.bay2_entered_at is None:
                v.bay2_entered_at = occurred_at
            if frm == Location.BAY_1 and v.bay1_completed_at is None:
                v.bay1_completed_at = occurred_at
        if frm == Location.BAY_2 and loc in (Location.PICKUP_AREA, Location.EXITED) and v.bay2_completed_at is None:
            v.bay2_completed_at = occurred_at
        if frm == Location.BAY_1 and loc in (Location.PICKUP_AREA, Location.EXITED) and v.bay1_completed_at is None:
            v.bay1_completed_at = occurred_at
        if v.has_flag(VisitFlag.BAY_CONFLICT) and loc not in BAYS:
            v.remove_flag(VisitFlag.BAY_CONFLICT)
        if loc == Location.EXITED and v.exited_at is None:
            v.exited_at = occurred_at
        return True

    # ------------------------------------------------------------------ core status mutation
    def _apply_status(
        self,
        v: Visit,
        target: VisitStatus,
        *,
        kind: TransitionKind,
        source: EventSource,
        origin: EventMethod,
        occurred_at: datetime,
        reason: str | None = None,
        is_override: bool = False,
        source_id: int | None = None,
        recognition_event_id: int | None = None,
        location: Location | None = None,
        force_bay: bool = False,
    ) -> None:
        current = VisitStatus(v.status)
        if target != S.CANCELLED and not force_bay:
            self._guard_bay(v, location or DEFAULT_LOCATION.get(target))  # before any change
        self._status_event(v, current, target, source, origin, occurred_at, reason=reason, is_override=is_override, source_id=source_id, recognition_event_id=recognition_event_id, details={"kind": kind.value})
        if target == S.CANCELLED:
            v.status_before_cancel = current
            v.cancelled_at, v.cancel_reason = occurred_at, reason
            v.ready_due_at = None
            self.notifications.cancel_queued_for_visit(v.id, "visit cancelled")
        else:
            if current == S.CANCELLED:
                v.cancelled_at = v.cancel_reason = None
            backwards = target in STATUS_RANK and current in STATUS_RANK and STATUS_RANK[target] < STATUS_RANK[current]
            if backwards:
                for st, rank in STATUS_RANK.items():
                    if rank > STATUS_RANK[target]:
                        setattr(v, TIMESTAMP_FIELD[st], None)
                if STATUS_RANK[target] <= STATUS_RANK[S.WASH_STARTED]:
                    # Back to waiting, or a re-wash: the bay stages start again.
                    v.bay1_entered_at = v.bay1_completed_at = v.bay2_entered_at = v.bay2_completed_at = None
                v.ready_due_at = None
            setattr(v, TIMESTAMP_FIELD[target], occurred_at)
            if target == S.DELIVERED and v.ready_at is None:
                v.ready_at = occurred_at  # blueprint: READY recorded at the same moment, no ready message
            if target == S.WASH_COMPLETED and v.location == Location.BAY_1 and v.bay2_entered_at is None:
                # Q14: a Bay-1-only wash is normal where allowed; otherwise Bay 2 was missed/not observed.
                v.add_flag(VisitFlag.SKIPPED_BAY if self.settings.get("workflow.allow_bay_skip") else VisitFlag.MISSING_STEP)
        if kind == TransitionKind.FORWARD_SKIP:
            v.add_flag(VisitFlag.MISSING_STEP)
        if is_override:
            v.add_flag(VisitFlag.OVERRIDDEN)
        v.remove_flag(VisitFlag.OVERSTAY)
        v.overstay_alerted_status = None
        v.status = target
        v.status_changed_at = max(occurred_at, v.status_changed_at) if source == EventSource.CAMERA else occurred_at
        v.version += 1
        new_loc = location or DEFAULT_LOCATION.get(target)
        if new_loc:
            self._move_location(v, new_loc, source, origin, occurred_at, reason=reason, source_id=source_id, recognition_event_id=recognition_event_id, force=force_bay)
        # Side effects
        if target == S.WASH_COMPLETED:
            self._schedule_ready(v, occurred_at, source, origin)
        elif target == S.READY_FOR_PICKUP:
            v.ready_due_at = None
            self.notifications.on_visit_ready(v)
        emit(self.db, "visit.updated", visit_event_payload(v) | {"from_status": current.value}, self.branch_id)

    def _schedule_ready(self, v: Visit, completed_at: datetime, source, origin) -> None:
        delay = int(self.settings.get("workflow.ready_delay_minutes"))
        if delay <= 0:
            self._apply_status(v, S.READY_FOR_PICKUP, kind=TransitionKind.NORMAL, source=EventSource.SYSTEM, origin=origin, occurred_at=completed_at, reason="ready delay 0 min")
        else:
            v.ready_due_at = completed_at + timedelta(minutes=delay)

    # ------------------------------------------------------------------ staff actions
    def staff_set_status(
        self, visit_id: int, target: VisitStatus, *, reason: str | None = None, override: bool = False, expected_version: int | None = None
    ) -> Visit:
        if self.actor.role is None:
            raise Forbidden("Staff action requires a user")
        v = self.get(visit_id)
        if expected_version is not None and expected_version != v.version:
            raise Conflict("This visit was changed by someone else. The screen has been refreshed; please try again.", code="stale_version", details={"version": v.version})
        current = VisitStatus(v.status)
        decision = check_staff_transition(current, target, self.actor.role, reason=reason, override=override)
        if not decision.allowed:
            if decision.kind == TransitionKind.SAME:
                return v  # idempotent double-tap
            raise InvalidTransition(decision.message, details={"requires_reason": decision.requires_reason, "kind": decision.kind.value})
        is_override = decision.kind == TransitionKind.OVERRIDE
        if target == S.DELIVERED:
            self._check_delivery_payment(v, is_override=is_override, reason=reason)
        if target == S.CANCELLED:
            active_bill = self.db.scalar(select(Bill).where(Bill.visit_id == v.id, Bill.status != BillStatus.CANCELLED))
            if active_bill:
                raise Conflict(f"Cancel bill {active_bill.bill_no} before cancelling the visit", code="bill_exists")
        now = utcnow()
        old = {"status": current.value, "version": v.version}
        try:
            self._apply_status(v, target, kind=decision.kind, source=EventSource.STAFF, origin=EventMethod.MANUAL, occurred_at=now, reason=reason, is_override=is_override)
        except BayOccupied as e:
            raise self._bay_conflict_error(e) from e
        audit_service.record(
            self.db, self.actor, "visit.override" if is_override else "visit.status", "visit", v.id, old=old, new={"status": target.value}, reason=reason
        )
        return v

    @staticmethod
    def _bay_conflict_error(e: BayOccupied) -> Conflict:
        return Conflict(
            f"{e.describe()}. Move or complete that vehicle first, or confirm the move as a correction.",
            code="bay_occupied",
            details={"bay": e.bay.value, "occupants": [{"visit_id": o.id, "visit_no": o.visit_no, "plate": o.plate_display} for o in e.occupants]},
        )

    def _check_delivery_payment(self, v: Visit, *, is_override: bool, reason: str | None) -> None:
        if not self.settings.get("workflow.require_paid_bill_for_delivery"):
            return
        self.db.flush()  # a payment made earlier in this transaction must count (no autoflush)
        paid = self.db.scalar(select(Bill.id).where(Bill.visit_id == v.id, Bill.status == BillStatus.PAID))
        if paid:
            return
        if self.actor.role == Role.OWNER and reason:
            return  # owner-approved credit / free wash, audited with reason
        raise Conflict("Bill must be paid before the vehicle is delivered (owner can override with a reason)", code="bill_unpaid")

    def staff_set_location(self, visit_id: int, location: Location, reason: str | None = None, *, force: bool = False, expected_version: int | None = None) -> Visit:
        """Staff move. Into a full bay: refused (code bay_occupied) unless ``force`` with a reason - the
        physical reality wins, but the occupant is NOT evicted: both get BAY_CONFLICT and a review item."""
        v = self.get(visit_id)
        if expected_version is not None and expected_version != v.version:
            raise Conflict("This visit was changed by someone else. The screen has been refreshed; please try again.", code="stale_version", details={"version": v.version})
        if v.status in (S.DELIVERED, S.CANCELLED) and location != Location.EXITED:
            raise InvalidTransition("Visit is closed")
        if force and not (reason and reason.strip()):
            raise ValidationFailed("A reason is required to move a vehicle into an occupied bay")
        now = utcnow()
        old = v.location
        held: BayOccupied | None = None
        if force and location in BAYS and v.location != location:
            occupants = self._bay_occupants(location, exclude_id=v.id)
            held = BayOccupied(location, occupants) if occupants else None
        try:
            # Moving into a bay implies the wash has started.
            if location in BAYS and v.status == S.ARRIVED:
                self._apply_status(
                    v, S.WASH_STARTED, kind=TransitionKind.NORMAL, source=EventSource.STAFF, origin=EventMethod.MANUAL, occurred_at=now, reason=reason, location=location, force_bay=held is not None
                )
            elif self._move_location(v, location, EventSource.STAFF, EventMethod.MANUAL, now, reason=reason, force=held is not None):
                v.version += 1
                emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)
        except BayOccupied as e:
            raise self._bay_conflict_error(e) from e
        if held is not None:
            self._raise_bay_conflict(v, held, occurred_at=now, staff_forced=True)
        audit_service.record(self.db, self.actor, "visit.location", "visit", v.id, old={"location": old}, new={"location": location.value, "forced_into_occupied_bay": held is not None}, reason=reason)
        return v

    def mark_bay_done(self, visit_id: int, bay: Location, reason: str | None = None) -> Visit:
        """Bay 1 work finished; the vehicle still physically occupies Bay 1 until it moves (there is no
        waiting area between the bays) - shown as 'waiting to transfer'. Bay 2 done = wash completed."""
        if bay != Location.BAY_1:
            raise ValidationFailed("Only Bay 1 can be marked done; finishing Bay 2 completes the wash")
        v = self.get(visit_id)
        if v.status != S.WASH_STARTED or v.location != Location.BAY_1:
            raise InvalidTransition("The vehicle is not in Bay 1")
        if v.bay1_completed_at is not None:
            return v  # idempotent double tap
        now = utcnow()
        v.bay1_completed_at = now
        v.version += 1
        self._location_event(v, v.location, v.location, EventSource.STAFF, EventMethod.MANUAL, now, reason=reason or "Bay 1 done; waiting to transfer to Bay 2")
        audit_service.record(self.db, self.actor, "visit.bay_done", "visit", v.id, new={"bay": bay.value}, reason=reason)
        emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)
        return v

    def occupancy(self) -> dict[str, Any]:
        """Logical bay occupancy and queue, derived from visit state (survives restarts)."""
        rows = self.open_visits()
        by_loc: dict[str, list[Visit]] = {}
        for r in rows:
            by_loc.setdefault(r.location, []).append(r)
        bays = []
        for b in BAYS:
            occ = sorted(by_loc.get(b.value, []), key=lambda r: r.location_changed_at)
            bays.append({"bay": b.value, "capacity": self.bay_capacity(b), "occupants": [r.id for r in occ], "free": max(0, self.bay_capacity(b) - len(occ)), "over_capacity": len(occ) > self.bay_capacity(b)})
        def ids(pred):
            return [r.id for r in rows if pred(r)]
        return {
            "bays": bays,
            "waiting": ids(lambda r: r.status == S.ARRIVED and r.location in (Location.WAITING_AREA, Location.UNKNOWN) and not r.has_flag(VisitFlag.BAY_CONFLICT)),
            "waiting_to_transfer": ids(lambda r: r.location == Location.BAY_1 and r.bay1_completed_at is not None and r.status == S.WASH_STARTED),
            "wash_completed": ids(lambda r: r.status == S.WASH_COMPLETED),
            "ready_for_pickup": ids(lambda r: r.status == S.READY_FOR_PICKUP),
            "conflicts": ids(lambda r: r.has_flag(VisitFlag.BAY_CONFLICT)),
            "unknown_location": ids(lambda r: r.location == Location.UNKNOWN and r.status != S.ARRIVED),
            "category_unconfirmed": ids(lambda r: r.vehicle_type_status != VehicleTypeStatus.CONFIRMED),
            "needs_review": ids(lambda r: r.needs_review),
        }

    # ------------------------------------------------------------------ camera / system
    def camera_observed(
        self,
        v: Visit,
        role: SourceRole,
        occurred_at: datetime,
        *,
        origin: EventMethod,
        source_id: int | None,
        recognition_event_id: int | None,
        snapshot_media_id: int | None = None,
    ) -> str:
        """Apply a recognition event from a detection point to an existing visit. Returns an outcome string.

        Camera evidence never moves a vehicle backwards, never double-books a bay (the move is held,
        flagged BAY_CONFLICT and sent to review) and never evicts the vehicle already in the bay."""
        if snapshot_media_id:
            v.latest_snapshot_media_id = snapshot_media_id
        try:
            return self._camera_observed(v, role, occurred_at, origin=origin, source_id=source_id, recognition_event_id=recognition_event_id)
        except BayOccupied as e:
            if role == SourceRole.BAY1_TO_BAY2 and v.location == Location.BAY_1 and v.bay1_completed_at is None:
                v.bay1_completed_at = occurred_at  # it reached the transfer point: Bay 1 work is over
                v.version += 1
            self._raise_bay_conflict(v, e, source_id=source_id, recognition_event_id=recognition_event_id, occurred_at=occurred_at)
            return f"held: {e.describe()}; bay conflict sent to review"

    def _camera_observed(self, v: Visit, role: SourceRole, occurred_at: datetime, *, origin: EventMethod, source_id: int | None, recognition_event_id: int | None) -> str:
        target = SOURCE_ROLE_STATUS.get(role)
        target_loc = SOURCE_ROLE_LOCATION.get(role)
        outcome = "no change"
        if target is not None:
            has_ts = getattr(v, TIMESTAMP_FIELD[target]) is not None
            d = check_camera_transition(VisitStatus(v.status), target, has_ts)
            if d.action == "advance":
                self._apply_status(
                    v, target, kind=d.kind, source=EventSource.CAMERA, origin=origin, occurred_at=occurred_at, source_id=source_id, recognition_event_id=recognition_event_id, location=target_loc
                )
                return f"status {target.value}" + (" (stage skipped, flagged)" if d.kind == TransitionKind.FORWARD_SKIP else "")
            if d.action == "backfill":
                setattr(v, TIMESTAMP_FIELD[target], occurred_at)
                v.add_flag(VisitFlag.LATE_EVENTS)
                v.version += 1
                self._status_event(v, v.status, target, EventSource.CAMERA, origin, occurred_at, is_backfill=True, source_id=source_id, recognition_event_id=recognition_event_id, reason="late event: timestamp backfilled")
                emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)
                return f"late {target.value} event: timestamp backfilled"
            if d.action == "duplicate":
                outcome = "status already recorded"
            else:
                return f"ignored: {d.message}"
        if target_loc is not None:
            if role == SourceRole.BAY1_TO_BAY2 and v.status == S.ARRIVED:
                # Bay 1 entry was missed; the vehicle is evidently washing.
                self._apply_status(v, S.WASH_STARTED, kind=TransitionKind.FORWARD_SKIP, source=EventSource.CAMERA, origin=origin, occurred_at=occurred_at, source_id=source_id, recognition_event_id=recognition_event_id, location=Location.BAY_2)
                return "moved to Bay 2 (Bay 1 entry not observed, flagged)"
            if v.status in (S.DELIVERED, S.CANCELLED) and target_loc != Location.EXITED:
                return "ignored: visit closed"
            cur = Location(v.location) if v.location in Location.__members__ else Location.UNKNOWN
            if v.location != target_loc.value and LOCATION_RANK.get(target_loc, 0) < LOCATION_RANK.get(cur, 0):
                return f"ignored: vehicle is already at {cur.value} (camera events never move it backwards)"
            if self._move_location(v, target_loc, EventSource.CAMERA, origin, occurred_at, source_id=source_id, recognition_event_id=recognition_event_id):
                v.version += 1
                emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)
                return f"location {target_loc.value}"
        return outcome

    def promote_due_ready(self) -> int:
        """Scheduler: WASH_COMPLETED + delay -> READY_FOR_PICKUP (PRD 4.1)."""
        now = utcnow()
        due = list(
            self.db.scalars(
                select(Visit).where(Visit.branch_id == self.branch_id, Visit.status == S.WASH_COMPLETED, Visit.ready_due_at.is_not(None), Visit.ready_due_at <= now)
            )
        )
        for v in due:
            self._apply_status(v, S.READY_FOR_PICKUP, kind=TransitionKind.NORMAL, source=EventSource.SYSTEM, origin=EventMethod.AUTOMATIC, occurred_at=v.ready_due_at or now, reason="ready delay elapsed")
        return len(due)

    def check_overstay(self) -> int:
        """VIS-08: alert when a vehicle stays in one status longer than its limit."""
        limits: dict[str, int] = self.settings.get("workflow.overstay_minutes") or {}
        now = utcnow()
        alerts = AlertService(self.db, self.branch_id)
        count = 0
        for v in self.open_visits():
            limit = limits.get(v.status)
            if not limit or v.overstay_alerted_status == v.status:
                continue
            if now - v.status_changed_at > timedelta(minutes=int(limit)):
                v.add_flag(VisitFlag.OVERSTAY)
                v.overstay_alerted_status = v.status
                alerts.raise_alert(
                    AlertKind.OVERSTAY,
                    f"{v.plate_display or v.visit_no} has been {v.status.replace('_', ' ').lower()} for over {limit} min",
                    entity="visit",
                    entity_id=v.id,
                    dedup_key=f"overstay:{v.id}:{v.status}",
                )
                emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)
                count += 1
        return count

    # ------------------------------------------------------------------ enrichment
    def enrich_from_event(self, v: Visit, ev: RecognitionEvent) -> list[str]:
        """A later, possibly better, recognition of the SAME vehicle (duplicate within the debounce
        window, or a re-read at the entry) adds information the visit lacks - it never overrides
        staff-confirmed data, a registered vehicle's category, a plate or a bill. Returns what changed."""
        changed: list[str] = []
        if v.status in (S.DELIVERED, S.CANCELLED):
            return changed
        if self.category.suggest(
            v, ai_type=ev.vehicle_type, ai_class=ev.vehicle_class, ai_confidence=ev.detection_confidence, evidence=f"recognition event #{ev.id} (track {ev.track_id or '-'}, {ev.observations or 1} observation(s))"
        ):
            changed.append(f"category suggestion {v.vehicle_type}")
        if v.plate_crop_media_id is None and ev.plate_crop_media_id:
            v.plate_crop_media_id = ev.plate_crop_media_id
            changed.append("plate crop")
        if ev.snapshot_media_id:
            v.latest_snapshot_media_id = ev.snapshot_media_id
            if v.snapshot_media_id is None:
                v.snapshot_media_id = ev.snapshot_media_id
                changed.append("snapshot")
        return changed

    # ------------------------------------------------------------------ corrections
    def correct_plate(self, visit_id: int, plate: str, *, reason: str | None, recognition_event_id: int | None = None) -> Visit:
        """Fix a misread / identify an unidentified vehicle; links vehicle & customer (AC-3)."""
        v = self.get(visit_id)
        if v.status in (S.DELIVERED, S.CANCELLED) and self.actor.role != Role.OWNER:
            raise Forbidden("Only the owner can correct closed visits")
        a = plates.analyse(plate, allow_other=True)
        if not a.is_valid or not a.canonical:
            raise ValidationFailed("Plate is not in a recognised format: " + "; ".join(a.issues), details={"field": "plate", "candidates": [c.canonical for c in a.candidates]})
        if a.canonical != v.plate_canonical:
            other = self.open_visit_for_plate(a.canonical) if v.status in OPEN_STATUSES else None
            if other and other.id != v.id:
                raise Conflict(
                    f"{a.display} already has an open visit ({other.visit_no}). Merge the two visits instead.",
                    code="possible_duplicate",
                    details={"visit_id": other.id},
                )
        old = {"plate": v.plate_canonical, "vehicle_id": v.vehicle_id, "customer_id": v.customer_id}
        previously_messaged = (
            v.customer_id is not None
            and self.db.scalar(select(Notification.id).where(Notification.visit_id == v.id, Notification.status.in_(["SENT", "DELIVERED", "READ"]))) is not None
        )
        v.plate_canonical, v.plate_display = a.canonical, a.display
        vehicle = self.db.scalar(select(Vehicle).where(Vehicle.branch_id == self.branch_id, Vehicle.plate_canonical == a.canonical))
        for f in (VisitFlag.UNIDENTIFIED, VisitFlag.NEEDS_REVIEW, VisitFlag.NEW_VEHICLE, VisitFlag.UNREGISTERED):
            v.remove_flag(f)
        if vehicle:
            v.vehicle_id = vehicle.id
            if v.vehicle_type_source != VehicleTypeSource.STAFF:  # staff confirmation on this visit wins
                v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source = vehicle.vehicle_type, VehicleTypeStatus.CONFIRMED, VehicleTypeSource.VEHICLE_RECORD
            v.customer_id = vehicle.customer_id
            if not vehicle.customer_id:
                v.add_flag(VisitFlag.UNREGISTERED)
        else:
            if v.vehicle_type_source == VehicleTypeSource.VEHICLE_RECORD:
                # The category came from the previously linked (wrong) vehicle: back to the AI suggestion.
                v.vehicle_type = v.ai_vehicle_type
                v.vehicle_type_status = VehicleTypeStatus.SUGGESTED if v.ai_vehicle_type else VehicleTypeStatus.UNKNOWN
                v.vehicle_type_source = VehicleTypeSource.AI if v.ai_vehicle_type else None
            v.vehicle_id = v.customer_id = None
            v.add_flag(VisitFlag.NEW_VEHICLE)
            v.add_flag(VisitFlag.UNREGISTERED)
        self._sync_review_flag(v)
        v.version += 1
        ev_q = select(RecognitionEvent).where(RecognitionEvent.visit_id == v.id)
        if recognition_event_id:
            ev_q = ev_q.where(RecognitionEvent.id == recognition_event_id)
        now = utcnow()
        for ev in self.db.scalars(ev_q):
            if ev.plate_canonical != a.canonical:
                ev.corrected_plate, ev.corrected_by, ev.corrected_at = a.canonical, self.actor.user_id, now
        audit_service.record(self.db, self.actor, "visit.correct_plate", "visit", v.id, old=old, new={"plate": a.canonical, "vehicle_id": v.vehicle_id, "customer_id": v.customer_id}, reason=reason)
        if previously_messaged and old["customer_id"] != v.customer_id:
            AlertService(self.db, self.branch_id).raise_alert(
                "MISLINK_AFTER_MESSAGE",
                f"Visit {v.visit_no} was re-linked after a WhatsApp message went to the previous customer. Review for a privacy incident.",
                severity="critical",
                entity="visit",
                entity_id=v.id,
            )
        # Messages blocked by review can now go out.
        if v.status == S.READY_FOR_PICKUP:
            self.notifications.on_visit_ready(v)
        elif v.status == S.ARRIVED:
            self.notifications.on_visit_arrived(v)
        emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)
        return v

    def update_details(self, visit_id: int, *, vehicle_type: str | None = None, notes: str | None = None, reason: str | None = None) -> Visit:
        """Staff edit. Setting vehicle_type CONFIRMS the category (and updates the registered vehicle,
        its other open visits and an unpaid draft bill - see VehicleCategoryService)."""
        v = self.get(visit_id)
        if vehicle_type is not None:
            self.category.confirm(v, vehicle_type, reason=reason)
        updates = {k: val for k, val in {"notes": notes}.items() if val is not None}
        old, new = audit_service.diff(v, ["notes"], updates)
        for k, val in new.items():
            setattr(v, k, val)
        if new:
            v.version += 1
            audit_service.record(self.db, self.actor, "visit.update", "visit", v.id, old=old, new=new)
            emit(self.db, "visit.updated", visit_event_payload(v), self.branch_id)
        return v

    def merge(self, keep_id: int, remove_id: int, reason: str) -> Visit:
        """VIS-06: merge two visits created for the same vehicle. Both histories are kept."""
        if keep_id == remove_id:
            raise ValidationFailed("Choose two different visits")
        if not reason:
            raise ValidationFailed("A reason is required")
        keep, dup = self.get(keep_id), self.get(remove_id)
        if dup.status == S.DELIVERED:
            raise Conflict("A delivered visit cannot be merged away; merge the other way round")
        if self.db.scalar(select(Bill.id).where(Bill.visit_id == dup.id, Bill.status != BillStatus.CANCELLED)):
            raise Conflict("The visit being merged away has a bill; cancel it first")
        if keep.plate_canonical and dup.plate_canonical and keep.plate_canonical != dup.plate_canonical:
            raise Conflict("Visits have different plates; correct the plate first")
        now = utcnow()
        old = {"keep": visit_event_payload(keep), "remove": visit_event_payload(dup)}
        dup_plate, dup_vehicle, dup_customer, dup_display = dup.plate_canonical, dup.vehicle_id, dup.customer_id, dup.plate_display
        # Close the duplicate first (frees the one-open-visit-per-plate index).
        self._status_event(dup, dup.status, S.CANCELLED, EventSource.STAFF, EventMethod.MANUAL, now, reason=f"merged into {keep.visit_no}: {reason}")
        dup.status_before_cancel, dup.status = dup.status, S.CANCELLED
        dup.cancelled_at, dup.cancel_reason, dup.merged_into_visit_id = now, f"Merged into {keep.visit_no}", keep.id
        dup.add_flag(VisitFlag.MERGED)
        dup.plate_canonical = None
        dup.version += 1
        self.db.flush()
        if not keep.plate_canonical and dup_plate:
            keep.plate_canonical, keep.plate_display, keep.vehicle_id, keep.customer_id = dup_plate, dup_display, dup_vehicle, dup_customer
            for f in (VisitFlag.UNIDENTIFIED, VisitFlag.NEEDS_REVIEW):
                keep.remove_flag(f)
        dup.plate_canonical = dup_plate  # cancelled visits are outside the open-plate unique index
        # Category: keep the better-established one (CONFIRMED > SUGGESTED > UNKNOWN); keep AI evidence.
        rank = {VehicleTypeStatus.CONFIRMED: 2, VehicleTypeStatus.SUGGESTED: 1}
        if rank.get(dup.vehicle_type_status, 0) > rank.get(keep.vehicle_type_status, 0):
            keep.vehicle_type, keep.vehicle_type_status, keep.vehicle_type_source = dup.vehicle_type, dup.vehicle_type_status, dup.vehicle_type_source
        if keep.ai_vehicle_type is None and dup.ai_vehicle_type:
            keep.ai_vehicle_type, keep.ai_vehicle_class, keep.ai_vehicle_confidence = dup.ai_vehicle_type, dup.ai_vehicle_class, dup.ai_vehicle_confidence
        for f in ("bay1_entered_at", "bay1_completed_at", "bay2_entered_at", "bay2_completed_at"):
            if getattr(keep, f) is None and getattr(dup, f) is not None:
                setattr(keep, f, getattr(dup, f))
        # Combine timelines: earliest arrival, latest progress.
        for st in (S.ARRIVED, S.WASH_STARTED, S.WASH_COMPLETED, S.READY_FOR_PICKUP):
            f = TIMESTAMP_FIELD[st]
            a_ts, b_ts = getattr(keep, f), getattr(dup, f)
            if b_ts and (a_ts is None or (st == S.ARRIVED and b_ts < a_ts)):
                setattr(keep, f, b_ts)
        prev = VisitStatus(dup.status_before_cancel) if dup.status_before_cancel else None
        if prev in STATUS_RANK and STATUS_RANK[prev] > STATUS_RANK.get(VisitStatus(keep.status), -1) and keep.status != S.DELIVERED:
            self._status_event(keep, keep.status, prev, EventSource.STAFF, EventMethod.MANUAL, now, reason=f"merged from {dup.visit_no}")
            keep.status, keep.status_changed_at = prev, now
            keep.location = dup.location
        for model in (RecognitionEvent,):
            for row in self.db.scalars(select(model).where(model.visit_id == dup.id)):
                row.visit_id = keep.id
        for r in self.db.scalars(select(ReviewItem).where(ReviewItem.visit_id == dup.id, ReviewItem.status == ReviewStatus.OPEN)):
            r.status, r.resolution, r.resolved_by, r.resolved_at = ReviewStatus.RESOLVED, f"merged into {keep.visit_no}", self.actor.user_id, now
        keep.add_flag(VisitFlag.MERGED)
        keep.remove_flag(VisitFlag.POSSIBLE_DUPLICATE)
        self._sync_review_flag(keep)
        keep.version += 1
        audit_service.record(self.db, self.actor, "visit.merge", "visit", keep.id, old=old, new={"kept": keep.id, "merged": dup.id}, reason=reason)
        emit(self.db, "visit.updated", visit_event_payload(keep), self.branch_id)
        emit(self.db, "visit.updated", visit_event_payload(dup), self.branch_id)
        if keep.status == S.READY_FOR_PICKUP:
            self.notifications.on_visit_ready(keep)
        return keep

    # ------------------------------------------------------------------ queries
    def list(
        self,
        *,
        status: list[str] | None = None,
        q: str | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        needs_review: bool | None = None,
        flag: str | None = None,
        customer_id: int | None = None,
        vehicle_id: int | None = None,
        vehicle_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[Visit], int]:
        stmt = select(Visit).where(Visit.branch_id == self.branch_id)
        if status:
            stmt = stmt.where(Visit.status.in_(status))
        if q:
            term = plates.clean(q)
            stmt = stmt.outerjoin(Customer, Customer.id == Visit.customer_id).where(
                or_(Visit.plate_canonical.like(f"%{term}%"), Visit.visit_no.ilike(f"%{q.strip()}%"), Customer.name.ilike(f"%{q.strip()}%"))
            )
        if date_from:
            stmt = stmt.where(Visit.created_at >= date_from)
        if date_to:
            stmt = stmt.where(Visit.created_at < date_to)
        if needs_review is not None:
            stmt = stmt.where(Visit.needs_review == needs_review)
        if flag:
            stmt = stmt.where(Visit.flags.like(f'%"{flag}"%'))
        if customer_id:
            stmt = stmt.where(Visit.customer_id == customer_id)
        if vehicle_id:
            stmt = stmt.where(Visit.vehicle_id == vehicle_id)
        if vehicle_type:
            stmt = stmt.where(Visit.vehicle_type == vehicle_type)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = list(self.db.scalars(stmt.order_by(Visit.created_at.desc()).limit(limit).offset(offset)))
        return rows, total

    def timeline(self, visit_id: int) -> list[dict[str, Any]]:
        self.get(visit_id)
        from app.models import User

        users = {u.id: u.name for u in self.db.scalars(select(User))}
        items: list[dict[str, Any]] = []
        for e in self.db.scalars(select(VisitStatusEvent).where(VisitStatusEvent.visit_id == visit_id)):
            items.append(
                {
                    "kind": "status",
                    "at": e.occurred_at,
                    "recorded_at": e.recorded_at,
                    "from": e.from_status,
                    "to": e.to_status,
                    "source": e.source,
                    "origin": e.origin,
                    "is_override": e.is_override,
                    "is_backfill": e.is_backfill,
                    "user": users.get(e.user_id) if e.user_id else None,
                    "reason": e.reason,
                    "source_id": e.source_id,
                    "recognition_event_id": e.recognition_event_id,
                }
            )
        for e in self.db.scalars(select(VisitLocationEvent).where(VisitLocationEvent.visit_id == visit_id)):
            items.append(
                {
                    "kind": "location",
                    "at": e.occurred_at,
                    "recorded_at": e.recorded_at,
                    "from": e.from_location,
                    "to": e.to_location,
                    "source": e.source,
                    "origin": e.origin,
                    "user": users.get(e.user_id) if e.user_id else None,
                    "reason": e.reason,
                    "source_id": e.source_id,
                }
            )
        for b in self.db.scalars(select(Bill).where(Bill.visit_id == visit_id)):
            items.append({"kind": "bill", "at": b.created_at, "to": f"Bill {b.bill_no} created", "source": "STAFF", "origin": "MANUAL", "user": users.get(b.created_by)})
            if b.paid_at:
                items.append({"kind": "bill", "at": b.paid_at, "to": f"Bill {b.bill_no} paid ({b.payment_mode})", "source": "STAFF", "origin": "MANUAL"})
            if b.cancelled_at:
                items.append({"kind": "bill", "at": b.cancelled_at, "to": f"Bill {b.bill_no} cancelled", "reason": b.cancelled_reason, "source": "STAFF", "origin": "MANUAL"})
        for n in self.db.scalars(select(Notification).where(Notification.visit_id == visit_id)):
            items.append(
                {
                    "kind": "notification",
                    "at": n.queued_at,
                    "to": f"WhatsApp {n.template_code} {n.status}" + (" (SIMULATED)" if n.is_simulated else ""),
                    "source": "SYSTEM",
                    "origin": "SIMULATED" if n.is_simulated else "AUTOMATIC",
                    "reason": n.error,
                }
            )
        items.sort(key=lambda i: (i["at"], {"status": 0, "location": 1}.get(i["kind"], 2)))
        return items
