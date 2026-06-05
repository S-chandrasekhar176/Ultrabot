import os
os.environ["ZEROBOT_FORCE_MARKET_OPEN"] = "1"

from core.config import load_config
from core.state import StateManager
from models.signals import KronosSignal, TradeSignal
from risk.risk_engine import validate
from broker.factory import get_broker

cfg    = load_config()
sm     = StateManager(100000.0, "paper")
broker = get_broker(cfg)
broker.connect()

sig = KronosSignal("TCS","LONG","EQ",4100.0,4050.0,4200.0,
      0.78,"bull_flag","momentum","trending","test")

risk  = validate(sig, sm.snapshot(), cfg)
trade = TradeSignal(sig, risk, max(1,int(risk.adjusted_size)), "MARKET", "paper")

pos = broker.place_order(trade)
if pos:
    sm.open_position(pos)
    exit_px = broker.close_position(pos, 4150.0)
    pnl = sm.close_position(pos.symbol, exit_px)
    print(f"PnL: Rs{pnl:+,.2f}")
    print("SESSION 3 PASS ✅")
else:
    print("Rejected (random) — run again")