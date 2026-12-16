"""Price list, bills, bill lines and per-financial-year bill number sequences.

Money is stored as integer paise to avoid floating point and DB-specific decimal types.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.clock import utcnow
from app.models.base import Base, BranchMixin, IdMixin, TimestampMixin, UTCDateTime

_ACTIVE_BILL = "status <> 'CANCELLED'"


class PriceListEntry(IdMixin, BranchMixin, Base):
    """Effective-dated prices; the latest entry with effective_from <= now applies."""

    __tablename__ = "price_list"
    __table_args__ = (Index("ix_price_type_from", "branch_id", "vehicle_type", "effective_from"),)

    vehicle_type: Mapped[str] = mapped_column(String(16))
    amount_paise: Mapped[int] = mapped_column(Integer)
    effective_from: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class BillSequence(IdMixin, BranchMixin, Base):
    __tablename__ = "bill_sequences"
    __table_args__ = (UniqueConstraint("branch_id", "financial_year", name="uq_bill_seq_branch_fy"),)

    financial_year: Mapped[str] = mapped_column(String(7))
    last_number: Mapped[int] = mapped_column(Integer, default=0)


class Bill(IdMixin, BranchMixin, TimestampMixin, Base):
    __tablename__ = "bills"
    __table_args__ = (
        UniqueConstraint("branch_id", "bill_no", name="uq_bills_branch_no"),
        UniqueConstraint("branch_id", "financial_year", "sequence", name="uq_bills_branch_fy_seq"),
        Index(
            "uq_bills_active_visit",
            "visit_id",
            unique=True,
            sqlite_where=text(_ACTIVE_BILL),
            postgresql_where=text(_ACTIVE_BILL),
        ),
    )

    visit_id: Mapped[int] = mapped_column(ForeignKey("visits.id", ondelete="RESTRICT"), index=True)
    bill_no: Mapped[str] = mapped_column(String(30))
    financial_year: Mapped[str] = mapped_column(String(7))
    sequence: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="UNPAID")
    subtotal_paise: Mapped[int] = mapped_column(Integer, default=0)
    tax_rate_bp: Mapped[int] = mapped_column(Integer, default=0)  # basis points, 1800 = 18%
    tax_paise: Mapped[int] = mapped_column(Integer, default=0)
    total_paise: Mapped[int] = mapped_column(Integer, default=0)
    gst_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    gstin: Mapped[str | None] = mapped_column(String(15))
    sac_code: Mapped[str | None] = mapped_column(String(10))
    payment_mode: Mapped[str | None] = mapped_column(String(10))
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # Snapshots so receipts stay correct after anonymisation or vehicle transfer.
    plate_snapshot: Mapped[str | None] = mapped_column(String(24))
    vehicle_type_snapshot: Mapped[str | None] = mapped_column(String(16))
    customer_name_snapshot: Mapped[str | None] = mapped_column(String(120))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), index=True)
    notes: Mapped[str | None] = mapped_column(Text)
    cancelled_reason: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    cancelled_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    lines: Mapped[list[BillLine]] = relationship(back_populates="bill", cascade="all, delete-orphan", order_by="BillLine.position")


class BillLine(IdMixin, Base):
    __tablename__ = "bill_lines"

    bill_id: Mapped[int] = mapped_column(ForeignKey("bills.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_paise: Mapped[int] = mapped_column(Integer)
    amount_paise: Mapped[int] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)
    from_price_list: Mapped[bool] = mapped_column(Boolean, default=False)

    bill: Mapped[Bill] = relationship(back_populates="lines")
