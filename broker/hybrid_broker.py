"""
Hybrid broker with primary/fallback execution (stubs).
"""

import logging
from typing import Any, Dict, Optional

from .base import BrokerBase

logger = logging.getLogger(__name__)


class HybridBroker(BrokerBase):
    """Broker that falls back to a secondary broker if primary fails (stub)."""

    def __init__(self, primary: BrokerBase, fallback: BrokerBase, config: Optional[Dict[str, Any]] = None) -> None:
        """Initialize HybridBroker with primary and fallback brokers."""
        self.primary = primary
        self.fallback = fallback
        self.config = config or {}

    def place_order(self, order: Any) -> Any:
        """Attempt to place order on primary, else fallback (stub)."""
        raise NotImplementedError("HybridBroker.place_order not implemented.")
