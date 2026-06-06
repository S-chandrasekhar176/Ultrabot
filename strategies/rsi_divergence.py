"""
strategies/rsi_divergence.py
----------------------------
RSI Divergence strategy.
Detects divergence between price and RSI for reversal signals.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict
from models.signals import Bar, KronosSignal

logger = logging.getLogger(__name__)


class RSIDivergenceStrategy(BaseStrategy):
    """
    RSI Divergence strategy.
    - Bullish: price makes lower low, RSI makes higher low
    - Bearish: price makes higher high, RSI makes lower high
    """

    def __init__(self, weight: float = 0.7, rsi_period: int = 14) -> None:
        super().__init__(name="rsi_divergence", weight=weight)
        self.rsi_period = rsi_period

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        if len(bars) < 40:
            return self._no_trade("Not enough bars")

        closes = np.array([b.close for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])
        current_price = closes[-1]

        # Calculate RSI series
        rsi_values = self._calculate_rsi_series(closes, self.rsi_period)
        if len(rsi_values) < 20:
            return self._no_trade("RSI calculation insufficient")

        # Find recent swing points
        price_swings = self._find_swings(closes[-20:])
        rsi_swings = self._find_swings(rsi_values[-20:])

        atr = self._calculate_atr(highs, lows, closes, 14)
        if atr == 0:
            return self._no_trade("ATR is zero")

        # Check for divergence
        bullish_div = self._check_bullish_divergence(closes, rsi_values)
        bearish_div = self._check_bearish_divergence(closes, rsi_values)

        if not (bullish_div or bearish_div):
            return self._no_trade("No RSI divergence detected")

        # Score
        current_rsi = rsi_values[-1]
        if bullish_div:
            score = 0.5 + (0.3 if current_rsi < 35 else 0.1)
            direction = "LONG"
            entry = current_price
            sl = current_price - atr * 2.0
            target = current_price + atr * 3.0
        else:
            score = 0.5 + (0.3 if current_rsi > 65 else 0.1)
            direction = "SHORT"
            entry = current_price
            sl = current_price + atr * 2.0
            target = current_price - atr * 3.0

        signal = KronosSignal(
            symbol=bars[-1].symbol, direction=direction, instrument="EQ",
            entry=round(entry, 2), stop_loss=round(sl, 2), target=round(target, 2),
            confidence=round(score, 3), pattern=f"rsi_{'bullish' if bullish_div else 'bearish'}_divergence",
            strategy_tag="rsi_divergence", regime=regime,
            rationale=f"RSI Divergence: {'BULLISH' if bullish_div else 'BEARISH'} | RSI={current_rsi:.1f}",
        )

        return StrategyVerdict(
            strategy_name=self.name, signal=signal, score=score,
            reasoning=signal.rationale, weight=self.weight,
        )

    @staticmethod
    def _calculate_rsi_series(closes, period=14) -> np.ndarray:
        deltas = np.diff(closes)
        if len(deltas) < period:
            return np.array([])
        rsi = np.full(len(closes), 50.0)
        for i in range(period, len(closes)):
            chunk = deltas[i-period:i]
            gains = np.mean(chunk[chunk > 0]) if np.any(chunk > 0) else 0
            losses = np.mean(-chunk[chunk < 0]) if np.any(chunk < 0) else 0
            if losses == 0:
                rsi[i] = 100.0
            else:
                rs = gains / losses
                rsi[i] = 100 - (100 / (1 + rs))
        return rsi[period:]

    @staticmethod
    def _find_swings(data, window=3):
        swings = []
        for i in range(window, len(data) - window):
            if data[i] == max(data[i-window:i+window+1]):
                swings.append(("high", i, data[i]))
            elif data[i] == min(data[i-window:i+window+1]):
                swings.append(("low", i, data[i]))
        return swings

    @staticmethod
    def _check_bullish_divergence(closes, rsi_values):
        n = min(20, len(closes) - 1, len(rsi_values) - 1)
        if n < 10:
            return False
        # Price making lower low, RSI making higher low
        price_lows = [closes[-i] for i in range(1, n, 3)]
        rsi_lows = [rsi_values[-i] for i in range(1, n, 3)]
        if len(price_lows) >= 2 and len(rsi_lows) >= 2:
            return price_lows[0] < price_lows[-1] and rsi_lows[0] > rsi_lows[-1]
        return False

    @staticmethod
    def _check_bearish_divergence(closes, rsi_values):
        n = min(20, len(closes) - 1, len(rsi_values) - 1)
        if n < 10:
            return False
        price_highs = [closes[-i] for i in range(1, n, 3)]
        rsi_highs = [rsi_values[-i] for i in range(1, n, 3)]
        if len(price_highs) >= 2 and len(rsi_highs) >= 2:
            return price_highs[0] > price_highs[-1] and rsi_highs[0] < rsi_highs[-1]
        return False

    @staticmethod
    def _calculate_atr(highs, lows, closes, period=14) -> float:
        if len(closes) < period + 1:
            return 0.0
        tr = []
        for i in range(1, len(closes)):
            tr.append(max(highs[i]-lows[i], abs(highs[i]-closes[i-1]), abs(lows[i]-closes[i-1])))
        return float(np.mean(tr[-period:])) if tr else 0.0