"""
broker/base.py
--------------
BrokerBase abstract class.
Every broker implementation must extend this.
Engine only talks to BrokerBase — never to concrete brokers directly.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Optional
from models.signals import TradeSignal, Position


class BrokerBase(ABC):
    """Abstract broker. One interface — many implementations."""

    @abstractmethod
    def connect(self) -> bool:
        """Connect to broker. Returns True if successful."""
        ...

    @abstractmethod
    def disconnect(self) -> None:
        """Disconnect cleanly."""
        ...

    @abstractmethod
    def place_order(self, trade: TradeSignal) -> Optional[Position]:
        """
        Place order. Returns Position if filled, None if rejected.
        Never raises — catches all broker errors internally.
        """
        ...

    @abstractmethod
    def close_position(self, position: Position, exit_price: float) -> float:
        """
        Close open position. Returns actual exit price achieved.
        Never raises — catches all broker errors internally.
        """
        ...

    @abstractmethod
    def get_ltp(self, symbol: str) -> float:
        """Get last traded price for symbol. Returns 0.0 on failure."""
        ...

    @abstractmethod
    def is_connected(self) -> bool:
        """True if broker connection is live."""
        ...

    @property
    @abstractmethod
    def mode(self) -> str:
        """Return broker mode string: paper | live | dual | angel_paper etc."""
        