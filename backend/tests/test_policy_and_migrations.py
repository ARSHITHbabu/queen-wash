"""Auto-accept policy and database migrations."""

from __future__ import annotations

from sqlalchemy import create_engine, inspect

from app.domain.recognition_policy import AcceptancePolicy, decide
from app.domain.enums import EventProcessingStatus as P
from tests.test_recognition_flow import visits

POLICY = AcceptancePolicy()


def d(**kw):
    base = dict(confident_format=True, confidence=0.95, agreement=None, support=2, manual=False, policy=POLICY)
    return decide(**(base | kw))


def test_policy_accepts_corroborated_read():
    assert d().accepted


def test_policy_rejects_uncorroborated_read_below_strict_threshold():
    # Measured failure: DL2SN625 (last digit dropped) read with 0.92 by one engine only.
    r = d(confidence=0.92, support=1)
    assert not r.accepted and "independent" in r.reason


def test_policy_accepts_uncorroborated_read_above_strict_threshold():
    assert d(confidence=0.99, support=1).accepted


def test_policy_unknown_support_uses_normal_threshold():
    assert d(confidence=0.9, support=None).accepted  # e.g. external ANPR camera


def test_policy_rejects_low_confidence_bad_format_and_disagreement():
    assert not d(confidence=0.5).accepted
    assert not d(confident_format=False).accepted
    assert not d(agreement=0.4).accepted
    assert not d(confidence=None).accepted


def test_policy_manual_entry_accepted():
    assert d(confidence=None, support=None, manual=True).accepted


def test_uncorroborated_event_goes_to_review(db, owner, sources, clock):
    import uuid

    from app.schemas.events import RecognitionEventIn
    from app.services.recognition_service import RecognitionService

    data = RecognitionEventIn(
        event_uid=uuid.uuid4().hex, source_id=sources["CAM-1"].id, plate_raw="DL2SN6252", ocr_confidence=0.922, agreement=1.0, support=1, captured_at=clock()
    )
    ev, _ = RecognitionService(db, owner).ingest(data)
    db.commit()
    assert ev.processing_status == P.NEEDS_REVIEW
    assert "independent" in ev.outcome
    (v,) = visits(db)
    assert v.needs_review


def test_truncated_read_goes_to_review_even_when_corroborated(db, owner, sources, clock):
    """The phase-1 failure (DL2SN625 read for DL2SN6252) is now stopped by the format gate even
    when two engines agree on the truncated text."""
    import uuid

    from app.schemas.events import RecognitionEventIn
    from app.services.recognition_service import RecognitionService

    data = RecognitionEventIn(
        event_uid=uuid.uuid4().hex, source_id=sources["CAM-1"].id, plate_raw="DL2SN625", ocr_confidence=0.99, agreement=1.0, support=2, captured_at=clock()
    )
    ev, _ = RecognitionService(db, owner).ingest(data)
    db.commit()
    assert ev.processing_status == P.NEEDS_REVIEW
    assert "fewer than 4 digits" in ev.outcome


def test_alembic_migration_matches_models(tmp_path):
    from alembic import command
    from alembic.config import Config

    from app.core.db import Base
    from app.main import migrate_database  # noqa: F401  (same config path as the app)
    import app.models  # noqa: F401

    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    from pathlib import Path

    backend = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    eng = create_engine(url)
    insp = inspect(eng)
    tables = set(insp.get_table_names()) - {"alembic_version"}
    assert tables == set(Base.metadata.tables)
    for name, table in Base.metadata.tables.items():
        cols = {c["name"] for c in insp.get_columns(name)}
        assert cols == {c.name for c in table.columns}, name
    idx = {i["name"] for i in insp.get_indexes("visits")}
    assert "uq_visits_open_plate" in idx
    command.downgrade(cfg, "base")
    assert set(inspect(create_engine(url)).get_table_names()) <= {"alembic_version"}
    eng.dispose()


def test_production_disables_dev_accounts_that_keep_the_published_password(db, monkeypatch):
    from sqlalchemy import select

    from app import bootstrap as bs
    from app.core.security import hash_password
    from app.models import User

    changed = db.scalar(select(User).where(User.email == "counter@queenwash.local"))
    changed.password_hash = hash_password("A-new-secret-2026")
    db.commit()

    class Prod:
        environment = "production"

    monkeypatch.setattr(bs, "get_settings", lambda: Prod())
    bs.bootstrap(db)
    db.commit()
    by_email = {u.email: u.active for u in db.scalars(select(User))}
    assert by_email["owner@queenwash.local"] is False  # published password -> disabled
    assert by_email["bay@queenwash.local"] is False
    assert by_email["counter@queenwash.local"] is True  # password changed -> kept


def test_production_config_rejects_placeholders():
    from app.core.config import Settings

    s = Settings(environment="production", secret_key="change-me-to-a-long-random-string", encryption_key="x", cookie_secure=True)
    probs = s.validate_for_runtime()
    assert any("QW_SECRET_KEY" in p for p in probs) and any("CORS" in p for p in probs)
    ok = Settings(environment="production", secret_key="k" * 48, encryption_key="x", cookie_secure=True, cors_origins=[])
    assert ok.validate_for_runtime() == []


def test_camera_url_masking_hides_userinfo_and_query_credentials():
    from app.core.security import mask_secret_url as m

    assert m("rtsp://admin:S3cret@192.168.1.10:554/ch1") == "rtsp://***@192.168.1.10:554/ch1"
    masked = m("http://cam/mjpg?user=admin&pwd=S3cret")
    assert "S3cret" not in masked and "admin" not in masked
    assert m("C:/videos/a.mp4") == "C:/videos/a.mp4"


def test_model_names_and_stream_urls_are_validated(tmp_path):
    import pytest

    from app.core.errors import ValidationFailed
    from app.services.source_service import _validate_stream_url
    from app.vision.registry import ModelRegistry

    reg = ModelRegistry(tmp_path)
    for bad in ("../../etc/x", "..", "a/b", "C:\\\\x", ""):
        with pytest.raises(ValueError):
            reg._vehicle_path(bad)
    assert reg._plate_path("tinylens-license-plate-detector-small") is None  # valid name, missing here
    _validate_stream_url("RTSP", "rtsp://cam/1")
    for bad in ("file:///C:/Windows/win.ini", "concat:a|b", "tcp://10.0.0.1:22"):
        with pytest.raises(ValidationFailed):
            _validate_stream_url("RTSP", bad)
    with pytest.raises(ValidationFailed):
        _validate_stream_url("FILE", "http://169.254.169.254/")
    _validate_stream_url("FILE", "D:/footage/gate.mp4")


def test_defaults_ship_only_commercially_cleared_models_and_strict_policy():
    """Audit decision (docs/COMMERCIAL_LICENSING_AUDIT.md): the default plate detector is Apache-2.0,
    and single-engine reads are not auto-accepted until the site calibrates the policy."""
    from app.services.settings_service import DEFAULTS
    from app.vision.registry import DEFAULT_MODELS, LICENCES, plate_licence_key

    assert DEFAULT_MODELS["plate_detector"] == DEFAULTS["models.plate_detector"] == "tinylens-license-plate-detector-small"
    assert LICENCES[plate_licence_key(DEFAULT_MODELS["plate_detector"])]["commercial"].startswith("cleared")
    assert LICENCES[plate_licence_key("yolo-v9-t-640-license-plate-end2end")]["commercial"].startswith("NOT CLEARED")
    assert DEFAULTS["recognition.uncorroborated_threshold"] == 1.0


def test_strict_mode_rejects_single_engine_reads_even_at_confidence_one():
    from app.domain.recognition_policy import AcceptancePolicy, decide

    strict = AcceptancePolicy(uncorroborated_threshold=1.0)
    single = decide(confident_format=True, confidence=1.0, agreement=None, support=1, manual=False, policy=strict)
    both = decide(confident_format=True, confidence=0.9, agreement=None, support=2, manual=False, policy=strict)
    assert not single.accepted and both.accepted
