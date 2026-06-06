"""
db/models.py
------------
SQLAlchemy ORM models for UltraBot persistence.
SINGLE source of truth for table schemas.
7 tables: trades, signals, sessions, equity_curve, state_snapshots, audit_log, schema_version
"""
from __future__ import annotations
from datetime import datetime
from sqlalchemy import (
    Column, Integer, Float, String, Boolean,
    DateTime, Text, Index
)
from sqlalchemy.orm import declarative_base

Base = declarative_base()


# ──────────────────────────────────────────────
# SCHEMA VERSION — tracks migration version
# ──────────────────────────────────────────────
class SchemaVersion(Base):
    """Tracks which schema version is applied."""
    __tablename__ = "schema_version"

    version     = Column(Integer, primary_key=True)
    applied_at  = Column(String(30), default=lambda: datetime.now().isoformat())


# ──────────────────────────────────────────────
# TRADES — completed trade journal
# ──────────────────────────────────────────────
class TradeRecord(Base):
    """One closed trade with full details."""
    __tablename__ = "trades"

    id              = Column(Integer, primary_key=True, autoincrement=True)
    session_id      = Column(String(60), index=True)
    symbol          = Column(String(20), index=True)
    direction       = Column(String(10))                     # LONG | SHORT
    instrument      = Column(String(10), default="EQ")       # EQ | FUT | OPT
    strategy_tag    = Column(String(50), default="")
    entry_price     = Column(Float)
    exit_price      = Column(Float)
    quantity        = Column(Float)
    pnl             = Column(Float)
    pnl_pct         = Column(Float, default=0.0)
    stop_loss       = Column(Float, default=0.0)
    target          = Column(Float, default=0.0)
    exit_reason     = Column(String(30), default="")         # SL_HIT | TARGET_HIT | EOD_CLOSE | MANUAL_EXIT
    hold_duration_secs = Column(Float, default=0.0)
    mode            = Column(String(20), default="paper")     # paper | live | demo
    entry_time      = Column(Float, default=0.0)             # epoch seconds
    exit_time       = Column(Float, default=0.0)             # epoch seconds
    created_at      = Column(String(30), default=lambda: datetime.now().isoformat())

    def __repr__(self) -> str:
        return f"<Trade {self.symbol} {self.direction} pnl=₹{self.pnl:+,.2f}>"


# ──────────────────────────────────────────────
# SIGNALS — all Kronos signals (blocked + executed)
# ──────────────────────────────────────────────
class SignalRecord(Base):
    """Every signal generated — passed or blocked by risk engine."""
    __tablename__ = "signals"

    id                  = Column(Integer, primary_key=True, autoincrement=True)
    session_id          = Column(String(60), index=True)
    symbol              = Column(String(20), index=True)
    direction           = Column(String(10))
    instrument          = Column(String(10), default="EQ")
    entry               = Column(Float)
    stop_loss           = Column(Float)
    target              = Column(Float)
    confidence          = Column(Float)
    pattern             = Column(String(50), default="")
    strategy_tag        = Column(String(50), default="")
    regime              = Column(String(20), default="")
    rationale           = Column(Text, default="")
    risk_passed         = Column(Boolean, default=False)
    gate_failed         = Column(String(30), default="")
    risk_reason         = Column(Text, default="")
    adjusted_size       = Column(Float, default=0.0)
    adjusted_confidence = Column(Float, default=0.0)
    executed            = Column(Boolean, default=False, index=True)
    mode                = Column(String(20), default="paper")
    created_at          = Column(String(30), default=lambda: datetime.now().isoformat())

    def __repr__(self) -> str:
        status = "EXEC" if self.executed else f"BLOCK[{self.gate_failed}]"
        return f"<Signal {self.symbol} {self.direction} {status}>"


# ──────────────────────────────────────────────
# SESSIONS — daily session summaries
# ──────────────────────────────────────────────
class SessionRecord(Base):
    """One trading session (one market day)."""
    __tablename__ = "sessions"

    id                  = Column(Integer, primary_key=True, autoincrement=True)
    session_id          = Column(String(60), unique=True, index=True)
    date                = Column(String(20), index=True)
    mode                = Column(String(20), index=True)
    starting_capital    = Column(Float)
    ending_capital      = Column(Float, default=0.0)
    daily_pnl           = Column(Float, default=0.0)
    daily_pnl_pct       = Column(Float, default=0.0)
    total_trades        = Column(Integer, default=0)
    wins                = Column(Integer, default=0)
    losses              = Column(Integer, default=0)
    win_rate            = Column(Float, default=0.0)
    max_drawdown_pct    = Column(Float, default=0.0)
    peak_capital        = Column(Float, default=0.0)
    best_trade          = Column(Float, default=0.0)
    worst_trade         = Column(Float, default=0.0)
    risk_blocks         = Column(Integer, default=0)
    kronos_signals      = Column(Integer, default=0)
    notes               = Column(Text, default="")
    created_at          = Column(String(30), default=lambda: datetime.now().isoformat())

    def __repr__(self) -> str:
        return f"<Session {self.date} pnl=₹{self.daily_pnl:+,.2f} wr={self.win_rate}%>"


# ──────────────────────────────────────────────
# EQUITY CURVE — timestamped capital snapshots
# ──────────────────────────────────────────────
class EquityPoint(Base):
    """One equity curve data point for charting."""
    __tablename__ = "equity_curve"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    session_id  = Column(String(60), index=True)
    timestamp   = Column(Float, index=True)       # epoch seconds
    capital     = Column(Float)
    event       = Column(String(20), default="")  # OPEN | CLOSE | EOD | PERIODIC
    created_at  = Column(String(30), default=lambda: datetime.now().isoformat())


# ──────────────────────────────────────────────
# STATE SNAPSHOTS — full state for crash recovery
# ──────────────────────────────────────────────
class StateSnapshot(Base):
    """Full BotState snapshot for crash recovery."""
    __tablename__ = "state_snapshots"

    id              = Column(Integer, primary_key=True, autoincrement=True)
    timestamp       = Column(Float, index=True)
    capital         = Column(Float)
    starting_capital = Column(Float)
    peak_capital    = Column(Float)
    daily_pnl       = Column(Float, default=0.0)
    daily_pnl_pct   = Column(Float, default=0.0)
    trades_today    = Column(Integer, default=0)
    wins_today      = Column(Integer, default=0)
    losses_today    = Column(Integer, default=0)
    win_streak      = Column(Integer, default=0)
    loss_streak     = Column(Integer, default=0)
    is_halted       = Column(Boolean, default=False)
    halt_reason     = Column(String(200), default="")
    vix             = Column(Float, default=0.0)
    market_regime   = Column(String(20), default="")
    warmup_complete  = Column(Boolean, default=False)
    broker_mode     = Column(String(20), default="paper")
    positions_json  = Column(Text, default="{}")
    created_at      = Column(String(30), default=lambda: datetime.now().isoformat())


# ──────────────────────────────────────────────
# AUDIT LOG — halt, resume, error, config events
# ──────────────────────────────────────────────
class AuditRecord(Base):
    """Audit trail: halts, errors, config changes, engine events."""
    __tablename__ = "audit_log"

    id          = Column(Integer, primary_key=True, autoincrement=True)
    timestamp   = Column(Float)
    event_type  = Column(String(50), index=True)   # HALT | RESUME | ERROR | ENGINE_START | etc.
    details     = Column(Text, default="")
    severity    = Column(String(10), index=True)    # INFO | WARNING | CRITICAL
    created_at  = Column(String(30), default=lambda: datetime.now().isoformat())

    def __repr__(self) -> str:
        return f"<Audit {self.event_type}: {self.details[:50]}>"


# ──────────────────────────────────────────────
# COMPOSITE INDEXES
# ──────────────────────────────────────────────
Index("ix_trades_session_symbol", TradeRecord.session_id, TradeRecord.symbol)
Index("ix_signals_session_symbol", SignalRecord.session_id, SignalRecord.symbol)
Index("ix_equity_session_ts", EquityPoint.session_id, EquityPoint.timestamp)