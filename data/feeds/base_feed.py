"""
data/feeds/base_feed.py
-----------------------
Abstract base class for all market data feeds.
Engine subscribes to BaseFeed — never to concrete feeds.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, List, Optional

from models.signals import Bar, Tick

# Type alias for callbacks
BarCallback = Callable[[Bar], None]
TickCallback = Callable[[Tick], None]


class BaseFeed(ABC):
    """
    Abstract market data feed.
    Provides real-time bars and ticks to the engine.
    """

    def __init__(self, symbols: List[str], timeframe: str = "5min") -> None:
        self._symbols = symbols
        self._timeframe = timeframe
        self._connected: bool = False
        self._bar_callbacks: List[BarCallback] = []
        self._tick_callbacks: List[TickCallback] = []
        self._bar_history: dict[str, List[Bar]] = {s: [] for s in symbols}

    # ──────────────────────────────────────────
    # Connection
    # ──────────────────────────────────────────

    @abstractmethod
    def connect(self) -> bool:
        """Connect to data source. Returns True if successful."""
        ...

    @abstractmethod
    def disconnect(self) -> None:
        """Disconnect cleanly."""
        ...

    @abstractmethod
    def is_connected(self) -> bool:
        """True if data feed is live."""
        ...

    # ──────────────────────────────────────────
    # Data
    # ──────────────────────────────────────────

    @abstractmethod
    def get_ltp(self, symbol: str) -> float:
        """Get last traded price. Returns 0.0 on failure."""
        ...

    @abstractmethod
    def get_history(self, symbol: str, bars: int = 100) -> List[Bar]:
        """Get historical bars for symbol. Returns empty list on failure."""
        ...

    # ──────────────────────────────────────────
    # Callbacks
    # ──────────────────────────────────────────

    def on_bar(self, callback: BarCallback) -> None:
        """Register callback for new bar events."""
        self._bar_callbacks.append(callback)

    def on_tick(self, callback: TickCallback) -> None:
        """Register callback for new tick events."""
        self._tick_callbacks.append(callback)

    def _emit_bar(self, bar: Bar) -> None:
        """Fire all registered bar callbacks."""
        # Store in history
        if bar.symbol in self._bar_history:
            self._bar_history[bar.symbol].append(bar)
            # Keep last 500 bars per symbol
            if len(self._bar_history[bar.symbol]) > 500:
                self._bar_history[bar.symbol] = self._bar_history[bar.symbol][-500:]

        for cb in self._bar_callbacks:
            try:
                cb(bar)
            except Exception as e:
                print(f"Bar callback error for {bar.symbol}: {e}")

    def _emit_tick(self, tick: Tick) -> None:
        """Fire all registered tick callbacks."""
        for cb in self._tick_callbacks:
            try:
                cb(tick)
            except Exception as e:
                print(f"Tick callback error for {tick.symbol}: {e}")

    # ──────────────────────────────────────────
    # Properties
    # ──────────────────────────────────────────

    @property
    def symbols(self) -> List[str]:
        return self._symbols

    @property
    def timeframe(self) -> str:
        return self._timeframe

    @property
    def bar_history(self) -> dict:
        return self._bar_history

    def latest_bar(self, symbol: str) -> Optional[Bar]:
        """Return most recent bar for symbol."""
        hist = self._bar_history.get(symbol, [])
        return hist[-1] if hist else None