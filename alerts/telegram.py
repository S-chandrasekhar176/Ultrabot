"""
alerts/telegram.py
------------------
Telegram bot alerts.
Sends trade notifications, risk blocks, and EOD reports.
"""
from __future__ import annotations

import logging
import requests
from typing import Optional

from models.signals import SessionReport, Position

logger = logging.getLogger(__name__)


def send_message(text: str, cfg) -> bool:
    """Send a text message via Telegram bot."""
    if not cfg.alerts.telegram_enabled:
        return False
    if not cfg.alerts.telegram_token or not cfg.alerts.telegram_chat_id:
        logger.warning("Telegram token/chat_id not configured")
        return False

    url = f"https://api.telegram.org/bot{cfg.alerts.telegram_token}/sendMessage"
    payload = {
        "chat_id": cfg.alerts.telegram_chat_id,
        "text": text,
        "parse_mode": "HTML",
    }

    try:
        resp = requests.post(url, json=payload, timeout=10)
        if resp.status_code == 200:
            logger.debug(f"Telegram sent: {text[:50]}...")
            return True
        else:
            logger.error(f"Telegram error {resp.status_code}: {resp.text}")
            return False
    except Exception as e:
        logger.error(f"Telegram send error: {e}")
        return False


def send_trade_opened(position: Position, cfg) -> None:
    """Alert for new trade opened."""
    text = (
        f"🟢 <b>TRADE OPENED</b>\n"
        f"Symbol: {position.symbol}\n"
        f"Direction: {position.direction}\n"
        f"Qty: {position.quantity}\n"
        f"Entry: ₹{position.entry_price:,.2f}\n"
        f"SL: ₹{position.stop_loss:,.2f}\n"
        f"Target: ₹{position.target:,.2f}\n"
        f"Strategy: {position.strategy_tag}"
    )
    send_message(text, cfg)


def send_trade_closed(symbol: str, direction: str, pnl: float, cfg) -> None:
    """Alert for trade closed."""
    emoji = "✅" if pnl >= 0 else "❌"
    text = (
        f"{emoji} <b>TRADE CLOSED</b>\n"
        f"Symbol: {symbol}\n"
        f"Direction: {direction}\n"
        f"PnL: ₹{pnl:+,.2f}"
    )
    send_message(text, cfg)


def send_risk_block(symbol: str, gate: str, reason: str, cfg) -> None:
    """Alert for risk gate block."""
    text = (
        f"🛑 <b>RISK BLOCK</b>\n"
        f"Symbol: {symbol}\n"
        f"Gate: {gate}\n"
        f"Reason: {reason}"
    )
    send_message(text, cfg)


def send_eod_report(report: SessionReport, cfg) -> None:
    """Send end-of-day session report."""
    pnl_emoji = "📈" if report.daily_pnl >= 0 else "📉"
    text = (
        f"{pnl_emoji} <b>EOD REPORT — {report.date}</b>\n"
        f"Mode: {report.mode}\n"
        f"PnL: ₹{report.daily_pnl:+,.2f} ({report.daily_pnl_pct:+.2f}%)\n"
        f"Capital: ₹{report.starting_capital:,.0f} → ₹{report.ending_capital:,.0f}\n"
        f"Trades: {report.total_trades} (W:{report.wins} L:{report.losses})\n"
        f"Win Rate: {report.win_rate}%\n"
        f"Max DD: {report.max_drawdown_pct:.2f}%\n"
        f"Best: ₹{report.best_trade:+,.2f} | Worst: ₹{report.worst_trade:+,.2f}\n"
        f"Risk Blocks: {report.risk_blocks}\n"
        f"Kronos Signals: {report.kronos_signals}"
    )
    send_message(text, cfg)


def send_halt_alert(reason: str, cfg) -> None:
    """Alert when bot is halted."""
    text = f"🚨 <b>BOT HALTED</b>\nReason: {reason}"
    send_message(text, cfg)