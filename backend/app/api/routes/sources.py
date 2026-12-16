"""Camera / input source management (owner) and status (staff)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import DB, AnyStaff, Owner
from app.api.serialize import event_out, source_out
from app.core.errors import Conflict
from app.domain.enums import SourceKind, SourceRole
from app.ingest.stream_manager import stream_manager
from app.services.source_service import SourceService

router = APIRouter(tags=["sources"])


class SourceIn(BaseModel):
    code: str = Field(min_length=1, max_length=30, pattern=r"^[A-Za-z0-9_\-]+$")
    name: str = Field(min_length=1, max_length=120)
    role: SourceRole
    kind: SourceKind = SourceKind.VIRTUAL
    enabled: bool = True
    stream_url: str | None = Field(default=None, max_length=500, description="RTSP/HTTP URL or file path; stored encrypted")
    device_index: int | None = Field(default=None, ge=0, le=16)
    roi: list[list[float]] | None = None
    trigger_line: dict[str, Any] | None = None
    dedup_window_seconds: int | None = Field(default=None, ge=0, le=86400)
    min_confidence: float | None = Field(default=None, ge=0, le=1)
    sample_fps: float | None = Field(default=None, ge=0.5, le=30)
    notes: str | None = Field(default=None, max_length=2000)


class SourcePatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    role: SourceRole | None = None
    kind: SourceKind | None = None
    enabled: bool | None = None
    stream_url: str | None = Field(default=None, max_length=500)
    device_index: int | None = Field(default=None, ge=0, le=16)
    roi: list[list[float]] | None = None
    trigger_line: dict[str, Any] | None = None
    dedup_window_seconds: int | None = Field(default=None, ge=0, le=86400)
    min_confidence: float | None = Field(default=None, ge=0, le=1)
    sample_fps: float | None = Field(default=None, ge=0.5, le=30)
    notes: str | None = Field(default=None, max_length=2000)


def _view(svc: SourceService, s, counts: dict[int, int] | None = None) -> dict:
    latest = svc.latest_event(s.id)
    return source_out(
        s,
        svc.masked_url(s),
        {
            "event_count": (counts or {}).get(s.id, 0),
            "latest_event": event_out(latest) if latest else None,
            "stream": stream_manager.status(s.id),
        },
    )


@router.get("/sources")
def list_sources(cur: AnyStaff, db: DB):
    svc = SourceService(db, cur.actor)
    counts = svc.event_counts()
    return [_view(svc, s, counts) for s in svc.list()]


@router.post("/sources", status_code=201)
def create_source(body: SourceIn, cur: Owner, db: DB):
    svc = SourceService(db, cur.actor)
    s, api_key = svc.create(body.model_dump())
    db.commit()
    # The API key is shown exactly once; only its hash is stored.
    return {**_view(svc, s), "api_key": api_key}


@router.get("/sources/{source_id}")
def get_source(source_id: int, cur: AnyStaff, db: DB):
    svc = SourceService(db, cur.actor)
    return _view(svc, svc.get(source_id), svc.event_counts())


@router.patch("/sources/{source_id}")
def update_source(source_id: int, body: SourcePatch, cur: Owner, db: DB):
    svc = SourceService(db, cur.actor)
    s = svc.update(source_id, body.model_dump(exclude_unset=True))
    db.commit()
    if not s.enabled:
        stream_manager.stop_source(s.id)
    return _view(svc, s)


@router.post("/sources/{source_id}/api-key")
def rotate_key(source_id: int, cur: Owner, db: DB):
    key = SourceService(db, cur.actor).rotate_api_key(source_id)
    db.commit()
    return {"api_key": key, "note": "Store this key now; it cannot be shown again."}


@router.post("/sources/{source_id}/start")
def start_stream(source_id: int, cur: Owner, db: DB):
    s = SourceService(db, cur.actor).get(source_id)
    if s.kind not in (SourceKind.RTSP, SourceKind.WEBCAM, SourceKind.FILE):
        raise Conflict("Only RTSP, webcam or file sources can be started; virtual sources take uploads")
    if not s.enabled:
        raise Conflict("Enable the source first")
    stream_manager.start_source(s.id)
    return {"ok": True, "stream": stream_manager.status(s.id)}


@router.post("/sources/{source_id}/stop")
def stop_stream(source_id: int, cur: Owner, db: DB):
    SourceService(db, cur.actor).get(source_id)
    stream_manager.stop_source(source_id)
    return {"ok": True}
