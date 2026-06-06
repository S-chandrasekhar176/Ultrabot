"""
backtest/engine.py
------------------
Backtesting engine for UltraBot.
Replays historical bar data through the exact same code path as live trading.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Dict, Optional
from datetime import datetime

import numpy as np
import yfinance as yf

from core.config import Config
from core.state import StateManager
from risk.risk_engine import validate
from broker.paper import PaperBroker
from models.signals import Bar, KronosSignal, TradeSignal, RiskResult, Position
from strategies import load_strategies

logger = logging.getLogger(__name__)

YF_SUFFIX = ".NS"


@dataclass
class BacktestResult:
    """Results of a backtest run."""
    symbol: str
    strategy_name: str
    start_date: str
    end_date: str
    starting_capital: float
    ending_capital: float
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    total_pnl: float
    total_pnl_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    best_trade: float
    worst_trade: float
    risk_blocks: int
    trade_log: List[Dict]


class BacktestEngine:
    """Event-driven backtesting engine."""

    def __init__(self, cfg: Config) -> None:
        # IMPORTANT: Force market open for backtesting
        self.cfg = cfg
        self.cfg.force_market_open = True
        
        self.state = StateManager(cfg.capital, "backtest")
        self.broker = PaperBroker(slippage_pct=cfg.broker.slippage_pct, partial_fill_prob=0.0)
        self.broker.connect()
        self.strategies = load_strategies(cfg)
        self._trade_log: List[Dict] = []
        self._risk_blocks = 0
        self._best_trade = 0.0
        self._worst_trade = 0.0
        logger.info(f"BacktestEngine init | capital=Rs.{cfg.capital:,.0f}")

    def run(
        self,
        symbol: str,
        period: str = "3mo",
        interval: str = "1d",
        strategy_name: Optional[str] = None,
    ) -> BacktestResult:
        """Run backtest for a single symbol."""
        logger.info(f"BACKTEST START | {symbol} | period={period} | interval={interval} | strategy={strategy_name or 'all'}")

        bars = self._download_data(symbol, period, interval)
        if not bars:
            logger.error(f"No data for {symbol}")
            return self._empty_result(symbol, strategy_name or "all")

        logger.info(f"Downloaded {len(bars)} bars for {symbol}")

        # Reset
        self.state = StateManager(self.cfg.capital, "backtest")
        self._trade_log = []
        self._risk_blocks = 0
        self._best_trade = 0.0
        self._worst_trade = 0.0
        self.state.set_warmup_complete()
        self.state.update_vix(15.0)

        strategies = self.strategies
        if strategy_name:
            strategies = [s for s in self.strategies if s.name == strategy_name]
            if not strategies:
                logger.error(f"Strategy '{strategy_name}' not found")
                return self._empty_result(symbol, strategy_name)

        # Replay bars
        warmup_bars = 30
        for i in range(warmup_bars, len(bars)):
            current_bar = bars[i]
            historical_slice = bars[:i+1]
            
            self.state.update_position_price(current_bar.symbol, current_bar.close)
            self.broker.update_ltp(current_bar.symbol, current_bar.close)
            self._check_exits(current_bar)
            
            for strategy in strategies:
                verdict = strategy.evaluate(historical_slice, regime="unknown")
                if verdict.signal is None:
                    continue
                
                signal = verdict.signal
                snapshot = self.state.snapshot()
                result = validate(signal, snapshot, self.cfg)
                
                if not result.passed:
                    self._risk_blocks += 1
                    continue
                
                trade = TradeSignal(
                    symbol=signal.symbol, direction=signal.direction,
                    instrument=signal.instrument, entry=current_bar.close,
                    stop_loss=signal.stop_loss, target=signal.target,
                    quantity=result.adjusted_size, confidence=result.adjusted_confidence,
                    strategy_tag=signal.strategy_tag, pattern=signal.pattern,
                    rationale=signal.rationale,
                )
                
                position = self.broker.place_order(trade)
                if position:
                    self.state.open_position(position)
                    self._trade_log.append({
                        "type": "OPEN", "bar_index": i,
                        "symbol": symbol, "direction": position.direction,
                        "qty": position.quantity, "entry": position.entry_price,
                        "sl": position.stop_loss, "target": position.target,
                        "strategy": position.strategy_tag,
                    })

        # Force close remaining
        last_price = bars[-1].close
        snapshot = self.state.snapshot()
        for sym in list(snapshot.positions.keys()):
            pnl = self.state.close_position(sym, last_price)
            self._track_pnl(pnl)
            self._trade_log.append({
                "type": "FORCE_CLOSE", "symbol": sym,
                "exit": last_price, "pnl": pnl,
            })

        result = self._build_result(symbol, strategies, bars)
        logger.info(f"BACKTEST COMPLETE | {symbol} | Trades: {result.total_trades} | PnL: Rs.{result.total_pnl:+,.2f} ({result.total_pnl_pct:+.2f}%)")
        return result

    def _download_data(self, symbol: str, period: str, interval: str) -> List[Bar]:
        try:
            ticker = yf.Ticker(symbol + YF_SUFFIX)
            df = ticker.history(period=period, interval=interval)
            if df.empty:
                return []
            bars = []
            for idx, row in df.iterrows():
                bars.append(Bar(
                    symbol=symbol,
                    open=round(float(row["Open"]), 2),
                    high=round(float(row["High"]), 2),
                    low=round(float(row["Low"]), 2),
                    close=round(float(row["Close"]), 2),
                    volume=int(row["Volume"]),
                    timestamp=idx.timestamp() if hasattr(idx, "timestamp") else 0,
                    timeframe=interval,
                ))
            return bars
        except Exception as e:
            logger.error(f"Download error for {symbol}: {e}")
            return []

    def _check_exits(self, current_bar: Bar) -> None:
        snapshot = self.state.snapshot()
        for symbol, pos in list(snapshot.positions.items()):
            if pos.symbol != current_bar.symbol:
                continue
            should_close = False
            exit_reason = ""
            exit_price = current_bar.close
            if pos.direction == "LONG":
                if current_bar.low <= pos.stop_loss:
                    should_close = True; exit_reason = "SL_HIT"; exit_price = pos.stop_loss
                elif current_bar.high >= pos.target:
                    should_close = True; exit_reason = "TARGET_HIT"; exit_price = pos.target
            else:
                if current_bar.high >= pos.stop_loss:
                    should_close = True; exit_reason = "SL_HIT"; exit_price = pos.stop_loss
                elif current_bar.low <= pos.target:
                    should_close = True; exit_reason = "TARGET_HIT"; exit_price = pos.target
            if should_close:
                actual_exit = self.broker.close_position(pos, exit_price)
                pnl = self.state.close_position(symbol, actual_exit)
                self._track_pnl(pnl)
                self._trade_log.append({
                    "type": "CLOSE", "symbol": symbol,
                    "direction": pos.direction, "exit": actual_exit,
                    "pnl": pnl, "reason": exit_reason, "strategy": pos.strategy_tag,
                })

    def _track_pnl(self, pnl: float) -> None:
        if pnl > self._best_trade: self._best_trade = pnl
        if pnl < self._worst_trade: self._worst_trade = pnl

    def _build_result(self, symbol: str, strategies, bars: List[Bar]) -> BacktestResult:
        snap = self.state.snapshot()
        strat_names = "+".join(s.name for s in strategies)
        total_pnl = snap.daily_pnl
        total_pnl_pct = (snap.capital - self.cfg.capital) / self.cfg.capital * 100
        max_dd = snap.drawdown_pct()
        pnls = [t.get("pnl", 0) for t in self._trade_log if t.get("type") == "CLOSE"]
        sharpe = float(np.mean(pnls) / np.std(pnls) * np.sqrt(252)) if pnls and np.std(pnls) > 0 else 0.0
        sd = datetime.fromtimestamp(bars[0].timestamp).strftime("%Y-%m-%d") if bars else ""
        ed = datetime.fromtimestamp(bars[-1].timestamp).strftime("%Y-%m-%d") if bars else ""
        return BacktestResult(
            symbol=symbol, strategy_name=strat_names,
            start_date=sd, end_date=ed,
            starting_capital=self.cfg.capital, ending_capital=snap.capital,
            total_trades=snap.trades_today, wins=snap.wins_today, losses=snap.losses_today,
            win_rate=snap.win_rate(), total_pnl=round(total_pnl, 2),
            total_pnl_pct=round(total_pnl_pct, 2), max_drawdown_pct=round(max_dd, 2),
            sharpe_ratio=round(sharpe, 2), best_trade=round(self._best_trade, 2),
            worst_trade=round(self._worst_trade, 2), risk_blocks=self._risk_blocks,
            trade_log=self._trade_log,
        )

    def _empty_result(self, symbol, strategy) -> BacktestResult:
        return BacktestResult(
            symbol=symbol, strategy_name=strategy, start_date="", end_date="",
            starting_capital=self.cfg.capital, ending_capital=self.cfg.capital,
            total_trades=0, wins=0, losses=0, win_rate=0.0,
            total_pnl=0.0, total_pnl_pct=0.0, max_drawdown_pct=0.0,
            sharpe_ratio=0.0, best_trade=0.0, worst_trade=0.0,
            risk_blocks=0, trade_log=[],
        )