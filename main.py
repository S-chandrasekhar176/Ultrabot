"""
main.py
-------
Entry point for UltraBot.
Supports both CLI mode and Desktop GUI mode.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys


def setup_logging(level: str = "INFO") -> None:
    """Configure logging with rich formatting."""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s | %(levelname)-8s | %(name)-20s | %(message)s",
        datefmt="%H:%M:%S",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="UltraBot — AI Trading Engine for NSE India")
    parser.add_argument("--mode", default=None, help="Broker mode: paper, live, angel_paper, s_mode, dual, hybrid")
    parser.add_argument("--gui", action="store_true", help="Launch Desktop GUI")
    parser.add_argument("--health", action="store_true", help="Run health check")
    parser.add_argument("--log-level", default="INFO", help="Logging level: DEBUG, INFO, WARNING")

    args = parser.parse_args()

    setup_logging(args.log_level)
    logger = logging.getLogger(__name__)

    # SINGLE DB init point — SQLAlchemy creates all tables
    from db.database import create_tables
    create_tables()

    # Health check mode
    if args.health:
        from healthcheck import run_healthcheck
        ok = run_healthcheck()
        sys.exit(0 if ok else 1)

    # Override mode if specified
    if args.mode:
        os.environ["ZEROBOT_BROKER_MODE"] = args.mode

    # GUI mode
    if args.gui:
        logger.info("Launching UltraBot Desktop GUI...")
        from gui.app import launch_gui
        launch_gui()
        return

    # CLI mode
    logger.info("Starting UltraBot in CLI mode...")
    from core.config import load_config
    from core.engine import TradingEngine

    cfg = load_config()

    if args.mode:
        cfg.broker.mode = args.mode

    engine = TradingEngine(cfg)

    try:
        engine.run()
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        engine.stop()


if __name__ == "__main__":
    main()