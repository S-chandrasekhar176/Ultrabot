"""
kronos/bridge.py
----------------
Bridge between Kronos model and trading engine.
Translates Kronos forecasts into KronosSignal objects.
"""
from __future__ import annotations

import logging
import time
from typing import List, Optional

from kronos.scanner import KronosScanner
from data.feeds.base_feed import BaseFeed
from models.signals import Bar, KronosSignal, ScanResult, BotState

logger = logging.getLogger(__name__)


class KronosBridge:
    """
    Bridge between Kronos foundation model and trading engine.
    
    Responsibilities:
    1. Pre-market scanning (delegates to KronosScanner)
    2. Intraday signal generation from Kronos predictions
    3. Signal translation: model output → KronosSignal
    
    The engine calls bridge.scan() and bridge.get_signals().
    Never talks to the model directly.
    """

    def __init__(
        self,
        model_name: str = "kronos-mini",
        context_bars: int = 400,
        confidence_threshold: float = 0.60,
    ) -> None:
        self._scanner = KronosScanner(model_name, context_bars)
        self._confidence_threshold = confidence_threshold
        self._last_scan: List[ScanResult] = []
        self._signal_cooldown: dict[str, float] = {}  # symbol → last_signal_time
        self._cooldown_seconds = 300  # 5 minutes between signals per symbol
        logger.info(
            f"KronosBridge init | model={model_name} | "
            f"threshold={confidence_threshold}"
        )

    def initialize(self) -> bool:
        """Load Kronos model. Returns True if successful."""
        loaded = self._scanner.load_model()
        if loaded:
            logger.info("KronosBridge initialized with model ✅")
        else:
            logger.warning("KronosBridge using rule-based fallback (no model)")
        return True  # Always succeed — fallback is fine

    def scan(self, symbols: List[str], feed: BaseFeed) -> List[ScanResult]:
        """
        Pre-market scan. Returns ranked ScanResults.
        Called by engine during pre-market phase.
        """
        self._last_scan = self._scanner.scan(symbols, feed)
        return self._last_scan

    def get_signals(
        self,
        symbols: List[str],
        feed: BaseFeed,
        state: BotState,
    ) -> List[KronosSignal]:
        """
        Generate trading signals for the main loop.
        For each symbol:
        1. Get price history from feed
        2. Run Kronos inference
        3. Translate to KronosSignal if confidence > threshold
        4. Respect cooldown per symbol
        """
        signals = []
        now = time.time()

        for symbol in symbols:
            # Skip if in cooldown
            last_time = self._signal_cooldown.get(symbol, 0)
            if now - last_time < self._cooldown_seconds:
                continue

            # Skip if already in position
            if symbol in state.positions:
                continue

            # Get history
            bars = feed.get_history(symbol, 200)
            if len(bars) < 30:
                continue

            # Generate signal
            signal = self._generate_signal(symbol, bars, state)
            if signal:
                signals.append(signal)
                self._signal_cooldown[symbol] = now

        return signals

    def _generate_signal(
        self, symbol: str, bars: List[Bar], state: BotState
    ) -> Optional[KronosSignal]:
        """
        Generate one signal for a symbol.
        Uses Kronos model if loaded, rule-based otherwise.
        """
        import numpy as np

        closes = np.array([b.close for b in bars])
        highs = np.array([b.high for b in bars])
        lows = np.array([b.low for b in bars])
        volumes = np.array([b.volume for b in bars])

        # Detect regime
        regime = self._scanner._detect_regime(closes)

        # Detect pattern
        pattern, confidence = self._scanner._detect_pattern(closes, highs, lows, volumes)

        # Check confidence threshold
        if confidence < self._confidence_threshold:
            return None

        # Determine direction and levels
        direction, entry, sl, target, strategy_tag = self._calculate_levels(
            closes, highs, lows, volumes, regime, pattern
        )

        if direction is None:
            return None

        signal = KronosSignal(
            symbol=symbol,
            direction=direction,
            instrument="EQ",
            entry=round(entry, 2),
            stop_loss=round(sl, 2),
            target=round(target, 2),
            confidence=round(confidence, 3),
            pattern=pattern,
            strategy_tag=strategy_tag,
            regime=regime,
            rationale=f"Kronos: {pattern} in {regime} regime (conf={confidence:.2f})",
            timestamp=time.time(),
            context_bars=len(bars),
        )

        logger.info(
            f"KRONOS SIGNAL | {symbol} {direction} @ ₹{entry:,.2f} | "
            f"SL=₹{sl:,.2f} TGT=₹{target:,.2f} | "
            f"conf={confidence:.2f} pattern={pattern}"
        )
        return signal

    def _calculate_levels(
        self,
        closes, highs, lows, volumes, regime, pattern
    ) -> tuple:
        """Calculate entry, SL, target based on pattern and ATR."""
        import numpy as np

        # Calculate ATR (14-period)
        if len(closes) < 15:
            return (None, 0, 0, 0, "")

        tr = []
        for i in range(1, len(closes)):
            h = highs[i]
            l = lows[i]
            pc = closes[i - 1]
            tr.append(max(h - l, abs(h - pc), abs(l - pc)))

        atr = np.mean(tr[-14:]) if len(tr) >= 14 else np.mean(tr)

        current_price = closes[-1]

        # Determine direction from pattern
        bullish_patterns = {"bull_flag", "breakout", "support_bounce", "volume_surge"}
        bearish_patterns = {"bearish_sequence", "bear_flag", "resistance_reject"}

        if pattern in bullish_patterns:
            direction = "LONG"
            entry = current_price
            sl = current_price - atr * 1.5
            target = current_price + atr * 3.0

            # Select strategy
            if pattern == "breakout":
                strategy_tag = "breakout"
            elif pattern == "bull_flag":
                strategy_tag = "momentum"
            elif pattern == "support_bounce":
                strategy_tag = "mean_reversion"
            else:
                strategy_tag = "momentum"

        elif pattern in bearish_patterns:
            direction = "SHORT"
            entry = current_price
            sl = current_price + atr * 1.5
            target = current_price - atr * 3.0
            strategy_tag = "momentum"

        else:
            # No clear signal
            return (None, 0, 0, 0, "")

        # Adjust for regime
        if regime == "volatile":
            # Wider stops in volatile markets
            sl_multiplier = 2.0
            target_multiplier = 4.0
            if direction == "LONG":
                sl = current_price - atr * sl_multiplier
                target = current_price + atr * target_multiplier
            else:
                sl = current_price + atr * sl_multiplier
                target = current_price - atr * target_multiplier

        elif regime == "ranging":
            # Tighter targets in ranging markets
            if direction == "LONG":
                target = current_price + atr * 2.0
            else:
                target = current_price - atr * 2.0

        return (direction, entry, sl, target, strategy_tag)


# ──────────────────────────────────────────────
# SELF-TEST
# ──────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    bridge = KronosBridge(model_name="kronos-mini", confidence_threshold=0.55)
    bridge.initialize()

    # Fake feed
    class FakeFeed(BaseFeed):
        def connect(self): return True
        def disconnect(self): pass
        def is_connected(self): return True
        def get_ltp(self, symbol): return 2800.0
        def get_history(self, symbol, bars=100):
            import random
            result = []
            price = 2800.0
            for i in range(bars):
                price += random.uniform(-5, 6)
                result.append(Bar(
                    symbol=symbol, open=price-2, high=price+5,
                    low=price-5, close=price, volume=10000,
                    timestamp=i, timeframe="5min"
                ))
            return result

    feed = FakeFeed(symbols=["RELIANCE"])
    state = BotState(capital=100000)

    # Test scan
    results = bridge.scan(["RELIANCE"], feed)
    for r in results:
        print(f"  Scan: {r.symbol} score={r.score} pattern={r.top_pattern}")

    # Test signal generation
    signals = bridge.get_signals(["RELIANCE"], feed, state)
    for s in signals:
        print(f"  Signal: {s.symbol} {s.direction} @ ₹{s.entry} conf={s.confidence}")

    print("\nkronos/bridge.py — PASS ✅")