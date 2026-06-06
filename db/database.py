"""
db/database.py
--------------
SQLite setup for UltraBot.
Single source of truth for DB initialization.
SQLAlchemy creates all tables. Repository reads/writes with raw SQL.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker, Session

from db.models import Base, SchemaVersion

logger = logging.getLogger(__name__)

DB_PATH = Path("data/ultrabot.db")
CURRENT_SCHEMA_VERSION = 2

_engine = None
_SessionLocal = None


def get_engine():
    """Return SQLAlchemy engine. Creates DB file if not exists."""
    global _engine
    if _engine is None:
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        db_url = f"sqlite:///{DB_PATH}"
        _engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            echo=False,
        )
        # Enable WAL mode for better concurrent reads
        @event.listens_for(_engine, "connect")
        def set_pragma(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA journal_mode=WAL")
            dbapi_conn.execute("PRAGMA synchronous=NORMAL")
            dbapi_conn.execute("PRAGMA foreign_keys=ON")

        logger.info(f"Database engine ready: {DB_PATH.resolve()}")
    return _engine


def get_session() -> Session:
    """Return a new DB session. Caller must close it."""
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(), autocommit=False, autoflush=False
        )
    return _SessionLocal()


def _get_current_version() -> int:
    """Get schema version from DB. Returns 0 if not initialized."""
    try:
        with get_session() as session:
            result = session.execute(
                text("SELECT MAX(version) FROM schema_version")
            ).scalar()
            return int(result) if result else 0
    except Exception:
        return 0


def _needs_migration() -> bool:
    """Check if existing tables are missing required columns."""
    engine = get_engine()
    try:
        inspector = inspect(engine)

        # Check trades table has 'mode' column
        if inspector.has_table("trades"):
            columns = [col["name"] for col in inspector.get_columns("trades")]
            if "mode" not in columns:
                return True

        # Check signals table has 'mode' column
        if inspector.has_table("signals"):
            columns = [col["name"] for col in inspector.get_columns("signals")]
            if "mode" not in columns:
                return True

        return False
    except Exception:
        return False


def create_tables() -> None:
    """
    Create all tables if they don't exist. Handles migration.
    Safe to call multiple times. Single init point for entire app.
    """
    current_version = _get_current_version()
    needs_migrate = _needs_migration()

    if needs_migrate or (0 < current_version < CURRENT_SCHEMA_VERSION):
        logger.warning(
            f"Schema migration needed (version={current_version}, "
            f"needed={CURRENT_SCHEMA_VERSION}). Dropping old tables..."
        )
        # Drop all known tables for clean rebuild
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("DROP TABLE IF EXISTS trades"))
            conn.execute(text("DROP TABLE IF EXISTS signals"))
            conn.execute(text("DROP TABLE IF EXISTS sessions"))
            conn.execute(text("DROP TABLE IF EXISTS equity_curve"))
            conn.execute(text("DROP TABLE IF EXISTS state_snapshots"))
            conn.execute(text("DROP TABLE IF EXISTS audit_log"))
            conn.execute(text("DROP TABLE IF EXISTS errors"))
            conn.execute(text("DROP TABLE IF EXISTS schema_version"))
            conn.commit()
        logger.info("Old tables dropped for migration")

    # Create all tables (IF NOT EXISTS is implicit in SQLAlchemy)
    Base.metadata.create_all(get_engine())

    # Record schema version
    with get_session() as session:
        existing = session.execute(
            text("SELECT COUNT(*) FROM schema_version WHERE version = :v"),
            {"v": CURRENT_SCHEMA_VERSION}
        ).scalar()

        if existing == 0:
            session.execute(
                text("INSERT INTO schema_version (version) VALUES (:v)"),
                {"v": CURRENT_SCHEMA_VERSION}
            )
            session.commit()

    logger.info(f"All DB tables created/verified (schema v{CURRENT_SCHEMA_VERSION})")


def get_db_path() -> str:
    """Return the DB file path as string."""
    return str(DB_PATH)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_tables()
    print(f"DB created at: {DB_PATH.resolve()}")
    print("db/database.py — PASS ✅")