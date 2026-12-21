"""Database engine, migrations and sessions."""

from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, create_engine

from . import config

BACKEND_DIR = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    url = config.database_url()
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):  # type: ignore[no-untyped-def]
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    return engine


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", config.database_url())
    return cfg


def migrate() -> None:
    """Bring the database schema up to date (creates the file on first run)."""
    command.upgrade(alembic_config(), "head")


def _restrict_to_owner() -> None:
    """Make the database readable by this user only, creating it if needed."""
    file = get_engine().url.database
    if file and file != ":memory:":
        # Before SQLite opens it: the -wal and -shm files copy these permissions.
        Path(file).touch(mode=0o600)
        Path(file).chmod(0o600)


def init_db() -> None:
    from .seed import ensure_seed_data

    _restrict_to_owner()
    migrate()
    with Session(get_engine()) as session:
        ensure_seed_data(session)


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


def reset_engine() -> None:
    """Forget the cached engine (tests switch databases between cases)."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_engine.cache_clear()
