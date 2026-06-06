"""
strategies/supertrend.py
------------------------
Supertrend strategy.
Follows the Supertrend indicator for trend direction.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict
from models.signals import Bar, KronosSignal

logger = logging.getLogger(__name__)


class SupertrendStrategy(BaseStrategy):
    """
    Supertrend strategy.
    - Uses ATR-based Supertrend indicator
    - Enters on Supertrend flip
    - Stays in trade until next flip
    """

    def __init__(self, weight: float = 1.0) -> None:
        super().__init__(name="supertrend", weight=weight)
        self.atr_period = 10
        self.multiplier = 3.0

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        if len(bars) < self.atr_period + 2:
            return self._no_trade("Not enough bars")

        closes = np.array([b.close for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])

        supertrend, direction = self._calculate_supertrend(
            highs, lows, closes, self.atr_period, self.multiplier
        )

        if supertrend is None:
            return self._no_trade("Supertrend calculation failed")

        current_price = closes[-1]
        atr = self._calculate_atr(highs, lows, closes, 14)

        # Check for trend flip
        if direction == "UP" and current_price > supertrend:
            signal_dir = "LONG"
            entry = current_price
            sl = supertrend
            target = current_price + (current_price - supertrend) * 2
        elif direction == "DOWN" and current_price < supertrend:
            signal_dir = "SHORT"
            entry = current_price
            sl = supertrend
            target = current_price - (supertrend - current_price) * 2
        else:
            return self._no_trade(f"No Supertrend signal | dir={direction}")

        # Score based on distance from Supertrend
        distance = abs(current_price - supertrend) / current_price * 100
        score = min(distance / 3.0, 1.0) * 0.6 + 0.4

        signal = KronosSignal(
            symbol=bars[-1].symbol,
            direction=signal_dir,
            instrument="EQ",
            entry=round(entry, 2),
            stop_loss=round(sl, 2),
            target=round(target, 2),
            confidence=round(score, 3),
            pattern="supertrend",
            strategy_tag="supertrend",
            regime=regime,
            rationale=f"Supertrend: {direction} | ST=₹{supertrend:,.2f} | dist={distance:.2f}%",
        )

        return StrategyVerdict(
            strategy_name=self.name, signal=signal, score=score,
            reasoning=signal.rationale, weight=self.weight,
        )

    @staticmethod
    def _calculate_supertrend(highs, lows, closes, period=10, multiplier=3.0):
        """Calculate Supertrend indicator."""
        if len(closes) < period + 1:
            return None, "FLAT"

        # Calculate ATR
        tr = []
        for i in range(1, len(closes)):
            tr.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
        atr = np.mean(tr[-period:])

        # Basic bands
        hl2 = (highs[-1] + lows[-1]) / 2
        upper_band = hl2 + multiplier * atr
        lower_band = hl2 - multiplier * atr

        current = closes[-1]

        if current > upper_band:
            return float(lower_band), "UP"
        elif current < lower_band:
            return float(upper_band), "DOWN"
        else:
            return float(hl2), "FLAT"

    @staticmethod
    def _calculate_atr(highs, lows, closes, period=14) -> float:
        if len(closes) < period + 1:
            return 0.0
        tr = []
        for i in range(1, len(closes)):
            tr.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
        return float(np.mean(tr[-period:])) if tr else 0.0