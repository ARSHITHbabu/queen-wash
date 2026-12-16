from __future__ import annotations

from datetime import datetime

from sqlalchemy import ForeignKey, Integer
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.core.clock import utcnow
from app.core.db import Base, UTCDateTime

__all__ = ["Base", "UTCDateTime", "IdMixin", "BranchMixin", "TimestampMixin"]


class IdMixin:
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)


class BranchMixin:
    """PRD 6.1: every table carries a branch_id from day one (multi-branch ready)."""

    @declared_attr
    def branch_id(cls) -> Mapped[int]:  # noqa: N805
        return mapped_column(ForeignKey("branches.id", ondelete="RESTRICT"), index=True, nullable=False)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False)
