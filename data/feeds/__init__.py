"""
data/feeds/__init__.py
----------------------
Feed factory and convenience imports.
"""
from __future__ import annotations
import logging
from typing import List, Optional

from .base_feed import BaseFeed
from .yahoo_feed import YahooFeed

logger = logging.getLogger(__name__)


def create_feed(
    mode: str,
    symbols: List[str],
    timeframe: str = "5min",
    cfg=None,
) -> BaseFeed:
    """
    Create the appropriate data feed based on broker mode.

    Modes:
        paper       → YahooFeed (works anytime)
        s_mode      → ShoonyaFeed (Shoonya WebSocket)
        angel_paper → AngelFeed (Angel One WebSocket)
        live        → ShoonyaFeed
        dual        → AngelFeed
        hybrid      → AngelFeed
    """
    if mode in ("paper",):
        feed = YahooFeed(symbols=symbols, timeframe=timeframe)
        logger.info(f"Feed factory → YahooFeed (mode={mode})")
        return feed

    if mode in ("s_mode", "live"):
        from .shoonya_feed import ShoonyaFeed
        feed = ShoonyaFeed(
            symbols=symbols,
            timeframe=timeframe,
            user=cfg.shoonya_user if cfg else "",
            password=cfg.shoonya_password if cfg else "",
            totp_key=cfg.shoonya_totp_key if cfg else "",
        )
        logger.info(f"Feed factory → ShoonyaFeed (mode={mode})")
        return feed

    if mode in ("angel_paper", "dual", "hybrid"):
        from .angel_feed import AngelFeed
        feed = AngelFeed(
            symbols=symbols,
            timeframe=timeframe,
            api_key=cfg.angel_api_key if cfg else "",
            client_id=cfg.angel_client_id if cfg else "",
            password=cfg.angel_password if cfg else "",
            totp_key=cfg.angel_totp_key if cfg else "",
        )
        logger.info(f"Feed factory → AngelFeed (mode={mode})")
        return feed

    raise ValueError(f"Unknown mode for feed: '{mode}'")