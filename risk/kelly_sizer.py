"""
risk/kelly_sizer.py
-------------------
Kelly criterion position sizing.
Pure function — no side effects.
"""
from __future__ import annotations
import logging
from core.config import Config
from models.signals import BotState, KronosSignal

logger = logging.getLogger(__name__)

def calculate_size(signal: KronosSignal, state: BotState, cfg: Config) -> float:
    """
    Calculate position size using fractional Kelly criterion.
    Returns number of shares/lots to trade. Minimum 1.
    """
    if signal.entry <= 0 or signal.stop_loss <= 0:
        return 1.0
    risk_per_share = abs(signal.entry - signal.stop_loss)
    reward_per_share = abs(signal.target - signal.entry)
    if risk_per_share == 0:
        return 1.0
    win_prob = signal.confidence
    loss_prob = 1.0 - win_prob
    rr = reward_per_share / risk_per_share
    kelly = (win_prob * rr - loss_prob) / rr
    fractional_kelly = kelly * 0.25  # quarter Kelly — conservative
    fractional_kelly = max(0.01, min(fractional_kelly, 0.10))  # cap 1–10% capital
    capital_to_risk = state.capital * fractional_kelly
    shares = capital_to_risk / risk_per_share
    shares = max(1.0, min(shares, state.capital * 0.20 / signal.entry))
    logger.debug(
        f"Kelly size | {signal.symbol} | kelly={kelly:.3f} | "
        f"fractional={fractional_kelly:.3f} | shares={shares:.0f}"
    )
    return round(shares, 0)