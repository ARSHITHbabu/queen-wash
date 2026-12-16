"""Customers, consent history, vehicles and ownership history."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.clock import utcnow
from app.models.base import Base, BranchMixin, IdMixin, TimestampMixin, UTCDateTime


class Customer(IdMixin, BranchMixin, TimestampMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("branch_id", "phone", name="uq_customers_branch_phone"),)

    phone: Mapped[str | None] = mapped_column(String(20))  # E.164 (+91XXXXXXXXXX); NULL once anonymised
    name: Mapped[str | None] = mapped_column(String(120), index=True)
    whatsapp_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    consent_source: Mapped[str | None] = mapped_column(String(40))
    opted_out_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    anonymised_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    vehicles: Mapped[list[Vehicle]] = relationship(back_populates="customer")


class ConsentRecord(IdMixin, BranchMixin, Base):
    """Append-only consent ledger (DPDP notice & consent; blueprint D4)."""

    __tablename__ = "consent_records"

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(30))
    action: Mapped[str] = mapped_column(String(10))
    method: Mapped[str] = mapped_column(String(30))
    notice_version: Mapped[str | None] = mapped_column(String(20))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Vehicle(IdMixin, BranchMixin, TimestampMixin, Base):
    __tablename__ = "vehicles"
    __table_args__ = (UniqueConstraint("branch_id", "plate_canonical", name="uq_vehicles_branch_plate"),)

    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), index=True)
    plate_canonical: Mapped[str] = mapped_column(String(16))
    plate_display: Mapped[str] = mapped_column(String(24))
    plate_format: Mapped[str] = mapped_column(String(16), default="STANDARD")
    vehicle_type: Mapped[str] = mapped_column(String(16), default="CAR")
    make: Mapped[str | None] = mapped_column(String(60))
    model: Mapped[str | None] = mapped_column(String(60))
    colour: Mapped[str | None] = mapped_column(String(40))
    plate_colour: Mapped[str | None] = mapped_column(String(20))  # WHITE / YELLOW / GREEN / BLACK
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    customer: Mapped[Customer | None] = relationship(back_populates="vehicles")


class VehicleOwnership(IdMixin, BranchMixin, Base):
    """Ownership history so transfers keep visit history attributable (CUS-04)."""

    __tablename__ = "vehicle_ownerships"
    __table_args__ = (Index("ix_ownership_vehicle_period", "vehicle_id", "valid_to"),)

    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id", ondelete="CASCADE"))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), index=True)
    valid_from: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    valid_to: Mapped[datetime | None] = mapped_column(UTCDateTime)
    reason: Mapped[str | None] = mapped_column(Text)
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
