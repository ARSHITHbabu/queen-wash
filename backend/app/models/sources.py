"""Input sources (virtual/physical cameras), media files and processing jobs."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BranchMixin, IdMixin, TimestampMixin, UTCDateTime


class InputSource(IdMixin, BranchMixin, TimestampMixin, Base):
    """A logical detection point. VIRTUAL sources accept uploads; RTSP/WEBCAM/FILE are streamed;
    EXTERNAL sources (edge box, ANPR camera) post recognition events with an API key."""

    __tablename__ = "input_sources"
    __table_args__ = (UniqueConstraint("branch_id", "code", name="uq_input_sources_branch_code"),)

    code: Mapped[str] = mapped_column(String(30))  # e.g. CAM-1
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(20), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="VIRTUAL")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="IDLE")
    status_message: Mapped[str | None] = mapped_column(Text)
    stream_url_encrypted: Mapped[str | None] = mapped_column(Text)  # never returned by the API
    device_index: Mapped[int | None] = mapped_column(Integer)  # webcam index
    # Normalised [0..1] polygon [[x,y],...]; detections outside are ignored (CAM-02).
    roi: Mapped[list[list[float]] | None] = mapped_column(JSON)
    # Normalised trigger line {"start":[x,y],"end":[x,y],"direction":"any|in|out"}.
    trigger_line: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    dedup_window_seconds: Mapped[int | None] = mapped_column(Integer)  # overrides role default
    min_confidence: Mapped[float | None] = mapped_column(Float)  # overrides global threshold
    sample_fps: Mapped[float | None] = mapped_column(Float)
    api_key_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # heartbeat / frame
    last_event_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    notes: Mapped[str | None] = mapped_column(Text)


class MediaFile(IdMixin, BranchMixin, Base):
    """Any stored binary (uploads, snapshots, crops, annotated output). Content lives in the
    storage backend under ``storage_key``; never served without authentication."""

    __tablename__ = "media_files"
    __table_args__ = (Index("ix_media_expiry", "expires_at", "deleted_at"),)

    kind: Mapped[str] = mapped_column(String(30), index=True)
    storage_key: Mapped[str] = mapped_column(String(300), unique=True)
    original_filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    sha256: Mapped[str | None] = mapped_column(String(64), index=True)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    fps: Mapped[float | None] = mapped_column(Float)
    frame_count: Mapped[int | None] = mapped_column(Integer)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("input_sources.id", ondelete="SET NULL"))
    # Retention class: OPERATIONAL (plate crops/frames 90d), UNREGISTERED (30d), UPLOAD, EXPORT, KEEP
    retention_class: Mapped[str] = mapped_column(String(20), default="OPERATIONAL")
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime)


class ProcessingJob(IdMixin, BranchMixin, TimestampMixin, Base):
    __tablename__ = "processing_jobs"
    __table_args__ = (Index("ix_jobs_status", "status", "created_at"),)

    kind: Mapped[str] = mapped_column(String(30))
    mode: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="QUEUED")
    source_id: Mapped[int | None] = mapped_column(ForeignKey("input_sources.id", ondelete="SET NULL"), index=True)
    media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    annotated_media_id: Mapped[int | None] = mapped_column(ForeignKey("media_files.id", ondelete="SET NULL"))
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    frames_total: Mapped[int | None] = mapped_column(Integer)
    frames_processed: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[dict[str, Any] | None] = mapped_column(JSON)  # detections, tracks, timings
    error: Mapped[str | None] = mapped_column(Text)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    # Wall-clock time of the first frame (for recorded media: user-supplied or upload time).
    media_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
