"""
core/state.py
-------------
StateManager — thread-safe wrapper around BotState.
Single source of truth for all runtime state.
Engine reads from here. Never mutate BotState directly outside this file.
"""
from __future__ import annotations

import copy
import logging
import threading
from datetime import datetime
from typing import Optional

from models.signals import BotState, Position, KronosSignal

logger = logging.getLogger(__name__)


class StateManager:
    """
    Thread-safe manager for BotState.
    One instance per trading session. Engine owns this.
    All reads/writes go through this class — never touch BotState directly.
    """

    def __init__(self, starting_capital: float, broker_mode: str = "paper") -> None:
        """Initialise fresh state for a new trading session."""
        self._lock = threading.Lock()
        self._state = BotState(
            capital=starting_capital,
            starting_capital=starting_capital,
            peak_capital=starting_capital,
            broker_mode=broker_mode,
        )
        self.equity_curve = []
        logger.info(
            f"StateManager initialised | capital=₹{starting_capital:,.0f} | mode={broker_mode}"
        )

    @classmethod
    def from_saved_state(cls, saved: dict) -> "StateManager":
        """Restore StateManager from a DB snapshot dict."""
        starting_cap = saved.get("starting_capital", 100000.0)
        broker_mode = saved.get("broker_mode", "paper")

        sm = cls(starting_capital=starting_cap, broker_mode=broker_mode)

        with sm._lock:
            s = sm._state
            s.capital = saved.get("capital", starting_cap)
            s.peak_capital = saved.get("peak_capital", starting_cap)
            s.daily_pnl = saved.get("daily_pnl", 0.0)
            s.daily_pnl_pct = saved.get("daily_pnl_pct", 0.0)
            s.trades_today = saved.get("trades_today", 0)
            s.wins_today = saved.get("wins_today", 0)
            s.losses_today = saved.get("losses_today", 0)
            s.win_streak = saved.get("win_streak", 0)
            s.loss_streak = saved.get("loss_streak", 0)
            s.is_halted = saved.get("is_halted", False)
            s.halt_reason = saved.get("halt_reason", "")
            s.vix = saved.get("vix", 0.0)
            s.market_regime = saved.get("market_regime", "unknown")
            s.warmup_complete = saved.get("warmup_complete", False)

            positions_data = saved.get("positions", {})
            for sym, pdata in positions_data.items():
                s.positions[sym] = Position(
                    symbol=pdata.get("symbol", sym),
                    direction=pdata.get("direction", "LONG"),
                    instrument=pdata.get("instrument", "EQ"),
                    entry_price=float(pdata.get("entry_price", 0)),
                    quantity=float(pdata.get("quantity", 0)),
                    stop_loss=float(pdata.get("stop_loss", 0)),
                    target=float(pdata.get("target", 0)),
                    strategy_tag=pdata.get("strategy_tag", ""),
                    current_price=float(pdata.get("current_price", 0)),
                    timestamp=float(pdata.get("timestamp", 0)),
                )

        logger.info(
            f"StateManager RESTORED from snapshot | "
            f"capital=₹{sm._state.capital:,.0f} | "
            f"positions={sm._state.position_count()} | "
            f"halted={sm._state.is_halted}"
        )
        return sm

    def start_new_session(self) -> None:
        """Reset all daily counters for a fresh session."""
        with self._lock:
            self._state.starting_capital = self._state.capital
            self._state.peak_capital = self._state.capital
            self._state.daily_pnl = 0.0
            self._state.daily_pnl_pct = 0.0
            self._state.trades_today = 0
            self._state.wins_today = 0
            self._state.losses_today = 0
            self._state.win_streak = 0
            self._state.loss_streak = 0
            self._state.is_halted = False
            self._state.halt_reason = ""
            self._state.warmup_complete = False

        logger.info(
            f"New session started | starting_capital=₹{self._state.capital:,.0f}"
        )

    def clear_positions_neutral(self) -> float:
        """Close all open positions at their entry price (zero P&L)."""
        total_recovered = 0.0
        with self._lock:
            symbols = list(self._state.positions.keys())
            for symbol in symbols:
                pos = self._state.positions.pop(symbol)
                cost = pos.entry_price * pos.quantity
                self._state.capital += cost
                total_recovered += cost

        if total_recovered > 0:
            logger.info(
                f"Cleared {len(symbols)} stale positions neutrally | "
                f"recovered=₹{total_recovered:,.0f} | "
                f"capital=₹{self._state.capital:,.0f}"
            )
        return total_recovered

    # ------------------------------------------------------------------
    # READ — returns a THREAD-SAFE snapshot
    # ------------------------------------------------------------------

    def snapshot(self) -> BotState:
        """
        Return a thread-safe snapshot of current BotState.
        
        CRITICAL: The positions dict is COPIED so the caller can iterate
        it safely even if another thread modifies the live state.
        Without this copy, concurrent iteration + modification causes
        RuntimeError/KeyError and leaves GUI tables empty.
        """
        with self._lock:
            snap = copy.copy(self._state)
            # Deep-copy the positions dict so GUI iteration is thread-safe
            snap.positions = dict(self._state.positions)
            return snap

    def get_position(self, symbol: str) -> Optional[Position]:
        """Return open position for symbol, or None if not open."""
        with self._lock:
            return self._state.positions.get(symbol)

    def is_halted(self) -> bool:
        with self._lock:
            return self._state.is_halted

    def is_warmup_complete(self) -> bool:
        with self._lock:
            return self._state.warmup_complete

    # ------------------------------------------------------------------
    # WRITE — position lifecycle
    # ------------------------------------------------------------------

    def open_position(self, position: Position) -> None:
        with self._lock:
            cost = position.entry_price * position.quantity
            self._state.positions[position.symbol] = position
            self._state.capital -= cost
            self._state.trades_today += 1
            self.equity_curve.append((datetime.now().timestamp(), self._state.capital))
            logger.info(
                f"Position opened | {position.symbol} {position.direction} "
                f"x{position.quantity} @ ₹{position.entry_price:,.2f} | "
                f"capital remaining=₹{self._state.capital:,.0f}"
            )

    def close_position(self, symbol: str, exit_price: float) -> float:
        with self._lock:
            position = self._state.positions.pop(symbol, None)
            if position is None:
                logger.warning(f"close_position called for {symbol} but no open position found")
                return 0.0

            if position.direction == "LONG":
                pnl = (exit_price - position.entry_price) * position.quantity
            else:
                pnl = (position.entry_price - exit_price) * position.quantity

            cost = position.entry_price * position.quantity
            self._state.capital += cost + pnl
            self._state.daily_pnl += pnl
            self._state.daily_pnl_pct = self._state.daily_loss_pct()

            if self._state.capital > self._state.peak_capital:
                self._state.peak_capital = self._state.capital

            if pnl >= 0:
                self._state.wins_today += 1
                self._state.win_streak += 1
                self._state.loss_streak = 0
            else:
                self._state.losses_today += 1
                self._state.loss_streak += 1
                self._state.win_streak = 0

            logger.info(
                f"Position closed | {symbol} | exit=₹{exit_price:,.2f} | "
                f"pnl=₹{pnl:+,.2f} | daily_pnl=₹{self._state.daily_pnl:+,.2f} | "
                f"streak={'W'+str(self._state.win_streak) if pnl>=0 else 'L'+str(self._state.loss_streak)}"
            )

            self.equity_curve.append((datetime.now().timestamp(), self._state.capital))
            return pnl

    def update_position_price(self, symbol: str, current_price: float) -> None:
        with self._lock:
            if symbol in self._state.positions:
                self._state.positions[symbol].current_price = current_price

    # ------------------------------------------------------------------
    # WRITE — market context
    # ------------------------------------------------------------------

    def update_vix(self, vix: float) -> None:
        with self._lock:
            self._state.vix = vix

    def update_regime(self, regime: str) -> None:
        with self._lock:
            self._state.market_regime = regime

    def set_warmup_complete(self) -> None:
        with self._lock:
            self._state.warmup_complete = True
            logger.info("Warmup complete. Active trading begins.")

    # ------------------------------------------------------------------
    # WRITE — circuit breakers
    # ------------------------------------------------------------------

    def halt(self, reason: str) -> None:
        with self._lock:
            self._state.is_halted = True
            self._state.halt_reason = reason
            logger.warning(f"BOT HALTED: {reason}")

    def resume(self) -> None:
        with self._lock:
            self._state.is_halted = False
            self._state.halt_reason = ""
            logger.info("Bot resumed from halt.")

    # ------------------------------------------------------------------
    # EOD
    # ------------------------------------------------------------------

    def eod_reset(self) -> dict:
        with self._lock:
            summary = {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "daily_pnl": round(self._state.daily_pnl, 2),
                "daily_pnl_pct": round(self._state.daily_pnl_pct, 2),
                "trades": self._state.trades_today,
                "wins": self._state.wins_today,
                "losses": self._state.losses_today,
                "win_rate": self._state.win_rate(),
                "peak_capital": round(self._state.peak_capital, 2),
                "final_capital": round(self._state.capital, 2),
                "max_drawdown_pct": round(self._state.drawdown_pct(), 2),
                "starting_capital": round(self._state.starting_capital, 2),
                "best_trade": 0.0,
                "worst_trade": 0.0,
                "risk_blocks": 0,
                "kronos_signals": 0,
                "notes": "",
            }
            self._state.daily_pnl = 0.0
            self._state.daily_pnl_pct = 0.0
            self._state.loss_streak = 0
            self._state.win_streak = 0
            self._state.trades_today = 0
            self._state.wins_today = 0
            self._state.losses_today = 0
            self._state.positions.clear()
            self._state.is_halted = False
            self._state.halt_reason = ""
            self._state.warmup_complete = False
            self._state.starting_capital = self._state.capital
            self._state.peak_capital = self._state.capital

            logger.info(
                f"EOD Reset | PnL=₹{summary['daily_pnl']:+,.2f} "
                f"({summary['daily_pnl_pct']:+.2f}%) | "
                f"Trades={summary['trades']} | WinRate={summary['win_rate']}%"
            )
            return summary

    # ------------------------------------------------------------------
    # DEBUG
    # ------------------------------------------------------------------

    def status(self) -> str:
        with self._lock:
            s = self._state
            return (
                f"capital=₹{s.capital:,.0f} | "
                f"positions={s.position_count()} | "
                f"daily_pnl=₹{s.daily_pnl:+,.2f} | "
                f"vix={s.vix} | "
                f"halted={s.is_halted} | "
                f"mode={s.broker_mode}"
            )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    sm = StateManager(starting_capital=100000.0, broker_mode="paper")
    print("Initial:", sm.status())

    pos = Position(
        symbol="RELIANCE", direction="LONG", instrument="EQ",
        entry_price=2800.0, quantity=10, stop_loss=2750.0,
        target=2900.0, strategy_tag="momentum",
    )
    sm.open_position(pos)
    print("After open:", sm.status())

    # Test snapshot thread-safety
    snap = sm.snapshot()
    print(f"Snapshot positions: {list(snap.positions.keys())}")
    print(f"Snapshot is independent: {snap.positions is not sm._state.positions}")

    sm.update_position_price("RELIANCE", 2850.0)
    pnl = sm.close_position("RELIANCE", exit_price=2860.0)
    print(f"PnL: ₹{pnl:+,.2f}")
    print("After close:", sm.status())

    sm.start_new_session()
    print("After new session:", sm.status())

    print("\ncore/state.py — PASS ✅")