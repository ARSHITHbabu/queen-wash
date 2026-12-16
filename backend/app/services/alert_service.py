"""Operational alerts shown to owner and counter (CAM-07, VIS-08, failed sends/jobs)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import NotFound
from app.core.events import emit
from app.domain.enums import AlertStatus
from app.models import SystemAlert


class AlertService:
    def __init__(self, db: Session, branch_id: int) -> None:
        self.db = db
        self.branch_id = branch_id

    def raise_alert(
        self, kind: str, message: str, *, severity: str = "warning", entity: str | None = None, entity_id=None, dedup_key: str | None = None
    ) -> SystemAlert:
        if dedup_key:
            existing = self.db.scalar(
                select(SystemAlert).where(
                    SystemAlert.branch_id == self.branch_id, SystemAlert.dedup_key == dedup_key, SystemAlert.status != AlertStatus.RESOLVED
                )
            )
            if existing:
                return existing
        a = SystemAlert(
            branch_id=self.branch_id,
            kind=kind,
            severity=severity,
            message=message,
            entity=entity,
            entity_id=None if entity_id is None else str(entity_id),
            dedup_key=dedup_key,
        )
        self.db.add(a)
        self.db.flush()
        emit(self.db, "alert.raised", {"id": a.id, "kind": kind, "message": message, "severity": severity}, self.branch_id)
        return a

    def resolve_by_key(self, dedup_key: str) -> None:
        for a in self.db.scalars(
            select(SystemAlert).where(SystemAlert.branch_id == self.branch_id, SystemAlert.dedup_key == dedup_key, SystemAlert.status != AlertStatus.RESOLVED)
        ):
            a.status, a.resolved_at = AlertStatus.RESOLVED, utcnow()
            emit(self.db, "alert.resolved", {"id": a.id}, self.branch_id)

    def acknowledge(self, alert_id: int, user_id: int | None, resolve: bool = False) -> SystemAlert:
        a = self.db.get(SystemAlert, alert_id)
        if not a or a.branch_id != self.branch_id:
            raise NotFound("Alert not found")
        a.acknowledged_by = user_id
        a.status = AlertStatus.RESOLVED if resolve else AlertStatus.ACKNOWLEDGED
        if resolve:
            a.resolved_at = utcnow()
        emit(self.db, "alert.resolved" if resolve else "alert.updated", {"id": a.id}, self.branch_id)
        return a

    def open_alerts(self, limit: int = 50) -> list[SystemAlert]:
        return list(
            self.db.scalars(
                select(SystemAlert)
                .where(SystemAlert.branch_id == self.branch_id, SystemAlert.status != AlertStatus.RESOLVED)
                .order_by(SystemAlert.created_at.desc())
                .limit(limit)
            )
        )
