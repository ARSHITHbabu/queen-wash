"""Database engine/session management.

Business code only depends on SQLAlchemy ORM sessions (portable across SQLite
and PostgreSQL). SQLite-specific tuning is isolated in ``_configure_sqlite``.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from starlette.requests import Request
from sqlalchemy import DateTime, MetaData, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC datetimes on every backend.

    SQLite has no timezone support, so values are stored naive-UTC and re-tagged
    on load. PostgreSQL gets ``timestamptz``.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):  # noqa: ANN001
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetimes are not allowed; use utcnow()")
        value = value.astimezone(timezone.utc)
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value: datetime | None, dialect):  # noqa: ANN001
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def _configure_sqlite(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn, _record):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=10000")
        cur.close()

    # Write sessions use BEGIN IMMEDIATE so writers serialise cleanly (bill numbers, dedup
    # checks) instead of failing late with "database is locked". Read-only sessions use
    # BEGIN DEFERRED: in WAL mode they never take the write lock and never wait for writers.
    @event.listens_for(engine, "begin")
    def _begin(conn):  # noqa: ANN001
        mode = conn.get_execution_options().get("sqlite_begin", "IMMEDIATE")
        conn.exec_driver_sql("BEGIN DEFERRED" if mode == "DEFERRED" else "BEGIN IMMEDIATE")


def build_engine(url: str | None = None, **extra) -> Engine:
    settings = get_settings()
    url = url or settings.resolved_database_url
    # In production SQL errors are logged without bound parameters (they can hold phone numbers).
    kwargs: dict = {"future": True, "pool_pre_ping": True, "hide_parameters": settings.is_production, **extra}
    if url.startswith("sqlite"):
        if ":memory:" not in url and url.startswith("sqlite:///"):
            Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        eng = create_engine(url, **kwargs)
        _configure_sqlite_isolation(eng)
        _configure_sqlite(eng)
        return eng
    return create_engine(url, **kwargs)


def _configure_sqlite_isolation(engine: Engine) -> None:
    # pysqlite's own transaction handling must be disabled for BEGIN IMMEDIATE.
    @event.listens_for(engine, "connect")
    def _disable_pysqlite_tx(dbapi_conn, _record):  # noqa: ANN001
        dbapi_conn.isolation_level = None


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_read_session_factory: sessionmaker[Session] | None = None


@event.listens_for(Session, "before_flush")
def _refuse_writes_in_read_sessions(session: Session, _ctx, _instances) -> None:  # noqa: ANN001
    if session.info.get("read_only") and (session.new or session.dirty or session.deleted):
        raise RuntimeError("Write attempted in a read-only (GET) request session; use the WriteDB dependency")


def init_engine(url: str | None = None) -> Engine:
    global _engine, _session_factory, _read_session_factory
    _engine = build_engine(url)
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False, autoflush=False)
    _read_session_factory = sessionmaker(
        bind=_engine.execution_options(sqlite_begin="DEFERRED"), expire_on_commit=False, autoflush=False, info={"read_only": True}
    )
    return _engine


def dispose_engine() -> None:
    """Close pooled connections (application shutdown; releases the SQLite file on Windows)."""
    global _engine, _session_factory, _read_session_factory
    if _engine is not None:
        _engine.dispose()
    _engine, _session_factory, _read_session_factory = None, None, None


def get_engine() -> Engine:
    if _engine is None:
        init_engine()
    assert _engine is not None
    return _engine


def session_factory() -> sessionmaker[Session]:
    if _session_factory is None:
        init_engine()
    assert _session_factory is not None
    return _session_factory


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope for background work (jobs, scheduler)."""
    session = session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def read_session_factory() -> sessionmaker[Session]:
    """Sessions for read-only work: no write lock, cannot flush changes."""
    if _read_session_factory is None:
        init_engine()
    assert _read_session_factory is not None
    return _read_session_factory


_READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_db(request: Request) -> Iterator[Session]:
    """FastAPI dependency: one session per request. GET/HEAD requests get a read-only session
    (never blocks on, or blocks, writers); other methods get a write session committed by the route."""
    factory = read_session_factory() if request.method in _READ_METHODS else session_factory()
    session = factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_write_db() -> Iterator[Session]:
    """FastAPI dependency for the few GET routes that must write (e.g. audited exports)."""
    session = session_factory()()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
