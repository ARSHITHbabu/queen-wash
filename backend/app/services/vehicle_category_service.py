"""Vehicle business category: suggestion vs confirmation, precedence, propagation, re-pricing.

Why this exists (capability audit 2026-12): the vehicle detector only knows COCO car / motorcycle /
bus / truck. Autos, vans, pickups and mini-trucks come out as LORRY or BUS (0 of 17 typed correctly),
so an AI category must never silently decide a price. Every visit therefore carries:

* ``ai_vehicle_class`` / ``ai_vehicle_type`` / ``ai_vehicle_confidence`` - raw model evidence (kept);
* ``vehicle_type`` - the category shown, searched and counted;
* ``vehicle_type_status`` - CONFIRMED / SUGGESTED / UNKNOWN; only CONFIRMED may price a bill;
* ``vehicle_type_source`` - VEHICLE_RECORD / STAFF / AI.

Precedence (highest first), applied by every writer:

1. STAFF confirmation on the visit;
2. VEHICLE_RECORD - the registered vehicle's type (chosen by staff at registration);
3. AI suggestion - the best-evidenced one (enrichment may replace a weaker AI suggestion, never 1 or 2).

A staff confirmation also updates the registered vehicle record (returning vehicles keep it) and the
vehicle's other OPEN visits; closed visits and paid bills keep their history (bills snapshot the type).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import Conflict, ValidationFailed
from app.core.events import emit
from app.domain.enums import BillLineKind, BillStatus, OPEN_STATUSES, Role, VehicleType, VehicleTypeSource, VehicleTypeStatus
from app.models import Bill, PriceListEntry, Vehicle, Visit
from app.services import audit_service
from app.services.context import Actor
from app.services.settings_service import SettingsService

CS, SRC = VehicleTypeStatus, VehicleTypeSource


def _payload(v: Visit) -> dict[str, Any]:
    return {"id": v.id, "visit_no": v.visit_no, "status": v.status, "location": v.location, "plate": v.plate_display, "vehicle_type": v.vehicle_type, "vehicle_type_status": v.vehicle_type_status}


class VehicleCategoryService:
    def __init__(self, db: Session, actor: Actor) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id
        self.settings = SettingsService(db, actor.branch_id)

    # ------------------------------------------------------------------ new visits
    def initial(
        self,
        *,
        vehicle: Vehicle | None,
        requested_type: str | None,
        staff: bool,
        ai_type: str | None = None,
        ai_class: str | None = None,
        ai_confidence: float | None = None,
    ) -> dict[str, Any]:
        """Category fields for a new visit (see precedence in the module docstring)."""
        if requested_type is not None and requested_type not in VehicleType.__members__:
            raise ValidationFailed("Unknown vehicle type", details={"field": "vehicle_type"})
        if not staff and ai_type is None:
            ai_type = requested_type  # producers report the AI category as vehicle_type
        f: dict[str, Any] = {"ai_vehicle_type": ai_type if not staff else None, "ai_vehicle_class": ai_class, "ai_vehicle_confidence": ai_confidence}
        now = utcnow()
        if vehicle is not None and vehicle.vehicle_type:
            f.update(vehicle_type=vehicle.vehicle_type, vehicle_type_status=CS.CONFIRMED, vehicle_type_source=SRC.VEHICLE_RECORD)
        elif staff and requested_type:
            f.update(vehicle_type=requested_type, vehicle_type_status=CS.CONFIRMED, vehicle_type_source=SRC.STAFF, vehicle_type_confirmed_by=self.actor.user_id, vehicle_type_confirmed_at=now)
        elif ai_type:
            auto = ai_type in (self.settings.get("vehicle_category.ai_auto_confirm_types") or [])
            f.update(vehicle_type=ai_type, vehicle_type_status=CS.CONFIRMED if auto else CS.SUGGESTED, vehicle_type_source=SRC.AI)
        else:
            f.update(vehicle_type=None, vehicle_type_status=CS.UNKNOWN, vehicle_type_source=None)
        return f

    # ------------------------------------------------------------------ enrichment from later evidence
    def suggest(self, v: Visit, *, ai_type: str | None, ai_class: str | None, ai_confidence: float | None, evidence: str) -> bool:
        """A later recognition event carries category evidence. Fills or improves an AI suggestion;
        never touches a STAFF or VEHICLE_RECORD category. Returns True if the visit changed."""
        if not ai_type or ai_type not in VehicleType.__members__:
            return False
        if v.vehicle_type_status == CS.CONFIRMED and v.vehicle_type_source in (SRC.STAFF, SRC.VEHICLE_RECORD):
            # Keep the authoritative category; remember the AI evidence only if none was kept.
            if v.ai_vehicle_type is None:
                v.ai_vehicle_type, v.ai_vehicle_class, v.ai_vehicle_confidence = ai_type, ai_class, ai_confidence
            return False
        better = v.ai_vehicle_type is None or (ai_confidence or 0.0) > (v.ai_vehicle_confidence or 0.0)
        if not better:
            return False
        old = {"vehicle_type": v.vehicle_type, "status": v.vehicle_type_status, "ai_class": v.ai_vehicle_class, "ai_confidence": v.ai_vehicle_confidence}
        v.ai_vehicle_type, v.ai_vehicle_class, v.ai_vehicle_confidence = ai_type, ai_class, ai_confidence
        auto = ai_type in (self.settings.get("vehicle_category.ai_auto_confirm_types") or [])
        v.vehicle_type, v.vehicle_type_source = ai_type, SRC.AI
        v.vehicle_type_status = CS.CONFIRMED if auto else CS.SUGGESTED
        v.version += 1
        audit_service.record(self.db, self.actor, "visit.category_suggested", "visit", v.id, old=old, new={"vehicle_type": ai_type, "status": v.vehicle_type_status, "ai_class": ai_class, "ai_confidence": ai_confidence}, reason=evidence)
        self._reprice_unpaid(v)
        emit(self.db, "visit.updated", _payload(v), self.branch_id)
        return True

    # ------------------------------------------------------------------ staff confirmation
    def confirm(self, v: Visit, vehicle_type: str, *, reason: str | None = None, update_vehicle_record: bool = True) -> Visit:
        if vehicle_type not in VehicleType.__members__:
            raise ValidationFailed("Unknown vehicle type", details={"field": "vehicle_type"})
        self.db.flush()  # sessions do not autoflush
        paid = self.db.scalar(select(Bill).where(Bill.visit_id == v.id, Bill.status == BillStatus.PAID))
        if paid is not None and vehicle_type != v.vehicle_type:
            if self.actor.role != Role.OWNER or not (reason and reason.strip()):
                raise Conflict(
                    f"Bill {paid.bill_no} is already paid for {paid.vehicle_type_snapshot or 'this vehicle'}; only the owner can change the category, with a reason (the paid bill is not changed - cancel and re-bill to correct the amount)",
                    code="bill_paid",
                )
        old = {"vehicle_type": v.vehicle_type, "status": v.vehicle_type_status, "source": v.vehicle_type_source}
        changed = (v.vehicle_type, v.vehicle_type_status) != (vehicle_type, CS.CONFIRMED)
        v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source = vehicle_type, CS.CONFIRMED, SRC.STAFF
        v.vehicle_type_confirmed_by, v.vehicle_type_confirmed_at = self.actor.user_id, utcnow()
        if changed:
            v.version += 1
        audit_service.record(self.db, self.actor, "visit.category_confirmed", "visit", v.id, old=old, new={"vehicle_type": vehicle_type, "status": CS.CONFIRMED, "source": SRC.STAFF}, reason=reason)
        self._reprice_unpaid(v)
        emit(self.db, "visit.updated", _payload(v), self.branch_id)
        if update_vehicle_record and v.vehicle_id:
            vehicle = self.db.get(Vehicle, v.vehicle_id)
            if vehicle and vehicle.vehicle_type != vehicle_type:
                audit_service.record(self.db, self.actor, "vehicle.update", "vehicle", vehicle.id, old={"vehicle_type": vehicle.vehicle_type}, new={"vehicle_type": vehicle_type}, reason=f"category confirmed on visit {v.visit_no}")
                vehicle.vehicle_type = vehicle_type
                self.sync_from_vehicle(vehicle, exclude_visit_id=v.id)
        return v

    def sync_from_vehicle(self, vehicle: Vehicle, *, exclude_visit_id: int | None = None) -> int:
        """Registered vehicle type changed or was just linked: apply it to the vehicle's OPEN visits
        (never to closed history, never over a paid bill). Returns the number of visits updated."""
        self.db.flush()  # sessions do not autoflush
        n = 0
        for v in self.db.scalars(select(Visit).where(Visit.branch_id == self.branch_id, Visit.vehicle_id == vehicle.id, Visit.status.in_(OPEN_STATUSES))):
            if v.id == exclude_visit_id:
                continue
            if self.db.scalar(select(Bill.id).where(Bill.visit_id == v.id, Bill.status == BillStatus.PAID)):
                continue
            if (v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source) == (vehicle.vehicle_type, CS.CONFIRMED, SRC.VEHICLE_RECORD):
                continue
            old = {"vehicle_type": v.vehicle_type, "status": v.vehicle_type_status}
            v.vehicle_type, v.vehicle_type_status, v.vehicle_type_source = vehicle.vehicle_type, CS.CONFIRMED, SRC.VEHICLE_RECORD
            v.version += 1
            audit_service.record(self.db, self.actor, "visit.category_from_vehicle", "visit", v.id, old=old, new={"vehicle_type": vehicle.vehicle_type, "status": CS.CONFIRMED})
            self._reprice_unpaid(v)
            emit(self.db, "visit.updated", _payload(v), self.branch_id)
            n += 1
        return n

    # ------------------------------------------------------------------ billing link
    def _price(self, vehicle_type: str | None) -> PriceListEntry | None:
        if not vehicle_type:
            return None
        now = utcnow()
        return self.db.scalar(
            select(PriceListEntry)
            .where(PriceListEntry.branch_id == self.branch_id, PriceListEntry.vehicle_type == vehicle_type, PriceListEntry.effective_from <= now)
            .order_by(PriceListEntry.effective_from.desc(), PriceListEntry.id.desc())
            .limit(1)
        )

    def _reprice_unpaid(self, v: Visit) -> None:
        """Draft prices follow the category: an UNPAID bill's price-list BASE line is re-priced
        (audited). Manually priced lines and paid/cancelled bills are never touched."""
        if v.vehicle_type_status != CS.CONFIRMED:
            return
        self.db.flush()  # sessions do not autoflush
        b = self.db.scalar(select(Bill).where(Bill.visit_id == v.id, Bill.status == BillStatus.UNPAID))
        if b is None:
            return
        price = self._price(v.vehicle_type)
        if price is None:
            return
        changed = False
        old = [(ln.description, ln.amount_paise) for ln in b.lines]
        for ln in b.lines:
            if ln.kind == BillLineKind.BASE and ln.from_price_list and ln.unit_paise != price.amount_paise:
                ln.unit_paise, ln.amount_paise = price.amount_paise, price.amount_paise * ln.quantity
                ln.description = f"{v.vehicle_type.title()} wash"
                changed = True
        if b.vehicle_type_snapshot != v.vehicle_type:
            b.vehicle_type_snapshot = v.vehicle_type
            changed = True
        if not changed:
            return
        subtotal = sum(ln.amount_paise for ln in b.lines)
        b.subtotal_paise = subtotal
        b.tax_paise = round(subtotal * b.tax_rate_bp / 10000) if b.gst_enabled else 0
        b.total_paise = b.subtotal_paise + b.tax_paise
        audit_service.record(self.db, self.actor, "bill.reprice", "bill", b.id, old={"lines": old}, new={"lines": [(ln.description, ln.amount_paise) for ln in b.lines], "total_paise": b.total_paise}, reason=f"vehicle category {v.vehicle_type} confirmed")
        emit(self.db, "bill.updated", {"id": b.id, "visit_id": v.id}, self.branch_id)

