"""
broker/paper.py
---------------
Paper trading broker — simulated execution.
No real orders. Tracks fills with slippage and partial fills.
Used for all paper modes and testing.
"""
from __future__ import annotations

import logging
import random
from typing import Optional

from .base import BrokerBase
from models.signals import TradeSignal, Position

logger = logging.getLogger(__name__)


class PaperBroker(BrokerBase):
    """
    Fully simulated broker for paper trading.
    Supports slippage, partial fills, and realistic fill simulation.
    """

    def __init__(
        self,
        slippage_pct: float = 0.05,
        partial_fill_prob: float = 0.1,
        commission_pct: float = 0.0,
    ) -> None:
        self._connected: bool = False
        self._slippage_pct = slippage_pct
        self._partial_fill_prob = partial_fill_prob
        self._commission_pct = commission_pct
        self._ltp_cache: dict[str, float] = {}
        self._fill_log: list[dict] = []
        logger.info(
            f"PaperBroker init | slip={slippage_pct}% | "
            f"partial_fill={partial_fill_prob}%"
        )

    # ──────────────────────────────────────────
    # Connection (simulated)
    # ──────────────────────────────────────────

    def connect(self) -> bool:
        """Paper broker is always connectable."""
        self._connected = True
        logger.info("PaperBroker connected ✅")
        return True

    def disconnect(self) -> None:
        """Disconnect paper broker."""
        self._connected = False
        logger.info("PaperBroker disconnected")

    def is_connected(self) -> bool:
        return self._connected

    @property
    def mode(self) -> str:
        return "paper"

    # ──────────────────────────────────────────
    # Order Execution
    # ──────────────────────────────────────────

    def place_order(self, trade: TradeSignal) -> Optional[Position]:
        """
        Simulate order fill.
        - Applies slippage against the trader
        - May partially fill (reduces quantity)
        - Returns Position if filled, None if rejected
        """
        if not self._connected:
            logger.error("PaperBroker not connected — cannot place order")
            return None

        if trade.entry <= 0:
            logger.error(f"Invalid entry price: {trade.entry}")
            return None

        if trade.quantity <= 0:
            logger.error(f"Invalid quantity: {trade.quantity}")
            return None

        # Calculate fill price with slippage
        slip_amount = trade.entry * (self._slippage_pct / 100)
        if trade.direction == "LONG":
            fill_price = trade.entry + slip_amount  # buy higher
        else:
            fill_price = trade.entry - slip_amount  # sell lower

        fill_price = round(fill_price, 2)

        # Partial fill simulation
        fill_qty = trade.quantity
        if random.random() < self._partial_fill_prob:
            fill_pct = random.uniform(0.5, 0.9)
            fill_qty = max(1, int(trade.quantity * fill_pct))
            logger.info(f"Partial fill: {fill_qty}/{trade.quantity} shares")

        # Build position
        position = Position(
            symbol=trade.symbol,
            direction=trade.direction,
            instrument=trade.instrument,
            entry_price=fill_price,
            quantity=fill_qty,
            stop_loss=trade.stop_loss,
            target=trade.target,
            strategy_tag=trade.strategy_tag,
            current_price=fill_price,
        )

        # Log the fill
        fill_record = {
            "symbol": trade.symbol,
            "direction": trade.direction,
            "requested_qty": trade.quantity,
            "filled_qty": fill_qty,
            "requested_price": trade.entry,
            "fill_price": fill_price,
            "slippage": round(fill_price - trade.entry, 2),
            "strategy": trade.strategy_tag,
        }
        self._fill_log.append(fill_record)

        # Cache LTP
        self._ltp_cache[trade.symbol] = fill_price

        logger.info(
            f"PAPER FILL | {trade.symbol} {trade.direction} "
            f"x{fill_qty} @ ₹{fill_price:,.2f} "
            f"(req=₹{trade.entry:,.2f} slip=₹{fill_price - trade.entry:+.2f})"
        )
        return position

    def close_position(self, position: Position, exit_price: float) -> float:
        """
        Simulate position close with slippage.
        Returns actual exit price achieved.
        """
        if exit_price <= 0:
            logger.error(f"Invalid exit price: {exit_price}")
            return exit_price

        slip_amount = exit_price * (self._slippage_pct / 100)
        if position.direction == "LONG":
            actual_exit = exit_price - slip_amount  # sell lower
        else:
            actual_exit = exit_price + slip_amount  # buy back higher

        actual_exit = round(actual_exit, 2)

        # Calculate PnL
        if position.direction == "LONG":
            pnl = (actual_exit - position.entry_price) * position.quantity
        else:
            pnl = (position.entry_price - actual_exit) * position.quantity

        self._ltp_cache[position.symbol] = exit_price

        logger.info(
            f"PAPER CLOSE | {position.symbol} @ ₹{actual_exit:,.2f} "
            f"(ltp=₹{exit_price:,.2f} slip=₹{actual_exit - exit_price:+.2f}) "
            f"PnL=₹{pnl:+,.2f}"
        )
        return actual_exit

    # ──────────────────────────────────────────
    # Market Data
    # ──────────────────────────────────────────

    def get_ltp(self, symbol: str) -> float:
        """Return last known price for symbol. 0.0 if unknown."""
        return self._ltp_cache.get(symbol, 0.0)

    def update_ltp(self, symbol: str, price: float) -> None:
        """Feed updates LTP from external data source."""
        if price > 0:
            self._ltp_cache[symbol] = price

    # ──────────────────────────────────────────
    # Reports
    # ──────────────────────────────────────────

    def get_fill_log(self) -> list[dict]:
        """Return copy of all fill records."""
        return list(self._fill_log)

    def fill_summary(self) -> str:
        """One-line summary of all fills."""
        if not self._fill_log:
            return "No fills yet"
        total = len(self._fill_log)
        partial = sum(1 for f in self._fill_log if f["filled_qty"] < f["requested_qty"])
        return f"Fills: {total} (partial: {partial})"


# ──────────────────────────────────────────────
# SELF-TEST
# ──────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    broker = PaperBroker(slippage_pct=0.05, partial_fill_prob=0.0)
    broker.connect()

    # Place a LONG order
    trade = TradeSignal(
        symbol="RELIANCE", direction="LONG", instrument="EQ",
        entry=2800, stop_loss=2750, target=2900, quantity=10,
        confidence=0.78, strategy_tag="momentum",
        pattern="bull_flag", rationale="test"
    )
    pos = broker.place_order(trade)
    assert pos is not None
    assert pos.symbol == "RELIANCE"
    print(f"✅ Opened: {pos.symbol} x{pos.quantity} @ ₹{pos.entry_price}")

    # Close position
    exit_price = broker.close_position(pos, exit_price=2900)
    assert exit_price < 2900  # slippage
    print(f"✅ Closed at: ₹{exit_price}")

    # LTP
    broker.update_ltp("TCS", 3800)
    assert broker.get_ltp("TCS") == 3800
    print(f"✅ LTP TCS: ₹{broker.get_ltp('TCS')}")

    # Summary
    print(f"✅ {broker.fill_summary()}")

    broker.disconnect()
    print("\nbroker/paper.py — PASS ✅")