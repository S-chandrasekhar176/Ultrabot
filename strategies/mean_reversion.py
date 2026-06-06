"""
strategies/mean_reversion.py
----------------------------
Mean reversion strategy.
Enters when price deviates significantly from mean, expects reversion.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict
from models.signals import Bar, KronosSignal

logger = logging.getLogger(__name__)


class MeanReversionStrategy(BaseStrategy):
    """
    Mean reversion strategy.
    - Uses Bollinger Bands for deviation detection
    - RSI for oversold/overbought confirmation
    - Enters when both agree on extreme deviation
    """

    def __init__(self, weight: float = 0.8) -> None:
        super().__init__(name="mean_reversion", weight=weight)
        self.bb_period = 20
        self.bb_std = 2.0
        self.rsi_period = 14

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        if len(bars) < self.bb_period + 5:
            return self._no_trade("Not enough bars")

        if regime == "trending":
            return self._no_trade("Mean reversion skipped in trending regime")

        closes = np.array([b.close for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])
        current_price = closes[-1]

        # Bollinger Bands
        sma = np.mean(closes[-self.bb_period:])
        std = np.std(closes[-self.bb_period:])
        upper_band = sma + self.bb_std * std
        lower_band = sma - self.bb_std * std

        # RSI
        rsi = self._calculate_rsi(closes, self.rsi_period)

        # ATR
        atr = self._calculate_atr(highs, lows, closes, 14)
        if atr == 0:
            return self._no_trade("ATR is zero")

        # CHECK CONDITIONS
        oversold = current_price <= lower_band and rsi < 30
        overbought = current_price >= upper_band and rsi > 70

        if not (oversold or overbought):
            return self._no_trade(
                f"No extreme deviation | price={current_price:.1f} "
                f"band=[{lower_band:.1f}, {upper_band:.1f}] RSI={rsi:.1f}"
            )

        # Score
        deviation = abs(current_price - sma) / std if std > 0 else 0
        rsi_extreme = (30 - rsi) / 30 if oversold else (rsi - 70) / 30
        score = min(deviation / 3.0, 1.0) * 0.5 + min(max(rsi_extreme, 0), 1.0) * 0.5

        if score < 0.35:
            return self._no_trade(f"Weak reversion setup (score={score:.2f})")

        # Build signal
        if oversold:
            direction = "LONG"
            entry = current_price
            sl = lower_band - atr
            target = sma
        else:
            direction = "SHORT"
            entry = current_price
            sl = upper_band + atr
            target = sma

        signal = KronosSignal(
            symbol=bars[-1].symbol,
            direction=direction,
            instrument="EQ",
            entry=round(entry, 2),
            stop_loss=round(sl, 2),
            target=round(target, 2),
            confidence=round(score, 3),
            pattern="mean_reversion",
            strategy_tag="mean_reversion",
            regime=regime,
            rationale=(
                f"MeanRev: {'OVERSOLD' if oversold else 'OVERBOUGHT'} | "
                f"RSI={rsi:.1f} | BB_dev={deviation:.1f}σ | "
                f"target=₹{target:,.2f} (SMA)"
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
    def _calculate_rsi(closes, period=14) -> float:
        if len(closes) < period + 1:
            return 50.0
        deltas = np.diff(closes[-(period+1):])
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return float(100 - (100 / (1 + rs)))

    @staticmethod
    def _calculate_atr(highs, lows, closes, period=14) -> float:
        if len(closes) < period + 1:
            return 0.0
        tr = []
        for i in range(1, len(closes)):
            tr.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
        return float(np.mean(tr[-period:])) if tr else 0.0