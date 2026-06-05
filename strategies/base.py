"""
BaseStrategy abstract class.
"""

import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

from models.signals import KronosSignal

class BaseStrategy:
    """Abstract base class for trading strategies."""
    
    def __init__(self, config: Dict[str, Any]) -> None:
        """Initialize base strategy."""
        self.config = config
        
    def generate_signal(self, data: Any) -> KronosSignal:
        """Generate a trading signal from data."""
        raise NotImplementedError("Signal generation not implemented.")
