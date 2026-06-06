"""
gui/demo.py
-----------
Demo mode for UltraBot GUI.
Simulates trading activity so you can verify the dashboard works.

Fixed vs old version:
  - Trades are saved to DB (History page works)
  - Equity points saved to DB (chart persists)
  - State snapshots saved to DB (crash recovery)
  - Exit reason logged (SL_HIT / TARGET_HIT)
  - No stale positions from previous sessions
"""
from __future__ import annotations

import logging
import random
import time
import threading
from typing import Optional

from core.state import StateManager
from db.repository import TradeRepository
from models.signals import Position

logger = logging.getLogger(__name__)

DEMO_STOCKS = {
    "RELIANCE":   {"base": 2850, "range": 50},
    "TCS":        {"base": 3800, "range": 60},
    "INFY":       {"base": 1550, "range": 30},
    "HDFCBANK":   {"base": 1650, "range": 35},
    "ICICIBANK":  {"base": 1250, "range": 25},
    "SBIN":       {"base": 780,  "range": 15},
    "TATAMOTORS": {"base": 980,  "range": 20},
    "ITC":        {"base": 465,  "range": 8},
    "SUNPHARMA":  {"base": 1850, "range": 35},
    "TATASTEEL":  {"base": 155,  "range": 4},
}


class DemoEngine:
    """Simulated trading engine for demo/testing with DB persistence."""

    def __init__(
        self,
        state: StateManager,
        db: Optional[TradeRepository] = None,
        session_id: str = "",
    ):
        self.state = state
        self.db = db
        self.session_id = session_id
        self._running = False
        self._thread = None
        self._trade_count = 0
        self._max_trades = 25
        self._tick_counter = 0
        self._last_db_save = 0.0
        logger.info("DemoEngine initialized")

    def start(self):
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        logger.info("Demo simulation started")

    def stop(self):
        self._running = False
        # Save final state on stop
        if self.db:
            try:
                self.db.save_state_snapshot(self.state.snapshot())
                self.db.save_audit("DEMO_STOP", f"trades={self._trade_count}", "INFO")
            except Exception as e:
                logger.error(f"Demo stop DB save error: {e}")
        logger.info("Demo simulation stopped")

    def _run_loop(self):
        time.sleep(2)
        self.state.set_warmup_complete()
        self.state.update_vix(14.5)
        self.state.update_regime("trending")

        # Save initial equity point
        if self.db:
            snap = self.state.snapshot()
            self.db.save_equity_point(self.session_id, snap.capital, "DEMO_START")
            self.db.save_audit("DEMO_START", f"capital=₹{snap.capital:,.0f}", "INFO")

        while self._running and self._trade_count < self._max_trades:
            self._tick_counter += 1
            self._simulate_price_ticks()

            if random.random() < 0.30:
                self._maybe_open_position()

            self._check_exits()

            if self._tick_counter % 10 == 0:
                vix = random.uniform(12.0, 18.0)
                self.state.update_vix(round(vix, 1))

            if self._tick_counter % 20 == 0:
                regime = random.choice(["trending", "ranging", "trending"])
                self.state.update_regime(regime)

            # Periodic DB save every 15 seconds
            now = time.time()
            if self.db and now - self._last_db_save >= 15:
                try:
                    snap = self.state.snapshot()
                    self.db.save_state_snapshot(snap)
                    self.db.save_equity_point(self.session_id, snap.capital, "PERIODIC")
                    self._last_db_save = now
                except Exception as e:
                    logger.error(f"Demo periodic DB save error: {e}")

            time.sleep(random.uniform(2.0, 4.0))

        # Demo complete — close all remaining positions
        self._close_all_on_finish()

        final_snap = self.state.snapshot()
        logger.info(
            f"Demo complete | {self._trade_count} trades | "
            f"Capital: Rs.{final_snap.capital:,.0f} | "
            f"PnL: Rs.{final_snap.daily_pnl:+,.2f}"
        )

    def _maybe_open_position(self):
        snap = self.state.snapshot()
        if snap.position_count() >= 5:
            return

        available = [s for s in DEMO_STOCKS if s not in snap.positions]
        if not available:
            return

        symbol = random.choice(available)
        stock = DEMO_STOCKS[symbol]
        base_price = stock["base"] + random.uniform(-stock["range"], stock["range"])
        direction = random.choice(["LONG", "LONG", "LONG", "SHORT"])
        quantity = random.randint(5, 30)
        strategy = random.choice([
            "momentum", "supertrend", "vwap", "breakout",
            "mean_reversion", "opening_range_breakout"
        ])

        if direction == "LONG":
            sl = base_price - random.uniform(15, 40)
            target = base_price + random.uniform(30, 80)
        else:
            sl = base_price + random.uniform(15, 40)
            target = base_price - random.uniform(30, 80)

        cost = base_price * quantity
        if cost > snap.capital * 0.20:
            quantity = max(1, int((snap.capital * 0.15) / base_price))
            cost = base_price * quantity

        if cost > snap.capital:
            return

        position = Position(
            symbol=symbol, direction=direction, instrument="EQ",
            entry_price=round(base_price, 2), quantity=quantity,
            stop_loss=round(sl, 2), target=round(target, 2),
            strategy_tag=strategy, current_price=round(base_price, 2),
        )

        self.state.open_position(position)
        self._trade_count += 1

        # Save equity point on open
        if self.db:
            try:
                new_snap = self.state.snapshot()
                self.db.save_equity_point(self.session_id, new_snap.capital, "OPEN")
            except Exception:
                pass

        logger.info(
            f"DEMO TRADE #{self._trade_count} | {symbol} {direction} "
            f"x{quantity} @ Rs.{base_price:,.2f}"
        )

    def _simulate_price_ticks(self):
        snap = self.state.snapshot()
        for symbol, pos in snap.positions.items():
            stock = DEMO_STOCKS.get(symbol, {"base": pos.entry_price, "range": 20})
            drift = 0.0002
            volatility = stock["range"] * 0.008
            change = random.gauss(drift * pos.current_price, volatility)
            new_price = pos.current_price + change
            new_price = max(new_price, pos.entry_price * 0.85)
            new_price = round(new_price, 2)
            self.state.update_position_price(symbol, new_price)

    def _check_exits(self):
        snap = self.state.snapshot()
        for symbol, pos in list(snap.positions.items()):
            should_close = False
            exit_reason = ""

            if pos.direction == "LONG":
                if pos.current_price <= pos.stop_loss:
                    should_close = True
                    exit_reason = "SL_HIT"
                elif pos.current_price >= pos.target:
                    should_close = True
                    exit_reason = "TARGET_HIT"
            else:
                if pos.current_price >= pos.stop_loss:
                    should_close = True
                    exit_reason = "SL_HIT"
                elif pos.current_price <= pos.target:
                    should_close = True
                    exit_reason = "TARGET_HIT"

            if should_close:
                exit_price = pos.current_price
                if pos.direction == "LONG":
                    exit_price -= random.uniform(0.5, 2.0)
                else:
                    exit_price += random.uniform(0.5, 2.0)
                exit_price = round(max(exit_price, 0.01), 2)

                pnl = self.state.close_position(symbol, exit_price)
                result = "TARGET" if pnl >= 0 else "STOP LOSS"

                # Save trade to DB
                if self.db:
                    try:
                        self.db.save_trade(
                            pos, exit_price, pnl,
                            self.session_id, "demo",
                            exit_reason=exit_reason,
                        )
                        new_snap = self.state.snapshot()
                        self.db.save_equity_point(self.session_id, new_snap.capital, "CLOSE")
                    except Exception as e:
                        logger.error(f"Demo trade DB save error: {e}")

                logger.info(
                    f"DEMO CLOSE | {symbol} @ Rs.{exit_price:,.2f} | "
                    f"PnL=Rs.{pnl:+,.2f} | {result}"
                )

    def _close_all_on_finish(self):
        """Close all remaining positions when demo completes."""
        snap = self.state.snapshot()
        for symbol in list(snap.positions.keys()):
            pos = snap.positions.get(symbol)
            if pos:
                exit_price = pos.current_price if pos.current_price > 0 else pos.entry_price
                pnl = self.state.close_position(symbol, exit_price)
                if self.db:
                    try:
                        self.db.save_trade(
                            pos, exit_price, pnl,
                            self.session_id, "demo",
                            exit_reason="DEMO_END",
                        )
                    except Exception as e:
                        logger.error(f"Demo end trade DB save error: {e}")
                logger.info(
                    f"DEMO END CLOSE | {symbol} @ Rs.{exit_price:,.2f} | "
                    f"PnL=Rs.{pnl:+,.2f}"
                )