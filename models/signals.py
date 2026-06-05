"""
models/signals.py
-----------------
All dataclasses used across UltraBot.
Every module imports from here. Never use raw dicts for signals or results.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class KronosSignal:
    """Output from Kronos brain + strategy selector. Single unit of work."""
    symbol: str
    direction: str               # "LONG" | "SHORT"
    instrument: str              # "EQ" | "CE" | "PE"
    entry: float
    stop_loss: float
    target: float
    confidence: float            # 0.0 to 1.0 — feeds Gate 6
    pattern: str                 # "bull_flag" | "ORB" | "mean_revert" etc
    strategy_tag: str
    regime: str                  # "trending" | "ranging" | "volatile"
    rationale: str
    timestamp: datetime = field(default_factory=datetime.now)
    strike: Optional[int] = None        # options only
    expiry: Optional[str] = None        # options only

    def risk_reward(self) -> float:
        """Return reward/risk ratio."""
        risk = abs(self.entry - self.stop_loss)
        reward = abs(self.target - self.entry)
        return round(reward / risk, 2) if risk > 0 else 0.0

    def is_valid(self) -> bool:
        """Sanity check before risk engine."""
        return (
            self.direction in ("LONG", "SHORT")
            and self.instrument in ("EQ", "CE", "PE")
            and 0.0 <= self.confidence <= 1.0
            and self.entry > 0
            and self.stop_loss > 0
            and self.target > 0
        )


@dataclass
class RiskResult:
    """Output from risk_engine.validate(). Never raises — always returns."""
    passed: bool
    gate_failed: str             # empty string if passed
    reason: str
    adjusted_size: float         # Kelly-adjusted position size
    adjusted_confidence: float   # confidence after VIX penalty

    def __str__(self) -> str:
        if self.passed:
            return f"PASS | size={self.adjusted_size} | conf={self.adjusted_confidence:.2f}"
        return f"BLOCK [{self.gate_failed}] | {self.reason}"


@dataclass
class TradeSignal:
    """Signal + risk result combined. Sent to broker after validation."""
    signal: KronosSignal
    risk: RiskResult
    quantity: int
    order_type: str              # "MARKET" | "LIMIT"
    broker_mode: str             # "paper" | "live" | "dual" | "angel_paper"
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class Position:
    """One open position."""
    symbol: str
    direction: str               # "LONG" | "SHORT"
    instrument: str              # "EQ" | "CE" | "PE"
    entry_price: float
    quantity: int
    stop_loss: float
    target: float
    strategy_tag: str
    entry_time: datetime = field(default_factory=datetime.now)
    current_price: float = 0.0

    def unrealised_pnl(self) -> float:
        """Current unrealised PnL in rupees."""
        if self.direction == "LONG":
            return (self.current_price - self.entry_price) * self.quantity
        return (self.entry_price - self.current_price) * self.quantity

    def is_stopped_out(self) -> bool:
        """True if current price hit stop loss."""
        if self.direction == "LONG":
            return self.current_price <= self.stop_loss
        return self.current_price >= self.stop_loss

    def is_target_hit(self) -> bool:
        """True if current price hit target."""
        if self.direction == "LONG":
            return self.current_price >= self.target
        return self.current_price <= self.target


@dataclass
class BotState:
    """
    Global state. Single source of truth.
    Passed to risk engine on every call. Never mutated directly outside state.py.
    """
    capital: float
    starting_capital: float
    peak_capital: float
    positions: dict = field(default_factory=dict)   # symbol -> Position
    daily_pnl: float = 0.0
    daily_pnl_pct: float = 0.0
    loss_streak: int = 0
    win_streak: int = 0
    trades_today: int = 0
    wins_today: int = 0
    losses_today: int = 0
    vix: float = 0.0
    market_regime: str = "unknown"
    is_halted: bool = False
    halt_reason: str = ""
    warmup_complete: bool = False
    broker_mode: str = "paper"

    def drawdown_pct(self) -> float:
        """Drawdown from peak as percentage."""
        if self.peak_capital == 0:
            return 0.0
        return round((self.capital - self.peak_capital) / self.peak_capital * 100, 2)

    def position_count(self) -> int:
        """Number of open positions."""
        return len(self.positions)

    def daily_loss_pct(self) -> float:
        """Today's PnL as percentage of starting capital."""
        if self.starting_capital == 0:
            return 0.0
        return round(self.daily_pnl / self.starting_capital * 100, 2)

    def win_rate(self) -> float:
        """Win rate percentage for today."""
        if self.trades_today == 0:
            return 0.0
        return round(self.wins_today / self.trades_today * 100, 1)