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
        event_uid=uuid.uuid4().hex, source_id=sources["CAM-1"].id, plate_raw="DL2SN625", ocr_confidence=0.922, agreement=1.0, support=1, captured_at=clock()
    )
    ev, _ = RecognitionService(db, owner).ingest(data)
    db.commit()
    assert ev.processing_status == P.NEEDS_REVIEW
    assert "independent" in ev.outcome
    (v,) = visits(db)
    assert v.needs_review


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
