"""
strategies/breakout.py
----------------------
Breakout strategy.
Enters when price breaks through a consolidation range with volume.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict
from models.signals import Bar, KronosSignal

logger = logging.getLogger(__name__)


class BreakoutStrategy(BaseStrategy):
    """
    Breakout strategy.
    - Detects consolidation ranges (N-bar high/low squeeze)
    - Enters on volume-backed breakout above resistance or below support
    """

    def __init__(self, weight: float = 0.9, consolidation_bars: int = 10) -> None:
        super().__init__(name="breakout", weight=weight)
        self.consolidation_bars = consolidation_bars

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        if len(bars) < self.consolidation_bars + 5:
            return self._no_trade("Not enough bars")

        closes = np.array([b.close for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])
        volumes = np.array([b.volume for b in bars], dtype=float)

        current_price = closes[-1]

        # Recent range
        n = self.consolidation_bars
        range_high = np.max(highs[-n-1:-1])
        range_low = np.min(lows[-n-1:-1])
        range_size_pct = (range_high - range_low) / np.mean(closes[-n:]) * 100

        # Is it consolidating? (tight range < 3%)
        if range_size_pct > 3.0:
            return self._no_trade(f"Range too wide ({range_size_pct:.1f}%) — not consolidating")

        # Volume confirmation
        avg_vol = np.mean(volumes[-20:])
        current_vol = volumes[-1]
        vol_confirmed = current_vol > avg_vol * 1.3

        # Breakout check
        atr = self._calculate_atr(highs, lows, closes, 14)
        if atr == 0:
            return self._no_trade("ATR is zero")

        breakout_up = current_price > range_high
        breakout_down = current_price < range_low

        if not (breakout_up or breakout_down):
            return self._no_trade("No breakout yet")

        score = 0.5 + (0.3 if vol_confirmed else 0.0) + min(range_size_pct / 3, 0.2)

        if breakout_up:
            direction = "LONG"
            entry = current_price
            sl = range_low
            target = current_price + (range_high - range_low) * 3
        else:
            direction = "SHORT"
            entry = current_price
            sl = range_high
            target = current_price - (range_high - range_low) * 3

        signal = KronosSignal(
            symbol=bars[-1].symbol, direction=direction, instrument="EQ",
            entry=round(entry, 2), stop_loss=round(sl, 2), target=round(target, 2),
            confidence=round(score, 3), pattern="consolidation_breakout",
            strategy_tag="breakout", regime=regime,
            rationale=f"Breakout: {'UP' if breakout_up else 'DOWN'} | range=[₹{range_low:,.0f}, ₹{range_high:,.0f}] | vol={'✓' if vol_confirmed else '✗'}",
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