"""
core/config.py
--------------
Loads settings.yaml + .env on startup.
Returns a validated Config object. No raw dicts anywhere else.
Raises clear errors if required keys are missing.
"""
from __future__ import annotations
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import yaml
from dotenv import load_dotenv

logger = logging.getLogger(__name__)


@dataclass
class RiskConfig:
    """Risk engine thresholds."""
    daily_loss_limit_pct: float = -3.0
    max_positions: int = 8
    max_loss_streak: int = 3
    min_ml_confidence: float = 0.62
    vix_pass_threshold: float = 20.0
    vix_reduce_threshold: float = 25.0
    vix_halt_threshold: float = 25.0
    margin_buffer: float = 1.20
    max_sector_exposure_pct: float = 50.0
    max_correlation_pct: float = 40.0
    max_portfolio_var_pct: float = 5.0
    risk_per_trade_pct: float = 2.0  # Max % of capital risked per trade


@dataclass
class BrokerConfig:
    """Broker settings."""
    mode: str = "paper"          # paper | live | dual | angel_paper | s_mode
    slippage_pct: float = 0.05
    partial_fill_prob: float = 0.1


@dataclass
class KronosConfig:
    """Kronos model settings."""
    model: str = "kronos-mini"
    context_bars: int = 400
    confidence_threshold: float = 0.60
    rescan_interval_minutes: int = 30


@dataclass
class AlertsConfig:
    """Telegram alert settings."""
    telegram_enabled: bool = False
    telegram_token: str = ""
    telegram_chat_id: str = ""


@dataclass
class StrategyConfig:
    """One strategy's settings."""
    enabled: bool = True
    weight: float = 1.0


@dataclass
class DatabaseConfig:
    """Database persistence settings."""
    path: str = "data/ultrabot.db"
    wal_mode: bool = True
    auto_restore: bool = True
    snapshot_interval_seconds: int = 300


@dataclass
class Config:
    """
    Master config object. Single source of truth for all settings.
    Built by load_config() — never instantiate directly.
    """
    capital: float = 100000.0
    symbols: List[str] = field(default_factory=lambda: ["RELIANCE", "TCS", "INFY", "HDFCBANK"])
    risk: RiskConfig = field(default_factory=RiskConfig)
    broker: BrokerConfig = field(default_factory=BrokerConfig)
    kronos: KronosConfig = field(default_factory=KronosConfig)
    alerts: AlertsConfig = field(default_factory=AlertsConfig)
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    strategies: dict = field(default_factory=dict)
    shoonya_user: str = ""
    shoonya_password: str = ""
    shoonya_totp_key: str = ""
    angel_api_key: str = ""
    angel_client_id: str = ""
    angel_password: str = ""
    angel_totp_key: str = ""
    groq_api_key: str = ""
    groq_enabled: bool = False
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    gemini_api_key: str = ""
    force_market_open: bool = False


def load_config(
    settings_path: str = "config/settings.yaml",
    env_path: str = ".env"
) -> Config:
    """
    Load and validate full config from settings.yaml + .env.
    Raises ValueError with clear message if required keys are missing.
    """
    env_file = Path(env_path)
    if env_file.exists():
        load_dotenv(env_file)
        logger.info(f"Loaded .env from {env_path}")
    else:
        logger.warning(f".env file not found at {env_path} — using environment variables only")

    settings_file = Path(settings_path)
    if not settings_file.exists():
        raise FileNotFoundError(f"settings.yaml not found at {settings_path}")

    with open(settings_path, "r") as f:
        raw = yaml.safe_load(f)
    logger.info(f"Loaded settings from {settings_path}")

    cfg = Config()

    cfg.capital = float(raw.get("capital", 100000))
    cfg.symbols = raw.get("symbols", cfg.symbols)

    r = raw.get("risk", {})
    cfg.risk = RiskConfig(
        daily_loss_limit_pct=float(r.get("daily_loss_limit_pct", -3.0)),
        max_positions=int(r.get("max_positions", 8)),
        max_loss_streak=int(r.get("max_loss_streak", 3)),
        min_ml_confidence=float(r.get("min_ml_confidence", 0.62)),
        vix_pass_threshold=float(r.get("vix_pass_threshold", 20.0)),
        vix_reduce_threshold=float(r.get("vix_reduce_threshold", 25.0)),
        vix_halt_threshold=float(r.get("vix_halt_threshold", 25.0)),
        margin_buffer=float(r.get("margin_buffer", 1.20)),
        max_sector_exposure_pct=float(r.get("max_sector_exposure_pct", 50.0)),
        max_correlation_pct=float(r.get("max_correlation_pct", 40.0)),
        max_portfolio_var_pct=float(r.get("max_portfolio_var_pct", 5.0)),
        risk_per_trade_pct=float(r.get("risk_per_trade_pct", 2.0)),
    )

    b = raw.get("broker", {})
    cfg.broker = BrokerConfig(
        mode=str(b.get("mode", "paper")),
        slippage_pct=float(b.get("slippage_pct", 0.05)),
        partial_fill_prob=float(b.get("partial_fill_prob", 0.1)),
    )

    k = raw.get("kronos", {})
    cfg.kronos = KronosConfig(
        model=str(k.get("model", "kronos-mini")),
        context_bars=int(k.get("context_bars", 400)),
        confidence_threshold=float(k.get("confidence_threshold", 0.60)),
        rescan_interval_minutes=int(k.get("rescan_interval_minutes", 30)),
    )

    a = raw.get("alerts", {})
    cfg.alerts = AlertsConfig(
        telegram_enabled=bool(a.get("telegram_enabled", False)),
        telegram_token=os.environ.get("TELEGRAM_TOKEN", ""),
        telegram_chat_id=os.environ.get("TELEGRAM_CHAT_ID", ""),
    )

    d = raw.get("database", {})
    cfg.database = DatabaseConfig(
        path=str(d.get("path", "data/ultrabot.db")),
        wal_mode=bool(d.get("wal_mode", True)),
        auto_restore=bool(d.get("auto_restore", True)),
        snapshot_interval_seconds=int(d.get("snapshot_interval_seconds", 300)),
    )

    for name, vals in raw.get("strategies", {}).items():
        cfg.strategies[name] = StrategyConfig(
            enabled=bool(vals.get("enabled", True)),
            weight=float(vals.get("weight", 1.0)),
        )

    cfg.shoonya_user = os.environ.get("SHOONYA_USER", "")
    cfg.shoonya_password = os.environ.get("SHOONYA_PASSWORD", "")
    cfg.shoonya_totp_key = os.environ.get("SHOONYA_TOTP_KEY", "")
    cfg.angel_api_key = os.environ.get("ANGEL_API_KEY", "")
    cfg.angel_client_id = os.environ.get("ANGEL_CLIENT_ID", "")
    cfg.angel_password = os.environ.get("ANGEL_PASSWORD", "")
    cfg.angel_totp_key = os.environ.get("ANGEL_TOTP_KEY", "")

    cfg.groq_api_key = os.environ.get("GROQ_API_KEY", "")
    cfg.groq_enabled = os.environ.get("GROQ_ENABLED", "false").lower() == "true"
    cfg.openai_api_key = os.environ.get("OPENAI_API_KEY", "")
    cfg.anthropic_api_key = os.environ.get("ANTHROPIC_API_KEY", "")
    cfg.gemini_api_key = os.environ.get("GEMINI_API_KEY", "")

    cfg.force_market_open = os.environ.get("ZEROBOT_FORCE_MARKET_OPEN", "0") == "1"

    _validate(cfg)

    logger.info(
        f"Config loaded: capital=₹{cfg.capital:,.0f} | "
        f"symbols={len(cfg.symbols)} | "
        f"mode={cfg.broker.mode} | "
        f"db={cfg.database.path} | "
        f"risk_per_trade={cfg.risk.risk_per_trade_pct}% | "
        f"strategies={sum(1 for s in cfg.strategies.values() if s.enabled)} enabled | "
        f"ai_brain={'YES' if cfg.groq_api_key or cfg.openai_api_key or cfg.anthropic_api_key or cfg.gemini_api_key else 'NO KEYS'}"
    )
    return cfg


def _validate(cfg: Config) -> None:
    """Raise ValueError with clear message if config is invalid."""
    errors = []

    if cfg.capital <= 0:
        errors.append("capital must be > 0")
    if not cfg.symbols:
        errors.append("symbols list is empty")

    valid_modes = {"paper", "live", "dual", "angel_paper", "s_mode", "hybrid"}
    if cfg.broker.mode not in valid_modes:
        errors.append(f"broker.mode must be one of {valid_modes}, got '{cfg.broker.mode}'")

    if cfg.broker.mode in ("live", "dual", "s_mode"):
        if not cfg.shoonya_user:
            errors.append("SHOONYA_USER required for live/dual/s_mode")
        if not cfg.shoonya_password:
            errors.append("SHOONYA_PASSWORD required for live/dual/s_mode")

    if cfg.broker.mode in ("dual", "angel_paper", "hybrid"):
        if not cfg.angel_api_key:
            errors.append("ANGEL_API_KEY required for dual/angel_paper/hybrid mode")
        if not cfg.angel_client_id:
            errors.append("ANGEL_CLIENT_ID required for dual/angel_paper/hybrid mode")

    if cfg.database.snapshot_interval_seconds < 10:
        errors.append("database.snapshot_interval_seconds must be >= 10")
    if cfg.risk.risk_per_trade_pct <= 0 or cfg.risk.risk_per_trade_pct > 100:
        errors.append("risk.risk_per_trade_pct must be between 0 and 100")

    if errors:
        raise ValueError("Config validation failed:\n  - " + "\n  - ".join(errors))