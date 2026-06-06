# UltraBot - Project Context & Architecture

**Last Updated:** June 2026
**Target Architecture:** Autonomous AI Trading System (NSE India) 
**Tech Stack:** Python 3.10+, SQLite (SQLAlchemy), PyQt5 (GUI), Groq/Kronos AI, Pytest.

## Development Roadmap
✅ **Phase 1-5 (COMPLETED):**
- Full trading engine with 13-gate risk validation & Kelly sizing.
- 9 modular strategy algorithms.
- Kronos AI Brain integration.
- Backtesting engine & paper broker support.
- Modern GUI (Groww-style) Dashboard & API management.

✅ **Phase 6 (COMPLETED):**
- Database + Persistence.
- SQLite + SQLAlchemy orchestration via `db/` module. 
- Integrated to `core/engine.py` using `TradeRepository` allowing session, trade, and signal tracking.

🚀 **Upcoming Phases (Phase 7-10):**
- **Phase 7:** Live Broker Integration (Shoonya/Angel One APIs).
- **Phase 8:** Real Kronos Model integration.
- **Phase 9:** Options Trading Module.
- **Phase 10:** Production Hardening & Cloud Deployments.

## Project Directory Structure
```text
ultrabot/
├── .github/          # CI/CD and Agent Prompt Rules
├── alerts/           # Alerting modules (Telegram, etc.)
├── backtest/         # Backtesting algorithms & runner
├── broker/           # Broker implementations (Paper, Angel, Shoonya, Base, Factory)
├── config/           # YAML config (settings.yaml)
├── core/             # Core orchestrator: engine.py, config.py, state.py
├── data/             # Data feed implementations (Isolated fetch threads)
├── db/               # Persistence layer (database.py, models.py, repository.py)
├── gui/              # PyQt5 GUI interface dashboard
├── kronos/           # AI evaluation logic, scanners & LLM bridge
├── models/           # Data models via Pydantic/Dataclasses (signals.py)
├── risk/             # Purely functional risk gate logic & kelly sizer
├── strategies/       # 9 Isolated trading algorithms
└── tests/            # Pytest test cases
```

## Architectural Rules (Never Violate)
1. **Orchestrator Pattern (`core/engine.py`)**: `TradingEngine` handles the state loops, but MUST NOT contain any business/strategy logic itself.
2. **Pure Functions (`risk/risk_engine.py`)**: The risk module implements pure mathematical evaluations. No side effects, state mutations, or external service calls.
3. **Async Data Feeds (`data/feeds/`)**: Runs in dedicated threads to never block the main loop.
4. **Broker Interface (`broker/`)**: One abstract `BrokerBase`, explicitly inherited by paper, live, testing versions.
5. **No Cross-imports**: 
   - `strategies/` cannot import from `broker/` or `risk/`.
   - `broker/` should only know how to execute `TradeSignal`.
6. **Strict Types & Docstrings**: Every module and function MUST declare inputs and output types.

## AI AI Developer Notice
If an AI agent is tasked with extending the codebase:
- Always reference `models/signals.py` for exact data structures.
- Ensure the database schemas in `db/models.py` strictly map back to logic if fields are added to `Position` or `SessionReport`.
- Do not modify `.env` hardcodes in application files; configuration dynamically routes through `settings.yaml` and `core/config.py`.
