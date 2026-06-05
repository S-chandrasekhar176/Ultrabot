# UltraBot — Copilot Instructions

## Project
AI trading system. NSE India. Python 3.10+.
ZeroBot execution + Kronos brain + Groq sentiment.
Phase: FOUNDATION. Paper trading only.

## Stack
- Shoonya API + Angel One API (broker + WebSocket)
- Yahoo Finance (fallback data)
- Kronos-mini (CPU, 4.1M params)
- Groq API (LLM)
- pytest

## Architecture — ENFORCE ALWAYS
1. engine.py = orchestrator only. No logic inside.
2. risk_engine.py = pure function. No side effects.
3. data/feeds = isolated thread + queue. Never blocks engine.
4. strategies = no broker/risk imports ever.
5. broker = one BrokerBase interface, many implementations.
6. All signals = KronosSignal dataclass (models/signals.py)
7. All risk results = RiskResult dataclass (models/signals.py)
8. Config = settings.yaml + .env only. No hardcoded values.
9. All functions = type hints + docstring.
10. All risk decisions = logged with reason code.

## Broker modes
paper | live | dual | angel_paper | s_mode | hybrid
- paper: Yahoo data + simulated execution
- s_mode: Shoonya WS data + simulated execution
- angel_paper: Angel One WS data + simulated execution
- dual: Angel One data + Shoonya live execution
- live: Shoonya data + Shoonya live execution
- hybrid: Angel One data + Angel One live execution

## Module map
models/signals.py    → KronosSignal, RiskResult, TradeSignal, Position, BotState
core/config.py       → load_config() → Config
core/state.py        → StateManager (thread-safe BotState)
core/engine.py       → TradingEngine (thin loop)
risk/risk_engine.py  → validate(signal, state, cfg) → RiskResult
risk/kelly_sizer.py  → calculate_size(signal, state, cfg) → float
data/feeds/base.py   → BaseFeed abstract
data/feeds/yahoo.py  → YahooFeed
data/feeds/shoonya.py→ ShoonyaFeed (WebSocket thread)
kronos/bridge.py     → KronosBridge → KronosSignal
kronos/scanner.py    → KronosScanner.scan(symbols) → List[KronosSignal]
broker/base.py       → BrokerBase abstract
broker/paper.py      → PaperBroker
broker/shoonya_live.py → ShoonyaLiveBroker
broker/angel_one.py  → AngelOneBroker
broker/angel_paper.py→ AngelPaperBroker
broker/dual_broker.py→ DualBroker
broker/hybrid_broker.py → HybridBroker
broker/factory.py    → get_broker(cfg) → BrokerBase
alerts/telegram.py   → TelegramAlert

## NEVER DO
- Logic in engine.py
- State in risk_engine.py
- Broker import in strategies/
- Hardcode any value
- Skip type hints or docstring