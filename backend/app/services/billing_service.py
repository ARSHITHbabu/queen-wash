"""Billing (BIL-01..06): price list, one bill per visit, sequential FY numbers, payments, cancellation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import financial_year, local_date, utcnow
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.events import emit
from app.domain.enums import BillLineKind, BillStatus, PaymentMode, Role, VehicleType, VehicleTypeStatus, VisitStatus
from app.models import Bill, BillLine, BillSequence, Branch, Customer, PriceListEntry, Visit
from app.services import audit_service
from app.services.context import Actor
from app.services.notification_service import NotificationService
from app.services.settings_service import SettingsService

BILLABLE_STATUSES = {VisitStatus.WASH_COMPLETED, VisitStatus.READY_FOR_PICKUP, VisitStatus.DELIVERED}


class BillingService:
    def __init__(self, db: Session, actor: Actor) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id
        self.settings = SettingsService(db, actor.branch_id)

    # ------------------------------------------------------------------ price list
    def current_prices(self) -> dict[str, PriceListEntry]:
        now = utcnow()
        out: dict[str, PriceListEntry] = {}
        for vt in VehicleType:
            e = self.db.scalar(
                select(PriceListEntry)
                .where(PriceListEntry.branch_id == self.branch_id, PriceListEntry.vehicle_type == vt, PriceListEntry.effective_from <= now)
                .order_by(PriceListEntry.effective_from.desc(), PriceListEntry.id.desc())
                .limit(1)
            )
            if e:
                out[vt.value] = e
        return out

    def price_history(self) -> list[PriceListEntry]:
        return list(self.db.scalars(select(PriceListEntry).where(PriceListEntry.branch_id == self.branch_id).order_by(PriceListEntry.effective_from.desc())))

    def set_price(self, vehicle_type: str, amount_paise: int, note: str | None) -> PriceListEntry:
        if self.actor.role != Role.OWNER:
            raise Forbidden("Only the owner can change prices")
        if vehicle_type not in VehicleType.__members__:
            raise ValidationFailed("Unknown vehicle type")
        if amount_paise < 0 or amount_paise > 10_000_000:
            raise ValidationFailed("Price must be between 0 and 1,00,000")
        old = self.current_prices().get(vehicle_type)
        e = PriceListEntry(branch_id=self.branch_id, vehicle_type=vehicle_type, amount_paise=amount_paise, note=note, created_by=self.actor.user_id, effective_from=utcnow())
        self.db.add(e)
        self.db.flush()
        audit_service.record(self.db, self.actor, "price.set", "price_list", vehicle_type, old={"amount_paise": old.amount_paise if old else None}, new={"amount_paise": amount_paise}, reason=note)
        return e

    # ------------------------------------------------------------------ bills
    def get(self, bill_id: int) -> Bill:
        b = self.db.get(Bill, bill_id)
        if not b or b.branch_id != self.branch_id:
            raise NotFound("Bill not found")
        return b

    def active_bill_for_visit(self, visit_id: int) -> Bill | None:
        return self.db.scalar(select(Bill).where(Bill.visit_id == visit_id, Bill.status != BillStatus.CANCELLED))

    def _allocate_number(self) -> tuple[str, str, int]:
        branch = self.db.get(Branch, self.branch_id)
        fy = financial_year(utcnow(), branch.timezone if branch else None)
        seq = self.db.scalar(
            select(BillSequence).where(BillSequence.branch_id == self.branch_id, BillSequence.financial_year == fy).with_for_update()
        )
        if seq is None:
            seq = BillSequence(branch_id=self.branch_id, financial_year=fy, last_number=0)
            self.db.add(seq)
        seq.last_number += 1
        self.db.flush()
        prefix = branch.bill_prefix if branch else "QW"
        return f"{prefix}/{fy}/{seq.last_number:06d}", fy, seq.last_number

    def _validate_lines(self, lines: list[dict[str, Any]]) -> list[BillLine]:
        if not lines:
            raise ValidationFailed("A bill needs at least one line")
        out = []
        for i, ln in enumerate(lines):
            kind = ln.get("kind", BillLineKind.EXTRA)
            if kind not in BillLineKind.__members__:
                raise ValidationFailed(f"Line {i + 1}: unknown kind")
            desc = (ln.get("description") or "").strip()
            if not desc:
                raise ValidationFailed(f"Line {i + 1}: description is required")
            qty = int(ln.get("quantity", 1))
            unit = int(ln.get("unit_paise", 0))
            if qty < 1 or qty > 100:
                raise ValidationFailed(f"Line {i + 1}: quantity must be 1-100")
            if kind != BillLineKind.ADJUSTMENT and unit < 0:
                raise ValidationFailed(f"Line {i + 1}: only adjustment lines can be negative")
            out.append(
                BillLine(
                    position=i,
                    kind=kind,
                    description=desc[:200],
                    quantity=qty,
                    unit_paise=unit,
                    amount_paise=qty * unit,
                    note=ln.get("note"),
                    from_price_list=bool(ln.get("from_price_list", False)),
                )
            )
        return out

    def _recalculate(self, b: Bill) -> None:
        subtotal = sum(ln.amount_paise for ln in b.lines)
        if subtotal < 0:
            raise ValidationFailed("Bill total cannot be negative")
        b.subtotal_paise = subtotal
        b.tax_paise = round(subtotal * b.tax_rate_bp / 10000) if b.gst_enabled else 0
        b.total_paise = b.subtotal_paise + b.tax_paise

    def category_pending(self, visit: Visit) -> bool:
        """True when the category may not price a bill yet (AI suggestion / unknown, not confirmed)."""
        if not self.settings.get("billing.require_confirmed_vehicle_type"):
            return visit.vehicle_type is None
        return visit.vehicle_type_status != VehicleTypeStatus.CONFIRMED or visit.vehicle_type is None

    def draft(self, visit: Visit) -> dict[str, Any]:
        """Suggested bill. While the category is unconfirmed the price is PENDING: the lines show the
        suggestion's price for information only and a bill cannot be created until staff confirm."""
        pending = self.category_pending(visit)
        return {
            "lines": self.draft_lines(visit) if visit.vehicle_type else [],
            "price_pending": pending,
            "vehicle_type": visit.vehicle_type,
            "vehicle_type_status": visit.vehicle_type_status,
            "vehicle_type_source": visit.vehicle_type_source,
            "ai_vehicle_class": visit.ai_vehicle_class,
            "pending_reason": (
                None
                if not pending
                else "Vehicle category not known - choose it before billing"
                if visit.vehicle_type is None
                else f"Category {visit.vehicle_type} is an AI suggestion (detector class '{visit.ai_vehicle_class or '?'}'); the detector cannot tell autos, vans or pickups from lorries - confirm it before billing"
            ),
            "prices": {k: e.amount_paise for k, e in self.current_prices().items()},
        }

    def draft_lines(self, visit: Visit) -> list[dict[str, Any]]:
        vt = visit.vehicle_type or "OTHER"
        price = self.current_prices().get(vt)
        return [
            {
                "kind": BillLineKind.BASE.value,
                "description": f"{vt.title()} wash",
                "quantity": 1,
                "unit_paise": price.amount_paise if price else 0,
                "from_price_list": price is not None,
            }
        ]

    def create(self, visit_id: int, lines: list[dict[str, Any]] | None = None, notes: str | None = None, *, confirm_vehicle_type: str | None = None) -> Bill:
        visit = self.db.get(Visit, visit_id)
        if not visit or visit.branch_id != self.branch_id:
            raise NotFound("Visit not found")
        if visit.status == VisitStatus.CANCELLED:
            raise Conflict("Cannot bill a cancelled visit")
        if visit.status not in BILLABLE_STATUSES and self.actor.role != Role.OWNER:
            raise Conflict("Bills can be created once the wash is completed")
        if self.active_bill_for_visit(visit.id):
            raise Conflict("This visit already has a bill", code="bill_exists")
        if confirm_vehicle_type:
            # Staff confirm the category in the same step as billing (one action, audited).
            from app.services.vehicle_category_service import VehicleCategoryService  # noqa: PLC0415

            VehicleCategoryService(self.db, self.actor).confirm(visit, confirm_vehicle_type, reason="confirmed while billing")
        if self.category_pending(visit):
            raise Conflict(
                self.draft(visit)["pending_reason"] or "Confirm the vehicle category before billing",
                code="vehicle_type_unconfirmed",
                details={"vehicle_type": visit.vehicle_type, "vehicle_type_status": visit.vehicle_type_status},
            )
        line_data = lines or self.draft_lines(visit)
        self._require_note_for_price_change(visit, line_data)
        bill_no, fy, seq = self._allocate_number()
        gst = bool(self.settings.get("billing.gst_enabled"))
        branch = self.db.get(Branch, self.branch_id)
        customer = self.db.get(Customer, visit.customer_id) if visit.customer_id else None
        b = Bill(
            branch_id=self.branch_id,
            visit_id=visit.id,
            bill_no=bill_no,
            financial_year=fy,
            sequence=seq,
            status=BillStatus.UNPAID,
            gst_enabled=gst,
            gstin=branch.gstin if gst and branch else None,
            sac_code=self.settings.get("billing.sac_code") if gst else None,
            tax_rate_bp=int(round(float(self.settings.get("billing.gst_rate_percent")) * 100)) if gst else 0,
            plate_snapshot=visit.plate_display,
            vehicle_type_snapshot=visit.vehicle_type,
            customer_name_snapshot=customer.name if customer else None,
            customer_id=customer.id if customer else None,
            notes=notes,
            created_by=self.actor.user_id,
        )
        b.lines = self._validate_lines(line_data)
        self._recalculate(b)
        self.db.add(b)
        try:
            with self.db.begin_nested():
                self.db.flush()
        except IntegrityError as e:
            raise Conflict("This visit already has a bill", code="bill_exists") from e
        audit_service.record(self.db, self.actor, "bill.create", "bill", b.id, new={"bill_no": bill_no, "total_paise": b.total_paise, "visit_id": visit.id})
        emit(self.db, "bill.created", {"id": b.id, "visit_id": visit.id, "bill_no": bill_no}, self.branch_id)
        return b

    def _require_note_for_price_change(self, visit: Visit, lines: list[dict[str, Any]]) -> None:
        """Price controls (audit M6): a changed BASE price and every discount need a written reason;
        counter staff may discount at most ``billing.max_counter_discount_percent`` of the bill,
        larger discounts need the owner. ``from_price_list`` is decided here, never by the client."""
        price = self.current_prices().get(visit.vehicle_type or "OTHER")
        gross = discount = 0
        for ln in lines:
            kind = ln.get("kind", "BASE")
            unit, qty = int(ln.get("unit_paise", 0)), int(ln.get("quantity", 1))
            note = (ln.get("note") or "").strip()
            ln["from_price_list"] = bool(kind == BillLineKind.BASE and price and unit == price.amount_paise)
            if kind == BillLineKind.BASE and price and unit != price.amount_paise and not note:
                raise ValidationFailed("Add a note explaining the changed price", details={"field": "note"})
            if kind == BillLineKind.ADJUSTMENT and unit < 0 and len(note) < 3:
                raise ValidationFailed("Add a note explaining the discount", details={"field": "note"})
            if unit > 0:
                gross += unit * qty
            if kind == BillLineKind.BASE and price and unit < price.amount_paise:
                discount += (price.amount_paise - unit) * qty
                gross += (price.amount_paise - unit) * qty
            if kind == BillLineKind.ADJUSTMENT and unit < 0:
                discount += -unit * qty
        if self.actor.role != Role.OWNER and discount:
            limit_pct = float(self.settings.get("billing.max_counter_discount_percent"))
            if gross <= 0 or 100 * discount / gross > limit_pct + 1e-9:
                raise Forbidden(f"Discounts above {limit_pct:g}% of the bill need the owner")

    def update_lines(self, bill_id: int, lines: list[dict[str, Any]], notes: str | None = None) -> Bill:
        b = self.get(bill_id)
        if b.status != BillStatus.UNPAID:
            raise Conflict("Only unpaid bills can be edited")
        visit = self.db.get(Visit, b.visit_id)
        self._require_note_for_price_change(visit, lines)
        old = {"total_paise": b.total_paise, "lines": [(ln.description, ln.amount_paise) for ln in b.lines]}
        b.lines.clear()
        self.db.flush()
        b.lines.extend(self._validate_lines(lines))
        if notes is not None:
            b.notes = notes
        self._recalculate(b)
        audit_service.record(self.db, self.actor, "bill.update", "bill", b.id, old=old, new={"total_paise": b.total_paise, "lines": [(ln.description, ln.amount_paise) for ln in b.lines]})
        emit(self.db, "bill.updated", {"id": b.id, "visit_id": b.visit_id}, self.branch_id)
        return b

    def pay(self, bill_id: int, payment_mode: str, *, send_receipt: bool | None = None) -> Bill:
        b = self.get(bill_id)
        if b.status != BillStatus.UNPAID:
            raise Conflict(f"Bill is already {b.status.lower()}")
        if payment_mode not in PaymentMode.__members__:
            raise ValidationFailed("Payment mode must be CASH, UPI or CARD")
        b.status, b.payment_mode, b.paid_at = BillStatus.PAID, payment_mode, utcnow()
        audit_service.record(self.db, self.actor, "bill.pay", "bill", b.id, old={"status": "UNPAID"}, new={"status": "PAID", "mode": payment_mode, "total_paise": b.total_paise})
        if send_receipt is None or send_receipt:
            ns = NotificationService(self.db, self.actor)
            if send_receipt:
                ns.enqueue("RECEIPT", bill=b, manual=False)
            else:
                ns.on_bill_paid(b)
        emit(self.db, "bill.updated", {"id": b.id, "visit_id": b.visit_id, "status": b.status}, self.branch_id)
        return b

    def cancel(self, bill_id: int, reason: str) -> Bill:
        """BIL-05: bills are never deleted, only cancelled with a reason."""
        if not reason or not reason.strip():
            raise ValidationFailed("A cancellation reason is required")
        b = self.get(bill_id)
        if b.status == BillStatus.CANCELLED:
            raise Conflict("Bill is already cancelled")
        if self.actor.role != Role.OWNER:
            if self.actor.role != Role.COUNTER:
                raise Forbidden("Only counter staff or the owner can cancel bills")
            branch = self.db.get(Branch, self.branch_id)
            tzn = branch.timezone if branch else None
            if self.settings.get("billing.counter_cancel_same_day_only") and local_date(b.created_at, tzn) != local_date(utcnow(), tzn):
                raise Forbidden("Counter staff can only cancel bills created today; ask the owner")
        visit = self.db.get(Visit, b.visit_id)
        if visit and visit.status == VisitStatus.DELIVERED and b.status == BillStatus.PAID and self.actor.role != Role.OWNER:
            raise Forbidden("Only the owner can cancel a paid bill for a delivered vehicle")
        old = {"status": b.status}
        b.status, b.cancelled_reason, b.cancelled_at, b.cancelled_by = BillStatus.CANCELLED, reason.strip(), utcnow(), self.actor.user_id
        audit_service.record(self.db, self.actor, "bill.cancel", "bill", b.id, old=old, new={"status": "CANCELLED"}, reason=reason)
        emit(self.db, "bill.updated", {"id": b.id, "visit_id": b.visit_id, "status": b.status}, self.branch_id)
        return b

    def list(
        self, *, status: str | None = None, q: str | None = None, date_from=None, date_to=None, payment_mode: str | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[Bill], int]:
        stmt = select(Bill).where(Bill.branch_id == self.branch_id)
        if status:
            stmt = stmt.where(Bill.status == status)
        if payment_mode:
            stmt = stmt.where(Bill.payment_mode == payment_mode)
        if q:
            term = q.strip().upper().replace(" ", "")
            stmt = stmt.where((Bill.bill_no.ilike(f"%{q.strip()}%")) | (func.replace(Bill.plate_snapshot, " ", "").like(f"%{term}%")))
        if date_from:
            stmt = stmt.where(Bill.created_at >= date_from)
        if date_to:
            stmt = stmt.where(Bill.created_at < date_to)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        return list(self.db.scalars(stmt.order_by(Bill.created_at.desc()).limit(limit).offset(offset))), total

    def receipt(self, bill_id: int) -> dict[str, Any]:
        b = self.get(bill_id)
        branch = self.db.get(Branch, self.branch_id)
        half = b.tax_paise // 2
        return {
            "business": {"name": branch.name, "address": branch.address, "phone": branch.phone, "gstin": b.gstin},
            "bill": b,
            "cgst_paise": half if b.gst_enabled else 0,
            "sgst_paise": b.tax_paise - half if b.gst_enabled else 0,
        }
