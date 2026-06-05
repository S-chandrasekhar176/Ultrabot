"""
broker/paper.py
---------------
PaperBroker — simulated execution. No real money. No API calls.
Simulates slippage, partial fills, and occasional rejections.
Used for paper mode and as base for angel_paper.
"""
from __future__ import annotations

import logging
import random
from datetime import datetime
from typing import Optional

from broker.base import BrokerBase
from models.signals import Position, TradeSignal

logger = logging.getLogger(__name__)


class PaperBroker(BrokerBase):
    """
    Simulated broker. Realistic fills with slippage.
    No API keys needed. Safe for testing anytime.
    """

    def __init__(
        self,
        slippage_pct: float = 0.05,
        partial_fill_prob: float = 0.1,
        rejection_prob: float = 0.02,
    ) -> None:
        """
        Initialise paper broker with simulation parameters.
        slippage_pct     : % price moves against you on fill (default 0.05%)
        partial_fill_prob: probability of partial fill (default 10%)
        rejection_prob   : probability of order rejection (default 2%)
        """
        self._slippage_pct = slippage_pct / 100.0
        self._partial_fill_prob = partial_fill_prob
        self._rejection_prob = rejection_prob
        self._connected = False
        self._order_count = 0
        self._prices: dict[str, float] = {}   # symbol -> last known price

    # ------------------------------------------------------------------
    # CONNECTION
    # ------------------------------------------------------------------

    def connect(self) -> bool:
        """Paper broker always connects instantly."""
        self._connected = True
        logger.info("PaperBroker connected (simulated)")
        return True

    def disconnect(self) -> None:
        """Disconnect paper broker."""
        self._connected = False
        logger.info("PaperBroker disconnected")

    def is_connected(self) -> bool:
        """Always connected once connect() is called."""
        return self._connected

    @property
    def mode(self) -> str:
        """Broker mode identifier."""
        return "paper"

    # ------------------------------------------------------------------
    # EXECUTION
    # ------------------------------------------------------------------

    def place_order(self, trade: TradeSignal) -> Optional[Position]:
        """
        Simulate order placement with realistic fills.
        Returns Position on fill, None on rejection.
        """
        if not self._connected:
            logger.error("PaperBroker: place_order called before connect()")
            return None

        signal = trade.signal
        self._order_count += 1
        order_id = f"PAPER-{self._order_count:05d}"

        # simulate rejection
        if random.random() < self._rejection_prob:
            logger.warning(f"[{order_id}] Order REJECTED (simulated) | {signal.symbol}")
            return None

        # simulate partial fill
        quantity = trade.quantity
        if random.random() < self._partial_fill_prob and quantity > 1:
            quantity = max(1, int(quantity * random.uniform(0.5, 0.9)))
            logger.info(f"[{order_id}] Partial fill: {quantity}/{trade.quantity} shares")

        # simulate slippage — price moves against direction
        if signal.direction == "LONG":
            fill_price = signal.entry * (1 + self._slippage_pct)
        else:
            fill_price = signal.entry * (1 - self._slippage_pct)

        fill_price = round(fill_price, 2)
        self._prices[signal.symbol] = fill_price

        position = Position(
            symbol=signal.symbol,
            direction=signal.direction,
            instrument=signal.instrument,
            entry_price=fill_price,
            quantity=quantity,
            stop_loss=signal.stop_loss,
            target=signal.target,
            strategy_tag=signal.strategy_tag,
            entry_time=datetime.now(),
            current_price=fill_price,
        )

        logger.info(
            f"[{order_id}] FILLED | {signal.symbol} {signal.direction} "
            f"x{quantity} @ ₹{fill_price:,.2f} | "
            f"SL=₹{signal.stop_loss:,.2f} | TGT=₹{signal.target:,.2f}"
        )
        return position

    def close_position(self, position: Position, exit_price: float) -> float:
        """
        Simulate position close with slippage.
        Returns actual exit price.
        """
        # slippage on close — also moves against direction
        if position.direction == "LONG":
            actual_exit = exit_price * (1 - self._slippage_pct)
        else:
            actual_exit = exit_price * (1 + self._slippage_pct)

        actual_exit = round(actual_exit, 2)

        if position.direction == "LONG":
            pnl = (actual_exit - position.entry_price) * position.quantity
        else:
            pnl = (position.entry_price - actual_exit) * position.quantity

        logger.info(
            f"PAPER CLOSE | {position.symbol} {position.direction} "
            f"x{position.quantity} | "
            f"entry=₹{position.entry_price:,.2f} | "
            f"exit=₹{actual_exit:,.2f} | "
            f"pnl=₹{pnl:+,.2f}"
        )
        return actual_exit

    def get_ltp(self, symbol: str) -> float:
        """Return last known price or 0.0 if not seen yet."""
        return self._prices.get(symbol, 0.0)

    def update_price(self, symbol: str, price: float) -> None:
        """Feed live price updates into paper broker (called by data feed)."""
        self._prices[symbol] = price

    # ------------------------------------------------------------------
    # STATS
    # ------------------------------------------------------------------

    def summary(self) -> dict:
        """Return paper broker session summary."""
        return {
            "mode": "paper",
            "orders_placed": self._order_count,
            "slippage_pct": self._slippage_pct * 100,
        }