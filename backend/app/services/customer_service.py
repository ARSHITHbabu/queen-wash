"""Customers, vehicles, consent and DPDP data-subject operations (CUS-01..06, PRD 6.5)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.events import emit
from app.domain import plates
from app.domain.enums import (
    OPEN_STATUSES,
    ConsentAction,
    ConsentMethod,
    ConsentPurpose,
    NotificationStatus,
    Role,
    VehicleType,
    VisitFlag,
    VisitStatus,
)
from app.domain.phone import normalise_indian_mobile
from app.models import (
    Bill,
    ConsentRecord,
    Customer,
    InboundMessage,
    Notification,
    NotificationEvent,
    RecognitionEvent,
    Vehicle,
    VehicleOwnership,
    Visit,
)
from app.services import audit_service
from app.services.context import Actor
from app.services.settings_service import SettingsService


class CustomerService:
    def __init__(self, db: Session, actor: Actor) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id

    # ------------------------------------------------------------------ customers
    def get(self, customer_id: int) -> Customer:
        c = self.db.get(Customer, customer_id)
        if not c or c.branch_id != self.branch_id:
            raise NotFound("Customer not found")
        return c

    def find_by_phone(self, phone: str) -> Customer | None:
        e164 = normalise_indian_mobile(phone)
        if not e164:
            return None
        return self.db.scalar(select(Customer).where(Customer.branch_id == self.branch_id, Customer.phone == e164))

    def create(
        self,
        *,
        phone: str,
        name: str | None,
        whatsapp_consent: bool,
        consent_method: str = ConsentMethod.COUNTER_VERBAL,
        notes: str | None = None,
    ) -> Customer:
        e164 = normalise_indian_mobile(phone)
        if not e164:
            raise ValidationFailed("Enter a valid Indian mobile number (10 digits starting 6-9)", details={"field": "phone"})
        if self.find_by_phone(e164):
            raise Conflict("A customer with this phone number already exists", code="duplicate_phone")
        c = Customer(
            branch_id=self.branch_id,
            phone=e164,
            name=(name or "").strip() or None,
            notes=notes,
            created_by=self.actor.user_id,
        )
        self.db.add(c)
        self.db.flush()
        if whatsapp_consent:
            self._record_consent(c, ConsentAction.GRANT, consent_method)
        audit_service.record(self.db, self.actor, "customer.create", "customer", c.id, new={"name": c.name, "consent": whatsapp_consent})
        emit(self.db, "customer.created", {"id": c.id}, self.branch_id)
        return c

    def update(self, customer_id: int, updates: dict[str, Any]) -> Customer:
        c = self.get(customer_id)
        if c.anonymised_at:
            raise Conflict("This customer has been anonymised")
        if "phone" in updates and updates["phone"] is not None:
            e164 = normalise_indian_mobile(updates["phone"])
            if not e164:
                raise ValidationFailed("Enter a valid Indian mobile number", details={"field": "phone"})
            other = self.find_by_phone(e164)
            if other and other.id != c.id:
                raise Conflict("Another customer already uses this phone number", code="duplicate_phone")
            updates["phone"] = e164
        if "name" in updates:
            updates["name"] = (updates["name"] or "").strip() or None
        old, new = audit_service.diff(c, ["phone", "name", "notes"], updates)
        for k, v in new.items():
            setattr(c, k, v)
        if new:
            audit_service.record(self.db, self.actor, "customer.update", "customer", c.id, old=old, new=new)
            emit(self.db, "customer.updated", {"id": c.id}, self.branch_id)
        return c

    def search(self, q: str | None, *, inactive_days: int | None = None, limit: int = 50, offset: int = 0) -> tuple[list[dict], int]:
        visit_stats = (
            select(
                Visit.customer_id.label("cid"),
                func.count(Visit.id).label("visit_count"),
                func.max(Visit.arrived_at).label("last_visit_at"),
            )
            .where(Visit.branch_id == self.branch_id, Visit.status != VisitStatus.CANCELLED)
            .group_by(Visit.customer_id)
            .subquery()
        )
        spend = (
            select(Bill.customer_id.label("cid"), func.coalesce(func.sum(Bill.total_paise), 0).label("total_spend"))
            .where(Bill.branch_id == self.branch_id, Bill.status == "PAID")
            .group_by(Bill.customer_id)
            .subquery()
        )
        stmt = (
            select(Customer, visit_stats.c.visit_count, visit_stats.c.last_visit_at, spend.c.total_spend)
            .outerjoin(visit_stats, visit_stats.c.cid == Customer.id)
            .outerjoin(spend, spend.c.cid == Customer.id)
            .where(Customer.branch_id == self.branch_id, Customer.anonymised_at.is_(None))
        )
        if q:
            term = q.strip()
            plate_term = plates.clean(term)
            phone_digits = "".join(ch for ch in term if ch.isdigit())
            conds = [Customer.name.ilike(f"%{term}%")]
            if len(phone_digits) >= 3:
                conds.append(Customer.phone.like(f"%{phone_digits}%"))
            if len(plate_term) >= 3:
                vids = select(Vehicle.customer_id).where(Vehicle.plate_canonical.like(f"%{plate_term}%"))
                conds.append(Customer.id.in_(vids))
            stmt = stmt.where(or_(*conds))
        if inactive_days:
            from datetime import timedelta

            cutoff = utcnow() - timedelta(days=inactive_days)
            stmt = stmt.where(or_(visit_stats.c.last_visit_at.is_(None), visit_stats.c.last_visit_at < cutoff))
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.db.execute(stmt.order_by(Customer.created_at.desc()).limit(limit).offset(offset)).all()
        return [
            {"customer": c, "visit_count": vc or 0, "last_visit_at": lv, "total_spend_paise": ts or 0}
            for c, vc, lv, ts in rows
        ], total

    # ------------------------------------------------------------------ consent
    def _record_consent(self, c: Customer, action: ConsentAction, method: str, purpose=ConsentPurpose.WHATSAPP_SERVICE) -> None:
        now = utcnow()
        notice = SettingsService(self.db, self.branch_id).get("business.consent_notice_version")
        self.db.add(
            ConsentRecord(
                branch_id=self.branch_id,
                customer_id=c.id,
                purpose=purpose,
                action=action,
                method=method,
                notice_version=notice,
                user_id=self.actor.user_id,
                created_at=now,
            )
        )
        if purpose == ConsentPurpose.WHATSAPP_SERVICE:
            if action == ConsentAction.GRANT:
                c.whatsapp_consent, c.consent_at, c.consent_source, c.opted_out_at = True, now, method, None
            else:
                c.whatsapp_consent, c.opted_out_at = False, now
                self._cancel_queued_notifications(c.id, "consent withdrawn")
        else:
            c.marketing_consent = action == ConsentAction.GRANT

    def set_consent(self, customer_id: int, granted: bool, method: str, reason: str | None = None) -> Customer:
        c = self.get(customer_id)
        if c.anonymised_at:
            raise Conflict("This customer has been anonymised")
        if granted == c.whatsapp_consent:
            return c
        self._record_consent(c, ConsentAction.GRANT if granted else ConsentAction.WITHDRAW, method)
        audit_service.record(
            self.db, self.actor, "customer.consent", "customer", c.id, old={"whatsapp_consent": not granted}, new={"whatsapp_consent": granted, "method": method}, reason=reason
        )
        emit(self.db, "customer.updated", {"id": c.id}, self.branch_id)
        return c

    def consent_history(self, customer_id: int) -> list[ConsentRecord]:
        self.get(customer_id)
        return list(self.db.scalars(select(ConsentRecord).where(ConsentRecord.customer_id == customer_id).order_by(ConsentRecord.created_at.desc())))

    def _cancel_queued_notifications(self, customer_id: int, reason: str) -> None:
        for n in self.db.scalars(
            select(Notification).where(Notification.customer_id == customer_id, Notification.status == NotificationStatus.QUEUED)
        ):
            n.status, n.error = NotificationStatus.CANCELLED, reason

    # ------------------------------------------------------------------ DPDP erasure / access
    def anonymise(self, customer_id: int, reason: str) -> Customer:
        """Removes name and phone everywhere, unlinks plates; keeps anonymised visit/bill totals (AC-14)."""
        if self.actor.role != Role.OWNER:
            raise Forbidden("Only the owner can delete customer data")
        if not reason:
            raise ValidationFailed("A reason is required")
        return self._erase(self.get(customer_id), reason)

    def purge_inactive(self, years: int, *, limit: int = 200) -> int:
        """Retention (PRD 6.5): erase customers with no visit for ``years`` years.

        Activity = latest visit arrival, or the registration date when there is none. Customers
        with an open visit are never touched. Runs as the system actor; every erasure is audited
        with the retention reason, exactly like a manual erasure."""
        if not self.actor.is_system:
            raise Forbidden("Retention purge runs only as the system scheduler")
        cutoff = utcnow() - timedelta(days=365 * int(years))
        last_visit = (
            select(Visit.customer_id, func.max(Visit.arrived_at).label("last"))
            .where(Visit.branch_id == self.branch_id, Visit.customer_id.is_not(None))
            .group_by(Visit.customer_id)
            .subquery()
        )
        open_visit = select(Visit.id).where(Visit.customer_id == Customer.id, Visit.status.in_(OPEN_STATUSES)).exists()
        rows = self.db.scalars(
            select(Customer)
            .outerjoin(last_visit, last_visit.c.customer_id == Customer.id)
            .where(
                Customer.branch_id == self.branch_id,
                Customer.anonymised_at.is_(None),
                func.coalesce(last_visit.c.last, Customer.created_at) < cutoff,
                ~open_visit,
            )
            .limit(limit)
        ).all()
        for c in rows:
            self._erase(c, f"retention: no visit for {years} year(s)")
        return len(rows)

    def _erase(self, c: Customer, reason: str) -> Customer:
        if c.anonymised_at:
            return c
        old = {"name_present": bool(c.name), "phone_present": bool(c.phone)}  # never the values themselves
        self._record_consent(c, ConsentAction.WITHDRAW, ConsentMethod.ANONYMISATION)
        phone_before = c.phone
        c.name, c.phone, c.notes = None, None, None
        c.whatsapp_consent = False
        c.marketing_consent = False
        c.anonymised_at = utcnow()
        for v in list(c.vehicles):
            self._end_ownership(v, "customer data erased")
            v.customer_id = None
        for b in self.db.scalars(select(Bill).where(Bill.customer_id == c.id)):
            b.customer_name_snapshot = None
        for n in self.db.scalars(select(Notification).where(Notification.customer_id == c.id)):
            n.to_phone = None
            n.rendered_body = "[removed on customer data erasure]"
            n.params = []
        notif_ids = list(
            self.db.scalars(select(Notification.id).where(Notification.customer_id == c.id))
        )
        if notif_ids:
            # Provider status payloads carry the recipient's number (WhatsApp `recipient_id`).
            for ev in self.db.scalars(select(NotificationEvent).where(NotificationEvent.notification_id.in_(notif_ids))):
                ev.payload, ev.detail = None, ("[removed on customer data erasure]" if ev.detail else None)
        inbound = InboundMessage.matched_customer_id == c.id
        if phone_before:
            inbound = or_(inbound, InboundMessage.from_phone == phone_before)  # also replies never matched to the record
        for m in self.db.scalars(select(InboundMessage).where(InboundMessage.branch_id == self.branch_id, inbound)):
            m.from_phone, m.body = None, "[removed]"
        redacted = audit_service.redact_personal_data(self.db, self.branch_id, "customer", c.id)
        audit_service.record(self.db, self.actor, "customer.anonymise", "customer", c.id, old=old, new={"anonymised": True, "audit_rows_redacted": redacted}, reason=reason)
        emit(self.db, "customer.updated", {"id": c.id}, self.branch_id)
        return c

    def export_data(self, customer_id: int) -> dict[str, Any]:
        """Data-access request: everything held about the customer (owner only)."""
        if self.actor.role != Role.OWNER:
            raise Forbidden("Only the owner can export customer data")
        c = self.get(customer_id)
        vehicles = list(self.db.scalars(select(Vehicle).where(Vehicle.customer_id == c.id)))
        visits = list(self.db.scalars(select(Visit).where(Visit.customer_id == c.id).order_by(Visit.arrived_at)))
        bills = list(self.db.scalars(select(Bill).where(Bill.customer_id == c.id)))
        notes = list(self.db.scalars(select(Notification).where(Notification.customer_id == c.id)))
        ownerships = list(self.db.scalars(select(VehicleOwnership).where(VehicleOwnership.customer_id == c.id)))
        vehicle_ids = {v.id for v in vehicles} | {o.vehicle_id for o in ownerships}
        inbound_filter = InboundMessage.matched_customer_id == c.id
        if c.phone:
            inbound_filter = or_(inbound_filter, InboundMessage.from_phone == c.phone)
        inbound = list(self.db.scalars(select(InboundMessage).where(inbound_filter).order_by(InboundMessage.received_at)))
        events = (
            list(self.db.scalars(select(RecognitionEvent).where(RecognitionEvent.matched_vehicle_id.in_(vehicle_ids)).order_by(RecognitionEvent.captured_at)))
            if vehicle_ids
            else []
        )
        image_ids = sorted(
            {m for v in visits for m in (v.snapshot_media_id, v.plate_crop_media_id, v.latest_snapshot_media_id) if m}
            | {m for e in events for m in (e.snapshot_media_id, e.plate_crop_media_id) if m}
        )
        audit_service.record(self.db, self.actor, "customer.export", "customer", c.id)
        return {
            "customer": {
                "id": c.id,
                "name": c.name,
                "phone": c.phone,
                "whatsapp_consent": c.whatsapp_consent,
                "marketing_consent": c.marketing_consent,
                "notes": c.notes,
                "consent_at": c.consent_at,
                "opted_out_at": c.opted_out_at,
                "created_at": c.created_at,
            },
            "consent_history": [
                {"action": r.action, "purpose": r.purpose, "method": r.method, "at": r.created_at, "notice_version": r.notice_version}
                for r in self.consent_history(c.id)
            ],
            "vehicles": [{"plate": v.plate_display, "type": v.vehicle_type, "make": v.make, "model": v.model, "colour": v.colour, "notes": v.notes} for v in vehicles],
            "vehicle_ownership_history": [{"vehicle_id": o.vehicle_id, "from": o.valid_from, "to": o.valid_to, "reason": o.reason} for o in ownerships],
            "visits": [
                {"visit_no": v.visit_no, "plate": v.plate_display, "status": v.status, "arrived_at": v.arrived_at, "delivered_at": v.delivered_at, "notes": v.notes}
                for v in visits
            ],
            "bills": [{"bill_no": b.bill_no, "total_rupees": b.total_paise / 100, "status": b.status, "date": b.created_at} for b in bills],
            "messages": [{"template": n.template_code, "status": n.status, "at": n.queued_at, "body": n.rendered_body} for n in notes],
            "messages_received": [{"at": m.received_at, "from": m.from_phone, "body": m.body, "action": m.action} for m in inbound],
            "camera_sightings": [
                {"at": e.captured_at, "detection_point": e.source_role, "plate_read": e.plate_display or e.plate_raw, "method": e.method} for e in events
            ],
            # Images are listed by reference; the owner retrieves them from /api/v1/media/{id} if requested.
            "image_media_ids": image_ids,
            "exported_at": utcnow(),
        }

    # ------------------------------------------------------------------ vehicles
    def get_vehicle(self, vehicle_id: int) -> Vehicle:
        v = self.db.get(Vehicle, vehicle_id)
        if not v or v.branch_id != self.branch_id:
            raise NotFound("Vehicle not found")
        return v

    def vehicle_by_plate(self, canonical: str) -> Vehicle | None:
        return self.db.scalar(select(Vehicle).where(Vehicle.branch_id == self.branch_id, Vehicle.plate_canonical == canonical))

    def register_vehicle(
        self,
        *,
        plate: str,
        vehicle_type: str,
        customer_id: int | None,
        make: str | None = None,
        model: str | None = None,
        colour: str | None = None,
        plate_colour: str | None = None,
    ) -> Vehicle:
        a = plates.analyse(plate, allow_other=True)
        if not a.is_valid or not a.canonical:
            raise ValidationFailed(
                "Plate number is not in a recognised format: " + "; ".join(a.issues),
                details={"field": "plate", "candidates": [c.canonical for c in a.candidates]},
            )
        if vehicle_type not in VehicleType.__members__:
            raise ValidationFailed("Unknown vehicle type", details={"field": "vehicle_type"})
        if self.vehicle_by_plate(a.canonical):
            raise Conflict(f"Vehicle {a.display} is already registered", code="duplicate_plate")
        if customer_id is not None:
            self.get(customer_id)
        v = Vehicle(
            branch_id=self.branch_id,
            customer_id=customer_id,
            plate_canonical=a.canonical,
            plate_display=a.display or a.canonical,
            plate_format=a.format.value,
            vehicle_type=vehicle_type,
            make=make,
            model=model,
            colour=colour,
            plate_colour=plate_colour,
            created_by=self.actor.user_id,
        )
        self.db.add(v)
        try:
            self.db.flush()
        except IntegrityError as e:
            raise Conflict("Vehicle already registered", code="duplicate_plate") from e
        if customer_id is not None:
            self.db.add(VehicleOwnership(branch_id=self.branch_id, vehicle_id=v.id, customer_id=customer_id, reason="registration", changed_by=self.actor.user_id))
        audit_service.record(self.db, self.actor, "vehicle.create", "vehicle", v.id, new={"plate": v.plate_canonical, "type": vehicle_type, "customer_id": customer_id})
        self._link_open_visits(v)
        emit(self.db, "vehicle.created", {"id": v.id, "plate": v.plate_canonical}, self.branch_id)
        return v

    def update_vehicle(self, vehicle_id: int, updates: dict[str, Any]) -> Vehicle:
        v = self.get_vehicle(vehicle_id)
        if "vehicle_type" in updates and updates["vehicle_type"] not in VehicleType.__members__:
            raise ValidationFailed("Unknown vehicle type")
        if "plate" in updates and updates["plate"]:
            a = plates.analyse(updates.pop("plate"), allow_other=True)
            if not a.is_valid or not a.canonical:
                raise ValidationFailed("Plate number is not in a recognised format")
            other = self.vehicle_by_plate(a.canonical)
            if other and other.id != v.id:
                raise Conflict("Another vehicle already has this plate", code="duplicate_plate")
            updates.update(plate_canonical=a.canonical, plate_display=a.display or a.canonical, plate_format=a.format.value)
        fields = ["plate_canonical", "plate_display", "plate_format", "vehicle_type", "make", "model", "colour", "plate_colour", "notes"]
        old, new = audit_service.diff(v, fields, updates)
        for k, val in new.items():
            setattr(v, k, val)
        if new:
            audit_service.record(self.db, self.actor, "vehicle.update", "vehicle", v.id, old=old, new=new)
            emit(self.db, "vehicle.updated", {"id": v.id}, self.branch_id)
            if "vehicle_type" in new:
                # The registered category is authoritative for the vehicle's open visits (and their draft bills).
                from app.services.vehicle_category_service import VehicleCategoryService  # noqa: PLC0415

                VehicleCategoryService(self.db, self.actor).sync_from_vehicle(v)
        return v

    def _end_ownership(self, v: Vehicle, reason: str) -> None:
        cur = self.db.scalar(
            select(VehicleOwnership).where(VehicleOwnership.vehicle_id == v.id, VehicleOwnership.valid_to.is_(None))
        )
        if cur:
            cur.valid_to = utcnow()
            cur.reason = (cur.reason or "") + f" | ended: {reason}"

    def transfer_vehicle(self, vehicle_id: int, new_customer_id: int, reason: str) -> Vehicle:
        """CUS-04: change current owner; history stays with the old owner via visit snapshots."""
        v = self.get_vehicle(vehicle_id)
        new_owner = self.get(new_customer_id)
        if new_owner.anonymised_at:
            raise Conflict("Cannot transfer to an anonymised customer")
        if v.customer_id == new_customer_id:
            return v
        old_owner = v.customer_id
        self._end_ownership(v, reason or "transfer")
        v.customer_id = new_customer_id
        self.db.add(VehicleOwnership(branch_id=self.branch_id, vehicle_id=v.id, customer_id=new_customer_id, reason=reason or "transfer", changed_by=self.actor.user_id))
        # Open visits follow the vehicle to its new owner; closed visits keep their snapshot.
        for visit in self.db.scalars(select(Visit).where(Visit.vehicle_id == v.id, Visit.status.not_in(["DELIVERED", "CANCELLED"]))):
            visit.customer_id = new_customer_id
            visit.remove_flag(VisitFlag.UNREGISTERED)
        audit_service.record(self.db, self.actor, "vehicle.transfer", "vehicle", v.id, old={"customer_id": old_owner}, new={"customer_id": new_customer_id}, reason=reason)
        emit(self.db, "vehicle.updated", {"id": v.id}, self.branch_id)
        return v

    def ownership_history(self, vehicle_id: int) -> list[VehicleOwnership]:
        return list(self.db.scalars(select(VehicleOwnership).where(VehicleOwnership.vehicle_id == vehicle_id).order_by(VehicleOwnership.valid_from)))

    def search_vehicles(self, q: str | None, vehicle_type: str | None = None, limit: int = 50, offset: int = 0) -> tuple[list[Vehicle], int]:
        stmt = select(Vehicle).where(Vehicle.branch_id == self.branch_id)
        if q:
            term = plates.clean(q)
            if self.actor.role in (Role.OWNER, Role.COUNTER):
                stmt = stmt.outerjoin(Customer, Customer.id == Vehicle.customer_id).where(
                    or_(Vehicle.plate_canonical.like(f"%{term}%"), Customer.name.ilike(f"%{q.strip()}%"), Customer.phone.like(f"%{''.join(ch for ch in q if ch.isdigit()) or '~'}%"))
                )
            else:
                # BAY: plate search only. Searching by name/phone would reveal personal data
                # through which rows match (audit H1).
                stmt = stmt.where(Vehicle.plate_canonical.like(f"%{term}%"))
        if vehicle_type:
            stmt = stmt.where(Vehicle.vehicle_type == vehicle_type)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = list(self.db.scalars(stmt.order_by(Vehicle.created_at.desc()).limit(limit).offset(offset)))
        return rows, total

    def all_plates(self) -> list[str]:
        return list(self.db.scalars(select(Vehicle.plate_canonical).where(Vehicle.branch_id == self.branch_id)))

    def _link_open_visits(self, v: Vehicle) -> None:
        """After registering a plate, attach any open visit for it (new-customer flow, PRD 4.2 step 3)."""
        for visit in self.db.scalars(
            select(Visit).where(
                Visit.branch_id == self.branch_id,
                Visit.plate_canonical == v.plate_canonical,
                Visit.status.not_in(["DELIVERED", "CANCELLED"]),
            )
        ):
            visit.vehicle_id = v.id
            visit.remove_flag(VisitFlag.NEW_VEHICLE)
            if v.customer_id:
                visit.customer_id = v.customer_id
                visit.remove_flag(VisitFlag.UNREGISTERED)
            emit(self.db, "visit.updated", {"id": visit.id}, self.branch_id)
        # Registration is a staff decision about the category: apply it to the open visits (draft bills follow).
        from app.services.vehicle_category_service import VehicleCategoryService  # noqa: PLC0415

        VehicleCategoryService(self.db, self.actor).sync_from_vehicle(v)

    def register_walk_in(
        self,
        *,
        phone: str,
        name: str | None,
        whatsapp_consent: bool,
        plate: str,
        vehicle_type: str,
        make: str | None = None,
        model: str | None = None,
        colour: str | None = None,
    ) -> tuple[Customer, Vehicle, bool]:
        """Single-screen registration (target < 60 s): reuse customer by phone, create or link vehicle.

        Returns (customer, vehicle, customer_was_created).
        """
        customer = self.find_by_phone(phone)
        created = False
        if customer is None:
            customer = self.create(phone=phone, name=name, whatsapp_consent=whatsapp_consent)
            created = True
        else:
            if name and not customer.name:
                customer.name = name.strip()
            if whatsapp_consent and not customer.whatsapp_consent:
                self.set_consent(customer.id, True, ConsentMethod.COUNTER_VERBAL)
        a = plates.analyse(plate, allow_other=True)
        if not a.canonical:
            raise ValidationFailed("Plate number is not in a recognised format", details={"field": "plate"})
        vehicle = self.vehicle_by_plate(a.canonical)
        if vehicle is None:
            vehicle = self.register_vehicle(plate=plate, vehicle_type=vehicle_type, customer_id=customer.id, make=make, model=model, colour=colour)
        else:
            if vehicle.customer_id and vehicle.customer_id != customer.id:
                raise Conflict(
                    f"{vehicle.plate_display} belongs to another customer; use 'Transfer ownership'",
                    code="vehicle_owned_by_other",
                    details={"vehicle_id": vehicle.id, "owner_id": vehicle.customer_id},
                )
            if vehicle.customer_id is None:
                vehicle.customer_id = customer.id
                self.db.add(VehicleOwnership(branch_id=self.branch_id, vehicle_id=vehicle.id, customer_id=customer.id, reason="registration", changed_by=self.actor.user_id))
            if vehicle_type and vehicle.vehicle_type != vehicle_type:
                vehicle.vehicle_type = vehicle_type
            self._link_open_visits(vehicle)
        return customer, vehicle, created
