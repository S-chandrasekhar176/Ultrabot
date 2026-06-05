"""
risk/risk_engine.py
-------------------
13-gate risk validator. PURE FUNCTION — no side effects, no I/O, no state.
validate(signal, state, cfg) -> RiskResult

Every trade must pass ALL 13 gates.
Any gate failure returns immediately with reason code.
"""
from __future__ import annotations
import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from core.config import Config
from models.signals import BotState, KronosSignal, RiskResult

logger = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")


def validate(signal: KronosSignal, state: BotState, cfg: Config) -> RiskResult:
    """
    Run signal through all 13 risk gates.
    Returns RiskResult. Pure function — reads only, never writes.
    """
    def block(gate: str, reason: str) -> RiskResult:
        logger.warning(f"RISK BLOCK [{gate}] {reason}")
        return RiskResult(passed=False, gate_failed=gate, reason=reason,
                          adjusted_size=0.0, adjusted_confidence=signal.confidence)

    # GATE 1 — not halted
    if state.is_halted:
        return block("G1_HALTED", f"Bot halted: {state.halt_reason}")

    # GATE 2 — market hours
    now_ist = datetime.now(IST)
    if not cfg.force_market_open:
        open_t  = now_ist.replace(hour=9,  minute=15, second=0, microsecond=0)
        close_t = now_ist.replace(hour=15, minute=30, second=0, microsecond=0)
        noentry = now_ist.replace(hour=15, minute=15, second=0, microsecond=0)
        if now_ist < open_t or now_ist >= close_t:
            return block("G2_MARKET_HOURS", f"Outside market hours: {now_ist.strftime('%H:%M')} IST")
        if now_ist >= noentry:
            return block("G2_NO_ENTRY", f"No new entries after 15:15 IST")

    # GATE 3 — warmup
    if not cfg.force_market_open:
        warmup_end = now_ist.replace(hour=9, minute=30, second=0, microsecond=0)
        if now_ist < warmup_end:
            return block("G3_WARMUP", "No trades before 09:30 IST warmup ends")

    # GATE 4 — daily loss limit
    daily_loss_pct = state.daily_loss_pct()
    if daily_loss_pct <= cfg.risk.daily_loss_limit_pct:
        return block("G4_DAILY_LOSS",
            f"Daily loss {daily_loss_pct:.2f}% hit limit {cfg.risk.daily_loss_limit_pct}%")

    # GATE 5 — max positions
    if state.position_count() >= cfg.risk.max_positions:
        return block("G5_POS_COUNT", f"Max {cfg.risk.max_positions} positions already open")

    # GATE 6 — no duplicate symbol
    if signal.symbol in state.positions:
        return block("G6_DUPLICATE", f"Already have open position on {signal.symbol}")

    # GATE 7 — loss streak
    if state.loss_streak >= cfg.risk.max_loss_streak:
        return block("G7_LOSS_STREAK",
            f"Loss streak {state.loss_streak} hit limit {cfg.risk.max_loss_streak}")

    # GATE 8 — VIX hard halt (must run before confidence penalty)
    if state.vix > 0 and state.vix > cfg.risk.vix_halt_threshold:
        return block("G9_VIX", f"VIX {state.vix:.1f} above halt threshold {cfg.risk.vix_halt_threshold}")

    # GATE 9 — confidence (with VIX penalty applied after VIX hard halt passes)
    adjusted_conf = _vix_penalty(signal.confidence, state.vix, cfg)
    if adjusted_conf < cfg.risk.min_ml_confidence:
        return block("G8_CONFIDENCE",
            f"Confidence {adjusted_conf:.2f} below threshold {cfg.risk.min_ml_confidence}")

    # GATE 10 — margin
    required = signal.entry * cfg.risk.margin_buffer
    if state.capital < required:
        return block("G10_MARGIN",
            f"Capital ₹{state.capital:,.0f} below required ₹{required:,.0f}")

    # GATE 11 — sector exposure
    sector = _get_sector(signal.symbol)
    if sector != "UNKNOWN":
        sector_cap = sum(p.entry_price * p.quantity
                         for p in state.positions.values()
                         if _get_sector(p.symbol) == sector)
        sector_pct = ((sector_cap + signal.entry) / state.starting_capital) * 100
        if sector_pct > cfg.risk.max_sector_exposure_pct:
            return block("G11_SECTOR",
                f"Sector {sector} exposure {sector_pct:.1f}% > limit {cfg.risk.max_sector_exposure_pct}%")

    # GATE 12 — correlation
    if state.position_count() > 0:
        same = sum(1 for p in state.positions.values() if _get_sector(p.symbol) == sector)
        same_pct = (same / state.position_count()) * 100
        if same_pct >= cfg.risk.max_correlation_pct:
            return block("G12_CORRELATION",
                f"{same}/{state.position_count()} positions in {sector} ({same_pct:.0f}%)")

    # GATE 13 — portfolio VaR
    existing_var = sum(abs(p.entry_price - p.stop_loss) * p.quantity
                       for p in state.positions.values())
    proposed_var = abs(signal.entry - signal.stop_loss)
    var_pct = ((existing_var + proposed_var) / state.starting_capital) * 100
    if var_pct > cfg.risk.max_portfolio_var_pct:
        return block("G13_VAR",
            f"Portfolio VaR {var_pct:.2f}% exceeds limit {cfg.risk.max_portfolio_var_pct}%")

    # ALL 13 PASSED
    from risk.kelly_sizer import calculate_size
    size = calculate_size(signal, state, cfg)
    logger.info(f"RISK PASS | {signal.symbol} {signal.direction} | conf={adjusted_conf:.2f} | size={size}")
    return RiskResult(passed=True, gate_failed="", reason="All 13 gates passed",
                      adjusted_size=size, adjusted_confidence=adjusted_conf)


def _vix_penalty(confidence: float, vix: float, cfg: Config) -> float:
    """Linear confidence penalty when VIX is between pass and halt threshold."""
    if vix <= cfg.risk.vix_pass_threshold:
        return confidence
    if vix <= cfg.risk.vix_reduce_threshold:
        excess = vix - cfg.risk.vix_pass_threshold
        spread = cfg.risk.vix_reduce_threshold - cfg.risk.vix_pass_threshold
        return round(confidence * (1.0 - 0.15 * (excess / spread)), 4)
    return 0.0


SECTOR_MAP: dict[str, str] = {
    "HDFCBANK":"BANKING","ICICIBANK":"BANKING","SBIN":"BANKING","KOTAKBANK":"BANKING",
    "AXISBANK":"BANKING","BANKBARODA":"BANKING","INDUSINDBK":"BANKING","IDFCFIRSTB":"BANKING",
    "TCS":"IT","INFY":"IT","WIPRO":"IT","HCLTECH":"IT","TECHM":"IT","LTIM":"IT","COFORGE":"IT",
    "RELIANCE":"ENERGY","ONGC":"ENERGY","NTPC":"ENERGY","POWERGRID":"ENERGY","BPCL":"ENERGY",
    "TATAMOTORS":"AUTO","MARUTI":"AUTO","M&M":"AUTO","BAJAJ-AUTO":"AUTO","EICHERMOT":"AUTO",
    "SUNPHARMA":"PHARMA","DRREDDY":"PHARMA","CIPLA":"PHARMA","DIVISLAB":"PHARMA",
    "HINDUNILVR":"FMCG","ITC":"FMCG","NESTLEIND":"FMCG","BRITANNIA":"FMCG",
    "TATASTEEL":"METALS","JSWSTEEL":"METALS","HINDALCO":"METALS","COALINDIA":"METALS",
    "NIFTY50":"INDEX","BANKNIFTY":"INDEX","FINNIFTY":"INDEX",
}

def _get_sector(symbol: str) -> str:
    """Return sector for symbol or UNKNOWN."""
    return SECTOR_MAP.get(symbol.upper(), "UNKNOWN")


if __name__ == "__main__":
    import os
    os.environ["ZEROBOT_FORCE_MARKET_OPEN"] = "1"
    logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")

    from core.config import load_config
    from core.state import StateManager
    from models.signals import KronosSignal, Position

    cfg  = load_config()
    sm   = StateManager(100000.0, "paper")

    def sig(symbol="RELIANCE", conf=0.75):
        return KronosSignal(symbol=symbol, direction="LONG", instrument="EQ",
            entry=2800.0, stop_loss=2750.0, target=2900.0, confidence=conf,
            pattern="bull_flag", strategy_tag="momentum",
            regime="trending", rationale="test")

    results = []

    def test(name, mutate_fn, expected_gate, restore_fn=None):
        mutate_fn()
        r = validate(sig() if "CONF" not in name else sig(conf=0.40), sm.snapshot(), cfg)
        ok = (not r.passed) and r.gate_failed == expected_gate
        results.append((name, ok, r.gate_failed))
        print(f"{'✅' if ok else '❌'} {name:20s} → {r}")
        if restore_fn: restore_fn()

    test("G1_HALTED",     lambda: sm.halt("test"),          "G1_HALTED",     lambda: sm.resume())
    test("G4_DAILY_LOSS", lambda: setattr(sm._state,'daily_pnl',-4000), "G4_DAILY_LOSS", lambda: setattr(sm._state,'daily_pnl',0))
    test("G5_POS_COUNT",  lambda: sm._state.positions.update({f"S{i}":None for i in range(8)}), "G5_POS_COUNT", lambda: sm._state.positions.clear())
    test("G7_LOSS_STREAK",lambda: setattr(sm._state,'loss_streak',3),   "G7_LOSS_STREAK",lambda: setattr(sm._state,'loss_streak',0))
    test("G8_CONFIDENCE", lambda: None, "G8_CONFIDENCE")
    test("G9_VIX",        lambda: sm.update_vix(26.0),      "G9_VIX",        lambda: sm.update_vix(18.0))

    r = validate(sig(), sm.snapshot(), cfg)
    results.append(("ALL_13_PASS", r.passed, "PASS"))
    print(f"{'✅' if r.passed else '❌'} {'ALL_13_PASS':20s} → {r}")

    passed = sum(1 for _, ok, _ in results if ok)
    print(f"\n{passed}/{len(results)} gate tests passed")
    if passed == len(results):
        print("risk/risk_engine.py — PASS ✅")
    else:
        print("SOME GATES FAILED ❌")