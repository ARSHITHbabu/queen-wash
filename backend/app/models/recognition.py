"""Recognition events (standardised, model/source independent), plate reads and review items."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.clock import utcnow
from app.models.base import Base, BranchMixin, IdMixin, TimestampMixin, UTCDateTime


class RecognitionEvent(IdMixin, BranchMixin, Base):
    """One standardised observation of one vehicle at one detection point.

    Produced by the local pipeline (image/video/stream), an external edge device, or
    a staff member. ``event_uid`` is producer-generated and unique, making ingestion
    idempotent for buffered/replayed events (CAM-08).
    """

    __tablename__ = "recognition_events"
    __table_args__ = (
        Index("ix_recog_plate_source_time", "plate_canonical", "source_id", "captured_at"),
        Index("ix_recog_status", "processing_status", "received_at"),
    )

    event_uid: Mapped[str] = mapped_column(String(64), unique=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("input_sources.id", ondelete="SET NULL"), index=True)
    source_role: Mapped[str] = mapped_column(String(20))
    event_type: Mapped[str] = mapped_column(String(30))
    method: Mapped[str] = mapped_column(String(30))  # RecognitionMethod
    origin: Mapped[str] = mapped_column(String(20))  # EventMethod: AUTOMATIC/UPLOADED/MANUAL/SIMULATED
    mode: Mapped[str] = mapped_column(String(20), default="OPERATIONAL")

    plate_raw: Mapped[str | None] = mapped_column(String(40))
    plate_canonical: Mapped[str | None] = mapped_column(String(16), index=True)
    plate_display: Mapped[str | None] = mapped_column(String(24))
    plate_format: Mapped[str | None] = mapped_column(String(16))
    plate_valid: Mapped[bool | None] = mapped_column()
    plate_ambiguous: Mapped[bool | None] = mapped_column()
    plate_issues: Mapped[list[str] | None] = mapped_column(JSON)
    plate_candidates: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    vehicle_type: Mapped[str | None] = mapped_column(String(16))
    vehicle_class: Mapped[str | None] = mapped_column(String(24))  # raw detector label (diagnostics)
    detection_confidence: Mapped[float | None] = mapped_column(Float)
    plate_detection_confidence: Mapped[float | None] = mapped_column(Float)
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    char_confidences: Mapped[list[float] | None] = mapped_column(JSON)
    observations: Mapped[int] = mapped_column(Integer, default=1)  # frames aggregated
    agreement: Mapped[float | None] = mapped_column(Float)  # share of reads agreeing with chosen text
    support: Mapped[int | None] = mapped_column(Integer)
    alternatives: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    track_id: Mapped[str | None] = mapped_column(String(40))
    direction: Mapped[str | None] = mapped_column(String(10))

    captured_at: Mapped[datetime] = mapped_column(UTCDateTime, index=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    snapshot_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    plate_crop_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    job_id: Mapped[int | None] = mapped_column(ForeignKey("processing_jobs.id", ondelete="SET NULL"), index=True)
    engine: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # model names/versions

    processing_status: Mapped[str] = mapped_column(String(20), default="PENDING")
    outcome: Mapped[str | None] = mapped_column(Text)  # human-readable result
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id", ondelete="SET NULL"), index=True)
    matched_vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"))
    duplicate_of_id: Mapped[int | None] = mapped_column(ForeignKey("recognition_events.id", ondelete="SET NULL"))

    # Staff correction kept alongside the original read for accuracy measurement (PRD 4.4).
    corrected_plate: Mapped[str | None] = mapped_column(String(16))
    corrected_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    corrected_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class PlateRead(IdMixin, BranchMixin, Base):
    """Per-frame detection detail from the local pipeline (diagnostics & model evaluation)."""

    __tablename__ = "plate_reads"

    job_id: Mapped[int] = mapped_column(ForeignKey("processing_jobs.id", ondelete="CASCADE"), index=True)
    recognition_event_id: Mapped[int | None] = mapped_column(ForeignKey("recognition_events.id", ondelete="SET NULL"))
    frame_index: Mapped[int] = mapped_column(Integer, default=0)
    frame_time_seconds: Mapped[float] = mapped_column(Float, default=0.0)
    track_id: Mapped[str | None] = mapped_column(String(40))
    vehicle_type: Mapped[str | None] = mapped_column(String(16))
    vehicle_class_name: Mapped[str | None] = mapped_column(String(40))
    vehicle_bbox: Mapped[list[float] | None] = mapped_column(JSON)
    vehicle_confidence: Mapped[float | None] = mapped_column(Float)
    plate_bbox: Mapped[list[float] | None] = mapped_column(JSON)
    plate_detection_confidence: Mapped[float | None] = mapped_column(Float)
    raw_text: Mapped[str | None] = mapped_column(String(40))
    plate_canonical: Mapped[str | None] = mapped_column(String(16))
    plate_valid: Mapped[bool | None] = mapped_column()
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    char_confidences: Mapped[list[float] | None] = mapped_column(JSON)
    sharpness: Mapped[float | None] = mapped_column(Float)
    crop_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ReviewItem(IdMixin, BranchMixin, TimestampMixin, Base):
    """Manual review queue (VIS-05): low confidence, invalid, unidentified, near matches, duplicates."""

    __tablename__ = "review_items"
    __table_args__ = (Index("ix_review_open", "branch_id", "status", "created_at"),)

    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="OPEN")
    priority: Mapped[int] = mapped_column(Integer, default=2)  # 1 high .. 3 low
    visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id", ondelete="CASCADE"), index=True)
    recognition_event_id: Mapped[int | None] = mapped_column(ForeignKey("recognition_events.id", ondelete="SET NULL"))
    related_visit_id: Mapped[int | None] = mapped_column(ForeignKey("visits.id", ondelete="SET NULL"))
    summary: Mapped[str] = mapped_column(Text)
    suggestions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    resolution: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
