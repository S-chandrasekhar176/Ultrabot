"""
strategies/opening_range_breakout.py
------------------------------------
Opening Range Breakout (ORB) strategy.
Enters when price breaks above/below the first 15-minute range.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict
from models.signals import Bar, KronosSignal

logger = logging.getLogger(__name__)


class OpeningRangeBreakoutStrategy(BaseStrategy):
    """
    Opening Range Breakout strategy.
    - Defines opening range from first 3 bars (15 min with 5min bars)
    - Enters LONG on break above range high
    - Enters SHORT on break below range low
    - Best in trending regime
    """

    def __init__(self, weight: float = 1.0, range_bars: int = 3) -> None:
        super().__init__(name="opening_range_breakout", weight=weight)
        self.range_bars = range_bars

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        if len(bars) < self.range_bars + 5:
            return self._no_trade("Not enough bars")

        closes = np.array([b.close for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])

        current_price = closes[-1]

        # Opening range
        range_high = np.max(highs[:self.range_bars])
        range_low = np.min(lows[:self.range_bars])

        # ATR
        atr = self._calculate_atr(highs, lows, closes, 14)
        if atr == 0:
            return self._no_trade("ATR is zero")

        # Breakout detection
        breakout_up = current_price > range_high
        breakout_down = current_price < range_low

        if not (breakout_up or breakout_down):
            return self._no_trade(
                f"Within ORB range [{range_low:.1f}, {range_high:.1f}]"
            )

        # Score
        range_size = range_high - range_low
        breakout_distance = abs(current_price - (range_high if breakout_up else range_low))
        score = min(breakout_distance / (range_size + 1), 1.0) * 0.5 + 0.5

        if breakout_up:
            direction = "LONG"
            entry = current_price
            sl = range_low
            target = current_price + range_size * 2
        else:
            direction = "SHORT"
            entry = current_price
            sl = range_high
            target = current_price - range_size * 2

        signal = KronosSignal(
            symbol=bars[-1].symbol, direction=direction, instrument="EQ",
            entry=round(entry, 2), stop_loss=round(sl, 2), target=round(target, 2),
            confidence=round(score, 3), pattern="orb_breakout",
            strategy_tag="opening_range_breakout", regime=regime,
            rationale=f"ORB: {'UP' if breakout_up else 'DOWN'} breakout | range=[₹{range_low:,.0f}, ₹{range_high:,.0f}]",
        )

        return StrategyVerdict(
            strategy_name=self.name, signal=signal, score=score,
            reasoning=signal.rationale, weight=self.weight,
        )

    @staticmethod
    def _calculate_atr(highs, lows, closes, period=14) -> float:
        if len(closes) < period + 1:
            return 0.0
        tr = []
        for i in range(1, len(closes)):
            tr.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
        return float(np.mean(tr[-period:])) if tr else 0.0