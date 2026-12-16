"""Machine-to-machine ingest for future edge boxes / ANPR cameras (API key per source).

An external producer can only post events for its own source: the source in the
payload is overridden by the one bound to the API key.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, File, Header, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import DB
from app.core.config import get_settings
from app.core.errors import Forbidden, ServiceUnavailable, Unauthorized, ValidationFailed
from app.core.security import hash_api_key
from app.domain.enums import EventMethod, MediaKind, RecognitionMethod
from app.models import InputSource, MediaFile
from app.schemas.events import RecognitionEventIn, RecognitionEventResult
from app.services.context import Actor
from app.services.media_service import MediaService
from app.services.recognition_service import RecognitionService
from app.services.source_service import SourceService

router = APIRouter(tags=["ingest"], prefix="/ingest")


def _source(db, api_key: str | None) -> InputSource:
    if not get_settings().ingest_api_enabled:
        raise ServiceUnavailable("Ingest API is disabled")
    if not api_key or not api_key.startswith("qwk_"):
        raise Unauthorized("Missing or invalid X-API-Key")
    src = db.scalar(select(InputSource).where(InputSource.api_key_hash == hash_api_key(api_key)))
    if src is None:
        raise Unauthorized("Missing or invalid X-API-Key")
    if not src.enabled:
        raise Forbidden("Source is disabled")
    return src


@router.post("/events", response_model=RecognitionEventResult)
def ingest_event(body: RecognitionEventIn, db: DB, x_api_key: str | None = Header(None)):
    src = _source(db, x_api_key)
    body.source_id, body.source_code = src.id, None
    # Namespace the producer's idempotency key by source so devices cannot collide with
    # (or probe) events produced by other sources.
    if len(body.event_uid) > 52:
        raise ValidationFailed("event_uid must be at most 52 characters")
    body.event_uid = f"src{src.id}:{body.event_uid}"
    # Devices cannot claim staff authority: a MANUAL origin or method would skip the
    # confidence/corroboration policy and allow non-standard plate formats.
    if body.origin == EventMethod.MANUAL:
        body.origin = EventMethod.AUTOMATIC
    if body.method in (RecognitionMethod.MANUAL, RecognitionMethod.SIMULATED):
        body.method = RecognitionMethod.EXTERNAL_DEVICE
    body.job_id = None
    # A device clock (or a leaked key) must not post events from the future: later genuine events
    # would then look "late" and stop moving the vehicle (audit L4). Buffered past events are fine.
    if body.captured_at > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValidationFailed("captured_at is in the future; check the device clock (NTP)")
    for field in ("snapshot_media_id", "plate_crop_media_id"):
        mid = getattr(body, field)
        if mid is not None:
            mf = db.get(MediaFile, mid)
            if mf is None or mf.source_id != src.id:
                raise ValidationFailed(f"{field} does not belong to this source")
    actor = Actor.system(src.branch_id, f"device:{src.code}")
    ev, is_new = RecognitionService(db, actor).ingest(body)
    db.commit()
    return RecognitionEventResult(
        id=ev.id, event_uid=ev.event_uid, processing_status=ev.processing_status, outcome=ev.outcome,
        visit_id=ev.visit_id, plate_canonical=ev.plate_canonical, duplicate=not is_new,
    )


@router.post("/media", status_code=201)
def ingest_media(db: DB, file: UploadFile = File(...), x_api_key: str | None = Header(None)):
    """Upload a snapshot/crop first, then reference its id in the event."""
    src = _source(db, x_api_key)
    data = file.file.read(10 * 1024 * 1024 + 1)
    if len(data) > 10 * 1024 * 1024:
        raise ValidationFailed("Snapshot larger than 10 MB")
    import cv2
    import numpy as np

    from app.services.media_service import check_image_header

    try:
        check_image_header(data)  # refuse decompression bombs before decoding
    except ValueError as e:
        raise ValidationFailed(f"Not an acceptable image: {e}") from e
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValidationFailed("Not a decodable image")
    ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])  # re-encode: strips metadata/payloads
    mf = MediaService(db, src.branch_id).store_bytes(jpg.tobytes(), MediaKind.SNAPSHOT, "image/jpeg", source_id=src.id, width=img.shape[1], height=img.shape[0])
    db.commit()
    return {"media_id": mf.id}


class HeartbeatIn(BaseModel):
    status: str | None = None
    message: str | None = Field(default=None, max_length=500)


@router.post("/heartbeat")
def heartbeat(body: HeartbeatIn, db: DB, x_api_key: str | None = Header(None)):
    src = _source(db, x_api_key)
    SourceService(db, Actor.system(src.branch_id, f"device:{src.code}")).heartbeat(src, body.status, body.message)
    db.commit()
    return {"ok": True}
