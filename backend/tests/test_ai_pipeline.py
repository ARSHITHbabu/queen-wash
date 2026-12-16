"""Real model inference (no mocks) on openly licensed sample media.

Skipped automatically when models or sample media have not been downloaded
(scripts/download_models.py, scripts/fetch_sample_media.py).
"""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from sqlalchemy import select

from app.domain import plates
from app.domain.enums import JobStatus, ProcessingMode
from app.models import ProcessingJob, RecognitionEvent, Visit
from app.services.media_service import MediaService
from app.services.source_service import SourceService
from app.jobs.runner import get_runner
from tests.conftest import MODELS, SAMPLES

pytestmark = pytest.mark.skipif(not (MODELS / "MANIFEST.json").exists(), reason="models not downloaded")


def _sample(name: str) -> Path:
    p = SAMPLES / name
    if not p.exists():
        pytest.skip(f"sample media missing: {name}")
    return p


def _run(db, actor, path: Path, source=None, mode=ProcessingMode.RECOGNITION_ONLY, sample_fps=None) -> ProcessingJob:
    media = MediaService(db, actor.branch_id, actor.user_id).store_upload(io.BytesIO(path.read_bytes()), path.name, source_id=source.id if source else None)
    job = SourceService(db, actor).create_job(media=media, source_id=source.id if source else None, mode=mode, recorded_at=None, sample_fps=sample_fps)
    db.commit()
    get_runner().submit(job.id)  # InlineJobRunner: runs now
    db.expire_all()
    return db.get(ProcessingJob, job.id)


def test_single_image_recognition_only(db, counter):
    job = _run(db, counter, _sample("images/kl_car_pink_patrol_kollam.jpg"))
    assert job.status == JobStatus.COMPLETED, job.error
    s = job.summary
    assert s["vehicles"] >= 1 and s["plates"] >= 1
    reads = [d["ocr"]["raw"] for d in s["detections"] if d["ocr"]]
    assert any(plates.analyse(r).canonical == "KL01BY8401" for r in reads)
    assert job.annotated_media_id is not None
    # Recognition-only: no visits, no events.
    assert db.scalar(select(Visit.id)) is None
    for d in s["detections"]:
        if d["ocr"]:
            assert 0.0 <= d["ocr"]["confidence"] <= 1.0  # real model probabilities


def test_operational_image_creates_visit(db, counter, sources):
    job = _run(db, counter, _sample("images/kl_auto_two_line.jpg"), source=sources["CAM-1"], mode=ProcessingMode.OPERATIONAL)
    assert job.status == JobStatus.COMPLETED, job.error
    v = db.scalar(select(Visit))
    assert v is not None
    ev = db.scalar(select(RecognitionEvent).where(RecognitionEvent.visit_id == v.id))
    assert ev.engine and ev.engine.get("ocr_engines_used")
    if v.plate_canonical:
        assert v.plate_canonical == "KL07AA8514"


def test_unreadable_plate_is_never_invented(db, counter, sources):
    # Known failure image: the model reads only part of the plate.
    job = _run(db, counter, _sample("images/kl_car_two_line_old.jpg"), source=sources["CAM-1"], mode=ProcessingMode.OPERATIONAL)
    assert job.status == JobStatus.COMPLETED
    for v in db.scalars(select(Visit)):
        if v.plate_canonical:
            assert v.plate_canonical == "KL11K432"  # either correct or absent, never a guess
        else:
            assert v.needs_review


def test_all_reported_confidences_come_from_models(db, counter):
    manifest = json.loads((SAMPLES / "manifest.json").read_text(encoding="utf-8"))
    names = [i["file"] for i in manifest["items"] if i["kind"] == "image" and (SAMPLES / i["file"]).exists()][:6]
    if not names:
        pytest.skip("no sample images")
    for n in names:
        job = _run(db, counter, SAMPLES / n)
        assert job.status == JobStatus.COMPLETED, (n, job.error)
        for d in job.summary["detections"]:
            if d["plate"] and d["plate"]["method"] == "full_frame":
                assert d["plate"]["confidence"] is None  # fallback crop has no detector score - none invented
            if d["accepted"]:
                assert d["plate_analysis"]["is_valid"]


@pytest.mark.slow
def test_video_two_vehicles_tracked_once_each(db, counter, sources):
    """Scenario C/G on a SYNTHETIC clip (animated CC photos): one event per vehicle, not per frame."""
    job = _run(db, counter, _sample("demo_videos/two_vehicles_in_sequence.webm"), source=sources["CAM-1"], mode=ProcessingMode.OPERATIONAL, sample_fps=5)
    assert job.status == JobStatus.COMPLETED, job.error
    s = job.summary
    print("video:", s["frames_processed"], "frames;", [(t["plate_raw"], t["observations"], t.get("support"), t["event"]["status"] if t.get("event") else None) for t in s["tracks"]], s["stats"])
    assert job.annotated_media_id is not None
    events = list(db.scalars(select(RecognitionEvent).where(RecognitionEvent.job_id == job.id)))
    assert 1 <= len(events) <= 4 < s["frames_processed"]  # aggregated per track
    open_plates = [v.plate_canonical for v in db.scalars(select(Visit)) if v.plate_canonical]
    assert len(open_plates) == len(set(open_plates))  # never two open visits for one plate
    assert set(open_plates) <= {"KL07AA8514", "TS02EH8889"}  # nothing invented
    # Re-processing the same clip is idempotent per (job, track) and deduplicated per plate.
    job2 = _run(db, counter, _sample("demo_videos/two_vehicles_in_sequence.webm"), source=sources["CAM-1"], mode=ProcessingMode.OPERATIONAL, sample_fps=5)
    assert job2.status == JobStatus.COMPLETED
    open_plates2 = [v.plate_canonical for v in db.scalars(select(Visit)) if v.plate_canonical]
    assert sorted(open_plates2) == sorted(open_plates)


@pytest.mark.slow
def test_real_traffic_video_tracking_only(db, counter, sources):
    """Real CC0 street video: distant vehicles, plates too small to read -> no invented plates."""
    job = _run(db, counter, _sample("videos/kochi_traffic_cc0.webm"), source=sources["CAM-1"], mode=ProcessingMode.OPERATIONAL, sample_fps=2)
    assert job.status == JobStatus.COMPLETED, job.error
    s = job.summary
    assert s["stats"]["vehicle_detections"] > 0
    for v in db.scalars(select(Visit)):
        assert v.plate_canonical is None or v.plate_canonical in {e.plate_canonical for e in db.scalars(select(RecognitionEvent))}
