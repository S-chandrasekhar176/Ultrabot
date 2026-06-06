"""
broker/hybrid_broker.py
-----------------------
Hybrid broker: Angel One data + Angel One execution (Stub).
"""
from __future__ import annotations
import logging
from typing import Optional
from .base import BrokerBase
from models.signals import TradeSignal, Position

logger = logging.getLogger(__name__)

class HybridBroker(BrokerBase):
    def __init__(self, cfg=None) -> None:
        self._connected = False
    
    def connect(self) -> bool:
        logger.warning("HybridBroker.connect() — STUB")
        self._connected = True
        return True
    
    def disconnect(self) -> None:
        self._connected = False
    
    def place_order(self, trade: TradeSignal) -> Optional[Position]:
        logger.warning("HybridBroker.place_order() — STUB")
        return None
    
    def close_position(self, position: Position, exit_price: float) -> float:
        logger.warning("HybridBroker.close_position() — STUB")
        return exit_price
    
    def get_ltp(self, symbol: str) -> float:
        return 0.0
    
    def is_connected(self) -> bool:
        return self._connected
    
    @property
    def mode(self) -> str:
        return "hybrid"