"""
broker/factory.py
-----------------
Creates the right broker based on config mode.
Engine never knows which concrete broker it's using.
"""
from __future__ import annotations

import logging
from typing import Optional

from .base import BrokerBase
from .paper import PaperBroker
from models.signals import Position

logger = logging.getLogger(__name__)


def create_broker(mode: str, cfg=None) -> BrokerBase:
    """
    Factory function — returns the correct broker instance.

    Modes:
        paper       → PaperBroker (Yahoo data)
        s_mode      → PaperBroker (Shoonya data, paper exec)
        angel_paper → AngelPaperBroker (Angel data, paper exec)
        live        → Shoonya live broker
        dual        → DualBroker (Angel data + Shoonya exec)
        hybrid      → HybridBroker (Angel data + Angel exec)
    """
    slippage = cfg.broker.slippage_pct if cfg else 0.05
    partial = cfg.broker.partial_fill_prob if cfg else 0.1

    if mode == "paper":
        broker = PaperBroker(slippage_pct=slippage, partial_fill_prob=partial)
        logger.info("Factory → PaperBroker")
        return broker

    if mode == "s_mode":
        # Shoonya data feed + paper execution
        broker = PaperBroker(slippage_pct=slippage, partial_fill_prob=partial)
        logger.info("Factory → PaperBroker (s_mode — Shoonya data, paper exec)")
        return broker

    if mode == "angel_paper":
        from .angel_paper import AngelPaperBroker
        broker = AngelPaperBroker(slippage_pct=slippage)
        logger.info("Factory → AngelPaperBroker")
        return broker

    if mode == "live":
        from .shoonya_live import ShoonyaLiveBroker
        broker = ShoonyaLiveBroker(cfg=cfg)
        logger.info("Factory → ShoonyaLiveBroker ⚠️ LIVE TRADING")
        return broker

    if mode == "dual":
        from .dual_broker import DualBroker
        broker = DualBroker(cfg=cfg)
        logger.info("Factory → DualBroker (Angel data + Shoonya exec)")
        return broker

    if mode == "hybrid":
        from .hybrid_broker import HybridBroker
        broker = HybridBroker(cfg=cfg)
        logger.info("Factory → HybridBroker (Angel all)")
        return broker

    raise ValueError(
        f"Unknown broker mode: '{mode}'. "
        f"Valid: paper, s_mode, angel_paper, live, dual, hybrid"
    )


# ──────────────────────────────────────────────
# STUB BROKERS (for future implementation)
# ──────────────────────────────────────────────

class _StubBroker(BrokerBase):
    """Placeholder for live brokers not yet implemented."""

    def __init__(self, name: str = "stub", cfg=None) -> None:
        self._name = name
        self._cfg = cfg
        self._connected = False

    def connect(self) -> bool:
        logger.warning(f"{self._name} broker — STUB, not yet implemented")
        self._connected = True
        return True

    def disconnect(self) -> None:
        self._connected = False

    def place_order(self, trade) -> Optional[Position]:
        logger.warning(f"{self._name}.place_order — STUB")
        return None

    def close_position(self, position: Position, exit_price: float) -> float:
        logger.warning(f"{self._name}.close_position — STUB")
        return exit_price

    def get_ltp(self, symbol: str) -> float:
        return 0.0

    def is_connected(self) -> bool:
        return self._connected

    @property
    def mode(self) -> str:
        return self._name


# These will be replaced with real implementations later
try:
    from .shoonya_live import ShoonyaLiveBroker
except ImportError:
    ShoonyaLiveBroker = _StubBroker  # type: ignore

try:
    from .dual_broker import DualBroker
except ImportError:
    DualBroker = _StubBroker  # type: ignore

try:
    from .hybrid_broker import HybridBroker
except ImportError:
    HybridBroker = _StubBroker  # type: ignore


# ──────────────────────────────────────────────
# SELF-TEST
# ──────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    # Paper mode
    b = create_broker("paper")
    assert isinstance(b, PaperBroker)
    b.connect()
    print(f"✅ paper mode → {b.__class__.__name__} connected={b.is_connected()}")

    # s_mode
    b2 = create_broker("s_mode")
    assert isinstance(b2, PaperBroker)
    print(f"✅ s_mode → {b2.__class__.__name__}")

    # Invalid mode
    try:
        create_broker("invalid")
        print("❌ Should have raised ValueError")
    except ValueError:
        print("✅ Invalid mode raises ValueError")

    print("\nbroker/factory.py — PASS ✅")