"""
db/repository.py
----------------
TradeRepository — single interface for all database operations.
SQLite-backed persistence. Thread-safe. Zero setup.

IMPORTANT: Does NOT create tables. That's handled by db/database.py
           which runs first via main.py. This class just reads/writes.

Design rules:
- NEVER raise exceptions — log and return -1 / empty list / None
- NEVER block the engine — all writes are synchronous but fast
- NEVER create tables — db/database.py owns that
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from models.signals import BotState, KronosSignal, Position, RiskResult

logger = logging.getLogger(__name__)


class TradeRepository:
    """
    Thread-safe repository for all UltraBot persistence.
    One instance per trading session. Engine owns this.
    Assumes tables already exist (created by db/database.py).
    """

    def __init__(self, db_path: str = "data/ultrabot.db") -> None:
        self._db_path = db_path
        self._lock = threading.Lock()

        # Ensure directory exists
        db_dir = os.path.dirname(db_path)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)

        # Connect — tables should already exist from db/database.py
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row  # dict-like access
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")

        # Verify tables exist (safety check)
        self._verify_tables()

        logger.info(f"TradeRepository initialised | path={db_path}")

    def _verify_tables(self) -> None:
        """Verify required tables exist. Warn if not."""
        try:
            cursor = self._conn.cursor()
            cursor.execute(
                "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
            )
            tables = {row[0] for row in cursor.fetchall()}
            required = {"trades", "signals", "sessions", "equity_curve",
                        "state_snapshots", "audit_log"}
            missing = required - tables
            if missing:
                logger.warning(
                    f"Missing DB tables: {missing}. "
                    f"Run db/database.py:create_tables() first or restart the app."
                )
                # Attempt to create missing tables via raw SQL as fallback
                self._create_missing_tables(missing)
        except Exception as e:
            logger.error(f"Table verification error: {e}", exc_info=True)

    def _create_missing_tables(self, missing: set) -> None:
        """Fallback: create missing tables with raw SQL if ORM didn't run."""
        cursor = self._conn.cursor()

        if "trades" in missing:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS trades (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT, symbol TEXT, direction TEXT,
                    instrument TEXT DEFAULT 'EQ', strategy_tag TEXT DEFAULT '',
                    entry_price REAL, exit_price REAL, quantity REAL,
                    pnl REAL, pnl_pct REAL DEFAULT 0.0,
                    stop_loss REAL DEFAULT 0.0, target REAL DEFAULT 0.0,
                    exit_reason TEXT DEFAULT '', hold_duration_secs REAL DEFAULT 0.0,
                    mode TEXT DEFAULT 'paper',
                    entry_time REAL DEFAULT 0.0, exit_time REAL DEFAULT 0.0,
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)

        if "signals" in missing:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT, symbol TEXT, direction TEXT,
                    instrument TEXT DEFAULT 'EQ',
                    entry REAL, stop_loss REAL, target REAL, confidence REAL,
                    pattern TEXT DEFAULT '', strategy_tag TEXT DEFAULT '',
                    regime TEXT DEFAULT '', rationale TEXT DEFAULT '',
                    risk_passed INTEGER DEFAULT 0, gate_failed TEXT DEFAULT '',
                    risk_reason TEXT DEFAULT '',
                    adjusted_size REAL DEFAULT 0.0, adjusted_confidence REAL DEFAULT 0.0,
                    executed INTEGER DEFAULT 0, mode TEXT DEFAULT 'paper',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)

        if "sessions" in missing:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT UNIQUE, date TEXT, mode TEXT DEFAULT 'paper',
                    starting_capital REAL, ending_capital REAL DEFAULT 0.0,
                    daily_pnl REAL DEFAULT 0.0, daily_pnl_pct REAL DEFAULT 0.0,
                    total_trades INTEGER DEFAULT 0, wins INTEGER DEFAULT 0,
                    losses INTEGER DEFAULT 0, win_rate REAL DEFAULT 0.0,
                    max_drawdown_pct REAL DEFAULT 0.0, peak_capital REAL DEFAULT 0.0,
                    best_trade REAL DEFAULT 0.0, worst_trade REAL DEFAULT 0.0,
                    risk_blocks INTEGER DEFAULT 0, kronos_signals INTEGER DEFAULT 0,
                    notes TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)

        if "equity_curve" in missing:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS equity_curve (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT, timestamp REAL, capital REAL,
                    event TEXT DEFAULT '',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)

        if "state_snapshots" in missing:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS state_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL, capital REAL, starting_capital REAL,
                    peak_capital REAL, daily_pnl REAL DEFAULT 0.0,
                    daily_pnl_pct REAL DEFAULT 0.0,
                    trades_today INTEGER DEFAULT 0, wins_today INTEGER DEFAULT 0,
                    losses_today INTEGER DEFAULT 0, win_streak INTEGER DEFAULT 0,
                    loss_streak INTEGER DEFAULT 0, is_halted INTEGER DEFAULT 0,
                    halt_reason TEXT DEFAULT '', vix REAL DEFAULT 0.0,
                    market_regime TEXT DEFAULT '', warmup_complete INTEGER DEFAULT 0,
                    broker_mode TEXT DEFAULT 'paper', positions_json TEXT DEFAULT '{}',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)

        if "audit_log" in missing:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL, event_type TEXT, details TEXT DEFAULT '',
                    severity TEXT DEFAULT 'INFO',
                    created_at TEXT DEFAULT (datetime('now'))
                )
            """)

        if "schema_version" in missing:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
            """)

        self._conn.commit()
        logger.info(f"Fallback: created missing tables: {missing}")

    # ──────────────────────────────────────────
    # WRITE — trades
    # ──────────────────────────────────────────

    def save_trade(
        self,
        position: Position,
        exit_price: float,
        pnl: float,
        session_id: str,
        mode: str,
        exit_reason: str = "",
    ) -> int:
        """Record a completed trade. Returns row id, or -1 on error."""
        try:
            cost = position.entry_price * position.quantity
            pnl_pct = (pnl / cost * 100) if cost > 0 else 0.0
            exit_time = time.time()
            hold_secs = exit_time - position.timestamp if position.timestamp > 0 else 0.0

            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO trades
                        (session_id, symbol, direction, instrument, strategy_tag,
                         entry_price, exit_price, quantity, pnl, pnl_pct,
                         stop_loss, target, exit_reason, hold_duration_secs,
                         mode, entry_time, exit_time)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id, position.symbol, position.direction,
                        position.instrument, position.strategy_tag,
                        position.entry_price, exit_price, position.quantity,
                        round(pnl, 2), round(pnl_pct, 2),
                        position.stop_loss, position.target, exit_reason,
                        round(hold_secs, 1), mode,
                        position.timestamp, exit_time,
                    ),
                )
                self._conn.commit()
                row_id = cursor.lastrowid

            logger.debug(
                f"Trade saved | id={row_id} | {position.symbol} "
                f"pnl=₹{pnl:+,.2f} ({pnl_pct:+.2f}%) | reason={exit_reason or 'N/A'}"
            )
            return row_id

        except Exception as e:
            logger.error(f"save_trade error: {e}", exc_info=True)
            return -1

    # ──────────────────────────────────────────
    # WRITE — signals
    # ──────────────────────────────────────────

    def save_signal(
        self,
        signal: KronosSignal,
        result: RiskResult,
        executed: bool,
        session_id: str = "",
        mode: str = "paper",
    ) -> int:
        """Record a Kronos signal and its risk verdict. Returns row id, or -1."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO signals
                        (session_id, symbol, direction, instrument,
                         entry, stop_loss, target, confidence,
                         pattern, strategy_tag, regime, rationale,
                         risk_passed, gate_failed, risk_reason,
                         adjusted_size, adjusted_confidence,
                         executed, mode)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id, signal.symbol, signal.direction,
                        signal.instrument, signal.entry, signal.stop_loss,
                        signal.target, signal.confidence, signal.pattern,
                        signal.strategy_tag, signal.regime, signal.rationale,
                        int(result.passed), result.gate_failed, result.reason,
                        result.adjusted_size, result.adjusted_confidence,
                        int(executed), mode,
                    ),
                )
                self._conn.commit()
                row_id = cursor.lastrowid

            logger.debug(
                f"Signal saved | id={row_id} | {signal.symbol} "
                f"passed={result.passed} executed={executed}"
            )
            return row_id

        except Exception as e:
            logger.error(f"save_signal error: {e}", exc_info=True)
            return -1

    # ──────────────────────────────────────────
    # WRITE — sessions
    # ──────────────────────────────────────────

    def save_session(self, summary: Dict[str, Any], mode: str) -> int:
        """Save or update a daily session summary. Returns row id, or -1."""
        try:
            date_str = summary.get("date", datetime.now().strftime("%Y-%m-%d"))
            session_id = f"{date_str}_{mode}"

            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO sessions
                        (session_id, date, mode,
                         starting_capital, ending_capital,
                         daily_pnl, daily_pnl_pct,
                         total_trades, wins, losses, win_rate,
                         max_drawdown_pct, peak_capital,
                         best_trade, worst_trade,
                         risk_blocks, kronos_signals, notes)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id, date_str, mode,
                        summary.get("starting_capital", 0),
                        summary.get("final_capital", 0),
                        summary.get("daily_pnl", 0),
                        summary.get("daily_pnl_pct", 0),
                        summary.get("trades", 0),
                        summary.get("wins", 0),
                        summary.get("losses", 0),
                        summary.get("win_rate", 0),
                        summary.get("max_drawdown_pct", 0),
                        summary.get("peak_capital", 0),
                        summary.get("best_trade", 0),
                        summary.get("worst_trade", 0),
                        summary.get("risk_blocks", 0),
                        summary.get("kronos_signals", 0),
                        summary.get("notes", ""),
                    ),
                )
                self._conn.commit()
                row_id = cursor.lastrowid

            logger.info(f"Session saved | id={row_id} | {session_id}")
            return row_id

        except Exception as e:
            logger.error(f"save_session error: {e}", exc_info=True)
            return -1

    # ──────────────────────────────────────────
    # WRITE — equity curve
    # ──────────────────────────────────────────

    def save_equity_point(self, session_id: str, capital: float, event: str = "") -> int:
        """Record an equity curve data point. Returns row id, or -1."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(
                    "INSERT INTO equity_curve (session_id, timestamp, capital, event) VALUES (?, ?, ?, ?)",
                    (session_id, time.time(), round(capital, 2), event),
                )
                self._conn.commit()
                return cursor.lastrowid
        except Exception as e:
            logger.error(f"save_equity_point error: {e}", exc_info=True)
            return -1

    # ──────────────────────────────────────────
    # WRITE — state snapshots (crash recovery)
    # ──────────────────────────────────────────

    def save_state_snapshot(self, state: BotState) -> int:
        """Save full BotState for crash recovery. Returns row id, or -1."""
        try:
            positions_json = json.dumps(
                {
                    sym: {
                        "symbol": p.symbol, "direction": p.direction,
                        "instrument": p.instrument, "entry_price": p.entry_price,
                        "quantity": p.quantity, "stop_loss": p.stop_loss,
                        "target": p.target, "strategy_tag": p.strategy_tag,
                        "current_price": p.current_price, "timestamp": p.timestamp,
                    }
                    for sym, p in state.positions.items()
                }
            )

            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(
                    """
                    INSERT INTO state_snapshots
                        (timestamp, capital, starting_capital, peak_capital,
                         daily_pnl, daily_pnl_pct,
                         trades_today, wins_today, losses_today,
                         win_streak, loss_streak,
                         is_halted, halt_reason,
                         vix, market_regime, warmup_complete, broker_mode,
                         positions_json)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        time.time(), state.capital, state.starting_capital,
                        state.peak_capital, state.daily_pnl, state.daily_pnl_pct,
                        state.trades_today, state.wins_today, state.losses_today,
                        state.win_streak, state.loss_streak,
                        int(state.is_halted), state.halt_reason,
                        state.vix, state.market_regime,
                        int(state.warmup_complete), state.broker_mode,
                        positions_json,
                    ),
                )
                self._conn.commit()
                row_id = cursor.lastrowid

            logger.debug(f"State snapshot saved | id={row_id} | capital=₹{state.capital:,.0f}")
            return row_id

        except Exception as e:
            logger.error(f"save_state_snapshot error: {e}", exc_info=True)
            return -1

    # ──────────────────────────────────────────
    # WRITE — audit log
    # ──────────────────────────────────────────

    def save_audit(self, event_type: str, details: str = "", severity: str = "INFO") -> int:
        """Record an audit event. Returns row id, or -1."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(
                    "INSERT INTO audit_log (timestamp, event_type, details, severity) VALUES (?, ?, ?, ?)",
                    (time.time(), event_type, details, severity),
                )
                self._conn.commit()
                return cursor.lastrowid
        except Exception as e:
            logger.error(f"save_audit error: {e}", exc_info=True)
            return -1

    # ──────────────────────────────────────────
    # READ — trades
    # ──────────────────────────────────────────

    def get_trades(
        self,
        session_id: Optional[str] = None,
        symbol: Optional[str] = None,
        mode: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Query completed trades with optional filters."""
        try:
            with self._lock:
                query = "SELECT * FROM trades WHERE 1=1"
                params: list = []
                if session_id:
                    query += " AND session_id = ?"
                    params.append(session_id)
                if symbol:
                    query += " AND symbol = ?"
                    params.append(symbol)
                if mode:
                    query += " AND mode = ?"
                    params.append(mode)
                query += " ORDER BY id DESC LIMIT ?"
                params.append(limit)

                cursor = self._conn.cursor()
                cursor.execute(query, params)
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"get_trades error: {e}", exc_info=True)
            return []

    def get_trade_by_id(self, trade_id: int) -> Optional[Dict[str, Any]]:
        """Get a single trade by its row id."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute("SELECT * FROM trades WHERE id = ?", (trade_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"get_trade_by_id error: {e}", exc_info=True)
            return None

    # ──────────────────────────────────────────
    # READ — signals
    # ──────────────────────────────────────────

    def get_signals(
        self,
        session_id: Optional[str] = None,
        symbol: Optional[str] = None,
        executed_only: bool = False,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Query Kronos signals with optional filters."""
        try:
            with self._lock:
                query = "SELECT * FROM signals WHERE 1=1"
                params: list = []
                if session_id:
                    query += " AND session_id = ?"
                    params.append(session_id)
                if symbol:
                    query += " AND symbol = ?"
                    params.append(symbol)
                if executed_only:
                    query += " AND executed = 1"
                query += " ORDER BY id DESC LIMIT ?"
                params.append(limit)

                cursor = self._conn.cursor()
                cursor.execute(query, params)
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"get_signals error: {e}", exc_info=True)
            return []

    # ──────────────────────────────────────────
    # READ — sessions
    # ──────────────────────────────────────────

    def get_sessions(self, limit: int = 30) -> List[Dict[str, Any]]:
        """Get recent session summaries, newest first."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute("SELECT * FROM sessions ORDER BY id DESC LIMIT ?", (limit,))
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"get_sessions error: {e}", exc_info=True)
            return []

    def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific session by session_id."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,))
                row = cursor.fetchone()
                return dict(row) if row else None
        except Exception as e:
            logger.error(f"get_session error: {e}", exc_info=True)
            return None

    # ──────────────────────────────────────────
    # READ — equity curve
    # ──────────────────────────────────────────

    def get_equity_curve(self, session_id: Optional[str] = None, limit: int = 2000) -> List[Dict[str, Any]]:
        """Get equity curve points for charting."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                if session_id:
                    cursor.execute(
                        "SELECT timestamp, capital, event FROM equity_curve WHERE session_id = ? ORDER BY timestamp ASC LIMIT ?",
                        (session_id, limit),
                    )
                else:
                    cursor.execute(
                        "SELECT timestamp, capital, event FROM equity_curve ORDER BY timestamp ASC LIMIT ?",
                        (limit,),
                    )
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"get_equity_curve error: {e}", exc_info=True)
            return []

    # ──────────────────────────────────────────
    # READ — state recovery
    # ──────────────────────────────────────────

    def restore_latest_state(self) -> Optional[Dict[str, Any]]:
        """Get the most recent state snapshot for crash recovery."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute("SELECT * FROM state_snapshots ORDER BY id DESC LIMIT 1")
                row = cursor.fetchone()

            if not row:
                return None

            data = dict(row)
            data["positions"] = json.loads(data.get("positions_json", "{}"))
            data["is_halted"] = bool(data.get("is_halted", 0))
            data["warmup_complete"] = bool(data.get("warmup_complete", 0))
            return data

        except Exception as e:
            logger.error(f"restore_latest_state error: {e}", exc_info=True)
            return None

    # ──────────────────────────────────────────
    # READ — audit log
    # ──────────────────────────────────────────

    def get_audit_log(self, event_type: Optional[str] = None, severity: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        """Query audit log with optional filters."""
        try:
            with self._lock:
                query = "SELECT * FROM audit_log WHERE 1=1"
                params: list = []
                if event_type:
                    query += " AND event_type = ?"
                    params.append(event_type)
                if severity:
                    query += " AND severity = ?"
                    params.append(severity)
                query += " ORDER BY id DESC LIMIT ?"
                params.append(limit)

                cursor = self._conn.cursor()
                cursor.execute(query, params)
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"get_audit_log error: {e}", exc_info=True)
            return []

    # ──────────────────────────────────────────
    # READ — aggregate stats
    # ──────────────────────────────────────────

    def get_trade_stats(self, days: int = 30) -> Dict[str, Any]:
        """Aggregate trade statistics over the last N days."""
        try:
            cutoff = datetime.now().timestamp() - (days * 86400)
            with self._lock:
                cursor = self._conn.cursor()
                cursor.execute(
                    """
                    SELECT
                        COUNT(*) as total_trades,
                        SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
                        SUM(CASE WHEN pnl <= 0 THEN 1 ELSE 0 END) as losses,
                        COALESCE(SUM(pnl), 0) as total_pnl,
                        COALESCE(AVG(pnl), 0) as avg_pnl,
                        COALESCE(MAX(pnl), 0) as best_trade,
                        COALESCE(MIN(pnl), 0) as worst_trade,
                        COALESCE(AVG(CASE WHEN pnl > 0 THEN pnl END), 0) as avg_win,
                        COALESCE(AVG(CASE WHEN pnl <= 0 THEN pnl END), 0) as avg_loss
                    FROM trades WHERE exit_time >= ?
                    """,
                    (cutoff,),
                )
                row = cursor.fetchone()

                if not row or row["total_trades"] == 0:
                    return {"total_trades": 0, "wins": 0, "losses": 0,
                            "win_rate": 0.0, "total_pnl": 0.0, "avg_pnl": 0.0,
                            "best_trade": 0.0, "worst_trade": 0.0,
                            "avg_win": 0.0, "avg_loss": 0.0,
                            "profit_factor": 0.0, "days": days}

                total = row["total_trades"]
                wins = row["wins"]
                losses = row["losses"]
                win_rate = round((wins / total) * 100, 1) if total > 0 else 0.0
                gross_profit = abs(row["avg_win"] * wins) if wins > 0 else 0.0
                gross_loss = abs(row["avg_loss"] * losses) if losses > 0 else 1.0
                profit_factor = round(gross_profit / gross_loss, 2) if gross_loss > 0 else 0.0

                cursor.execute(
                    """
                    SELECT strategy_tag, COUNT(*) as count,
                           SUM(CASE WHEN pnl > 0 THEN 1 ELSE 0 END) as wins,
                           COALESCE(SUM(pnl), 0) as total_pnl
                    FROM trades WHERE exit_time >= ?
                    GROUP BY strategy_tag ORDER BY total_pnl DESC
                    """,
                    (cutoff,),
                )
                by_strategy = [dict(r) for r in cursor.fetchall()]

                return {
                    "total_trades": total, "wins": wins, "losses": losses,
                    "win_rate": win_rate,
                    "total_pnl": round(row["total_pnl"], 2),
                    "avg_pnl": round(row["avg_pnl"], 2),
                    "best_trade": round(row["best_trade"], 2),
                    "worst_trade": round(row["worst_trade"], 2),
                    "avg_win": round(row["avg_win"], 2),
                    "avg_loss": round(row["avg_loss"], 2),
                    "profit_factor": profit_factor,
                    "by_strategy": by_strategy, "days": days,
                }
        except Exception as e:
            logger.error(f"get_trade_stats error: {e}", exc_info=True)
            return {"total_trades": 0, "days": days}

    def get_risk_gate_stats(self, session_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Breakdown of which risk gates blocked the most signals."""
        try:
            with self._lock:
                cursor = self._conn.cursor()
                if session_id:
                    cursor.execute(
                        """
                        SELECT gate_failed, COUNT(*) as block_count
                        FROM signals WHERE session_id = ? AND risk_passed = 0
                        GROUP BY gate_failed ORDER BY block_count DESC
                        """,
                        (session_id,),
                    )
                else:
                    cursor.execute(
                        """
                        SELECT gate_failed, COUNT(*) as block_count
                        FROM signals WHERE risk_passed = 0
                        GROUP BY gate_failed ORDER BY block_count DESC
                        """,
                    )
                return [dict(row) for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"get_risk_gate_stats error: {e}", exc_info=True)
            return []

    # ──────────────────────────────────────────
    # LIFECYCLE
    # ──────────────────────────────────────────

    def close(self) -> None:
        """Close database connection."""
        try:
            with self._lock:
                self._conn.close()
            logger.info("TradeRepository connection closed")
        except Exception as e:
            logger.error(f"close error: {e}", exc_info=True)

    def get_db_size_mb(self) -> float:
        """Return database file size in MB."""
        try:
            return round(os.path.getsize(self._db_path) / (1024 * 1024), 2)
        except Exception:
            return 0.0

    def table_counts(self) -> Dict[str, int]:
        """Return row counts for all main tables."""
        try:
            counts = {}
            tables = ["trades", "signals", "sessions", "equity_curve", "state_snapshots", "audit_log"]
            with self._lock:
                cursor = self._conn.cursor()
                for table in tables:
                    try:
                        cursor.execute(f"SELECT COUNT(*) FROM {table}")
                        counts[table] = cursor.fetchone()[0]
                    except Exception:
                        counts[table] = 0
            return counts
        except Exception as e:
            logger.error(f"table_counts error: {e}", exc_info=True)
            return {}