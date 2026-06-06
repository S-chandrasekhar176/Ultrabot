# UltraBot — Full Architecture Document
## The Complete Technical Blueprint for Continuing Development

---

## 1. PROJECT AIM

Build a fully autonomous AI-driven algorithmic trading system for NSE India that:
- Uses Kronos LLM brain to read charts and make trade decisions
- Validates every trade through 13 risk gates before execution
- Supports paper trading (safe) and live trading (Shoonya + Angel One)
- Runs continuously during market hours (09:15–15:30 IST)
- Generates EOD reports and Telegram alerts

**This is not a toy. This is production-grade.**

---

## 2. CURRENT STATE — WHAT IS BUILT (Phase 1–5)

### Phase 1: Foundation ✅
**Files:** `models/signals.py`, `core/config.py`, `core/state.py`

What works:
- All dataclasses (KronosSignal, RiskResult, TradeSignal, Position, BotState, SessionReport, ScanResult)
- Config loads from `config/settings.yaml` + `.env`
- StateManager — thread-safe wrapper around BotState
- Tracks capital, positions, PnL, drawdown, loss/win streak
- EOD reset returns session summary

### Phase 2: Risk Engine ✅
**Files:** `risk/risk_engine.py`, `risk/kelly_sizer.py`

What works:
- 13-gate pure function validator
- validate(signal, state, cfg) → RiskResult
- Gate order: G1 halt → G2 hours → G3 warmup → G4 daily loss →
  G5 pos count → G6 duplicate → G7 streak → G9 VIX hard halt →
  G8 confidence (with VIX penalty) → G10 margin → G11 sector →
  G12 correlation → G13 VaR
- VIX tiering: ≤20 full size, 20–25 reduce, >25 hard halt
- Kelly criterion position sizing (quarter Kelly, 1–10% capital cap)
- Uses `zoneinfo` (stdlib) — no pytz dependency

### Phase 3: Broker Layer ✅
**Files:** `broker/base.py`, `broker/paper.py`, `broker/factory.py`,
           `broker/angel_one.py`, `broker/angel_paper.py`,
           `broker/shoonya_live.py`, `broker/dual_broker.py`, `broker/hybrid_broker.py`

What works:
- BrokerBase abstract interface — engine never imports concrete brokers
- PaperBroker — simulated execution with slippage + partial fills
- get_broker(cfg) factory — mode from settings.yaml selects broker
- All 6 modes wired: paper, s_mode, angel_paper, live, dual, hybrid

### Phase 4: Data Feeds ✅
**Files:** `data/feeds/base_feed.py`, `data/feeds/yahoo_feed.py`,
           `data/feeds/angel_feed.py`, `data/feeds/shoonya_feed.py`

What works:
- BaseFeed abstract + Bar + Tick dataclasses
- YahooFeed — NSE OHLCV via yfinance, no API key, works weekends
- AngelFeed — Angel One SmartAPI WS, primary live feed, Yahoo fallback
- ShoonyaFeed — Shoonya WS, isolated thread, pushes ticks to queue

### Phase 5: Engine + GUI + Kronos LLM + Backtest ✅
**Files:** `core/engine.py`, `gui/app.py`, `kronos/llm_brain.py`,
           `kronos/bridge.py`, `kronos/scanner.py`, `backtest/engine.py`

What works:
- TradingEngine — thin orchestrator, 5-phase lifecycle
  - Phase 1: pre_market (Kronos scan)
  - Phase 2: warmup (09:15–09:30, price updates only)
  - Phase 3: main_loop (signal → risk → execute)
  - Phase 4: wind_down (close all at 15:15)
  - Phase 5: EOD report + Telegram
- KronosLLMBrain — multi-provider LLM (Groq/OpenAI/Anthropic/Gemini)
  - Sends 20-bar OHLCV summary to LLM
  - Gets back JSON: action, entry, SL, target, confidence, pattern
  - Model fallback chain per provider
- KronosBridge — connects scanner to engine
- BacktestEngine — event-driven, replays historical bars, same code path as live
- GUI (CustomTkinter) — Groww-style dark dashboard, 1145 lines
  - Live P&L chart, market scanner, API key management, demo mode
  - Mode selector with risk warnings

---

## 3. WHAT IS PENDING (Phase 6–10)

### Phase 6: Database + Persistence ← NEXT
**Goal:** Persist trade history, session data, and bot state across restarts

What needs to be built:
- `db/database.py` — SQLite setup (no PostgreSQL needed for now)
- `db/models.py` — SQLAlchemy ORM tables: trades, sessions, signals, errors
- `db/repository.py` — CRUD methods used by engine + GUI
- Save every trade to DB on close
- Save every session report to DB on EOD
- Load trade history in GUI chart (not just in-memory)
- Trade log table in GUI showing all historical trades

Tables needed:
```
trades: id, date, symbol, direction, entry, exit, pnl, strategy, session_id
sessions: id, date, mode, starting_capital, ending_capital, pnl, trades, win_rate
signals: id, date, symbol, confidence, pattern, gate_failed, reason
errors: id, date, module, message, traceback
```

### Phase 7: Live Broker Integration
**Goal:** Actually connect to Shoonya and Angel One and place real orders

What needs to be built:
- Complete `broker/shoonya_live.py` — Shoonya NorenAPI order placement
- Complete `broker/angel_one.py` — Angel One SmartAPI order placement
- Order status polling — confirm fill before updating state
- Order rejection handling — retry or skip
- Real-time position sync — reconcile broker positions with bot state
- Test with 1-share orders first before full sizing

### Phase 8: Real Kronos Model
**Goal:** Replace LLM API calls with local Kronos foundation model inference

What needs to be built:
- Download kronos-mini (4.1M params) from HuggingFace
- `kronos/model.py` — KronosPredictor wrapper
- `kronos/tokenizer.py` — OHLCV → discrete tokens
- Replace KronosLLMBrain.analyze_symbol() with local inference
- CPU inference: 2–4s per symbol (acceptable for 5-min candles)
- Finetune on NSE data via Google Colab (free GPU)

### Phase 9: Options Module
**Goal:** Trade NIFTY/BANKNIFTY CE/PE options

What needs to be built:
- `data/feeds/option_chain.py` — NSE option chain OI + IV
- Strike selection logic based on Kronos direction + current ATM
- Greeks tracking (Delta, Theta, IV)
- Options-specific risk gates (IV rank, OI buildup, expiry proximity)
- `broker/shoonya_live.py` F&O order support

### Phase 10: Production Hardening
**Goal:** Make it run unattended for months

What needs to be built:
- Auto-restart on crash (Windows Task Scheduler)
- Health monitoring — alert if bot stops unexpectedly
- Daily backup of DB and logs
- Walk-forward backtest validation before any strategy change
- Performance dashboard — rolling Sharpe, win rate trends

---

## 4. ARCHITECTURE PRINCIPLES

These rules are enforced in `.github/copilot-instructions.md`.
Never break them.

```
1. engine.py = orchestrator only. No business logic.
2. risk_engine.py = pure function. No side effects. No I/O.
3. data/feeds = isolated thread + queue. Feed crash never kills engine.
4. strategies = no broker or risk imports ever.
5. broker = one BrokerBase interface, many implementations.
6. All signals = KronosSignal dataclass (models/signals.py)
7. All risk results = RiskResult dataclass (models/signals.py)
8. Config = settings.yaml + .env only. No hardcoded values.
9. All functions = type hints + docstring.
10. All risk decisions = logged with reason code.
```

---

## 5. DATA FLOW — HOW A TRADE HAPPENS

```
AngelFeed (WS thread)
    ↓ tick queue
Engine._update_prices()
    ↓ current prices in BotState
Engine._process_signals()
    ↓
KronosBridge.get_signals(symbols, feed, state)
    ↓ LLM analyzes 20-bar OHLCV
KronosSignal (direction, entry, SL, target, confidence, pattern)
    ↓
risk_engine.validate(signal, state, cfg)
    ↓ 13 gates
RiskResult (passed=True, adjusted_size, adjusted_confidence)
    ↓
TradeSignal (signal + risk + quantity + order_type)
    ↓
broker.place_order(trade)
    ↓ slippage simulation (paper) or API call (live)
Position (symbol, entry_price, quantity, SL, target)
    ↓
state.open_position(position)
    ↓ capital updated, position tracked
Engine._monitor_positions() — every loop cycle
    ↓ SL or target hit?
broker.close_position(position, exit_price)
    ↓
state.close_position(symbol, exit_price)
    ↓ PnL calculated, win/loss streak updated
EOD: state.eod_reset() → SessionReport → Telegram
```

---

## 6. BROKER MODES EXPLAINED

| Mode | Data Feed | Execution | Real Money | When To Use |
|------|-----------|-----------|------------|-------------|
| paper | Yahoo (15min lag) | Simulated | NO | Weekends, safe testing |
| angel_paper | Angel One WS | Simulated | NO | Live prices, paper trades |
| s_mode | Shoonya WS | Simulated | NO | Shoonya data, paper trades |
| live | Shoonya WS | Shoonya API | YES | Real trading |
| dual | Angel One WS | Shoonya API | YES | Best combo |
| hybrid | Angel One WS | Angel One API | YES | All Angel One |

---

## 7. RISK GATE REFERENCE

| Gate | Code | Block Condition |
|------|------|-----------------|
| 1 | G1_HALTED | state.is_halted == True |
| 2 | G2_MARKET_HOURS | Outside 09:15–15:30 IST |
| 3 | G3_WARMUP | Before 09:30 IST |
| 4 | G4_DAILY_LOSS | daily_loss_pct ≤ -3.0% |
| 5 | G5_POS_COUNT | open positions ≥ 8 |
| 6 | G6_DUPLICATE | symbol already in positions |
| 7 | G7_LOSS_STREAK | loss_streak ≥ 3 |
| 8 | G9_VIX | VIX > 25.0 (hard halt) |
| 9 | G8_CONFIDENCE | adjusted_confidence < 0.62 |
| 10 | G10_MARGIN | capital < entry × 1.20 |
| 11 | G11_SECTOR | sector exposure > 50% |
| 12 | G12_CORRELATION | same-sector % ≥ 40% |
| 13 | G13_VAR | portfolio VaR > 5% |

VIX penalty: confidence × (1 - 0.15 × (vix-20)/5) when 20 < vix ≤ 25

---

## 8. KEY FILES — WHAT EACH DOES

| File | Lines | Purpose |
|------|-------|---------|
| models/signals.py | 306 | All dataclasses — imports only from here |
| core/config.py | ~180 | Loads settings.yaml + .env → Config object |
| core/state.py | ~200 | Thread-safe BotState manager |
| core/engine.py | 555 | Thin orchestrator loop, 5 lifecycle phases |
| risk/risk_engine.py | ~200 | 13-gate pure validator |
| risk/kelly_sizer.py | ~50 | Kelly criterion position sizing |
| broker/base.py | ~60 | BrokerBase abstract interface |
| broker/paper.py | ~160 | Simulated execution with slippage |
| broker/factory.py | ~80 | Mode → concrete broker selector |
| data/feeds/base_feed.py | ~80 | BaseFeed + Bar + Tick dataclasses |
| data/feeds/yahoo_feed.py | ~180 | yfinance NSE data, no API key |
| data/feeds/angel_feed.py | ~280 | Angel One WS, primary live feed |
| data/feeds/shoonya_feed.py | ~200 | Shoonya WS, backup feed |
| kronos/llm_brain.py | 348 | Multi-LLM chart analysis → KronosSignal |
| kronos/bridge.py | ~150 | Connects scanner to engine |
| backtest/engine.py | 245 | Event-driven historical replay |
| gui/app.py | 1145 | Groww-style dashboard, CustomTkinter |

---

## 9. HOW TO CONTINUE IN A NEW CLAUDE CHAT

If conversation is lost, start new Claude chat and say:

> "I am building UltraBot — NSE India AI trading system.
> Phase 1–5 complete. Starting Phase 6: Database + Persistence.
> Here is my ARCHITECTURE.md. Continue from Phase 6."

Attach this file. Claude will have full context instantly.

**Current build state to tell Claude:**
- Python 3.12, Windows 11
- CPU only — Intel i7-1165G7, 16GB RAM, no GPU
- Kronos using LLM API (Groq primary) — real Kronos model in Phase 8
- Angel One WebSocket = primary data feed
- Paper mode working and tested
- All Phase 1–5 files committed on branch: U-phase-1

---

## 10. HARDWARE CONSTRAINTS

| Constraint | Impact | Solution |
|------------|--------|----------|
| No GPU (Iris Xe) | Kronos model inference slow | Use kronos-mini (4.1M params, 2-4s CPU) or LLM API (Phase 5) |
| 16GB RAM | Model + engine + feed tight | Keep all modules under 12GB total |
| Windows 11 | Paths use backslash | Use pathlib.Path throughout |
| Python 3.12 | No pytz | Use zoneinfo (stdlib) |

---

## 11. API KEYS NEEDED

| Key | .env Variable | Used For | Get From |
|-----|---------------|----------|----------|
| Groq | GROQ_API_KEY | LLM brain (primary) | console.groq.com |
| OpenAI | OPENAI_API_KEY | LLM brain (fallback) | platform.openai.com |
| Anthropic | ANTHROPIC_API_KEY | LLM brain (fallback) | console.anthropic.com |
| Gemini | GEMINI_API_KEY | LLM brain (fallback) | aistudio.google.com |
| Shoonya user | SHOONYA_USER | Broker + data feed | Shoonya account |
| Shoonya pass | SHOONYA_PASSWORD | Broker + data feed | Shoonya account |
| Shoonya TOTP | SHOONYA_TOTP_KEY | 2FA | Shoonya account |
| Angel API key | ANGEL_API_KEY | Broker + data feed | Angel One SmartAPI |
| Angel client | ANGEL_CLIENT_ID | Broker + data feed | Angel One account |
| Angel pass | ANGEL_PASSWORD | Broker + data feed | Angel One account |
| Angel TOTP | ANGEL_TOTP_KEY | 2FA | Angel One account |
| Telegram token | TELEGRAM_TOKEN | EOD alerts | @BotFather |
| Telegram chat | TELEGRAM_CHAT_ID | EOD alerts | Telegram chat ID |

---

## 12. DEVELOPMENT RULES

- Claude writes all full files and complex logic
- Copilot autocomplete only — never write risk or broker logic
- One module per Claude session — run and test before next
- Save every file immediately after download
- Commit after every passing session test
- NEVER skip paper trading before going live
- NEVER commit .env file (it is gitignored)

---

**Version:** Phase 5 Complete | **Branch:** U-phase-1 | **Next:** Phase 6 Database
