"""
db/schema.py
------------
SQLite schema definitions and migration logic.
All DDL lives here. Repository calls init_db() on startup.
"""
from __future__ import annotations

import logging
import sqlite3
from typing import List, Tuple

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 2  # Bumped from 1 to force clean rebuild with all columns

# ──────────────────────────────────────────────
# DDL — all table creation SQL
# ──────────────────────────────────────────────

SCHEMA_SQL = """
-- ──────────────────────────────────────────
-- SCHEMA VERSION TRACKER
-- ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ──────────────────────────────────────────
-- TRADES — completed trade journal
-- ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    instrument TEXT NOT NULL DEFAULT 'EQ',
    strategy_tag TEXT NOT NULL DEFAULT '',
    entry_price REAL NOT NULL,
    exit_price REAL NOT NULL,
    quantity REAL NOT NULL,
    pnl REAL NOT NULL,
    pnl_pct REAL NOT NULL DEFAULT 0.0,
    stop_loss REAL NOT NULL DEFAULT 0.0,
    target REAL NOT NULL DEFAULT 0.0,
    exit_reason TEXT NOT NULL DEFAULT '',
    hold_duration_secs REAL NOT NULL DEFAULT 0.0,
    mode TEXT NOT NULL DEFAULT 'paper',
    entry_time REAL NOT NULL DEFAULT 0.0,
    exit_time REAL NOT NULL DEFAULT 0.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ──────────────────────────────────────────
-- SIGNALS — all Kronos signals (blocked + executed)
-- ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    instrument TEXT NOT NULL DEFAULT 'EQ',
    entry REAL NOT NULL,
    stop_loss REAL NOT NULL,
    target REAL NOT NULL,
    confidence REAL NOT NULL,
    pattern TEXT NOT NULL DEFAULT '',
    strategy_tag TEXT NOT NULL DEFAULT '',
    regime TEXT NOT NULL DEFAULT '',
    rationale TEXT NOT NULL DEFAULT '',
    risk_passed INTEGER NOT NULL DEFAULT 0,
    gate_failed TEXT NOT NULL DEFAULT '',
    risk_reason TEXT NOT NULL DEFAULT '',
    adjusted_size REAL NOT NULL DEFAULT 0.0,
    adjusted_confidence REAL NOT NULL DEFAULT 0.0,
    executed INTEGER NOT NULL DEFAULT 0,
    mode TEXT NOT NULL DEFAULT 'paper',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ──────────────────────────────────────────
-- SESSIONS — daily session summaries
-- ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL UNIQUE,
    date TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'paper',
    starting_capital REAL NOT NULL,
    ending_capital REAL NOT NULL DEFAULT 0.0,
    daily_pnl REAL NOT NULL DEFAULT 0.0,
    daily_pnl_pct REAL NOT NULL DEFAULT 0.0,
    total_trades INTEGER NOT NULL DEFAULT 0,
    wins INTEGER NOT NULL DEFAULT 0,
    losses INTEGER NOT NULL DEFAULT 0,
    win_rate REAL NOT NULL DEFAULT 0.0,
    max_drawdown_pct REAL NOT NULL DEFAULT 0.0,
    peak_capital REAL NOT NULL DEFAULT 0.0,
    best_trade REAL NOT NULL DEFAULT 0.0,
    worst_trade REAL NOT NULL DEFAULT 0.0,
    risk_blocks INTEGER NOT NULL DEFAULT 0,
    kronos_signals INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ──────────────────────────────────────────
-- EQUITY CURVE — timestamped capital snapshots
-- ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS equity_curve (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    timestamp REAL NOT NULL,
    capital REAL NOT NULL,
    event TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ──────────────────────────────────────────
-- STATE SNAPSHOTS — full state for crash recovery
-- ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS state_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL NOT NULL,
    capital REAL NOT NULL,
    starting_capital REAL NOT NULL,
    peak_capital REAL NOT NULL,
    daily_pnl REAL NOT NULL DEFAULT 0.0,
    daily_pnl_pct REAL NOT NULL DEFAULT 0.0,
    trades_today INTEGER NOT NULL DEFAULT 0,
    wins_today INTEGER NOT NULL DEFAULT 0,
    losses_today INTEGER NOT NULL DEFAULT 0,
    win_streak INTEGER NOT NULL DEFAULT 0,
    loss_streak INTEGER NOT NULL DEFAULT 0,
    is_halted INTEGER NOT NULL DEFAULT 0,
    halt_reason TEXT NOT NULL DEFAULT '',
    vix REAL NOT NULL DEFAULT 0.0,
    market_regime TEXT NOT NULL DEFAULT '',
    warmup_complete INTEGER NOT NULL DEFAULT 0,
    broker_mode TEXT NOT NULL DEFAULT 'paper',
    positions_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ──────────────────────────────────────────
-- AUDIT LOG — halt, resume, error, config events
-- ──────────────────────────────────────────
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp REAL NOT NULL,
    event_type TEXT NOT NULL,
    details TEXT NOT NULL DEFAULT '',
    severity TEXT NOT NULL DEFAULT 'INFO',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

INDEX_SQL = """
-- Trades indexes
CREATE INDEX IF NOT EXISTS idx_trades_session ON trades(session_id);
CREATE INDEX IF NOT EXISTS idx_trades_symbol ON trades(symbol);
CREATE INDEX IF NOT EXISTS idx_trades_mode ON trades(mode);
CREATE INDEX IF NOT EXISTS idx_trades_created ON trades(created_at);

-- Signals indexes
CREATE INDEX IF NOT EXISTS idx_signals_session ON signals(session_id);
CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol);
CREATE INDEX IF NOT EXISTS idx_signals_executed ON signals(executed);

-- Sessions indexes
CREATE INDEX IF NOT EXISTS idx_sessions_date ON sessions(date);
CREATE INDEX IF NOT EXISTS idx_sessions_mode ON sessions(mode);

-- Equity curve indexes
CREATE INDEX IF NOT EXISTS idx_equity_session ON equity_curve(session_id);
CREATE INDEX IF NOT EXISTS idx_equity_timestamp ON equity_curve(timestamp);

-- State snapshots indexes
CREATE INDEX IF NOT EXISTS idx_state_timestamp ON state_snapshots(timestamp);

-- Audit log indexes
CREATE INDEX IF NOT EXISTS idx_audit_type ON audit_log(event_type);
CREATE INDEX IF NOT EXISTS idx_audit_severity ON audit_log(severity);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at);
"""


def init_db(conn: sqlite3.Connection) -> None:
    """
    Create all tables and indexes if they don't exist.
    Handles migration: if schema version is outdated, drops old tables
    for a clean rebuild. Safe to call multiple times.
    """
    cursor = conn.cursor()

    # Check current schema version from DB
    current_version = 0
    try:
        cursor.execute("SELECT MAX(version) FROM schema_version")
        row = cursor.fetchone()
        if row and row[0]:
            current_version = row[0]
    except sqlite3.OperationalError:
        # schema_version table doesn't exist yet — fresh DB
        current_version = 0

    # If schema is outdated, drop all tables for clean migration
    if current_version > 0 and current_version < SCHEMA_VERSION:
        logger.warning(
            f"Schema version {current_version} < {SCHEMA_VERSION}. "
            f"Dropping old tables for clean rebuild."
        )
        cursor.executescript("""
            DROP TABLE IF EXISTS trades;
            DROP TABLE IF EXISTS signals;
            DROP TABLE IF EXISTS sessions;
            DROP TABLE IF EXISTS equity_curve;
            DROP TABLE IF EXISTS state_snapshots;
            DROP TABLE IF EXISTS audit_log;
            DROP TABLE IF EXISTS schema_version;
        """)
        conn.commit()
        logger.info("Old tables dropped. Rebuilding schema...")

    # Create all tables (IF NOT EXISTS handles fresh DB)
    cursor.executescript(SCHEMA_SQL)

    # Create all indexes
    cursor.executescript(INDEX_SQL)

    # Record schema version if not already recorded
    cursor.execute(
        "SELECT COUNT(*) FROM schema_version WHERE version = ?",
        (SCHEMA_VERSION,),
    )
    if cursor.fetchone()[0] == 0:
        cursor.execute(
            "INSERT INTO schema_version (version) VALUES (?)",
            (SCHEMA_VERSION,),
        )

    conn.commit()
    logger.info(f"Database schema initialised (version={SCHEMA_VERSION})")


def get_schema_version(conn: sqlite3.Connection) -> int:
    """Return current schema version from DB. 0 if not initialised."""
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT MAX(version) FROM schema_version")
        row = cursor.fetchone()
        return row[0] if row and row[0] else 0
    except sqlite3.OperationalError:
        return 0


# ──────────────────────────────────────────────
# SELF-TEST
# ──────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    import os
    import tempfile

    # Use a temp file for testing
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)

    try:
        conn = sqlite3.connect(path)
        init_db(conn)

        # Verify all tables exist
        cursor = conn.cursor()
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        )
        tables = [row[0] for row in cursor.fetchall()]
        expected = [
            "audit_log", "equity_curve", "schema_version",
            "sessions", "signals", "state_snapshots", "trades",
        ]
        for t in expected:
            assert t in tables, f"Missing table: {t}"
            print(f"  ✅ Table: {t}")

        # Verify schema version
        version = get_schema_version(conn)
        assert version == SCHEMA_VERSION
        print(f"  ✅ Schema version: {version}")

        # Verify indexes
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%' ORDER BY name"
        )
        indexes = [row[0] for row in cursor.fetchall()]
        print(f"  ✅ Indexes: {len(indexes)}")

        # Verify idempotency — call init_db again
        init_db(conn)
        print("  ✅ Re-init idempotent")

        # Verify migration works (simulate old version)
        cursor.execute("DELETE FROM schema_version")
        cursor.execute("INSERT INTO schema_version (version) VALUES (1)")
        conn.commit()
        print("  ✅ Simulated old schema version 1")

        # Re-run init_db — should drop and rebuild
        init_db(conn)
        version = get_schema_version(conn)
        assert version == SCHEMA_VERSION
        print(f"  ✅ Migration to version {SCHEMA_VERSION} successful")

        conn.close()
        print("\ndb/schema.py — PASS ✅")

    finally:
        os.unlink(path)