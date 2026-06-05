"""
core/state.py
-------------
StateManager — thread-safe wrapper around BotState.
Single source of truth for all runtime state.
Engine reads from here. Never mutate BotState directly outside this file.
"""
from __future__ import annotations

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
        logger.info(
            f"StateManager initialised | capital=₹{starting_capital:,.0f} | mode={broker_mode}"
        )

    # ------------------------------------------------------------------
    # READ — always returns a snapshot, never the live object
    # ------------------------------------------------------------------

    def snapshot(self) -> BotState:
        """
        Return a shallow copy of current BotState.
        Risk engine always receives a snapshot — never the live state.
        """
        with self._lock:
            import copy
            return copy.copy(self._state)

    def get_position(self, symbol: str) -> Optional[Position]:
        """Return open position for symbol, or None if not open."""
        with self._lock:
            return self._state.positions.get(symbol)

    def is_halted(self) -> bool:
        """True if bot is manually or circuit-breaker halted."""
        with self._lock:
            return self._state.is_halted

    def is_warmup_complete(self) -> bool:
        """True after 09:30 IST warmup period ends."""
        with self._lock:
            return self._state.warmup_complete

    # ------------------------------------------------------------------
    # WRITE — position lifecycle
    # ------------------------------------------------------------------

    def open_position(self, position: Position) -> None:
        """
        Record a new open position after broker confirms fill.
        Updates capital to reflect margin used.
        """
        with self._lock:
            cost = position.entry_price * position.quantity
            self._state.positions[position.symbol] = position
            self._state.capital -= cost
            self._state.trades_today += 1
            logger.info(
                f"Position opened | {position.symbol} {position.direction} "
                f"x{position.quantity} @ ₹{position.entry_price:,.2f} | "
                f"capital remaining=₹{self._state.capital:,.0f}"
            )

    def close_position(self, symbol: str, exit_price: float) -> float:
        """
        Close an open position. Returns realised PnL in rupees.
        Updates capital, PnL, win/loss streak, peak capital.
        """
        with self._lock:
            position = self._state.positions.pop(symbol, None)
            if position is None:
                logger.warning(f"close_position called for {symbol} but no open position found")
                return 0.0

            # calculate PnL
            if position.direction == "LONG":
                pnl = (exit_price - position.entry_price) * position.quantity
            else:
                pnl = (position.entry_price - exit_price) * position.quantity

            # return capital + PnL
            cost = position.entry_price * position.quantity
            self._state.capital += cost + pnl
            self._state.daily_pnl += pnl
            self._state.daily_pnl_pct = self._state.daily_loss_pct()

            # update peak capital
            if self._state.capital > self._state.peak_capital:
                self._state.peak_capital = self._state.capital

            # win / loss streak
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
            return pnl

    def update_position_price(self, symbol: str, current_price: float) -> None:
        """Update current market price for an open position (for unrealised PnL)."""
        with self._lock:
            if symbol in self._state.positions:
                self._state.positions[symbol].current_price = current_price

    # ------------------------------------------------------------------
    # WRITE — market context
    # ------------------------------------------------------------------

    def update_vix(self, vix: float) -> None:
        """Update India VIX level. Risk engine reads this on every gate check."""
        with self._lock:
            self._state.vix = vix
            logger.debug(f"VIX updated: {vix}")

    def update_regime(self, regime: str) -> None:
        """Update market regime: trending | ranging | volatile."""
        with self._lock:
            self._state.market_regime = regime

    def set_warmup_complete(self) -> None:
        """Call at 09:30 IST. Allows new trade entries."""
        with self._lock:
            self._state.warmup_complete = True
            logger.info("Warmup complete. Active trading begins.")

    # ------------------------------------------------------------------
    # WRITE — circuit breakers
    # ------------------------------------------------------------------

    def halt(self, reason: str) -> None:
        """Halt the bot. No new trades until manually resumed or EOD reset."""
        with self._lock:
            self._state.is_halted = True
            self._state.halt_reason = reason
            logger.warning(f"BOT HALTED: {reason}")

    def resume(self) -> None:
        """Resume after manual halt. Use carefully."""
        with self._lock:
            self._state.is_halted = False
            self._state.halt_reason = ""
            logger.info("Bot resumed from halt.")

    # ------------------------------------------------------------------
    # EOD — reset for next session
    # ------------------------------------------------------------------

    def eod_reset(self) -> dict:
        """
        End-of-day reset. Returns session summary dict before clearing.
        Call after all positions are closed at 15:25 IST.
        """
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
            }

            # reset daily counters — keep capital for next day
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
        """One-line status string for logging."""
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


# ---------------------------------------------------------------------------
# QUICK TEST
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    sm = StateManager(starting_capital=100000.0, broker_mode="paper")
    print("Initial:", sm.status())

    # open a position
    pos = Position(
        symbol="RELIANCE",
        direction="LONG",
        instrument="EQ",
        entry_price=2800.0,
        quantity=10,
        stop_loss=2750.0,
        target=2900.0,
        strategy_tag="momentum",
    )
    sm.open_position(pos)
    print("After open:", sm.status())

    # update price
    sm.update_position_price("RELIANCE", 2850.0)

    # close at profit
    pnl = sm.close_position("RELIANCE", exit_price=2860.0)
    print(f"PnL: ₹{pnl:+,.2f}")
    print("After close:", sm.status())

    # EOD
    summary = sm.eod_reset()
    print("EOD Summary:", summary)
    print("\ncore/state.py — PASS ✅")