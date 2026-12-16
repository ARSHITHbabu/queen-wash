"""Settings, branch profile, audit log, alerts, system health and logs."""

from __future__ import annotations

import platform
import shutil
import sys
import time
from datetime import date
from typing import Any

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from app.api.deps import DB, AnyStaff, Owner
from app.api.serialize import cols
from app.core.clock import range_bounds_utc, utcnow
from app.core.config import get_settings
from app.core.logging import recent_logs
from app.domain.enums import JobStatus, SourceKind
from app.ingest.stream_manager import stream_manager
from app.models import AuditLog, Branch, InputSource, Notification, ProcessingJob, User
from app.notifications.providers import get_provider
from app.realtime.hub import hub
from app.services import audit_service
from app.services.alert_service import AlertService
from app.services.settings_service import DEFAULTS, SettingsService
from app.storage.backend import get_storage

router = APIRouter(tags=["admin"])
STARTED_AT = time.time()


@router.get("/settings")
def get_settings_values(cur: AnyStaff, db: DB):
    return {"values": SettingsService(db, cur.actor.branch_id).all(), "defaults": DEFAULTS}


class SettingsIn(BaseModel):
    values: dict[str, Any]


@router.put("/settings")
def put_settings(body: SettingsIn, cur: Owner, db: DB):
    changes = SettingsService(db, cur.actor.branch_id).set_many(body.values, cur.user.id)
    if changes:
        audit_service.record(db, cur.actor, "settings.update", "settings", None, old={k: v[0] for k, v in changes.items()}, new={k: v[1] for k, v in changes.items()})
    db.commit()
    return {"values": SettingsService(db, cur.actor.branch_id).all(), "changed": list(changes)}


class BranchPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    address: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=20)
    gstin: str | None = Field(default=None, pattern=r"^$|^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")


@router.get("/branch")
def get_branch(cur: AnyStaff, db: DB):
    return cols(db.get(Branch, cur.actor.branch_id))


@router.patch("/branch")
def update_branch(body: BranchPatch, cur: Owner, db: DB):
    b = db.get(Branch, cur.actor.branch_id)
    upd = body.model_dump(exclude_unset=True)
    old, new = audit_service.diff(b, list(upd), upd)
    for k, v in new.items():
        setattr(b, k, v or None)
    if new:
        audit_service.record(db, cur.actor, "branch.update", "branch", b.id, old=old, new=new)
    db.commit()
    return cols(b)


@router.get("/audit")
def audit_log(
    cur: Owner, db: DB, action: str | None = None, entity: str | None = None, entity_id: str | None = None, user_id: int | None = None,
    date_from: date | None = None, date_to: date | None = None, limit: int = Query(100, le=500), offset: int = 0,
):
    stmt = select(AuditLog).where(AuditLog.branch_id == cur.actor.branch_id)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if date_from or date_to:
        s, e = range_bounds_utc(date_from or date_to, date_to or date_from)
        stmt = stmt.where(AuditLog.created_at >= s, AuditLog.created_at < e)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(AuditLog.id.desc()).limit(limit).offset(offset))
    return {"items": [cols(r) for r in rows], "total": total}


@router.get("/alerts")
def alerts(cur: AnyStaff, db: DB, limit: int = Query(50, le=200)):
    return [cols(a) for a in AlertService(db, cur.actor.branch_id).open_alerts(limit)]


class AckIn(BaseModel):
    resolve: bool = False


@router.post("/alerts/{alert_id}/ack")
def ack(alert_id: int, body: AckIn, cur: AnyStaff, db: DB):
    a = AlertService(db, cur.actor.branch_id).acknowledge(alert_id, cur.user.id, body.resolve)
    db.commit()
    return cols(a)


@router.get("/health")
def public_health(db: DB):
    """Unauthenticated liveness probe: no internal details."""
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/system/health")
def system_health(cur: Owner, db: DB):
    from app.vision.registry import registry

    s = get_settings()
    t0 = time.perf_counter()
    db.execute(text("SELECT 1"))
    db_ms = (time.perf_counter() - t0) * 1000
    storage = get_storage()
    disk = shutil.disk_usage(s.data_dir)
    jobs = dict(db.execute(select(ProcessingJob.status, func.count()).where(ProcessingJob.branch_id == cur.actor.branch_id).group_by(ProcessingJob.status)).all())
    notif = dict(db.execute(select(Notification.status, func.count()).where(Notification.branch_id == cur.actor.branch_id).group_by(Notification.status)).all())
    sources = []
    now = utcnow()
    for src in db.scalars(select(InputSource).where(InputSource.branch_id == cur.actor.branch_id).order_by(InputSource.code)):
        sources.append({
            "id": src.id, "code": src.code, "name": src.name, "role": src.role, "kind": src.kind, "enabled": src.enabled, "status": src.status,
            "status_message": src.status_message,
            "last_seen_seconds": round((now - src.last_seen_at).total_seconds()) if src.last_seen_at else None,
            "last_event_at": src.last_event_at.isoformat() if src.last_event_at else None,
            "stream": stream_manager.status(src.id) if src.kind in (SourceKind.RTSP, SourceKind.WEBCAM, SourceKind.FILE) else None,
        })
    p = get_provider()
    url = s.resolved_database_url
    return {
        "server": {
            "environment": s.environment, "uptime_seconds": round(time.time() - STARTED_AT), "python": sys.version.split()[0],
            "platform": platform.platform(), "websocket_clients": hub.client_count, "time_utc": now.isoformat(),
        },
        "database": {"ok": True, "latency_ms": round(db_ms, 2), "engine": url.split(":", 1)[0], "users": db.scalar(select(func.count()).select_from(User))},
        "storage": {"backend": s.storage_backend, "used_bytes": storage.usage_bytes(), "disk_free_bytes": disk.free, "disk_total_bytes": disk.total},
        "models": registry.info(),
        "jobs": {"by_status": jobs, "active": jobs.get(JobStatus.RUNNING, 0) + jobs.get(JobStatus.QUEUED, 0)},
        "notifications": {"provider": p.name, "is_simulated": p.is_simulated, "by_status": notif},
        "scheduler": {"enabled": s.scheduler_enabled, "interval_seconds": s.scheduler_interval_seconds},
        "sources": sources,
        "alerts": [cols(a) for a in AlertService(db, cur.actor.branch_id).open_alerts(50)],
        "config_problems": s.validate_for_runtime(),
    }


@router.get("/system/logs")
def logs(cur: Owner, limit: int = Query(200, le=500), level: str = "INFO"):
    return recent_logs(limit, level)
