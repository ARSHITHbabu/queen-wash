"""Visits and their event history. StatusEvent is the source of truth; visit timestamps are copies."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.clock import utcnow
from app.models.base import Base, BranchMixin, IdMixin, TimestampMixin, UTCDateTime

_OPEN_PLATE_WHERE = "plate_canonical IS NOT NULL AND status NOT IN ('DELIVERED', 'CANCELLED')"


class Visit(IdMixin, BranchMixin, TimestampMixin, Base):
    __tablename__ = "visits"
    __table_args__ = (
        Index("ix_visits_status", "branch_id", "status"),
        Index("ix_visits_arrived", "branch_id", "arrived_at"),
        # One open visit per plate, enforced by the database (portable partial index).
        Index(
            "uq_visits_open_plate",
            "branch_id",
            "plate_canonical",
            unique=True,
            sqlite_where=text(_OPEN_PLATE_WHERE),
            postgresql_where=text(_OPEN_PLATE_WHERE),
        ),
    )

    visit_no: Mapped[str] = mapped_column(String(30), index=True)  # human reference e.g. V-261216-003 (numbered per local day of the visit)
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), index=True)
    plate_canonical: Mapped[str | None] = mapped_column(String(16))
    plate_display: Mapped[str | None] = mapped_column(String(24))
    # Business category used for display, search and analytics: the confirmed category, or the
    # current suggestion while vehicle_type_status is SUGGESTED. Billing uses it only when CONFIRMED.
    vehicle_type: Mapped[str | None] = mapped_column(String(16))
    vehicle_type_status: Mapped[str] = mapped_column(String(12), default="UNKNOWN", server_default="UNKNOWN")  # CONFIRMED / SUGGESTED / UNKNOWN
    vehicle_type_source: Mapped[str | None] = mapped_column(String(16))  # VEHICLE_RECORD / STAFF / AI
    vehicle_type_confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    vehicle_type_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Raw model output kept for diagnostics/audit; never billed directly.
    ai_vehicle_class: Mapped[str | None] = mapped_column(String(24))  # detector label, e.g. "truck"
    ai_vehicle_type: Mapped[str | None] = mapped_column(String(16))  # mapped suggestion, e.g. LORRY
    ai_vehicle_confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="ARRIVED")
    location: Mapped[str] = mapped_column(String(20), default="WAITING_AREA")
    status_before_cancel: Mapped[str | None] = mapped_column(String(20))
    status_changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    location_changed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    arrived_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    wash_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Per-bay timestamps (sequential bays, several vehicles at different stages at once).
    bay1_entered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    bay1_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # set while it still physically occupies Bay 1 = waiting to transfer
    bay2_entered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    bay2_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    wash_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    ready_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    exited_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    ready_due_at: Mapped[datetime | None] = mapped_column(UTCDateTime, index=True)

    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    flags: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_via: Mapped[str] = mapped_column(String(20))  # CAMERA / STAFF / SYSTEM
    origin: Mapped[str] = mapped_column(String(20))  # AUTOMATIC / UPLOADED / MANUAL / SIMULATED
    entry_source_id: Mapped[int | None] = mapped_column(ForeignKey("input_sources.id", ondelete="SET NULL"))
    # Soft reference (no FK) to avoid a visits <-> recognition_events FK cycle; events link back via visit_id.
    entry_event_id: Mapped[int | None] = mapped_column(Integer, index=True)
    snapshot_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    plate_crop_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    latest_snapshot_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    merged_into_visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id", ondelete="SET NULL"))
    overstay_alerted_status: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, default=1)  # optimistic locking for staff taps

    status_events: Mapped[list[VisitStatusEvent]] = relationship(
        back_populates="visit", order_by="VisitStatusEvent.occurred_at", cascade="all, delete-orphan"
    )

    def has_flag(self, flag: str) -> bool:
        return flag in (self.flags or [])

    def add_flag(self, flag: str) -> None:
        if flag not in (self.flags or []):
            self.flags = [*(self.flags or []), flag]

    def remove_flag(self, flag: str) -> None:
        if flag in (self.flags or []):
            self.flags = [f for f in self.flags if f != flag]


class VisitStatusEvent(IdMixin, BranchMixin, Base):
    __tablename__ = "visit_status_events"

    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(10))  # CAMERA / STAFF / SYSTEM
    origin: Mapped[str] = mapped_column(String(20))  # AUTOMATIC / UPLOADED / MANUAL / SIMULATED
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)
    is_backfill: Mapped[bool] = mapped_column(Boolean, default=False)  # late event filling a timestamp
    source_id: Mapped[int | None] = mapped_column(ForeignKey("input_sources.id", ondelete="SET NULL"))
    recognition_event_id: Mapped[int | None] = mapped_column(ForeignKey("recognition_events.id", ondelete="SET NULL"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON)

    visit: Mapped[Visit] = relationship(back_populates="status_events")


class VisitLocationEvent(IdMixin, BranchMixin, Base):
    __tablename__ = "visit_location_events"

    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"), index=True)
    from_location: Mapped[str | None] = mapped_column(String(20))
    to_location: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(10))
    origin: Mapped[str] = mapped_column(String(20))
    source_id: Mapped[int | None] = mapped_column(ForeignKey("input_sources.id", ondelete="SET NULL"))
    recognition_event_id: Mapped[int | None] = mapped_column(ForeignKey("recognition_events.id", ondelete="SET NULL"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reason: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime)
    recorded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
