"""AI Recognition & Testing: uploads, processing jobs, recognition events, models, manual events."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, File, Form, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB, AnyStaff, CounterUp, Owner
from app.api.serialize import cols, event_out, job_out, media_url
from app.core.errors import ValidationFailed
from app.domain.enums import ProcessingMode
from app.jobs.runner import get_runner
from app.models import PlateRead, RecognitionEvent
from app.services.media_service import MediaService
from app.services.recognition_service import RecognitionService
from app.services.settings_service import SettingsService
from app.services.source_service import SourceService

router = APIRouter(tags=["recognition"])


@router.post("/recognition/jobs", status_code=201)
def upload_and_process(
    cur: CounterUp,
    db: DB,
    file: UploadFile = File(...),
    mode: ProcessingMode = Form(ProcessingMode.RECOGNITION_ONLY),
    source_id: int | None = Form(None),
    recorded_at: datetime | None = Form(None, description="When the footage was captured (with timezone). Defaults to upload time."),
    sample_fps: float | None = Form(None, ge=0.5, le=30),
):
    """Upload an image or video and queue real model inference on it.

    * RECOGNITION_ONLY - shows detections/readings, never changes visits.
    * OPERATIONAL - the upload behaves as if captured by the chosen detection point (source).
    """
    if recorded_at is not None and recorded_at.tzinfo is None:
        raise ValidationFailed("recorded_at must include a timezone offset")
    sources = SourceService(db, cur.actor)
    if source_id is not None:
        sources.get(source_id)
    media = MediaService(db, cur.actor.branch_id, cur.user.id).store_upload(file.file, file.filename, source_id=source_id)
    job = sources.create_job(media=media, source_id=source_id, mode=mode, recorded_at=recorded_at, sample_fps=sample_fps)
    db.commit()
    get_runner().submit(job.id)
    return job_out(job)


@router.get("/recognition/jobs")
def list_jobs(cur: CounterUp, db: DB, status: str | None = None, limit: int = Query(50, le=200)):
    return [job_out(j) for j in SourceService(db, cur.actor).list_jobs(limit, status)]


@router.get("/recognition/jobs/{job_id}")
def get_job(job_id: int, cur: CounterUp, db: DB):
    job = SourceService(db, cur.actor).get_job(job_id)
    events = list(db.scalars(select(RecognitionEvent).where(RecognitionEvent.job_id == job.id).order_by(RecognitionEvent.captured_at)))
    reads = db.scalar(select(func.count()).select_from(PlateRead).where(PlateRead.job_id == job.id)) or 0
    return {**job_out(job), "events": [event_out(e) for e in events], "frame_read_count": reads}


@router.get("/recognition/jobs/{job_id}/reads")
def job_reads(job_id: int, cur: CounterUp, db: DB, limit: int = Query(500, le=5000), offset: int = 0):
    """Per-frame raw readings (diagnostics), including invalid ones."""
    job = SourceService(db, cur.actor).get_job(job_id)
    rows = db.scalars(select(PlateRead).where(PlateRead.job_id == job.id).order_by(PlateRead.frame_index, PlateRead.id).limit(limit).offset(offset))
    return [{**cols(r), "crop_url": media_url(r.crop_media_id)} for r in rows]


@router.post("/recognition/jobs/{job_id}/cancel")
def cancel_job(job_id: int, cur: CounterUp, db: DB):
    SourceService(db, cur.actor).get_job(job_id)
    get_runner().cancel(job_id)
    return {"ok": True}


@router.get("/recognition/events")
def list_events(
    cur: AnyStaff,
    db: DB,
    source_id: int | None = None,
    status: str | None = None,
    job_id: int | None = None,
    visit_id: int | None = None,
    plate: str | None = None,
    mode: str | None = None,
    limit: int = Query(50, le=500),
    offset: int = 0,
):
    stmt = select(RecognitionEvent).where(RecognitionEvent.branch_id == cur.actor.branch_id)
    if source_id:
        stmt = stmt.where(RecognitionEvent.source_id == source_id)
    if status:
        stmt = stmt.where(RecognitionEvent.processing_status == status)
    if job_id:
        stmt = stmt.where(RecognitionEvent.job_id == job_id)
    if visit_id:
        stmt = stmt.where(RecognitionEvent.visit_id == visit_id)
    if mode:
        stmt = stmt.where(RecognitionEvent.mode == mode)
    if plate:
        stmt = stmt.where(RecognitionEvent.plate_canonical.like(f"%{plate.upper().replace(' ', '')}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(RecognitionEvent.received_at.desc()).limit(limit).offset(offset))
    return {"items": [event_out(e) for e in rows], "total": total}


@router.get("/recognition/events/{event_id}")
def get_event(event_id: int, cur: AnyStaff, db: DB):
    e = db.get(RecognitionEvent, event_id)
    if not e or e.branch_id != cur.actor.branch_id:
        from app.core.errors import NotFound

        raise NotFound("Event not found")
    return event_out(e)


class ManualEventIn(BaseModel):
    source_id: int
    plate: str = Field(min_length=2, max_length=24)
    vehicle_type: str | None = None


@router.post("/recognition/manual-event", status_code=201)
def manual_event(body: ManualEventIn, cur: AnyStaff, db: DB):
    """Staff records what a detection point should have read (camera down / AI off). Same business path."""
    ev = RecognitionService(db, cur.actor).manual_event(body.source_id, body.plate, body.vehicle_type)
    db.commit()
    return event_out(ev)


@router.get("/recognition/models")
def models(cur: CounterUp, db: DB):
    from app.vision.registry import registry

    info = registry.info()
    info["recognition_enabled"] = SettingsService(db, cur.actor.branch_id).get("recognition.enabled")
    return info


@router.post("/recognition/models/reload")
def reload_models(cur: Owner, db: DB):
    from app.vision.registry import registry

    from app.jobs.recognition_jobs import model_config

    registry.reload(model_config(SettingsService(db, cur.actor.branch_id)))
    return registry.info()
