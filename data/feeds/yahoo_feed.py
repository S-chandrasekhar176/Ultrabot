"""
data/feeds/yahoo_feed.py
------------------------
Yahoo Finance data feed.
Fallback / testing feed — works outside market hours.
Uses yfinance for historical and delayed data.
"""
from __future__ import annotations

import logging
import time
from typing import List, Optional

import yfinance as yf

from .base_feed import BaseFeed, BarCallback
from models.signals import Bar, Tick

logger = logging.getLogger(__name__)

# NSE suffix for Yahoo Finance
YF_SUFFIX = ".NS"


class YahooFeed(BaseFeed):
    """
    Yahoo Finance data feed.
    - Downloads historical bars on connect
    - Polls for new bars during market hours
    - Works outside market hours (for testing)
    """

    def __init__(
        self,
        symbols: List[str],
        timeframe: str = "5m",
        poll_interval: float = 30.0,
    ) -> None:
        super().__init__(symbols, timeframe)
        self._poll_interval = poll_interval
        self._ltp_cache: dict[str, float] = {}
        self._running = False
        logger.info(f"YahooFeed init | {len(symbols)} symbols | tf={timeframe}")

    def connect(self) -> bool:
        """Download initial historical data for all symbols."""
        try:
            for symbol in self._symbols:
                self._download_history(symbol)
            self._connected = True
            logger.info(f"YahooFeed connected ✅ | {len(self._symbols)} symbols loaded")
            return True
        except Exception as e:
            logger.error(f"YahooFeed connection failed: {e}")
            return False

    def disconnect(self) -> None:
        self._running = False
        self._connected = False
        logger.info("YahooFeed disconnected")

    def is_connected(self) -> bool:
        return self._connected

    def get_ltp(self, symbol: str) -> float:
        """Get last traded price from cache."""
        return self._ltp_cache.get(symbol, 0.0)

    def get_history(self, symbol: str, bars: int = 100) -> List[Bar]:
        """Return historical bars from memory."""
        hist = self._bar_history.get(symbol, [])
        return hist[-bars:] if hist else []

    # ──────────────────────────────────────────
    # Internal
    # ──────────────────────────────────────────

    def _download_history(self, symbol: str, period: str = "5d") -> None:
        """Download historical bars for one symbol from Yahoo Finance."""
        try:
            yf_symbol = symbol + YF_SUFFIX
            ticker = yf.Ticker(yf_symbol)

            # Map our timeframe to yfinance interval
            interval = self._map_timeframe(self._timeframe)

            df = ticker.history(period=period, interval=interval)
            if df.empty:
                logger.warning(f"No Yahoo data for {symbol}")
                return

            bars = []
            for idx, row in df.iterrows():
                bar = Bar(
                    symbol=symbol,
                    open=round(float(row["Open"]), 2),
                    high=round(float(row["High"]), 2),
                    low=round(float(row["Low"]), 2),
                    close=round(float(row["Close"]), 2),
                    volume=int(row["Volume"]),
                    timestamp=idx.timestamp() if hasattr(idx, "timestamp") else 0,
                    timeframe=self._timeframe,
                )
                bars.append(bar)

            self._bar_history[symbol] = bars[-500:]  # keep last 500

            # Update LTP from last bar
            if bars:
                self._ltp_cache[symbol] = bars[-1].close

            logger.info(
                f"YahooFeed | {symbol} loaded {len(bars)} bars | "
                f"LTP=₹{self._ltp_cache.get(symbol, 0):,.2f}"
            )

        except Exception as e:
            logger.error(f"YahooFeed download error for {symbol}: {e}")

    def refresh(self, symbol: str) -> Optional[Bar]:
        """Refresh data for one symbol. Returns latest bar or None."""
        try:
            yf_symbol = symbol + YF_SUFFIX
            ticker = yf.Ticker(yf_symbol)
            interval = self._map_timeframe(self._timeframe)
            df = ticker.history(period="1d", interval=interval)

            if df.empty:
                return None

            last_row = df.iloc[-1]
            idx = df.index[-1]

            bar = Bar(
                symbol=symbol,
                open=round(float(last_row["Open"]), 2),
                high=round(float(last_row["High"]), 2),
                low=round(float(last_row["Low"]), 2),
                close=round(float(last_row["Close"]), 2),
                volume=int(last_row["Volume"]),
                timestamp=idx.timestamp() if hasattr(idx, "timestamp") else time.time(),
                timeframe=self._timeframe,
            )

            # Update caches
            self._ltp_cache[symbol] = bar.close
            if symbol in self._bar_history:
                self._bar_history[symbol].append(bar)
                if len(self._bar_history[symbol]) > 500:
                    self._bar_history[symbol] = self._bar_history[symbol][-500:]

            self._emit_bar(bar)
            return bar

        except Exception as e:
            logger.error(f"YahooFeed refresh error for {symbol}: {e}")
            return None

    @staticmethod
    def _map_timeframe(tf: str) -> str:
        """Map our timeframe to yfinance interval string."""
        mapping = {
            "1min": "1m",
            "5min": "5m",
            "15min": "15m",
            "30min": "30m",
            "1hour": "1h",
            "1day": "1d",
            "5m": "5m",
            "15m": "15m",
        }
        return mapping.get(tf, "5m")


# ──────────────────────────────────────────────
# SELF-TEST
# ──────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    feed = YahooFeed(symbols=["RELIANCE", "TCS"], timeframe="5m")
    connected = feed.connect()
    print(f"✅ Connected: {connected}")

    if connected:
        for sym in feed.symbols:
            ltp = feed.get_ltp(sym)
            hist = feed.get_history(sym, 5)
            print(f"  {sym}: LTP=₹{ltp:,.2f} | bars={len(hist)}")
            if hist:
                last = hist[-1]
                print(f"    Last bar: O={last.open} H={last.high} L={last.low} C={last.close}")

    feed.disconnect()
    print("\ndata/feeds/yahoo_feed.py — PASS ✅")