"""
strategies/market_making.py
---------------------------
Market making strategy.
Disabled by default. For providing liquidity and capturing bid-ask spread.
"""
from __future__ import annotations

import logging
from typing import List

from .base import BaseStrategy, StrategyVerdict

logger = logging.getLogger(__name__)


class MarketMakingStrategy(BaseStrategy):
    """
    Market making strategy.
    Currently disabled. Will place limit orders on both sides of the book.
    """

    def __init__(self, weight: float = 0.3) -> None:
        super().__init__(name="market_making", weight=weight)

    def evaluate(self, bars: List, regime: str = "unknown") -> StrategyVerdict:
        return self._no_trade("Market making strategy not yet implemented")