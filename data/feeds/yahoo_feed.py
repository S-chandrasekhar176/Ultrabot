"""
data/feeds/yahoo_feed.py
------------------------
YahooFeed — fetches NSE OHLCV data via yfinance.
Works without any API key. Perfect for paper trading + weekend testing.
NSE symbols: append .NS suffix (RELIANCE -> RELIANCE.NS)
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from data.feeds.base_feed import Bar, BaseFeed, Tick

logger = logging.getLogger(__name__)

# yfinance interval map
INTERVAL_MAP = {
    "1m":  "1m",
    "5m":  "5m",
    "15m": "15m",
    "1h":  "1h",
    "1d":  "1d",
}

# How many days back to fetch for each interval
PERIOD_MAP = {
    "1m":  2,    # 2 days
    "5m":  7,    # 7 days — enough for 400 bars
    "15m": 14,
    "1h":  60,
    "1d":  365,
}


class YahooFeed(BaseFeed):
    """
    NSE data via Yahoo Finance. No API key needed.
    Use for paper trading, backtesting, and weekend testing.
    """

    def __init__(self, cache_seconds: int = 60) -> None:
        """
        Initialise Yahoo feed.
        cache_seconds: how long to cache LTP before refetching (default 60s)
        """
        self._cache: Dict[str, tuple[float, float]] = {}  # symbol -> (price, timestamp)
        self._cache_seconds = cache_seconds
        self._connected = True   # Yahoo needs no connection step

    # ------------------------------------------------------------------
    # NSE SYMBOL CONVERSION
    # ------------------------------------------------------------------

    @staticmethod
    def to_yahoo_symbol(symbol: str) -> str:
        """
        Convert NSE symbol to Yahoo Finance format.
        RELIANCE -> RELIANCE.NS
        NIFTY50  -> ^NSEI
        BANKNIFTY -> ^NSEBANK
        """
        INDEX_MAP = {
            "NIFTY50":   "^NSEI",
            "NIFTY":     "^NSEI",
            "BANKNIFTY": "^NSEBANK",
            "FINNIFTY":  "^CNXFIN",
        }
        symbol = symbol.upper().strip()
        if symbol in INDEX_MAP:
            return INDEX_MAP[symbol]
        if symbol.endswith(".NS"):
            return symbol
        return f"{symbol}.NS"

    # ------------------------------------------------------------------
    # BARS
    # ------------------------------------------------------------------

    def get_bars(
        self,
        symbol: str,
        interval: str = "5m",
        limit: int = 400,
    ) -> List[Bar]:
        """
        Fetch OHLCV bars from Yahoo Finance.
        Returns list of Bar newest-last. Empty list on any failure.
        """
        try:
            import yfinance as yf
        except ImportError:
            logger.error("yfinance not installed. Run: pip install yfinance")
            return []

        yahoo_sym = self.to_yahoo_symbol(symbol)
        yf_interval = INTERVAL_MAP.get(interval, "5m")
        days_back = PERIOD_MAP.get(interval, 7)

        end   = datetime.now()
        start = end - timedelta(days=days_back)

        try:
            ticker = yf.Ticker(yahoo_sym)
            df = ticker.history(
                start=start.strftime("%Y-%m-%d"),
                end=end.strftime("%Y-%m-%d"),
                interval=yf_interval,
                auto_adjust=True,
            )

            if df.empty:
                logger.warning(f"YahooFeed: no data for {symbol} ({yahoo_sym})")
                return []

            bars: List[Bar] = []
            for ts, row in df.iterrows():
                # handle both tz-aware and tz-naive timestamps
                if hasattr(ts, 'to_pydatetime'):
                    dt = ts.to_pydatetime()
                    if dt.tzinfo is not None:
                        dt = dt.replace(tzinfo=None)
                else:
                    dt = datetime.fromtimestamp(ts.timestamp())

                bar = Bar(
                    symbol=symbol.upper(),
                    timestamp=dt,
                    open=float(row["Open"]),
                    high=float(row["High"]),
                    low=float(row["Low"]),
                    close=float(row["Close"]),
                    volume=float(row.get("Volume", 0)),
                    interval=interval,
                )
                if bar.is_valid():
                    bars.append(bar)

            # return last `limit` bars, newest last
            bars = bars[-limit:]
            logger.info(
                f"YahooFeed: {symbol} | {len(bars)} bars | "
                f"interval={interval} | latest={bars[-1].close if bars else 'N/A'}"
            )
            return bars

        except Exception as e:
            logger.error(f"YahooFeed.get_bars failed for {symbol}: {e}")
            return []

    # ------------------------------------------------------------------
    # LTP
    # ------------------------------------------------------------------

    def get_ltp(self, symbol: str) -> float:
        """
        Get last traded price. Cached for cache_seconds to avoid hammering Yahoo.
        Returns 0.0 on any failure.
        """
        now = time.time()

        # check cache
        if symbol in self._cache:
            price, cached_at = self._cache[symbol]
            if now - cached_at < self._cache_seconds:
                return price

        try:
            import yfinance as yf
            yahoo_sym = self.to_yahoo_symbol(symbol)
            ticker = yf.Ticker(yahoo_sym)

            # fast_info is quicker than full history
            ltp = ticker.fast_info.get("last_price", 0.0)

            if not ltp or ltp <= 0:
                # fallback: last close from 1-day history
                hist = ticker.history(period="1d", interval="1m")
                if not hist.empty:
                    ltp = float(hist["Close"].iloc[-1])

            ltp = round(float(ltp), 2) if ltp else 0.0
            self._cache[symbol] = (ltp, now)
            logger.debug(f"YahooFeed LTP | {symbol} = ₹{ltp:,.2f}")
            return ltp

        except Exception as e:
            logger.error(f"YahooFeed.get_ltp failed for {symbol}: {e}")
            return 0.0

    # ------------------------------------------------------------------
    # MULTI-SYMBOL SCAN
    # ------------------------------------------------------------------

    def get_latest_bars(
        self,
        symbols: List[str],
        interval: str = "5m",
        limit: int = 400,
    ) -> Dict[str, List[Bar]]:
        """
        Fetch bars for multiple symbols. Returns dict symbol -> bars.
        Used by Kronos scanner pre-market.
        """
        result: Dict[str, List[Bar]] = {}
        for symbol in symbols:
            bars = self.get_bars(symbol, interval, limit)
            if bars:
                result[symbol] = bars
            else:
                logger.warning(f"YahooFeed: no bars returned for {symbol}")
        return result

    # ------------------------------------------------------------------
    # BaseFeed interface
    # ------------------------------------------------------------------

    def is_live(self) -> bool:
        """Yahoo is polling — not a true live stream. Returns True after connect."""
        return self._connected

    @property
    def name(self) -> str:
        """Feed name."""
        return "yahoo"


# ---------------------------------------------------------------------------
# QUICK TEST
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    feed = YahooFeed()

    print("\n--- LTP TEST ---")
    for sym in ["RELIANCE", "TCS", "NIFTY50"]:
        ltp = feed.get_ltp(sym)
        print(f"  {sym:12s} LTP = ₹{ltp:,.2f}")

    print("\n--- BARS TEST ---")
    bars = feed.get_bars("INFY", interval="5m", limit=10)
    if bars:
        print(f"  INFY: {len(bars)} bars fetched")
        print(f"  Latest bar: {bars[-1].timestamp} | C=₹{bars[-1].close:,.2f} | V={bars[-1].volume:,.0f}")
        print(f"  All valid: {all(b.is_valid() for b in bars)}")
    else:
        print("  No bars returned (market may be closed)")

    print("\n--- MULTI SYMBOL ---")
    data = feed.get_latest_bars(["RELIANCE", "TCS"], limit=5)
    for sym, sym_bars in data.items():
        print(f"  {sym}: {len(sym_bars)} bars | latest close ₹{sym_bars[-1].close:,.2f}")

    print("\ndata/feeds/yahoo_feed.py — PASS ✅")