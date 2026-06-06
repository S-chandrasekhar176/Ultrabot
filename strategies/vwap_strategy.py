"""
strategies/vwap_strategy.py
----------------------------
VWAP strategy.
Uses Volume Weighted Average Price for intraday direction.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict
from models.signals import Bar, KronosSignal

logger = logging.getLogger(__name__)


class VWAPStrategy(BaseStrategy):
    """
    VWAP strategy.
    - Calculates VWAP from intraday bars
    - Goes LONG when price is above VWAP with momentum
    - Goes SHORT when price is below VWAP with momentum
    """

    def __init__(self, weight: float = 0.9) -> None:
        super().__init__(name="vwap", weight=weight)

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        if len(bars) < 20:
            return self._no_trade("Not enough bars")

        closes = np.array([b.close for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])
        volumes = np.array([b.volume for b in bars], dtype=float)

        current_price = closes[-1]

        # Calculate VWAP
        typical_prices = (highs + lows + closes) / 3
        cumulative_vp = np.cumsum(typical_prices * volumes)
        cumulative_v = np.cumsum(volumes)
        vwap = cumulative_vp / np.where(cumulative_v > 0, cumulative_v, 1)
        current_vwap = vwap[-1]

        # ATR
        atr = self._calculate_atr(highs, lows, closes, 14)
        if atr == 0:
            return self._no_trade("ATR is zero")

        # Distance from VWAP
        distance_pct = (current_price - current_vwap) / current_vwap * 100

        # Direction
        if current_price > current_vwap and distance_pct > 0.1:
            direction = "LONG"
            entry = current_price
            sl = current_vwap - atr * 0.5
            target = current_price + atr * 2.0
        elif current_price < current_vwap and distance_pct < -0.1:
            direction = "SHORT"
            entry = current_price
            sl = current_vwap + atr * 0.5
            target = current_price - atr * 2.0
        else:
            return self._no_trade(f"Price near VWAP | dist={distance_pct:.2f}%")

        score = min(abs(distance_pct) / 1.5, 1.0) * 0.7 + 0.3

        signal = KronosSignal(
            symbol=bars[-1].symbol, direction=direction, instrument="EQ",
            entry=round(entry, 2), stop_loss=round(sl, 2), target=round(target, 2),
            confidence=round(score, 3), pattern="vwap",
            strategy_tag="vwap", regime=regime,
            rationale=f"VWAP: price={'above' if direction=='LONG' else 'below'} VWAP ₹{current_vwap:,.2f} | dist={distance_pct:+.2f}%",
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