"""Media storage: upload validation, derived images, retention dates, authenticated access."""

from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path
from typing import BinaryIO

import cv2
import numpy as np
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.core.config import get_settings
from app.core.errors import NotFound, ValidationFailed
from app.domain.enums import MediaKind
from app.models import MediaFile
from app.services.settings_service import SettingsService
from app.storage.backend import UploadTooLarge, get_storage

IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/bmp": ".bmp"}
VIDEO_TYPES = {"video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov", "video/x-msvideo": ".avi", "video/x-matroska": ".mkv", "video/ogg": ".ogv"}
VIDEO_EXT = {".mp4", ".webm", ".mov", ".avi", ".mkv", ".ogv", ".ogg", ".m4v"}
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _sniff(head: bytes) -> str | None:
    """Identify by magic bytes; the client-supplied content type is not trusted."""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"BM"):
        return "image/bmp"
    if head[4:8] == b"ftyp":
        return "video/quicktime" if head[8:10] == b"qt" else "video/mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"  # also covers mkv (EBML)
    if head[:4] == b"RIFF" and head[8:12] == b"AVI ":
        return "video/x-msvideo"
    if head.startswith(b"OggS"):
        return "video/ogg"
    return None


MAX_IMAGE_PIXELS = 60_000_000


def check_image_header(src) -> tuple[int, int]:
    """Read only the image header and refuse oversized images BEFORE a full decode (audit L1).

    A small, highly compressed PNG can declare e.g. 30000x30000 pixels and decode to gigabytes.
    ``src`` is a path or bytes. Returns (width, height)."""
    import io

    from PIL import Image

    fh = io.BytesIO(src) if isinstance(src, (bytes, bytearray)) else open(src, "rb")  # noqa: SIM115
    try:
        with Image.open(fh) as im:  # lazy: parses the header only
            w, h = im.size
    except Image.DecompressionBombError as e:
        raise ValueError("image resolution too large") from e
    except Exception as e:  # noqa: BLE001
        raise ValueError("cannot read image header") from e
    finally:
        fh.close()
    if w * h > MAX_IMAGE_PIXELS:
        raise ValueError("image resolution too large")
    return w, h


class MediaService:
    def __init__(self, db: Session, branch_id: int, user_id: int | None = None) -> None:
        self.db = db
        self.branch_id = branch_id
        self.user_id = user_id
        self.storage = get_storage()
        self.settings = SettingsService(db, branch_id)

    def _key(self, kind: str, ext: str) -> str:
        now = utcnow()
        return f"{kind.lower()}/{now:%Y/%m/%d}/{uuid.uuid4().hex}{ext}"

    def _expiry(self, retention_class: str):
        days = {
            "OPERATIONAL": self.settings.get("retention.media_days"),
            "UNREGISTERED": self.settings.get("retention.unregistered_read_days"),
            "UPLOAD": self.settings.get("retention.upload_days"),
            "EXPORT": 1,
        }.get(retention_class)
        return utcnow() + timedelta(days=int(days)) if days else None

    def store_upload(self, stream: BinaryIO, filename: str | None, *, source_id: int | None = None) -> MediaFile:
        """Validate (magic bytes + decodability + size) and store an uploaded image or video."""
        s = get_settings()
        head = stream.read(32)
        stream.seek(0)
        ctype = _sniff(head)
        ext = Path(filename or "").suffix.lower()
        if ctype is None:
            raise ValidationFailed("Unsupported file. Upload a JPEG/PNG/WebP image or an MP4/WebM/MOV/AVI/MKV video.")
        is_video = ctype.startswith("video/")
        if is_video and ext and ext not in VIDEO_EXT:
            raise ValidationFailed("File extension does not match its content")
        if not is_video and ext and ext not in IMAGE_EXT:
            raise ValidationFailed("File extension does not match its content")
        max_bytes = (s.max_video_upload_mb if is_video else s.max_image_upload_mb) * 1024 * 1024
        kind = MediaKind.UPLOAD_VIDEO if is_video else MediaKind.UPLOAD_IMAGE
        key = self._key(kind, (VIDEO_TYPES.get(ctype) if is_video else IMAGE_TYPES[ctype]) if not ext else ext)
        try:
            size, digest = self.storage.save_stream(key, stream, max_bytes)
        except UploadTooLarge as e:
            raise ValidationFailed(f"File is larger than {max_bytes // (1024 * 1024)} MB") from e
        path = self.storage.local_path(key)
        mf = MediaFile(
            branch_id=self.branch_id,
            kind=kind,
            storage_key=key,
            original_filename=(filename or "")[:255] or None,
            content_type=ctype,
            size_bytes=size,
            sha256=digest,
            source_id=source_id,
            retention_class="UPLOAD",
            expires_at=self._expiry("UPLOAD"),
            created_by=self.user_id,
            created_at=utcnow(),
        )
        try:
            if is_video:
                from app.ingest.sources import probe_video

                info = probe_video(path)
                if not info.width:
                    raise ValueError("no video stream")
                mf.width, mf.height, mf.fps, mf.frame_count, mf.duration_seconds = info.width, info.height, info.fps, info.frame_count, info.duration_seconds
            else:
                check_image_header(path)  # reject decompression bombs before decoding
                img = cv2.imdecode(np.fromfile(str(path), dtype=np.uint8), cv2.IMREAD_COLOR)
                if img is None:
                    raise ValueError("cannot decode image")
                mf.height, mf.width = img.shape[:2]
        except Exception as e:
            self.storage.delete(key)
            raise ValidationFailed(f"The file could not be read as {'a video' if is_video else 'an image'}: {e}") from e
        self.db.add(mf)
        self.db.flush()
        return mf

    def store_bytes(self, data: bytes, kind: MediaKind, content_type: str, *, retention_class: str = "OPERATIONAL", source_id: int | None = None, width=None, height=None) -> MediaFile:
        ext = {"image/jpeg": ".jpg", "image/png": ".png", "video/webm": ".webm", "text/csv": ".csv", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx", "application/json": ".json"}.get(content_type, ".bin")
        key = self._key(kind, ext)
        size = self.storage.save_bytes(key, data)
        mf = MediaFile(
            branch_id=self.branch_id,
            kind=kind,
            storage_key=key,
            content_type=content_type,
            size_bytes=size,
            source_id=source_id,
            width=width,
            height=height,
            retention_class=retention_class,
            expires_at=self._expiry(retention_class),
            created_by=self.user_id,
            created_at=utcnow(),
        )
        self.db.add(mf)
        self.db.flush()
        return mf

    def register_file(self, key: str, kind: MediaKind, content_type: str, *, retention_class: str = "OPERATIONAL", width=None, height=None, fps=None, frame_count=None, duration=None) -> MediaFile:
        path = self.storage.local_path(key)
        mf = MediaFile(
            branch_id=self.branch_id,
            kind=kind,
            storage_key=key,
            content_type=content_type,
            size_bytes=path.stat().st_size if path and path.exists() else 0,
            width=width,
            height=height,
            fps=fps,
            frame_count=frame_count,
            duration_seconds=duration,
            retention_class=retention_class,
            expires_at=self._expiry(retention_class),
            created_by=self.user_id,
            created_at=utcnow(),
        )
        self.db.add(mf)
        self.db.flush()
        return mf

    def new_key(self, kind: MediaKind, ext: str) -> str:
        return self._key(kind, ext)

    def get(self, media_id: int) -> MediaFile:
        mf = self.db.get(MediaFile, media_id)
        if not mf or mf.branch_id != self.branch_id or mf.deleted_at is not None:
            raise NotFound("Media not found")
        return mf

    def path(self, mf: MediaFile) -> Path:
        p = self.storage.local_path(mf.storage_key)
        if p is None or not p.exists():
            raise NotFound("Media file is no longer available")
        return p
