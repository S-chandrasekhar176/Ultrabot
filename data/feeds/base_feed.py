"""
data/feeds/base_feed.py
-----------------------
BaseFeed abstract class.
All feeds must extend this. Engine only talks to BaseFeed.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional


@dataclass
class Bar:
    """One OHLCV bar. Universal format for all feeds."""
    symbol:    str
    timestamp: datetime
    open:      float
    high:      float
    low:       float
    close:     float
    volume:    float
    interval:  str = "5m"   # "1m" | "5m" | "15m" | "1d"

    def is_valid(self) -> bool:
        """Basic sanity check."""
        return (
            self.close > 0
            and self.high >= self.low
            and self.high >= self.close
            and self.low  <= self.close
            and self.volume >= 0
        )


@dataclass
class Tick:
    """Live price tick. Used by WebSocket feeds."""
    symbol:    str
    price:     float
    volume:    float
    timestamp: datetime


class BaseFeed(ABC):
    """Abstract market data feed."""

    @abstractmethod
    def get_bars(
        self,
        symbol: str,
        interval: str = "5m",
        limit: int = 400,
    ) -> List[Bar]:
        """
        Fetch historical OHLCV bars.
        Returns list of Bar, newest last. Empty list on failure.
        """
        ...

    @abstractmethod
    def get_ltp(self, symbol: str) -> float:
        """Get last traded price. Returns 0.0 on failure."""
        ...

    @abstractmethod
    def is_live(self) -> bool:
        """True if feed is connected and streaming live data."""
        ...

    @property
    @abstractmethod
    def name(self) -> str:
        """Feed name string e.g. 'yahoo' | 'shoonya'."""
        ...