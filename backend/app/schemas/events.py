"""Standardised recognition event contract (independent of AI model and input source).

The same structure is produced by the local pipeline (uploaded image/video, RTSP,
webcam), by staff (manual plate entry) and by external producers such as an
on-site edge box or an ANPR camera posting to ``POST /api/v1/ingest/events``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

from app.domain.enums import EventMethod, ProcessingMode, RecognitionEventType, RecognitionMethod


class RecognitionEventIn(BaseModel):
    event_uid: str = Field(default_factory=lambda: uuid.uuid4().hex, min_length=4, max_length=64, description="Producer-generated idempotency key")
    source_id: int | None = None
    source_code: str | None = Field(default=None, description="Alternative to source_id for external producers")
    event_type: RecognitionEventType = RecognitionEventType.PLATE_READ
    method: RecognitionMethod = RecognitionMethod.ANPR_PIPELINE
    origin: EventMethod = EventMethod.AUTOMATIC
    mode: ProcessingMode = ProcessingMode.OPERATIONAL

    plate_raw: str | None = Field(default=None, max_length=40)
    vehicle_type: str | None = None
    vehicle_class: str | None = Field(default=None, max_length=24, description="raw detector label, e.g. 'truck' (diagnostic only)")
    detection_confidence: float | None = Field(default=None, ge=0, le=1)
    plate_detection_confidence: float | None = Field(default=None, ge=0, le=1)
    ocr_confidence: float | None = Field(default=None, ge=0, le=1)
    char_confidences: list[float] | None = None
    observations: int = Field(default=1, ge=1)
    agreement: float | None = Field(default=None, ge=0, le=1)
    support: int | None = Field(default=None, ge=0, description="Independent readings (engines x frames) of exactly this plate; omit if unknown")
    alternatives: list[dict[str, Any]] | None = None
    track_id: str | None = Field(default=None, max_length=40)
    direction: str | None = Field(default=None, max_length=10)

    captured_at: datetime
    snapshot_media_id: int | None = None
    plate_crop_media_id: int | None = None
    job_id: int | None = None
    engine: dict[str, Any] | None = None

    @field_validator("captured_at")
    @classmethod
    def _aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("captured_at must include a timezone offset")
        return v


class RecognitionEventResult(BaseModel):
    id: int
    event_uid: str
    processing_status: str
    outcome: str | None
    visit_id: int | None
    plate_canonical: str | None
    duplicate: bool = False
