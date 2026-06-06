"""
data/feeds/shoonya_feed.py
--------------------------
Shoonya (Finvasia) WebSocket feed.
Backup real-time data source.
"""
from __future__ import annotations

import logging
import time
from typing import List, Optional

from .base_feed import BaseFeed
from models.signals import Bar, Tick

logger = logging.getLogger(__name__)


class ShoonyaFeed(BaseFeed):
    """
    Shoonya WebSocket data feed.
    Backup feed when Angel One is unavailable.
    Uses NorenRestApi for connection and WebSocket for data.
    """

    def __init__(
        self,
        symbols: List[str],
        timeframe: str = "5min",
        user: str = "",
        password: str = "",
        totp_key: str = "",
    ) -> None:
        super().__init__(symbols, timeframe)
        self._user = user
        self._password = password
        self._totp_key = totp_key
        self._api = None
        self._ltp_cache: dict[str, float] = {}
        self._token_map: dict[str, str] = {}
        logger.info(f"ShoonyaFeed init | {len(symbols)} symbols")

    def connect(self) -> bool:
        """Connect to Shoonya API."""
        try:
            import NorenRestApi as NorenApi
            import pyotp

            self._api = NorenApi.Horizon()

            # Generate TOTP
            totp = ""
            if self._totp_key:
                totp = pyotp.TOTP(self._totp_key).now()

            # Login
            ret = self._api.set_session(
                userid=self._user,
                password=self._password,
                usertoken="",  # Will be set by set_session
            )

            # Alternative login method
            login_data = {
                "source": "API",
                "userid": self._user,
                "password": self._password,
                "totp": totp,
            }

            # Try direct login
            ret = self._api.login(login_data)

            if ret is None or (isinstance(ret, dict) and ret.get("stat") != "Ok"):
                logger.error(f"Shoonya login failed: {ret}")
                return False

            logger.info("Shoonya authenticated ✅")
            self._build_token_map()

            # Start WebSocket
            self._start_websocket()

            self._connected = True
            logger.info("ShoonyaFeed connected ✅")
            return True

        except ImportError:
            logger.error("NorenRestApi not installed. Run: pip install NorenRestApi")
            return False
        except Exception as e:
            logger.error(f"ShoonyaFeed connection failed: {e}")
            return False

    def disconnect(self) -> None:
        try:
            if self._api:
                self._api.logout()
        except Exception as e:
            logger.error(f"Shoonya disconnect error: {e}")
        finally:
            self._connected = False
            logger.info("ShoonyaFeed disconnected")

    def is_connected(self) -> bool:
        return self._connected

    def get_ltp(self, symbol: str) -> float:
        """Get LTP from cache or API."""
        cached = self._ltp_cache.get(symbol, 0.0)
        if cached > 0:
            return cached

        try:
            if self._api and symbol in self._token_map:
                ret = self._api.get_quotes(
                    exch="NSE",
                    token=self._token_map[symbol],
                )
                if ret and isinstance(ret, dict):
                    price = float(ret.get("lp", 0))
                    if price > 0:
                        self._ltp_cache[symbol] = price
                        return price
        except Exception as e:
            logger.error(f"Shoonya LTP error for {symbol}: {e}")

        return 0.0

    def get_history(self, symbol: str, bars: int = 100) -> List[Bar]:
        """Return cached history or fetch from API."""
        hist = self._bar_history.get(symbol, [])
        if hist:
            return hist[-bars:]

        # Try fetching from API
        try:
            if self._api and symbol in self._token_map:
                ret = self._api.get_time_price_series(
                    exch="NSE",
                    token=self._token_map[symbol],
                    starttime=int(time.time()) - 86400 * 5,  # 5 days
                    interval="5",
                )
                if ret and isinstance(ret, list):
                    bars_list = []
                    for item in ret:
                        bar = Bar(
                            symbol=symbol,
                            open=float(item.get("into", 0)),
                            high=float(item.get("inth", 0)),
                            low=float(item.get("intl", 0)),
                            close=float(item.get("intc", 0)),
                            volume=int(item.get("v", 0)),
                            timestamp=float(item.get("ssboe", 0)),
                            timeframe=self._timeframe,
                        )
                        bars_list.append(bar)
                    self._bar_history[symbol] = bars_list[-500:]
                    return bars_list[-bars:]
        except Exception as e:
            logger.error(f"Shoonya history error for {symbol}: {e}")

        return []

    # ──────────────────────────────────────────
    # Internal
    # ──────────────────────────────────────────

    def _build_token_map(self) -> None:
        """Map symbols to Shoonya instrument tokens."""
        COMMON_TOKENS = {
            "RELIANCE": "2885",
            "TCS": "11536",
            "INFY": "1594",
            "HDFCBANK": "1333",
            "ICICIBANK": "4963",
            "SBIN": "3045",
            "KOTAKBANK": "492",
            "TATAMOTORS": "3456",
            "ITC": "1660",
            "HINDUNILVR": "3518",
        }
        for symbol in self._symbols:
            self._token_map[symbol] = COMMON_TOKENS.get(symbol, "")
            if not self._token_map[symbol]:
                logger.warning(f"No Shoonya token for {symbol}")

    def _start_websocket(self) -> None:
        """Start Shoonya WebSocket for real-time data."""
        try:
            # Shoonya WebSocket integration
            # Will be implemented with full Shoonya SDK
            logger.info("Shoonya WebSocket — initializing (stub)")
        except Exception as e:
            logger.error(f"Shoonya WS start error: {e}")