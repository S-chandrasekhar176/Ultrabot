"""
backtest/runner.py
------------------
CLI runner for backtesting.
Usage: python -m backtest.runner --symbol RELIANCE --strategy momentum --period 1mo
"""
from __future__ import annotations

import argparse
import logging
import sys

from core.config import load_config
from backtest.engine import BacktestEngine


def run_backtest():
    parser = argparse.ArgumentParser(description="UltraBot Backtester")
    parser.add_argument("--symbol", default="RELIANCE", help="NSE symbol (e.g. RELIANCE, TCS)")
    parser.add_argument("--strategy", default=None, help="Strategy name (default: all enabled)")
    parser.add_argument("--period", default="1mo", help="Yahoo period: 5d, 1mo, 3mo, 6mo, 1y")
    parser.add_argument("--interval", default="5m", help="Candle interval: 1m, 5m, 15m, 1h, 1d")
    parser.add_argument("--capital", type=float, default=None, help="Override starting capital")
    parser.add_argument("--list", action="store_true", help="List available strategies")
    
    args = parser.parse_args()
    
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)-8s | %(message)s",
    )
    
    cfg = load_config()
    
    if args.capital:
        cfg.capital = args.capital
    
    # List strategies
    if args.list:
        from strategies import STRATEGY_REGISTRY
        print("\nAvailable Strategies:")
        print("-" * 30)
        for name, cls in STRATEGY_REGISTRY.items():
            strat_cfg = cfg.strategies.get(name)
            enabled = strat_cfg.enabled if strat_cfg else True
            weight = strat_cfg.weight if strat_cfg else 1.0
            status = "✅ ON" if enabled else "❌ OFF"
            print(f"  {name:25s} {status}  weight={weight}")
        print()
        return
    
    # Run backtest
    engine = BacktestEngine(cfg)
    result = engine.run(
        symbol=args.symbol,
        period=args.period,
        interval=args.interval,
        strategy_name=args.strategy,
    )
    
    # Print results
    print(f"\n{'='*60}")
    print(f"  ULTRABOT BACKTEST REPORT")
    print(f"{'='*60}")
    print(f"  Symbol:       {result.symbol}")
    print(f"  Strategy:     {result.strategy_name}")
    print(f"  Period:       {result.start_date} → {result.end_date}")
    print(f"  Interval:     {args.interval}")
    print(f"{'─'*60}")
    print(f"  Capital:      ₹{result.starting_capital:,.0f} → ₹{result.ending_capital:,.0f}")
    print(f"  PnL:          ₹{result.total_pnl:+,.2f} ({result.total_pnl_pct:+.2f}%)")
    print(f"  Trades:       {result.total_trades} (W:{result.wins} L:{result.losses})")
    print(f"  Win Rate:     {result.win_rate}%")
    print(f"  Max Drawdown: {result.max_drawdown_pct:.2f}%")
    print(f"  Sharpe Ratio: {result.sharpe_ratio:.2f}")
    print(f"  Best Trade:   ₹{result.best_trade:+,.2f}")
    print(f"  Worst Trade:  ₹{result.worst_trade:+,.2f}")
    print(f"  Risk Blocks:  {result.risk_blocks}")
    print(f"{'='*60}\n")
    
    # Print trade log if few trades
    if result.total_trades <= 20 and result.trade_log:
        print("Trade Log:")
        print("-" * 60)
        for t in result.trade_log:
            if t["type"] == "OPEN":
                print(f"  OPEN  | {t['symbol']} {t['direction']} x{t['qty']} "
                      f"@ ₹{t['entry']:,.2f} | SL=₹{t['sl']:,.2f} TGT=₹{t['target']:,.2f} "
                      f"| {t['strategy']}")
            elif t["type"] == "CLOSE":
                pnl_str = f"₹{t['pnl']:+,.2f}"
                print(f"  CLOSE | {t['symbol']} @ ₹{t['exit']:,.2f} | PnL={pnl_str} | {t['reason']}")
            elif t["type"] == "FORCE_CLOSE":
                pnl_str = f"₹{t['pnl']:+,.2f}"
                print(f"  FORCE | {t['symbol']} @ ₹{t['exit']:,.2f} | PnL={pnl_str}")
        print()


if __name__ == "__main__":
    run_backtest()