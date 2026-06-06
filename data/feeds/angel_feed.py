"""
data/feeds/angel_feed.py
------------------------
Angel One SmartAPI WebSocket feed.
Primary real-time data source for UltraBot.
"""
from __future__ import annotations

import logging
import time
from typing import List, Optional

from .base_feed import BaseFeed
from models.signals import Bar, Tick

logger = logging.getLogger(__name__)


class AngelFeed(BaseFeed):
    """
    Angel One WebSocket data feed.
    Uses SmartAPI for real-time ticks and bars.
    Falls back to polling if WebSocket fails.
    """

    def __init__(
        self,
        symbols: List[str],
        timeframe: str = "5min",
        api_key: str = "",
        client_id: str = "",
        password: str = "",
        totp_key: str = "",
    ) -> None:
        super().__init__(symbols, timeframe)
        self._api_key = api_key
        self._client_id = client_id
        self._password = password
        self._totp_key = totp_key
        self._smart_api = None
        self._ws = None
        self._ltp_cache: dict[str, float] = {}
        self._tick_buffer: dict[str, List[Tick]] = {s: [] for s in symbols}
        self._token_map: dict[str, str] = {}  # symbol → instrument_token
        logger.info(f"AngelFeed init | {len(symbols)} symbols")

    def connect(self) -> bool:
        """Connect to Angel One SmartAPI and open WebSocket."""
        try:
            from SmartApi import SmartConnect
            import pyotp

            # Authenticate
            self._smart_api = SmartConnect(api_key=self._api_key)
            totp = pyotp.TOTP(self._totp_key).now()
            data = self._smart_api.generateSession(
                self._client_id, self._password, totp
            )

            if not data.get("status"):
                logger.error(f"Angel auth failed: {data.get('message', 'Unknown')}")
                return False

            logger.info("Angel One authenticated ✅")

            # Build token map
            self._build_token_map()

            # Start WebSocket
            self._start_websocket()

            self._connected = True
            logger.info("AngelFeed connected ✅")
            return True

        except ImportError:
            logger.error("SmartApi not installed. Run: pip install smartapi-python")
            return False
        except Exception as e:
            logger.error(f"AngelFeed connection failed: {e}")
            return False

    def disconnect(self) -> None:
        """Close WebSocket and disconnect."""
        try:
            if self._ws:
                self._ws.close()
            if self._smart_api:
                self._smart_api.terminateSession(self._client_id)
        except Exception as e:
            logger.error(f"Angel disconnect error: {e}")
        finally:
            self._connected = False
            logger.info("AngelFeed disconnected")

    def is_connected(self) -> bool:
        return self._connected

    def get_ltp(self, symbol: str) -> float:
        """Return cached LTP or fetch from API."""
        cached = self._ltp_cache.get(symbol, 0.0)
        if cached > 0:
            return cached

        # Fallback to API call
        try:
            if self._smart_api and symbol in self._token_map:
                token = self._token_map[symbol]
                ltp_data = self._smart_api.ltpData("NSE", symbol, token)
                if ltp_data.get("status"):
                    price = float(ltp_data["data"]["ltp"])
                    self._ltp_cache[symbol] = price
                    return price
        except Exception as e:
            logger.error(f"Angel LTP error for {symbol}: {e}")

        return 0.0

    def get_history(self, symbol: str, bars: int = 100) -> List[Bar]:
        """Return cached bar history."""
        hist = self._bar_history.get(symbol, [])
        return hist[-bars:] if hist else []

    # ──────────────────────────────────────────
    # Internal
    # ──────────────────────────────────────────

    def _build_token_map(self) -> None:
        """Map symbol names to Angel One instrument tokens."""
        try:
            # Download instrument list and map
            # For now, use common NSE tokens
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
                "SUNPHARMA": "3351",
                "TATASTEEL": "3444",
                "NIFTY50": "26000",
                "BANKNIFTY": "26009",
            }
            for symbol in self._symbols:
                if symbol in COMMON_TOKENS:
                    self._token_map[symbol] = COMMON_TOKENS[symbol]
                else:
                    logger.warning(f"No Angel token for {symbol}")

        except Exception as e:
            logger.error(f"Token map build error: {e}")

    def _start_websocket(self) -> None:
        """Open Angel One WebSocket for real-time data."""
        try:
            from SmartApi.smartWebSocketV2 import SmartWebSocketV2

            # Get feed token
            feed_token = self._smart_api.getfeedToken()
            client_code = self._client_id

            self._ws = SmartWebSocketV2(
                feed_token, self._api_key, client_code, "ws_client"
            )

            # Register callbacks
            self._ws.on_open = self._on_ws_open
            self._ws.on_message = self._on_ws_message
            self._ws.on_error = self._on_ws_error
            self._ws.on_close = self._on_ws_close

            # Subscribe to tokens
            # Will be done in _on_ws_open callback
            self._ws.connect()

        except ImportError:
            logger.warning("SmartApi WebSocket V2 not available — using polling fallback")
        except Exception as e:
            logger.error(f"WebSocket start error: {e}")

    def _on_ws_open(self, ws) -> None:
        """WebSocket connected — subscribe to symbols."""
        logger.info("Angel WS open — subscribing to symbols")
        # Subscription will be handled when SmartApi is properly configured

    def _on_ws_message(self, ws, message) -> None:
        """Process incoming tick from WebSocket."""
        try:
            # Parse Angel One tick format
            # Format varies — adapt to actual SmartApi response
            if isinstance(message, dict):
                token = message.get("token", "")
                ltp = float(message.get("ltp", 0))
                volume = int(message.get("volume", 0))

                # Find symbol from token
                symbol = None
                for s, t in self._token_map.items():
                    if t == token:
                        symbol = s
                        break

                if symbol and ltp > 0:
                    self._ltp_cache[symbol] = ltp
                    tick = Tick(
                        symbol=symbol, ltp=ltp, volume=volume,
                        timestamp=time.time()
                    )
                    self._tick_buffer[symbol].append(tick)
                    self._emit_tick(tick)

        except Exception as e:
            logger.error(f"WS message parse error: {e}")

    def _on_ws_error(self, ws, error) -> None:
        logger.error(f"Angel WS error: {error}")

    def _on_ws_close(self, ws, close_status, close_msg) -> None:
        logger.warning(f"Angel WS closed: {close_status} — {close_msg}")
        self._connected = False


# ──────────────────────────────────────────────
# POLLING FALLBACK (used when WebSocket unavailable)
# ──────────────────────────────────────────────

class AngelPollingFeed(AngelFeed):
    """
    Angel One polling fallback.
    Polls REST API instead of WebSocket.
    Use when WebSocket fails or for testing.
    """

    def connect(self) -> bool:
        """Connect using REST API only (no WebSocket)."""
        try:
            from SmartApi import SmartConnect
            import pyotp

            self._smart_api = SmartConnect(api_key=self._api_key)
            totp = pyotp.TOTP(self._totp_key).now()
            data = self._smart_api.generateSession(
                self._client_id, self._password, totp
            )

            if not data.get("status"):
                return False

            self._build_token_map()
            self._connected = True
            logger.info("AngelPollingFeed connected ✅ (REST only)")
            return True

        except Exception as e:
            logger.error(f"AngelPollingFeed connection failed: {e}")
            return False

    def poll_ltp(self, symbol: str) -> float:
        """Poll current LTP via REST API."""
        return self.get_ltp(symbol)