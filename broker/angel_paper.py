"""
Angel One data + paper execution (stubs).
"""

import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional

from .base import BrokerBase

logger = logging.getLogger(__name__)


@dataclass
class AngelPaperOrder:
    """Order dataclass for paper execution."""
    symbol: str
    quantity: int
    price: Optional[float]
    order_type: str


class AngelPaperBroker(BrokerBase):
    """Paper broker using Angel One data (stub)."""

    def __init__(self, slippage_pct: Optional[float] = None, config: Optional[Dict[str, Any]] = None) -> None:
        """Initialize paper broker reading slippage from env or config."""
        self.slippage_pct = slippage_pct if slippage_pct is not None else float(os.environ.get("ANGEL_SLIPPAGE_PCT", "0.0"))
        self.config = config or {}

    def place_order(self, order: AngelPaperOrder) -> Any:
        """Simulate placing an order on paper (stub)."""
        raise NotImplementedError("AngelPaperBroker.place_order not implemented.")
