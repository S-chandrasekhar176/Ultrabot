"""
strategies/stat_arb.py
----------------------
Statistical arbitrage strategy.
Disabled by default. For pairs trading.
"""
from __future__ import annotations

import logging
import numpy as np
from typing import List

from .base import BaseStrategy, StrategyVerdict

logger = logging.getLogger(__name__)


class StatArbStrategy(BaseStrategy):
    """
    Statistical arbitrage / pairs trading strategy.
    Currently disabled. Will be implemented for correlated pairs.
    """

    def __init__(self, weight: float = 0.5) -> None:
        super().__init__(name="stat_arb", weight=weight)

    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        return self._no_trade("Stat arb strategy not yet implemented")