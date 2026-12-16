"""Test fixtures: isolated data directory, fresh SQLite database per test, inline jobs."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="qw-tests-"))
os.environ.update(
    {
        "QW_ENVIRONMENT": "test",
        "QW_DATA_DIR": str(_TMP),
        "QW_SCHEDULER_ENABLED": "false",
        "QW_VISION_ENABLED": "false",
        "QW_NOTIFICATION_PROVIDER": "mock",
        "QW_LOG_LEVEL": "WARNING",
    }
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.core import events  # noqa: E402
from app.core.db import Base, init_engine, session_factory  # noqa: E402
from app.domain.enums import Role  # noqa: E402
from app.jobs.runner import InlineJobRunner, set_runner  # noqa: E402
from app.models import InputSource, User  # noqa: E402
from app.notifications.providers import set_provider  # noqa: E402
from app.services.context import Actor  # noqa: E402
from app.storage.backend import LocalStorage, set_storage  # noqa: E402

PROJECT = Path(__file__).resolve().parents[2]
SAMPLES = PROJECT / "sample_media"
MODELS = PROJECT / "models"


@pytest.fixture()
def db_url(tmp_path: Path) -> str:
    return f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture()
def db(db_url, tmp_path):
    """A fresh, bootstrapped database (branch, dev users, virtual sources, prices, templates)."""
    from app.bootstrap import bootstrap

    engine = init_engine(db_url)
    Base.metadata.create_all(engine)
    set_storage(LocalStorage(tmp_path / "storage"))
    set_runner(InlineJobRunner())
    set_provider(None)
    events.clear_subscribers()
    s = session_factory()()
    bootstrap(s, with_dev_users=True)
    s.commit()
    yield s
    s.close()
    engine.dispose()
    set_storage(None)


def actor_for(db, role: Role) -> Actor:
    u = db.scalar(select(User).where(User.role == role).order_by(User.id))
    return Actor(u.branch_id, u.id, u.name, role, "127.0.0.1")


@pytest.fixture()
def owner(db) -> Actor:
    return actor_for(db, Role.OWNER)


@pytest.fixture()
def counter(db) -> Actor:
    return actor_for(db, Role.COUNTER)


@pytest.fixture()
def bay(db) -> Actor:
    return actor_for(db, Role.BAY)


@pytest.fixture()
def sources(db) -> dict[str, InputSource]:
    return {s.code: s for s in db.scalars(select(InputSource))}


class Clock:
    """Deterministic capture times for recognition events."""

    def __init__(self) -> None:
        self.t = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=2)

    def __call__(self, advance_seconds: float = 0) -> datetime:
        self.t += timedelta(seconds=advance_seconds)
        return self.t


@pytest.fixture()
def clock() -> Clock:
    return Clock()


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    from app.services.auth_service import _ip_throttle

    _ip_throttle.reset()
    yield
    _ip_throttle.reset()
