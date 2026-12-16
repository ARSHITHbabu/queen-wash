"""Data retention (PRD 6.5): delete expired images, unregistered plate reads, stale sessions,
and erase customers inactive for ``retention.inactive_customer_years``.

Raw video is never stored by live streams; uploaded test media expire after ``retention.upload_days``.
Bills are never deleted (tax law). Defaults are pending legal review (blueprint C11).
"""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.core.clock import utcnow
from app.models import MediaFile, PlateRead, RecognitionEvent, UserSession, Visit
from app.services.context import Actor
from app.services.customer_service import CustomerService
from app.services.settings_service import SettingsService
from app.storage.backend import get_storage

log = logging.getLogger(__name__)


class RetentionService:
    def __init__(self, db: Session, branch_id: int) -> None:
        self.db = db
        self.branch_id = branch_id
        self.settings = SettingsService(db, branch_id)

    def _delete_media(self, mf: MediaFile) -> None:
        get_storage().delete(mf.storage_key)
        mf.deleted_at = utcnow()

    def run(self) -> dict[str, int]:
        now = utcnow()
        storage_deleted = 0
        for mf in self.db.scalars(select(MediaFile).where(MediaFile.branch_id == self.branch_id, MediaFile.deleted_at.is_(None), MediaFile.expires_at.is_not(None), MediaFile.expires_at < now)):
            self._delete_media(mf)
            storage_deleted += 1

        # Unregistered plate reads: images removed after N days (visit rows stay for accounts).
        # Only events that still have a live image are scanned, so the hourly run does not
        # re-read every old event forever.
        cutoff = now - timedelta(days=int(self.settings.get("retention.unregistered_read_days")))
        unregistered = 0
        live_media = (
            select(MediaFile.id)
            .where(
                MediaFile.deleted_at.is_(None),
                or_(MediaFile.id == RecognitionEvent.snapshot_media_id, MediaFile.id == RecognitionEvent.plate_crop_media_id),
            )
            .exists()
        )
        rows = self.db.execute(
            select(RecognitionEvent)
            .outerjoin(Visit, Visit.id == RecognitionEvent.visit_id)
            .where(RecognitionEvent.branch_id == self.branch_id, RecognitionEvent.received_at < cutoff, Visit.customer_id.is_(None), live_media)
        ).scalars()
        for ev in rows:
            for mid in (ev.snapshot_media_id, ev.plate_crop_media_id):
                mf = self.db.get(MediaFile, mid) if mid else None
                if mf and mf.deleted_at is None:
                    self._delete_media(mf)
                    unregistered += 1
        # Plate text of reads that never became part of a visit and match no registered vehicle
        # (passers-by, ignored/duplicate detections) is removed on the same schedule as their
        # images (audit M5). Plates on visits are business records: kept (legal decision pending).
        passerby = 0
        for ev in self.db.scalars(
            select(RecognitionEvent).where(
                RecognitionEvent.branch_id == self.branch_id,
                RecognitionEvent.received_at < cutoff,
                RecognitionEvent.visit_id.is_(None),
                RecognitionEvent.matched_vehicle_id.is_(None),
                or_(RecognitionEvent.plate_raw.is_not(None), RecognitionEvent.plate_canonical.is_not(None), RecognitionEvent.corrected_plate.is_not(None)),
            )
        ):
            ev.plate_raw = ev.plate_canonical = ev.plate_display = ev.corrected_plate = None
            ev.plate_candidates = ev.alternatives = None
            ev.outcome = "[plate text removed by retention]"
            passerby += 1
        pr = self.db.execute(delete(PlateRead).where(PlateRead.branch_id == self.branch_id, PlateRead.created_at < cutoff)).rowcount or 0
        sessions = self.db.execute(delete(UserSession).where(UserSession.expires_at < now - timedelta(days=7))).rowcount or 0
        inactive = CustomerService(self.db, Actor.system(self.branch_id, "retention")).purge_inactive(int(self.settings.get("retention.inactive_customer_years")))
        result = {"media_expired": storage_deleted, "unregistered_images": unregistered, "passerby_plates": passerby, "frame_reads": pr, "sessions": sessions, "inactive_customers_erased": inactive}
        if any(result.values()):
            log.info("retention run: %s", result)
        return result
