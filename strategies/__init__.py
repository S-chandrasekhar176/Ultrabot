"""
strategies/__init__.py
----------------------
Strategy registry and loader.
"""
from __future__ import annotations
import logging
from typing import Dict, List

from .base import BaseStrategy, StrategyVerdict
from .momentum import MomentumStrategy
from .mean_reversion import MeanReversionStrategy
from .supertrend import SupertrendStrategy
from .vwap_strategy import VWAPStrategy
from .opening_range_breakout import OpeningRangeBreakoutStrategy
from .breakout import BreakoutStrategy
from .rsi_divergence import RSIDivergenceStrategy
from .stat_arb import StatArbStrategy
from .market_making import MarketMakingStrategy

logger = logging.getLogger(__name__)

# Map of strategy names to classes
STRATEGY_REGISTRY: Dict[str, type] = {
    "momentum": MomentumStrategy,
    "mean_reversion": MeanReversionStrategy,
    "supertrend": SupertrendStrategy,
    "vwap": VWAPStrategy,
    "opening_range_breakout": OpeningRangeBreakoutStrategy,
    "breakout": BreakoutStrategy,
    "rsi_divergence": RSIDivergenceStrategy,
    "stat_arb": StatArbStrategy,
    "market_making": MarketMakingStrategy,
}


def load_strategies(cfg) -> List[BaseStrategy]:
    """
    Load and instantiate enabled strategies from config.
    Returns list of BaseStrategy instances ready for evaluation.
    """
    strategies = []
    
    # If no strategies in config, load defaults
    if not hasattr(cfg, 'strategies') or not cfg.strategies:
        for name, cls in STRATEGY_REGISTRY.items():
            strategies.append(cls())
        return strategies

    for name, strat_cfg in cfg.strategies.items():
        if name not in STRATEGY_REGISTRY:
            logger.warning(f"Unknown strategy in config: {name}")
            continue
        
        if not strat_cfg.enabled:
            logger.info(f"Strategy disabled: {name}")
            continue
            
        cls = STRATEGY_REGISTRY[name]
        instance = cls(weight=strat_cfg.weight)
        strategies.append(instance)
        logger.info(f"Loaded strategy: {name} (weight={strat_cfg.weight})")

    if not strategies:
        logger.warning("No strategies enabled! Loading momentum as default.")
        strategies.append(MomentumStrategy())

    return strategies