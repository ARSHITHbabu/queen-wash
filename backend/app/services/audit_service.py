"""Audit trail (ADM-03). Called in the same transaction as the change it records.

Rows are never deleted or re-attributed. The one permitted change is `redact_personal_data`,
used by customer data erasure (DPDP / AC-14): personal values inside old/new are replaced,
while who did what and when is kept."""

from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog
from app.services.context import Actor


def _jsonable(v: Any) -> Any:
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [_jsonable(x) for x in v]
    return v


def record(
    db: Session,
    actor: Actor,
    action: str,
    entity: str,
    entity_id: Any,
    *,
    old: Any = None,
    new: Any = None,
    reason: str | None = None,
) -> AuditLog:
    row = AuditLog(
        branch_id=actor.branch_id,
        user_id=actor.user_id,
        actor_label=actor.name,
        action=action,
        entity=entity,
        entity_id=None if entity_id is None else str(entity_id),
        old_value=_jsonable(old),
        new_value=_jsonable(new),
        reason=reason,
        ip=actor.ip,
    )
    db.add(row)
    return row


def diff(obj: Any, fields: list[str], updates: dict[str, Any]) -> tuple[dict, dict]:
    """Return (old, new) dicts for fields that actually change."""
    old, new = {}, {}
    for f in fields:
        if f in updates and getattr(obj, f) != updates[f]:
            old[f] = getattr(obj, f)
            new[f] = updates[f]
    return old, new


REDACTED = "[erased]"
PERSONAL_KEYS = frozenset({"name", "phone", "notes", "to_phone", "from_phone", "email", "customer_name", "customer_name_snapshot"})


def redact_personal_data(db: Session, branch_id: int, entity: str, entity_id: Any, keys: frozenset[str] = PERSONAL_KEYS) -> int:
    """Replace personal values in the old/new snapshots of every audit row about one entity."""

    def scrub(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: (REDACTED if k in keys and x is not None else scrub(x)) for k, x in v.items()}
        if isinstance(v, list):
            return [scrub(x) for x in v]
        return v

    n = 0
    for row in db.scalars(select(AuditLog).where(AuditLog.branch_id == branch_id, AuditLog.entity == entity, AuditLog.entity_id == str(entity_id))):
        old, new = scrub(row.old_value), scrub(row.new_value)
        if old != row.old_value or new != row.new_value:
            row.old_value, row.new_value = old, new
            n += 1
    return n
