"""
db/
---
Database + Persistence layer for UltraBot.
SQLite file-based storage. Zero external DB dependencies.

Dependency: imports from models/signals.py only.
Never imported by models/ or core/config.py.
"""
from db.repository import TradeRepository

__all__ = ["TradeRepository"]