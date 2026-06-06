"""
strategies/base.py
------------------
BaseStrategy abstract class.
All strategies implement evaluate() and return a verdict.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional

from models.signals import Bar, KronosSignal


@dataclass
class StrategyVerdict:
    """Output of a strategy evaluation."""
    strategy_name: str
    signal: Optional[KronosSignal]  # None if no trade
    score: float          # 0.0–1.0 how strong the setup is
    reasoning: str
    weight: float = 1.0


class BaseStrategy(ABC):
    """
    Abstract trading strategy.
    Each strategy evaluates bars and returns a verdict.
    """

    def __init__(self, name: str, weight: float = 1.0) -> None:
        self.name = name
        self.weight = weight
        self._enabled = True

    @abstractmethod
    def evaluate(self, bars: List[Bar], regime: str = "unknown") -> StrategyVerdict:
        """
        Evaluate current market data and return a verdict.
        verdict.signal is None if no trade, KronosSignal if trade.
        """
        ...

    @property
    def enabled(self) -> bool:
        return self._enabled

    @enabled.setter
    def enabled(self, value: bool) -> None:
        self._enabled = value

    def _no_trade(self, reason: str) -> StrategyVerdict:
        """Helper: return a no-trade verdict."""
        return StrategyVerdict(
            strategy_name=self.name,
            signal=None,
            score=0.0,
            reasoning=reason,
            weight=self.weight,
        )