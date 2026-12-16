"""Notification templates, outbound messages, delivery events and inbound messages."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import utcnow
from app.models.base import Base, BranchMixin, IdMixin, TimestampMixin, UTCDateTime


class MessageTemplate(IdMixin, BranchMixin, TimestampMixin, Base):
    """Configurable templates per language (NOT-07: Malayalam later without code changes)."""

    __tablename__ = "message_templates"
    __table_args__ = (UniqueConstraint("branch_id", "code", "language", name="uq_templates_code_lang"),)

    code: Mapped[str] = mapped_column(String(30))
    language: Mapped[str] = mapped_column(String(10), default="en")
    provider_template_name: Mapped[str] = mapped_column(String(100))  # Meta-approved template name
    category: Mapped[str] = mapped_column(String(20), default="UTILITY")
    body: Mapped[str] = mapped_column(Text)  # preview text with {{name}} style variables
    params: Mapped[list[str]] = mapped_column(JSON, default=list)  # ordered variables -> {{1}}..{{n}}
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Notification(IdMixin, BranchMixin, TimestampMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint("dedup_key", name="uq_notifications_dedup"),
        Index("ix_notifications_due", "status", "next_attempt_at"),
    )

    visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id", ondelete="SET NULL"), index=True)
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), index=True)
    bill_id: Mapped[int | None] = mapped_column(ForeignKey("bills.id", ondelete="SET NULL"))
    template_code: Mapped[str] = mapped_column(String(30))
    language: Mapped[str] = mapped_column(String(10), default="en")
    to_phone: Mapped[str | None] = mapped_column(String(20))  # cleared on anonymisation
    params: Mapped[list[str]] = mapped_column(JSON, default=list)
    rendered_body: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(30))
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    provider_message_id: Mapped[str | None] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED")
    error: Mapped[str | None] = mapped_column(Text)
    error_permanent: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    send_group: Mapped[int] = mapped_column(Integer, default=1)  # manual resend starts a new group
    dedup_key: Mapped[str] = mapped_column(String(120))  # e.g. visit:12:READY:g1
    queued_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    read_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    failed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class NotificationEvent(IdMixin, BranchMixin, Base):
    """Delivery status history (from provider responses / webhooks)."""

    __tablename__ = "notification_events"

    notification_id: Mapped[int] = mapped_column(ForeignKey("notifications.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20))
    detail: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class InboundMessage(IdMixin, BranchMixin, Base):
    """Customer replies (STOP / START handling, NOT-06)."""

    __tablename__ = "inbound_messages"

    provider_message_id: Mapped[str] = mapped_column(String(128), unique=True)
    from_phone: Mapped[str | None] = mapped_column(String(20))
    body: Mapped[str | None] = mapped_column(Text)
    matched_customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"))
    action: Mapped[str | None] = mapped_column(String(30))  # OPT_OUT / OPT_IN / NONE
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
