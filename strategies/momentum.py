"""
strategies/momentum.py
----------------------
Momentum strategy.
Enters in the direction of a strong trend with volume confirmation.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict
from models.signals import Bar, KronosSignal

logger = logging.getLogger(__name__)


class MomentumStrategy(BaseStrategy):
    """
    Momentum strategy.
    - Detects trend using moving average slope
    - Confirms with volume surge
    - Enters pullbacks within the trend
    """

    def __init__(self, weight: float = 1.0) -> None:
        super().__init__(name="momentum", weight=weight)
        self.lookback = 20
        self.ma_short = 10
        self.ma_long = 20
        self.volume_threshold = 1.3  # 30% above average

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        if len(bars) < self.lookback:
            return self._no_trade("Not enough bars")

        closes = np.array([b.close for b in bars])
        volumes = np.array([b.volume for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])

        # Moving averages
        ma_short = np.mean(closes[-self.ma_short:])
        ma_long = np.mean(closes[-self.ma_long:])
        current_price = closes[-1]

        # ATR for position sizing
        atr = self._calculate_atr(highs, lows, closes, 14)
        if atr == 0:
            return self._no_trade("ATR is zero")

        # Volume check
        avg_vol = np.mean(volumes[-20:])
        current_vol = volumes[-1]
        vol_ratio = current_vol / avg_vol if avg_vol > 0 else 1.0

        # TREND DETECTION
        trend_up = ma_short > ma_long and current_price > ma_short
        trend_down = ma_short < ma_long and current_price < ma_short

        if not (trend_up or trend_down):
            return self._no_trade("No clear trend")

        # VOLUME CONFIRMATION
        vol_confirmed = vol_ratio >= self.volume_threshold

        # Score based on strength
        trend_strength = abs(ma_short - ma_long) / ma_long * 100
        score = min(trend_strength / 2.0, 1.0) * 0.6 + (0.4 if vol_confirmed else 0.1)

        if score < 0.4:
            return self._no_trade(f"Weak momentum (score={score:.2f})")

        # Build signal
        if trend_up:
            direction = "LONG"
            entry = current_price
            sl = current_price - atr * 1.5
            target = current_price + atr * 3.0
        else:
            direction = "SHORT"
            entry = current_price
            sl = current_price + atr * 1.5
            target = current_price - atr * 3.0

        signal = KronosSignal(
            symbol=bars[-1].symbol,
            direction=direction,
            instrument="EQ",
            entry=round(entry, 2),
            stop_loss=round(sl, 2),
            target=round(target, 2),
            confidence=round(score, 3),
            pattern="momentum_trend",
            strategy_tag="momentum",
            regime=regime,
            rationale=(
                f"Momentum: {'UP' if trend_up else 'DOWN'} trend | "
                f"MA{self.ma_short}/MA{self.ma_long} | "
                f"vol_ratio={vol_ratio:.1f}x | strength={trend_strength:.2f}%"
            ),
        )

        return StrategyVerdict(
            strategy_name=self.name,
            signal=signal,
            score=score,
            reasoning=signal.rationale,
            weight=self.weight,
        )

    @staticmethod
    def _calculate_atr(highs, lows, closes, period=14) -> float:
        if len(closes) < period + 1:
            return 0.0
        tr = []
        for i in range(1, len(closes)):
            tr.append(max(
                highs[i] - lows[i],
                abs(highs[i] - closes[i-1]),
                abs(lows[i] - closes[i-1])
            ))
        return float(np.mean(tr[-period:])) if tr else 0.0