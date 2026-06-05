"""
broker/factory.py
-----------------
get_broker(cfg) -> BrokerBase
Single place that decides which broker to use based on config.
Engine calls this once at startup — never imports concrete brokers directly.
"""
from __future__ import annotations

import logging
from core.config import Config
from broker.base import BrokerBase

logger = logging.getLogger(__name__)

# Broker mode -> description
BROKER_MODES = {
    "paper":       "Yahoo/data feed + simulated execution",
    "s_mode":      "Shoonya WebSocket data + simulated execution",
    "angel_paper": "Angel One WebSocket data + simulated execution",
    "live":        "Shoonya data + Shoonya live execution",
    "dual":        "Angel One data + Shoonya live execution",
    "hybrid":      "Angel One data + Angel One live execution",
}


def get_broker(cfg: Config) -> BrokerBase:
    """
    Return the correct broker instance based on cfg.broker.mode.
    Raises ValueError for unknown modes.
    """
    mode = cfg.broker.mode.lower().strip()
    logger.info(f"Broker factory: mode={mode} | {BROKER_MODES.get(mode, 'unknown')}")

    if mode == "paper":
        from broker.paper import PaperBroker
        return PaperBroker(
            slippage_pct=cfg.broker.slippage_pct,
            partial_fill_prob=cfg.broker.partial_fill_prob,
        )

    if mode == "s_mode":
        from broker.paper import PaperBroker
        # S-Mode uses Shoonya WS for data but paper execution
        # Data feed is handled separately in engine — broker is still paper
        logger.info("S-Mode: Shoonya WS data feed will be used. Execution is simulated.")
        return PaperBroker(
            slippage_pct=cfg.broker.slippage_pct,
            partial_fill_prob=cfg.broker.partial_fill_prob,
        )

    if mode == "angel_paper":
        from broker.angel_paper import AngelPaperBroker
        return AngelPaperBroker(
            api_key=cfg.angel_api_key,
            client_id=cfg.angel_client_id,
            password=cfg.angel_password,
            totp_key=cfg.angel_totp_key,
            slippage_pct=cfg.broker.slippage_pct,
        )

    if mode == "live":
        from broker.shoonya_live import ShoonyaLiveBroker
        return ShoonyaLiveBroker(
            user=cfg.shoonya_user,
            password=cfg.shoonya_password,
            totp_key=cfg.shoonya_totp_key,
        )

    if mode == "dual":
        from broker.dual_broker import DualBroker
        return DualBroker(
            angel_api_key=cfg.angel_api_key,
            angel_client_id=cfg.angel_client_id,
            angel_password=cfg.angel_password,
            angel_totp_key=cfg.angel_totp_key,
            shoonya_user=cfg.shoonya_user,
            shoonya_password=cfg.shoonya_password,
            shoonya_totp_key=cfg.shoonya_totp_key,
        )

    if mode == "hybrid":
        from broker.hybrid_broker import HybridBroker
        return HybridBroker(
            api_key=cfg.angel_api_key,
            client_id=cfg.angel_client_id,
            password=cfg.angel_password,
            totp_key=cfg.angel_totp_key,
        )

    raise ValueError(
        f"Unknown broker mode: '{mode}'. "
        f"Valid modes: {list(BROKER_MODES.keys())}"
    )