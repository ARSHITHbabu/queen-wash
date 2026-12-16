"""Input source (virtual & physical camera) management, uploads-to-jobs, health checks (CAM-01, CAM-07)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.core.events import emit
from app.core.security import encrypt_field, generate_api_key, hash_api_key, mask_secret_url, decrypt_field
from app.domain.enums import AlertKind, JobKind, JobStatus, MediaKind, ProcessingMode, Role, SourceKind, SourceRole, SourceStatus
from app.models import InputSource, MediaFile, ProcessingJob, RecognitionEvent
from app.services import audit_service
from app.services.alert_service import AlertService
from app.services.context import Actor
from app.services.settings_service import SettingsService

LIVE_KINDS = {SourceKind.RTSP, SourceKind.WEBCAM, SourceKind.FILE}


def _validate_geometry(roi: Any, line: Any) -> None:
    if roi is not None:
        if not isinstance(roi, list) or (roi and len(roi) < 3):
            raise ValidationFailed("Detection region needs at least 3 points")
        for p in roi:
            if not (isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in p)):
                raise ValidationFailed("Region points must be [x, y] between 0 and 1")
    if line is not None:
        if not isinstance(line, dict) or "start" not in line or "end" not in line:
            raise ValidationFailed("Trigger line needs start and end points")
        for k in ("start", "end"):
            p = line[k]
            if not (isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in p)):
                raise ValidationFailed("Trigger line points must be [x, y] between 0 and 1")
        if line.get("direction", "any") not in ("any", "in", "out"):
            raise ValidationFailed("Direction must be any, in or out")


class SourceService:
    def __init__(self, db: Session, actor: Actor) -> None:
        self.db = db
        self.actor = actor
        self.branch_id = actor.branch_id

    def _owner(self) -> None:
        if self.actor.role != Role.OWNER:
            raise Forbidden("Only the owner can configure cameras and sources")

    def get(self, source_id: int) -> InputSource:
        s = self.db.get(InputSource, source_id)
        if not s or s.branch_id != self.branch_id:
            raise NotFound("Source not found")
        return s

    def list(self) -> list[InputSource]:
        return list(self.db.scalars(select(InputSource).where(InputSource.branch_id == self.branch_id).order_by(InputSource.code)))

    def create(self, data: dict[str, Any]) -> tuple[InputSource, str | None]:
        self._owner()
        if data.get("role") not in SourceRole.__members__:
            raise ValidationFailed("Unknown source role")
        if data.get("kind", "VIRTUAL") not in SourceKind.__members__:
            raise ValidationFailed("Unknown source kind")
        if self.db.scalar(select(InputSource.id).where(InputSource.branch_id == self.branch_id, InputSource.code == data["code"])):
            raise Conflict("A source with this code already exists")
        _validate_geometry(data.get("roi"), data.get("trigger_line"))
        url = data.pop("stream_url", None)
        _validate_stream_url(data.get("kind", "VIRTUAL"), url)
        s = InputSource(branch_id=self.branch_id, **{k: v for k, v in data.items() if hasattr(InputSource, k)})
        s.stream_url_encrypted = encrypt_field(url)
        s.status = SourceStatus.IDLE if s.kind == SourceKind.VIRTUAL else SourceStatus.OFFLINE
        api_key = None
        if s.kind == SourceKind.EXTERNAL:
            api_key = generate_api_key()
            s.api_key_hash = hash_api_key(api_key)
        self.db.add(s)
        self.db.flush()
        audit_service.record(self.db, self.actor, "source.create", "input_source", s.id, new={"code": s.code, "role": s.role, "kind": s.kind})
        emit(self.db, "source.updated", {"id": s.id}, self.branch_id)
        return s, api_key

    def update(self, source_id: int, data: dict[str, Any]) -> InputSource:
        self._owner()
        s = self.get(source_id)
        if "role" in data and data["role"] not in SourceRole.__members__:
            raise ValidationFailed("Unknown source role")
        _validate_geometry(data.get("roi"), data.get("trigger_line"))
        old: dict[str, Any] = {}
        new: dict[str, Any] = {}
        if "stream_url" in data:
            url = data.pop("stream_url")
            if url != "********":
                _validate_stream_url(data.get("kind", s.kind), url)
                old["stream_url"], new["stream_url"] = "(hidden)", "(changed)"
                s.stream_url_encrypted = encrypt_field(url)
        for k, v in data.items():
            if k in ("name", "role", "kind", "enabled", "roi", "trigger_line", "dedup_window_seconds", "min_confidence", "sample_fps", "device_index", "notes") and getattr(s, k) != v:
                old[k], new[k] = getattr(s, k), v
                setattr(s, k, v)
        if "enabled" in new:
            s.status = (SourceStatus.IDLE if s.kind == SourceKind.VIRTUAL else SourceStatus.OFFLINE) if s.enabled else SourceStatus.DISABLED
        if new:
            audit_service.record(self.db, self.actor, "source.update", "input_source", s.id, old=old, new=new)
            emit(self.db, "source.updated", {"id": s.id}, self.branch_id)
        return s

    def rotate_api_key(self, source_id: int) -> str:
        self._owner()
        s = self.get(source_id)
        key = generate_api_key()
        s.api_key_hash = hash_api_key(key)
        audit_service.record(self.db, self.actor, "source.rotate_key", "input_source", s.id)
        return key

    def masked_url(self, s: InputSource) -> str | None:
        return mask_secret_url(decrypt_field(s.stream_url_encrypted))

    def latest_event(self, source_id: int) -> RecognitionEvent | None:
        return self.db.scalar(select(RecognitionEvent).where(RecognitionEvent.source_id == source_id).order_by(RecognitionEvent.received_at.desc()).limit(1))

    def event_counts(self) -> dict[int, int]:
        since = utcnow() - timedelta(hours=24)
        rows = self.db.execute(
            select(RecognitionEvent.source_id, func.count()).where(RecognitionEvent.branch_id == self.branch_id, RecognitionEvent.received_at >= since).group_by(RecognitionEvent.source_id)
        ).all()
        return {sid: n for sid, n in rows if sid}

    # -------------------------------------------------------------- jobs
    def create_job(self, *, media: MediaFile, source_id: int | None, mode: ProcessingMode, recorded_at: datetime | None, sample_fps: float | None) -> ProcessingJob:
        src = self.get(source_id) if source_id else None
        if mode == ProcessingMode.OPERATIONAL:
            if src is None:
                raise ValidationFailed("Operational mode needs a source (detection point) so the system knows the vehicle's stage")
            if not src.enabled:
                raise ValidationFailed(f"Source {src.code} is disabled")
            if src.role == SourceRole.DIAGNOSTIC:
                raise ValidationFailed("Diagnostic sources cannot drive visits; choose recognition-only mode")
        if not SettingsService(self.db, self.branch_id).get("recognition.enabled"):
            raise Conflict("AI recognition is switched off in Settings; use manual check-in instead", code="ai_disabled")
        kind = JobKind.VIDEO_RECOGNITION if media.kind == MediaKind.UPLOAD_VIDEO else JobKind.IMAGE_RECOGNITION
        job = ProcessingJob(
            branch_id=self.branch_id,
            kind=kind,
            mode=mode,
            status=JobStatus.QUEUED,
            source_id=src.id if src else None,
            media_id=media.id,
            params={"sample_fps": sample_fps} if sample_fps else {},
            media_started_at=recorded_at or utcnow(),
            created_by=self.actor.user_id,
        )
        self.db.add(job)
        self.db.flush()
        if src:
            src.last_seen_at = utcnow()
        audit_service.record(self.db, self.actor, "job.create", "processing_job", job.id, new={"kind": kind, "mode": mode, "source": src.code if src else None, "media": media.original_filename})
        emit(self.db, "job.updated", {"id": job.id, "status": job.status}, self.branch_id)
        return job

    def get_job(self, job_id: int) -> ProcessingJob:
        j = self.db.get(ProcessingJob, job_id)
        if not j or j.branch_id != self.branch_id:
            raise NotFound("Job not found")
        return j

    def list_jobs(self, limit: int = 50, status: str | None = None) -> list[ProcessingJob]:
        stmt = select(ProcessingJob).where(ProcessingJob.branch_id == self.branch_id)
        if status:
            stmt = stmt.where(ProcessingJob.status == status)
        return list(self.db.scalars(stmt.order_by(ProcessingJob.created_at.desc()).limit(limit)))

    # -------------------------------------------------------------- health (CAM-07)
    def check_health(self) -> int:
        limit = int(SettingsService(self.db, self.branch_id).get("health.source_offline_seconds"))
        now = utcnow()
        alerts = AlertService(self.db, self.branch_id)
        raised = 0
        for s in self.list():
            if not s.enabled or s.kind == SourceKind.VIRTUAL:
                continue
            stale = s.last_seen_at is None or (now - s.last_seen_at).total_seconds() > limit
            key = f"source-down:{s.id}"
            if stale:
                if s.status != SourceStatus.OFFLINE:
                    s.status = SourceStatus.OFFLINE
                    s.status_message = f"no frames/heartbeat for over {limit // 60} min"
                    emit(self.db, "source.status", {"id": s.id, "status": s.status, "message": s.status_message}, self.branch_id)
                alerts.raise_alert(
                    AlertKind.SOURCE_DOWN,
                    f"{s.name} ({s.code}) is offline - no frames or heartbeat for over {limit // 60} min. Use manual buttons on the tablet.",
                    severity="critical",
                    entity="input_source",
                    entity_id=s.id,
                    dedup_key=key,
                )
                raised += 1
            else:
                alerts.resolve_by_key(key)
        return raised

    def heartbeat(self, source: InputSource, status: str | None = None, message: str | None = None) -> None:
        source.last_seen_at = utcnow()
        # A device may only report its health (ONLINE / ERROR), not DISABLED/IDLE (owner decisions),
        # and only a healthy heartbeat clears the camera-down alert (audit L4).
        new_status = status if status in (SourceStatus.ONLINE, SourceStatus.ERROR) else SourceStatus.ONLINE
        if source.status == SourceStatus.DISABLED:
            new_status = SourceStatus.DISABLED
        if source.status != new_status:
            source.status = new_status
            emit(self.db, "source.status", {"id": source.id, "status": new_status}, self.branch_id)
        source.status_message = (message or "")[:500] or None
        if new_status == SourceStatus.ONLINE:
            AlertService(self.db, self.branch_id).resolve_by_key(f"source-down:{source.id}")


_URL_SCHEMES = ("rtsp://", "rtsps://", "http://", "https://")


def _validate_stream_url(kind: str, url: str | None) -> None:
    """Only camera protocols for camera sources (audit I1): FFmpeg would otherwise also accept
    file:, concat:, data:, tcp: etc., letting a stream URL read local files or probe services."""
    if not url:
        return
    low = url.strip().lower()
    if kind == SourceKind.RTSP and not low.startswith(_URL_SCHEMES):
        raise ValidationFailed("Camera URL must start with rtsp://, rtsps://, http:// or https://")
    if kind == SourceKind.FILE and ("://" in low or low.startswith(("concat:", "data:", "pipe:", "subfile,"))):
        raise ValidationFailed("A file source takes a local file path, not a URL")
