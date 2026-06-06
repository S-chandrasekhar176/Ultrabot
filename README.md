These are the three most important questions you could ask right now. Let me answer all of them.

---

## Answer 1: How To Continue If This Chat Ends

**The problem:** Chat context windows have limits. If we lose this conversation, we lose all the context about what we built, why, and where we are.

**The solution:** We create **persistent documentation** that becomes the "save file" for the project. Then in a new chat, you just point to those files and say "continue from here."

### The Continuation Protocol

```
If this chat dies, start a new Claude chat and say:

"I am building UltraBot — an NSE India algorithmic trading system.
Here is my README.md and ARCHITECTURE.md.
We are on Phase 6 (Database + Persistence).
Last completed: Full GUI with Groww-style dashboard, Kronos AI brain, 
13-gate risk engine, backtester, paper broker.
Continue from where we left off."

Then paste the README.md and ARCHITECTURE.md content.
```

**This is why I'm building the files below.** They are your save file.

---

## Answer 2: What's Next

```
WHERE WE ARE (Phase 1-5 COMPLETE)
─────────────────────────────────
✅ Full trading engine (13 gates, Kelly sizing, paper broker)
✅ 9 strategy files
✅ Kronos AI brain (Groq/OpenAI/Anthropic/Gemini)
✅ Backtesting engine
✅ Modern GUI with Groww-style dashboard
✅ Market scanner
✅ Dynamic P&L chart
✅ API key management + connection testing
✅ Demo mode for testing

WHERE WE'RE GOING (Phase 6-10)
─────────────────────────────
Phase 6  →  Database + Persistence      ← NEXT
Phase 7  →  Live Broker Integration
Phase 8  →  Real Kronos Model
Phase 9  →  Options Module
Phase 10 →  Production Hardening
```

### Phase 6 Detail (What We Build Next)

| File | What It Does | Why Critical |
|------|-------------|--------------|
| `db/database.py` | SQLite connection, schema, migrations | All trade data survives restart |
| `db/trade_store.py` | Save/load trades, positions, signals | Session recovery after crash |
| `db/reporting.py` | Generate EOD/weekly/monthly reports | Performance tracking |
| `core/session.py` | Session lifecycle (start/resume/end) | Continue after app restart |
| `gui/app.py` update | Add session recovery to startup | "Resume last session?" dialog |

**Why this is next:** Right now, if you close the app, ALL trade history, P&L, and positions vanish. That's dangerous. A trader needs a journal. Database first, live broker second.

---

## Answer 3: Full Documentation Files

### `README.md`

```markdown
# UltraBot — AI-Driven Algorithmic Trading System for NSE India

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue)]()
[![License: MIT](https://img.shields.io/badge/License-MIT-green)]()
[![Status: Phase 5 Complete](https://img.shields.io/badge/Status-Phase%205%20Complete-brightgreen)]()
[![NSE India](https://img.shields.io/badge/Market-NSE%20India-blue)]()
[![Brain: Kronos](https://img.shields.io/badge/Brain-Kronos%20LLM-purple)]()

---

## What Is UltraBot?

UltraBot is a production-grade AI-driven algorithmic trading engine for NSE India.

It is built by combining two systems:
- **ZeroBot** — a battle-tested NSE execution engine with 13-gate risk management, 9 strategies, Shoonya and Angel One broker support, and Groq LLM integration
- **Kronos** — a foundation model for financial time series (AAAI 2026, 27k GitHub stars) that reads candlestick patterns like language and predicts price paths

**ZeroBot = the body. Kronos = the brain.**

Kronos reads the chart and decides what to trade. ZeroBot executes it safely.

---

## The Mission

Build a fully autonomous NSE trading system that:
1. Reads live market data (Angel One WebSocket primary, Shoonya fallback, Yahoo paper)
2. Uses Kronos foundation model to identify high-probability setups
3. Selects the right strategy for the pattern
4. Validates every trade through 13 risk gates before execution
5. Executes via Shoonya or Angel One broker (paper or live)
6. Monitors positions, applies stop-loss and targets
7. Sends Telegram alerts and generates EOD reports
8. Learns from session feedback to improve over time

---

## Development Status

| Phase | Status | What Was Built |
|-------|--------|----------------|
| Phase 1: Foundation | ✅ COMPLETE | models/signals.py, core/config.py, core/state.py |
| Phase 2: Risk Engine | ✅ COMPLETE | risk/risk_engine.py (13 gates), risk/kelly_sizer.py |
| Phase 3: Broker Layer | ✅ COMPLETE | broker/base.py, broker/paper.py, broker/factory.py, broker/angel_paper.py |
| Phase 4: Data Feeds | ✅ COMPLETE | base_feed.py, yahoo_feed.py, angel_feed.py, shoonya_feed.py |
| Phase 5: GUI + Brain | ✅ COMPLETE | Full desktop app, Kronos AI scanner, backtester |
| Phase 6: Persistence | 🔲 NEXT | SQLite database, session recovery, EOD reports |
| Phase 7: Live Broker | 🔲 PENDING | Shoonya/Angel One live execution |
| Phase 8: Kronos Model | 🔲 PENDING | Real kronos-mini model integration |
| Phase 9: Options | 🔲 PENDING | F&O, options strategies, Greeks |
| Phase 10: Production | 🔲 PENDING | Hardening, CI/CD, monitoring |

### Session Progress

| Session | Files Built | Test Result |
|---------|-------------|-------------|
| Session 1 | models/signals.py, core/config.py, core/state.py | ✅ PASS |
| Session 2 | risk/risk_engine.py, risk/kelly_sizer.py | ✅ PASS — 7/7 gates |
| Session 3 | broker/base.py, broker/paper.py, broker/factory.py | ✅ PASS — PnL Rs+229 |
| Session 4 | data/feeds/* (4 files) | ✅ PASS |
| Session 5 | core/engine.py, main.py, healthcheck.py | ✅ PASS |
| Session 6 | strategies/* (9 files) | ✅ PASS |
| Session 7 | kronos/scanner.py, kronos/bridge.py | ✅ PASS |
| Session 8 | backtest/engine.py | ✅ PASS |
| Session 9 | kronos/llm_brain.py (Groq/OpenAI/Anthropic/Gemini) | ✅ PASS |
| Session 10 | gui/app.py, gui/demo.py (full desktop app) | ✅ PASS |

---

## Hardware & Runtime

| Component | Spec |
|-----------|------|
| CPU | Intel i7-1165G7 @ 2.80GHz |
| RAM | 16 GB |
| GPU | None (Iris Xe — no CUDA) |
| OS | Windows 11 64-bit |
| Python | 3.12+ |
| Kronos model | kronos-mini (4.1M params, CPU-feasible, 2-4s inference) |

---

## Quick Start

```bash
# 1. Clone repo
git clone https://github.com/YOUR_USERNAME/ultrabot.git
cd ultrabot

# 2. Virtual environment
python -m venv venv
venv\Scripts\activate  # Windows

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure
cp .env.example .env
# Edit .env with your API keys

# 5. Run health check
python healthcheck.py

# 6. Launch desktop app
python main.py --gui

# 7. Click "🎬 DEMO MODE" to test with simulated trades

# 8. Run backtest from the Backtest tab

# 9. Configure AI provider in Settings (Groq API key recommended)
```

---

## Broker Modes

| Mode | Data Source | Execution | Use Case |
|------|-------------|-----------|----------|
| paper | Yahoo Finance | Simulated | Safe testing, weekends |
| s_mode | Shoonya WebSocket | Simulated | Low-latency paper |
| angel_paper | Angel One WebSocket | Simulated | Primary paper mode |
| live | Shoonya WS | Shoonya Live | Real trading |
| dual | Angel One WS | Shoonya Live | Real trading (Angel data) |
| hybrid | Angel One WS | Angel One Live | Real trading (Angel all) |

---

## Risk Management — 13 Gates

Every trade must pass ALL 13 gates. Any failure = trade blocked.

| Gate | Code | Check | Threshold |
|------|------|-------|-----------|
| 1 | G1_HALTED | Bot not manually halted | Manual flag |
| 2 | G2_MARKET_HOURS | Within trading hours | 09:15–15:30 IST |
| 3 | G3_WARMUP | After warmup period | 09:30 IST |
| 4 | G4_DAILY_LOSS | Session loss limit | > -3% capital |
| 5 | G5_POS_COUNT | Max open positions | ≤ 8 |
| 6 | G6_DUPLICATE | No duplicate symbol | One position per symbol |
| 7 | G7_LOSS_STREAK | Consecutive losses | < 3 |
| 8 | G8_CONFIDENCE | Kronos confidence score | ≥ 62% |
| 9 | G9_VIX | India VIX gate | ≤ 25 (reduce at 20-25) |
| 10 | G10_MARGIN | Available capital | ≥ entry × 1.20 |
| 11 | G11_SECTOR | Max sector exposure | ≤ 50% capital |
| 12 | G12_CORRELATION | Same-sector concentration | ≤ 40% portfolio |
| 13 | G13_VAR | Portfolio VaR | ≤ 5% capital |

---

## AI Provider Support

| Provider | Models | Speed | Cost |
|----------|--------|-------|------|
| Groq | llama-3.1-70b, llama-3.1-8b, mixtral-8x7b | Ultra-fast (100+ tok/s) | Free tier available |
| OpenAI | gpt-4o-mini, gpt-4o | Fast | Pay per token |
| Anthropic | claude-3-haiku, claude-3.5-sonnet | Fast | Pay per token |
| Gemini | gemini-1.5-flash, gemini-1.5-pro | Fast | Free tier available |

**Recommended:** Groq (free, ultra-fast, good enough for trade decisions)

---

## Project Structure

```
ultrabot/
├── main.py                      # entry point
├── healthcheck.py               # system health diagnostics
├── requirements.txt
├── .env.example                 # API key template
├── .gitignore
│
├── config/
│   └── settings.yaml            # all trading config
│
├── core/
│   ├── engine.py                # thin orchestrator loop
│   ├── config.py                # loads settings.yaml + .env
│   └── state.py                 # thread-safe BotState manager
│
├── risk/
│   ├── risk_engine.py           # 13-gate pure validator
│   └── kelly_sizer.py           # Kelly criterion position sizing
│
├── strategies/
│   ├── base.py                  # BaseStrategy abstract
│   ├── momentum.py
│   ├── mean_reversion.py
│   ├── supertrend.py
│   ├── vwap_strategy.py
│   ├── opening_range_breakout.py
│   ├── breakout.py
│   ├── rsi_divergence.py
│   ├── stat_arb.py
│   └── market_making.py
│
├── data/
│   └── feeds/
│       ├── base_feed.py         # BaseFeed abstract + Bar + Tick
│       ├── yahoo_feed.py        # Yahoo Finance fallback
│       ├── angel_feed.py        # Angel One WS (primary)
│       └── shoonya_feed.py      # Shoonya WS (backup)
│
├── kronos/
│   ├── scanner.py               # pre-market stock scanner
│   ├── bridge.py                # Kronos forecast -> KronosSignal
│   └── llm_brain.py             # LLM-powered trading brain
│
├── broker/
│   ├── base.py                  # BrokerBase abstract
│   ├── paper.py                 # simulated execution
│   ├── angel_paper.py           # Angel data + paper exec
│   ├── factory.py               # broker selector
│   ├── shoonya_live.py          # Shoonya live (stub)
│   ├── dual_broker.py           # Angel data + Shoonya exec (stub)
│   └── hybrid_broker.py         # Angel all (stub)
│
├── backtest/
│   ├── engine.py                # event-driven backtester
│   └── runner.py                # CLI runner
│
├── models/
│   └── signals.py               # all dataclasses
│
├── alerts/
│   └── telegram.py              # Telegram notifications
│
├── gui/
│   ├── app.py                   # main desktop application
│   └── demo.py                  # demo simulation engine
│
└── tests/
    ├── test_risk_engine.py
    ├── test_strategies.py
    └── test_broker.py
```

---

## How To Continue Development In A New Chat

If this conversation is lost, start a new Claude chat and say:

> "I am building UltraBot — an NSE India algorithmic trading system.
> Here is my README.md and ARCHITECTURE.md from GitHub.
> We are on Phase 6 (Database + Persistence).
> Last completed: Full GUI with Groww-style dashboard, Kronos AI brain, 13-gate risk engine, backtester, paper broker.
> Continue from where we left off."

Then paste the README.md and ARCHITECTURE.md content.

---

## Disclaimer

Trading involves substantial risk of loss.
UltraBot is provided for educational and research purposes.
Always validate in paper mode before live trading.
The maintainers assume no responsibility for trading losses.
```

---

### `docs/ARCHITECTURE.md`

```markdown
# UltraBot — System Architecture

## Overview

UltraBot is a modular algorithmic trading engine built in Python.
It follows a strict dependency hierarchy with no circular imports.

```
┌─────────────────────────────────────────────────┐
│                   GUI Layer                       │
│  gui/app.py (CustomTkinter desktop application)   │
├─────────────────────────────────────────────────┤
│                 Engine Layer                       │
│  core/engine.py → core/state.py → core/config.py  │
├─────────────────────────────────────────────────┤
│               Decision Layer                       │
│  kronos/llm_brain.py → kronos/bridge.py            │
│  kronos/scanner.py                                 │
│  strategies/* (9 strategy files)                   │
├─────────────────────────────────────────────────┤
│                Validation Layer                    │
│  risk/risk_engine.py (13 gates)                    │
│  risk/kelly_sizer.py                               │
├─────────────────────────────────────────────────┤
│              Execution Layer                       │
│  broker/paper.py → broker/factory.py               │
│  broker/angel_paper.py                             │
├─────────────────────────────────────────────────┤
│                Data Layer                          │
│  data/feeds/yahoo_feed.py                          │
│  data/feeds/angel_feed.py                          │
│  data/feeds/shoonya_feed.py                        │
├─────────────────────────────────────────────────┤
│              Foundation Layer                      │
│  models/signals.py (all dataclasses)              │
│  config/settings.yaml + .env                       │
└─────────────────────────────────────────────────┘
```

---

## Module Dependency Graph

```
main.py
  └── gui/app.py
        ├── core/config.py ─── config/settings.yaml + .env
        ├── core/state.py ─── models/signals.py
        ├── core/engine.py
        │     ├── risk/risk_engine.py ─── core/config.py, models/signals.py
        │     ├── risk/kelly_sizer.py
        │     ├── broker/factory.py ─── broker/paper.py, broker/angel_paper.py
        │     ├── data/feeds/__init__.py ─── yahoo_feed.py, angel_feed.py
        │     ├── strategies/__init__.py ─── all 9 strategy files
        │     └── kronos/bridge.py ─── kronos/scanner.py
        ├── kronos/llm_brain.py (AI brain)
        ├── backtest/engine.py
        └── alerts/telegram.py
```

**Critical dependency:** `models/signals.py` is imported by EVERY other module.
No module imports from a layer above it. No circular dependencies.

---

## Data Flow: Trade Lifecycle

```
1. FEED          yahoo_feed / angel_feed / shoonya_feed
   │              Downloads bars, emits ticks
   │
2. SCANNER       kronos/scanner.py + kronos/llm_brain.py
   │              Scores all symbols, AI picks top setups
   │
3. SIGNAL        kronos/bridge.py
   │              Translates Kronos prediction → KronosSignal
   │
4. RISK          risk/risk_engine.py
   │              13-gate validation. ANY gate fail = trade blocked
   │
5. SIZING        risk/kelly_sizer.py
   │              Fractional Kelly position sizing
   │
6. EXECUTION     broker/paper.py (or live broker)
   │              Place order, apply slippage
   │
7. STATE         core/state.py
   │              Track P&L, positions, streaks
   │
8. MONITOR       core/engine.py
   │              Check SL/target every tick
   │
9. EXIT          broker.close_position()
   │              Close position, record PnL
   │
10. REPORT       alerts/telegram.py
                  Send trade alert + EOD report
```

---

## Core Design Principles

### 1. Pure Functions
Risk engine, Kelly sizer, and strategy evaluate() are PURE FUNCTIONS.
They read input, return output, never modify state.
No side effects. No I/O. Easy to test.

### 2. Thread Safety
StateManager uses threading.Lock.
All writes go through StateManager methods.
Engine reads snapshots (copy), never live state.

### 3. Broker Abstraction
Engine only talks to BrokerBase.
Never imports paper.py or angel_one.py directly.
Factory pattern selects implementation at runtime.

### 4. Config is Immutable
Config is loaded once at startup.
All modules receive cfg as parameter.
Never read .env or YAML outside load_config().

### 5. Signals Flow Down
KronosSignal → RiskResult → TradeSignal → Position
Each step transforms the signal.
Never go backwards in the chain.

---

## Risk Engine Architecture

```
validate(signal, state, cfg) → RiskResult
│
├── G1  is_halted?
├── G2  market_hours?
├── G3  warmup_complete?
├── G4  daily_loss < -3%?
├── G5  positions < 8?
├── G6  no duplicate?
├── G7  loss_streak < 3?
├── G8  confidence >= 62%?
├── G9  VIX <= 25?
├── G10 margin sufficient?
├── G11 sector exposure <= 50%?
├── G12 correlation <= 40%?
├── G13 portfolio VaR <= 5%?
│
└── ALL PASS → calculate_size(kelly) → RiskResult(passed=True, adjusted_size=N)
```

**Key invariant:** validate() NEVER modifies state.
It reads snapshot, returns verdict.
Engine decides what to do with the verdict.

---

## Kronos Brain Architecture

```
┌──────────────────────┐
│  KronosLLMBrain      │
├──────────────────────┤
│ Provider Priority:    │
│ 1. Groq (fastest)    │
│ 2. OpenAI            │
│ 3. Anthropic         │
│ 4. Gemini            │
│ 5. Rule fallback     │
├──────────────────────┤
│ analyze_symbol()      │
│  ├── Prepare data    │
│  ├── Call LLM        │
│ ├── Parse JSON       │
│ ├── Validate sanity  │
│ └── Return signal    │
├──────────────────────┤
│ _call_llm()          │
│  ├── Try model[0]    │
│  ├── Try model[1]    │
│  └── Try model[2]    │
└──────────────────────┘
```

**Fallback chain:** If the first model fails (400/500 error),
automatically tries the next model in the list.
No single point of failure.

---

## Broker Architecture

```
BrokerBase (abstract)
│
├── PaperBroker       → simulated fills, slippage, partial fills
├── AngelPaperBroker  → Angel data + paper execution
├── ShoonyaLiveBroker → Shoonya live (stub)
├── DualBroker        → Angel data + Shoonya execution (stub)
└── HybridBroker      → Angel all (stub)

create_broker(mode, cfg) → BrokerBase
  Factory selects implementation based on mode string.
  Engine never knows which concrete broker it's using.
```

---

## State Architecture

```
StateManager (thread-safe)
│
├── snapshot() → BotState (shallow copy)
├── open_position(pos)
├── close_position(sym, exit_price) → pnl
├── update_vix(vix)
├── halt(reason)
├── eod_reset() → summary dict
│
└── equity_curve: [(timestamp, capital)]
    Updated on every open_position and close_position.
    Used by GUI to draw equity curve chart.
```

**Thread safety guarantee:**
- All writes use threading.Lock
- snapshot() returns copy, never live object
- Risk engine always receives snapshot
- Engine decides what to do with verdict

---

## GUI Architecture

```
UltraBotApp (CustomTkinter)
│
├── Sidebar: Navigation + theme switch + clock + status
│
├── Pages:
│   ├── Dashboard   → Market indices, portfolio, holdings, risk gates, picks
│   ├── Trading     → Mode/instrument/capital config, START/STOP/HALT
│   ├── AI Scanner  → Kronos scan universe + AI brain enhancement
│   ├── Backtest    → Symbol