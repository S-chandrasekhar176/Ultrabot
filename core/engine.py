"""
core/engine.py
--------------
Trading engine — thin orchestrator loop.
Coordinates all subsystems: feed → kronos → risk → broker → state → db.
Never contains business logic itself.
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import List, Optional
from zoneinfo import ZoneInfo

from core.config import Config, load_config
from core.state import StateManager
from db.repository import TradeRepository
from risk.risk_engine import validate
from broker.base import BrokerBase
from broker.factory import create_broker
from broker.paper import PaperBroker
from data.feeds.base_feed import BaseFeed
from data.feeds import create_feed
from models.signals import (
    Bar, Tick, KronosSignal, TradeSignal, RiskResult, Position, SessionReport
)

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


class TradingEngine:
    """
    Main trading engine orchestrator.
    Thin loop — delegates everything to subsystems.

    Flow:
        feed.get_bars() → kronos.generate_signal() → risk.validate()
        → broker.place_order() → state.update() → db.persist()

    Lifecycle:
        pre_market() → warmup() → main_loop() → wind_down() → eod_report()
    """

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg

        # Phase 6: Database first (so state can restore)
        self.db = TradeRepository(cfg.database.path)

        # Phase 6: Restore state from DB if available
        if cfg.database.auto_restore:
            saved = self.db.restore_latest_state()
            if saved:
                self.state = StateManager.from_saved_state(saved)
                logger.info(
                    f"State RESTORED from DB | capital=₹{saved['capital']:,.0f} | "
                    f"positions={len(saved.get('positions', {}))}"
                )
                self.db.save_audit(
                    "STATE_RESTORED",
                    f"capital=₹{saved['capital']:,.0f} positions={len(saved.get('positions', {}))}",
                    "INFO",
                )
            else:
                self.state = StateManager(cfg.capital, cfg.broker.mode)
        else:
            self.state = StateManager(cfg.capital, cfg.broker.mode)

        self.broker: BrokerBase = create_broker(cfg.broker.mode, cfg)
        self.feed: BaseFeed = create_feed(
            cfg.broker.mode, cfg.symbols, cfg.strategies.get("timeframe", "5min"), cfg
        )
        self._running = False
        self._risk_blocks = 0
        self._signals_generated = 0
        self._best_trade = 0.0
        self._worst_trade = 0.0
        self._kronos_bridge = None

        # Phase 6: Session tracking
        self._session_id = f"{datetime.now(IST).strftime('%Y-%m-%d')}_{cfg.broker.mode}"
        self._last_snapshot_time = 0.0

        logger.info(
            f"TradingEngine init | capital=₹{cfg.capital:,.0f} | "
            f"mode={cfg.broker.mode} | symbols={len(cfg.symbols)} | "
            f"session={self._session_id}"
        )

    def set_kronos_bridge(self, bridge) -> None:
        """Inject Kronos bridge after initialization."""
        self._kronos_bridge = bridge
        logger.info("Kronos bridge injected into engine")

    # ──────────────────────────────────────────
    # LIFECYCLE
    # ──────────────────────────────────────────

    def run(self) -> None:
        """
        Main entry point. Runs the full trading session.
        Blocks until session ends (15:30 IST or manual stop).
        """
        logger.info("=" * 60)
        logger.info("UltraBot Trading Engine STARTING")
        logger.info("=" * 60)

        try:
            # Connect subsystems
            if not self._connect_all():
                logger.error("Failed to connect subsystems — aborting")
                return

            self._running = True

            # Phase 6: Audit engine start
            self.db.save_audit(
                "ENGINE_START",
                f"mode={self.cfg.broker.mode} capital=₹{self.cfg.capital:,.0f} "
                f"symbols={len(self.cfg.symbols)}",
                "INFO",
            )

            # Phase 1: Pre-market scan
            self._pre_market()

            # Phase 2: Warmup (09:15–09:30 IST)
            self._warmup()

            # Phase 3: Main trading loop (09:30–15:15 IST)
            self._main_loop()

            # Phase 4: Wind down (15:15–15:25 IST)
            self._wind_down()

            # Phase 5: EOD report
            report = self._eod_report()
            self._send_eod_alert(report)

        except KeyboardInterrupt:
            logger.info("Engine stopped by user (Ctrl+C)")
            self.db.save_audit("ENGINE_STOP", "User interrupt (Ctrl+C)", "WARNING")
        except Exception as e:
            logger.error(f"Engine error: {e}", exc_info=True)
            self.state.halt(f"Engine error: {e}")
            self.db.save_audit("ENGINE_ERROR", str(e), "CRITICAL")
        finally:
            self._shutdown()

    def stop(self) -> None:
        """Gracefully stop the engine."""
        self._running = False
        self.db.save_audit("ENGINE_STOP", "Stop requested", "INFO")
        logger.info("Engine stop requested")

    # ──────────────────────────────────────────
    # PHASE 1: PRE-MARKET
    # ──────────────────────────────────────────

    def _pre_market(self) -> None:
        """
        Pre-market scan (before 09:15 IST).
        - Load historical data
        - Run Kronos scanner on all symbols
        - Build watchlist for today
        """
        logger.info("--- PHASE 1: Pre-Market Scan ---")

        if self._kronos_bridge:
            try:
                scan_results = self._kronos_bridge.scan(self.cfg.symbols)
                self.state._state.scan_results = [
                    r.symbol for r in scan_results if r.score > 0.5
                ]
                logger.info(
                    f"Kronos scan complete | {len(scan_results)} scanned | "
                    f"{len(self.state._state.scan_results)} passed threshold"
                )
            except Exception as e:
                logger.error(f"Kronos scan error: {e}")

        # Get initial VIX
        self._update_vix()

        # Phase 6: Save initial equity point
        snap = self.state.snapshot()
        self.db.save_equity_point(self._session_id, snap.capital, "PRE_MARKET")

        logger.info(f"Pre-market complete | VIX={self.state._state.vix}")

    # ──────────────────────────────────────────
    # PHASE 2: WARMUP
    # ──────────────────────────────────────────

    def _warmup(self) -> None:
        """
        Warmup period (09:15–09:30 IST).
        No new trades — just build bars and update LTPs.
        """
        logger.info("--- PHASE 2: Warmup (09:15–09:30 IST) ---")

        if self.cfg.force_market_open:
            # Skip warmup in dev mode
            self.state.set_warmup_complete()
            logger.info("Warmup SKIPPED (force_market_open=1)")
            return

        warmup_end = datetime.now(IST).replace(
            hour=9, minute=30, second=0, microsecond=0
        )

        while self._running:
            now = datetime.now(IST)
            if now >= warmup_end:
                break

            # Update prices during warmup
            self._update_prices()
            self._update_vix()

            # Sleep 10 seconds between updates
            time.sleep(10)

        self.state.set_warmup_complete()
        logger.info("Warmup complete ✅ — active trading begins")

    # ──────────────────────────────────────────
    # PHASE 3: MAIN LOOP
    # ──────────────────────────────────────────

    def _main_loop(self) -> None:
        """
        Main trading loop (09:30–15:15 IST).
        Core cycle: update prices → check positions → scan signals → execute.
        """
        logger.info("--- PHASE 3: Main Trading Loop ---")

        no_entry_time = datetime.now(IST).replace(
            hour=15, minute=15, second=0, microsecond=0
        )

        while self._running:
            now = datetime.now(IST)

            # Stop new entries after 15:15 IST (unless dev mode)
            if not self.cfg.force_market_open and now >= no_entry_time:
                logger.info("15:15 IST reached — no new entries")
                break

            # Check if halted
            if self.state.is_halted():
                logger.warning("Bot is HALTED — waiting 30s")
                time.sleep(30)
                continue

            # 1. Update market data
            self._update_prices()
            self._update_vix()

            # 2. Monitor existing positions (SL/target)
            self._monitor_positions()

            # 3. Generate signals from Kronos
            self._process_signals()

            # Phase 6: Periodic state snapshot
            self._maybe_save_snapshot()

            # 4. Sleep between cycles
            loop_interval = self.cfg.strategies.get("engine", {}).get(
                "position_check_interval", 5
            ) if hasattr(self.cfg, 'strategies') else 5
            time.sleep(5)

    # ──────────────────────────────────────────
    # PHASE 4: WIND DOWN
    # ──────────────────────────────────────────

    def _wind_down(self) -> None:
        """
        Wind down (15:15–15:25 IST).
        Close all open positions. No new entries.
        """
        logger.info("--- PHASE 4: Wind Down ---")

        # Close all open positions
        snapshot = self.state.snapshot()
        for symbol in list(snapshot.positions.keys()):
            pos = snapshot.positions.get(symbol)
            if pos:
                ltp = self.broker.get_ltp(symbol)
                if ltp <= 0:
                    ltp = pos.current_price
                if ltp > 0:
                    actual_exit = self.broker.close_position(pos, ltp)
                    pnl = self.state.close_position(symbol, actual_exit)
                    self._track_pnl(pnl)
                    # Phase 6: Persist trade + equity
                    self.db.save_trade(
                        pos, actual_exit, pnl,
                        self._session_id, self.cfg.broker.mode,
                        exit_reason="EOD_CLOSE",
                    )
                    self.db.save_equity_point(
                        self._session_id, self.state.snapshot().capital, "CLOSE"
                    )

        logger.info("All positions closed ✅")

    # ──────────────────────────────────────────
    # PHASE 5: EOD REPORT
    # ──────────────────────────────────────────

    def _eod_report(self) -> SessionReport:
        """Generate end-of-day session report."""
        logger.info("--- PHASE 5: EOD Report ---")

        summary = self.state.eod_reset()

        # Phase 6: Save EOD session + equity point + audit + state snapshot
        self.db.save_session(summary, self.cfg.broker.mode)
        self.db.save_equity_point(
            self._session_id, summary.get("final_capital", 0), "EOD"
        )
        self.db.save_audit(
            "EOD_REPORT",
            f"PnL=₹{summary.get('daily_pnl', 0):+,.2f} "
            f"trades={summary.get('trades', 0)} "
            f"win_rate={summary.get('win_rate', 0)}%",
            "INFO",
        )
        # Save final state snapshot for next-day recovery
        self.db.save_state_snapshot(self.state.snapshot())

        report = SessionReport(
            date=summary["date"],
            mode=self.cfg.broker.mode,
            starting_capital=self.cfg.capital,
            ending_capital=summary["final_capital"],
            daily_pnl=summary["daily_pnl"],
            daily_pnl_pct=summary["daily_pnl_pct"],
            total_trades=summary["trades"],
            wins=summary["wins"],
            losses=summary["losses"],
            win_rate=summary["win_rate"],
            max_drawdown_pct=summary["max_drawdown_pct"],
            peak_capital=summary["peak_capital"],
            best_trade=self._best_trade,
            worst_trade=self._worst_trade,
            risk_blocks=self._risk_blocks,
            kronos_signals=self._signals_generated,
        )

        logger.info(
            f"\n{'=' * 60}\n"
            f"EOD REPORT | {report.date}\n"
            f"{'=' * 60}\n"
            f"Mode:        {report.mode}\n"
            f"PnL:         ₹{report.daily_pnl:+,.2f} ({report.daily_pnl_pct:+.2f}%)\n"
            f"Capital:     ₹{report.starting_capital:,.0f} → ₹{report.ending_capital:,.0f}\n"
            f"Trades:      {report.total_trades} (W:{report.wins} L:{report.losses})\n"
            f"Win Rate:    {report.win_rate}%\n"
            f"Max DD:      {report.max_drawdown_pct:.2f}%\n"
            f"Best Trade:  ₹{report.best_trade:+,.2f}\n"
            f"Worst Trade: ₹{report.worst_trade:+,.2f}\n"
            f"Risk Blocks: {report.risk_blocks}\n"
            f"Kronos Sigs: {report.kronos_signals}\n"
            f"{'=' * 60}"
        )

        return report

    # ──────────────────────────────────────────
    # CORE OPERATIONS
    # ──────────────────────────────────────────

    def _update_prices(self) -> None:
        """Update current prices for all watched symbols."""
        for symbol in self.cfg.symbols:
            try:
                if isinstance(self.feed, PaperBroker):
                    pass  # Paper broker doesn't need feed updates
                ltp = self.feed.get_ltp(symbol)
                if ltp > 0:
                    # Update broker LTP cache (for paper broker)
                    if isinstance(self.broker, PaperBroker):
                        self.broker.update_ltp(symbol, ltp)
                    # Update position prices
                    self.state.update_position_price(symbol, ltp)
            except Exception as e:
                logger.debug(f"Price update error for {symbol}: {e}")

    def _update_vix(self) -> None:
        """Update India VIX from data feed."""
        try:
            # Try getting VIX from feed
            vix = self.feed.get_ltp("NIFTY50")
            # If we have a proper VIX source, use it
            # For now, keep existing or default
            if vix > 0 and self.state._state.vix == 0:
                self.state.update_vix(15.0)  # Default moderate VIX
        except Exception:
            pass

    def _monitor_positions(self) -> None:
        """
        Check all open positions for stop-loss or target hit.
        Auto-close if SL or target is breached.
        """
        snapshot = self.state.snapshot()

        for symbol, pos in list(snapshot.positions.items()):
            if pos.current_price <= 0:
                continue

            should_close = False
            reason = ""
            exit_reason = ""

            # Check stop-loss
            if pos.direction == "LONG" and pos.current_price <= pos.stop_loss:
                should_close = True
                reason = f"SL hit: ₹{pos.current_price} ≤ ₹{pos.stop_loss}"
                exit_reason = "SL_HIT"
            elif pos.direction == "SHORT" and pos.current_price >= pos.stop_loss:
                should_close = True
                reason = f"SL hit: ₹{pos.current_price} ≥ ₹{pos.stop_loss}"
                exit_reason = "SL_HIT"

            # Check target
            elif pos.direction == "LONG" and pos.current_price >= pos.target:
                should_close = True
                reason = f"Target hit: ₹{pos.current_price} ≥ ₹{pos.target}"
                exit_reason = "TARGET_HIT"
            elif pos.direction == "SHORT" and pos.current_price <= pos.target:
                should_close = True
                reason = f"Target hit: ₹{pos.current_price} ≤ ₹{pos.target}"
                exit_reason = "TARGET_HIT"

            if should_close:
                logger.info(f"CLOSING {symbol}: {reason}")
                actual_exit = self.broker.close_position(pos, pos.current_price)
                pnl = self.state.close_position(symbol, actual_exit)
                self._track_pnl(pnl)

                # Phase 6: Persist trade + equity
                self.db.save_trade(
                    pos, actual_exit, pnl,
                    self._session_id, self.cfg.broker.mode,
                    exit_reason=exit_reason,
                )
                self.db.save_equity_point(
                    self._session_id, self.state.snapshot().capital, "CLOSE"
                )

    def _process_signals(self) -> None:
        """
        Generate Kronos signals, validate through risk engine, execute.
        """
        # Get Kronos signals
        signals = self._generate_signals()
        if not signals:
            return

        for signal in signals:
            self._signals_generated += 1

            # Validate through 13 risk gates
            snapshot = self.state.snapshot()
            result: RiskResult = validate(signal, snapshot, self.cfg)

            if not result.passed:
                self._risk_blocks += 1
                logger.info(
                    f"Signal blocked | {signal.symbol} | "
                    f"gate={result.gate_failed} | {result.reason}"
                )
                # Phase 6: Log blocked signal
                self.db.save_signal(
                    signal, result, executed=False,
                    session_id=self._session_id, mode=self.cfg.broker.mode,
                )
                continue

            # Build TradeSignal from approved KronosSignal
            trade = TradeSignal(
                symbol=signal.symbol,
                direction=signal.direction,
                instrument=signal.instrument,
                entry=signal.entry,
                stop_loss=signal.stop_loss,
                target=signal.target,
                quantity=result.adjusted_size,
                confidence=result.adjusted_confidence,
                strategy_tag=signal.strategy_tag,
                pattern=signal.pattern,
                rationale=signal.rationale,
                risk_gates_passed=13,
            )

            # Execute via broker
            position = self.broker.place_order(trade)
            if position:
                self.state.open_position(position)
                logger.info(
                    f"TRADE EXECUTED | {trade.symbol} {trade.direction} "
                    f"x{trade.quantity} @ ₹{trade.entry:,.2f} | "
                    f"SL=₹{trade.stop_loss} TGT=₹{trade.target}"
                )
                # Phase 6: Log executed signal + equity
                self.db.save_signal(
                    signal, result, executed=True,
                    session_id=self._session_id, mode=self.cfg.broker.mode,
                )
                self.db.save_equity_point(
                    self._session_id, self.state.snapshot().capital, "OPEN"
                )

    def _generate_signals(self) -> List[KronosSignal]:
        """
        Generate trading signals from Kronos brain.
        Falls back to simple strategy signals if Kronos not available.
        """
        if self._kronos_bridge:
            try:
                return self._kronos_bridge.get_signals(
                    self.cfg.symbols,
                    self.feed,
                    self.state.snapshot(),
                )
            except Exception as e:
                logger.error(f"Kronos signal error: {e}")
                return []

        # Fallback: simple momentum signals (for testing without Kronos)
        return self._simple_momentum_signals()

    def _simple_momentum_signals(self) -> List[KronosSignal]:
        """
        Simple momentum fallback for testing.
        Generates signals based on basic price movement.
        Only active when Kronos bridge is not connected.
        """
        signals = []
        snapshot = self.state.snapshot()

        for symbol in self.cfg.symbols:
            # Skip if already in position
            if symbol in snapshot.positions:
                continue

            # Get price history
            hist = self.feed.get_history(symbol, 20)
            if len(hist) < 5:
                continue

            # Simple: if last 3 bars are up, go LONG
            recent = hist[-3:]
            if all(bar.close > bar.open for bar in recent):
                entry = recent[-1].close
                atr = max(bar.high - bar.low for bar in recent)
                sl = entry - atr * 1.5
                target = entry + atr * 3.0

                signal = KronosSignal(
                    symbol=symbol,
                    direction="LONG",
                    instrument="EQ",
                    entry=round(entry, 2),
                    stop_loss=round(sl, 2),
                    target=round(target, 2),
                    confidence=0.65,  # Moderate confidence for fallback
                    pattern="simple_momentum",
                    strategy_tag="momentum",
                    regime="trending",
                    rationale=f"3-bar momentum (fallback, no Kronos)",
                )
                signals.append(signal)

        return signals

    # ──────────────────────────────────────────
    # HELPERS
    # ──────────────────────────────────────────

    def _connect_all(self) -> bool:
        """Connect broker and feed. Returns True if both succeed."""
        broker_ok = self.broker.connect()
        if not broker_ok:
            logger.error("Broker connection failed")
            return False

        feed_ok = self.feed.connect()
        if not feed_ok:
            logger.error("Feed connection failed")
            return False

        logger.info("All subsystems connected ✅")
        return True

    def _shutdown(self) -> None:
        """Clean shutdown of all subsystems."""
        logger.info("Shutting down engine...")
        self._running = False

        # Phase 6: Save final state snapshot before shutdown
        try:
            self.db.save_state_snapshot(self.state.snapshot())
            self.db.save_audit("ENGINE_SHUTDOWN", "Clean shutdown", "INFO")
        except Exception as e:
            logger.error(f"Final state save error: {e}")

        try:
            self.broker.disconnect()
        except Exception as e:
            logger.error(f"Broker disconnect error: {e}")

        try:
            self.feed.disconnect()
        except Exception as e:
            logger.error(f"Feed disconnect error: {e}")

        # Phase 6: Close DB connection
        try:
            self.db.close()
        except Exception as e:
            logger.error(f"DB close error: {e}")

        logger.info("Engine shutdown complete ✅")

    def _track_pnl(self, pnl: float) -> None:
        """Track best/worst trades for EOD report."""
        if pnl > self._best_trade:
            self._best_trade = pnl
        if pnl < self._worst_trade:
            self._worst_trade = pnl

    def _send_eod_alert(self, report: SessionReport) -> None:
        """Send EOD report via Telegram (if configured)."""
        if self.cfg.alerts.telegram_enabled:
            try:
                from alerts.telegram import send_eod_report
                send_eod_report(report, self.cfg)
            except Exception as e:
                logger.error(f"Telegram EOD alert error: {e}")

    # ──────────────────────────────────────────
    # Phase 6: PERIODIC STATE SNAPSHOT
    # ──────────────────────────────────────────

    def _maybe_save_snapshot(self) -> None:
        """
        Save periodic state snapshot to DB for crash recovery.
        Frequency controlled by cfg.database.snapshot_interval_seconds.
        """
        now = time.time()
        interval = self.cfg.database.snapshot_interval_seconds

        if now - self._last_snapshot_time >= interval:
            try:
                self.db.save_state_snapshot(self.state.snapshot())
                self._last_snapshot_time = now
                logger.debug("Periodic state snapshot saved")
            except Exception as e:
                logger.error(f"Periodic snapshot error: {e}")

    # ──────────────────────────────────────────
    # STATUS
    # ──────────────────────────────────────────

    def status(self) -> dict:
        """Return current engine status as dict."""
        snap = self.state.snapshot()
        return {
            "running": self._running,
            "mode": self.cfg.broker.mode,
            "capital": snap.capital,
            "positions": snap.position_count(),
            "daily_pnl": snap.daily_pnl,
            "vix": snap.vix,
            "halted": snap.is_halted,
            "signals": self._signals_generated,
            "risk_blocks": self._risk_blocks,
            "broker_connected": self.broker.is_connected(),
            "feed_connected": self.feed.is_connected(),
            "session_id": self._session_id,
            "db_size_mb": self.db.get_db_size_mb(),
        }