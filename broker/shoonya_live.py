"""
broker/shoonya_live.py
----------------------
Shoonya live broker (Stub for future implementation).
"""
from __future__ import annotations
import logging
from typing import Optional
from .base import BrokerBase
from models.signals import TradeSignal, Position

logger = logging.getLogger(__name__)

class ShoonyaLiveBroker(BrokerBase):
    """Shoonya live trading broker."""
    def __init__(self, cfg=None) -> None:
        self._connected = False
    
    def connect(self) -> bool:
        logger.warning("ShoonyaLiveBroker.connect() — STUB")
        self._connected = True
        return True
    
    def disconnect(self) -> None:
        self._connected = False
    
    def place_order(self, trade: TradeSignal) -> Optional[Position]:
        logger.warning("ShoonyaLiveBroker.place_order() — STUB")
        return None
    
    def close_position(self, position: Position, exit_price: float) -> float:
        logger.warning("ShoonyaLiveBroker.close_position() — STUB")
        return exit_price
    
    def get_ltp(self, symbol: str) -> float:
        return 0.0
    
    def is_connected(self) -> bool:
        return self._connected
    
    @property
    def mode(self) -> str:
        return "live"