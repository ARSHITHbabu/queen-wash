"""Turn track summaries into standardised recognition events and hand them to business logic."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from app.core.db import session_scope
from app.domain.enums import EventMethod, MediaKind, ProcessingMode, RecognitionEventType, RecognitionMethod
from app.models import InputSource
from app.schemas.events import RecognitionEventIn
from app.services.context import Actor
from app.services.media_service import MediaService
from app.services.recognition_service import RecognitionService
from app.vision.aggregator import TrackSummary

log = logging.getLogger(__name__)


def emit_track_event(
    *,
    branch_id: int,
    source_id: int,
    summary: TrackSummary,
    started_at: datetime,
    mode: ProcessingMode,
    origin: EventMethod,
    job_id: int | None,
    engine: dict,
    uid_prefix: str,
) -> dict:
    """Store snapshot/crop, build the event and ingest it in its own transaction. Returns a result dict."""
    with session_scope() as db:
        src = db.get(InputSource, source_id)
        media = MediaService(db, branch_id)
        retention = "OPERATIONAL" if summary.plate_raw else "UNREGISTERED"
        snap = media.store_bytes(summary.snapshot_jpeg, MediaKind.SNAPSHOT, "image/jpeg", retention_class=retention, source_id=source_id) if summary.snapshot_jpeg else None
        crop = media.store_bytes(summary.crop_jpeg, MediaKind.PLATE_CROP, "image/jpeg", retention_class=retention, source_id=source_id) if summary.crop_jpeg else None
        data = RecognitionEventIn(
            event_uid=f"{uid_prefix}-{summary.track_id}",
            source_id=source_id,
            event_type=RecognitionEventType.PLATE_READ if summary.plate_raw else RecognitionEventType.VEHICLE_NO_PLATE,
            method=RecognitionMethod.ANPR_PIPELINE,
            origin=origin,
            mode=mode,
            plate_raw=summary.plate_raw,
            vehicle_type=summary.vehicle_type,
            vehicle_class=summary.vehicle_class,
            detection_confidence=summary.detection_confidence,
            plate_detection_confidence=summary.plate_detection_confidence,
            ocr_confidence=summary.ocr_confidence,
            char_confidences=summary.char_confidences,
            observations=max(1, summary.observations),
            agreement=summary.agreement,
            support=summary.support,
            alternatives=summary.alternatives[:5],
            track_id=summary.track_id,
            direction=summary.direction,
            captured_at=started_at + timedelta(seconds=summary.best_t),
            snapshot_media_id=snap.id if snap else None,
            plate_crop_media_id=crop.id if crop else None,
            job_id=job_id,
            engine=engine | {"plate_colour": summary.plate_colour, "ocr_engines_used": summary.engines},
        )
        ev, _ = RecognitionService(db, Actor.system(branch_id, f"camera:{src.code if src else source_id}")).ingest(data)
        return {
            "event_id": ev.id,
            "track_id": summary.track_id,
            "plate_raw": ev.plate_raw,
            "plate": ev.plate_display or ev.plate_canonical,
            "status": ev.processing_status,
            "outcome": ev.outcome,
            "visit_id": ev.visit_id,
            "ocr_confidence": ev.ocr_confidence,
            "agreement": ev.agreement,
            "support": ev.support,
            "observations": ev.observations,
            "vehicle_type": ev.vehicle_type,
            "snapshot_media_id": ev.snapshot_media_id,
            "plate_crop_media_id": ev.plate_crop_media_id,
        }
