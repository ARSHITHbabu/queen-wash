"""Time helpers. All persisted times are UTC; business dates use the branch timezone."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

DEFAULT_TZ = "Asia/Kolkata"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def tz(name: str | None = None) -> ZoneInfo:
    return ZoneInfo(name or DEFAULT_TZ)


def local_date(dt: datetime, tz_name: str | None = None) -> date:
    return dt.astimezone(tz(tz_name)).date()


def day_bounds_utc(d: date, tz_name: str | None = None) -> tuple[datetime, datetime]:
    """Return [start, end) of a local calendar day expressed in UTC."""
    z = tz(tz_name)
    start = datetime.combine(d, time.min, tzinfo=z)
    end = start + timedelta(days=1)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def range_bounds_utc(start: date, end: date, tz_name: str | None = None) -> tuple[datetime, datetime]:
    """Inclusive local date range -> [start, end) UTC."""
    s, _ = day_bounds_utc(start, tz_name)
    _, e = day_bounds_utc(end, tz_name)
    return s, e


def financial_year(dt: datetime, tz_name: str | None = None) -> str:
    """Indian financial year label (April–March), e.g. '2026-27'."""
    d = local_date(dt, tz_name)
    start_year = d.year if d.month >= 4 else d.year - 1
    return f"{start_year}-{str(start_year + 1)[-2:]}"


def today(tz_name: str | None = None) -> date:
    """Current local business date (Asia/Kolkata by default)."""
    return local_date(utcnow(), tz_name)
