"""
gui/app.py — UltraBot Modern Desktop Control Panel (Groww-style)

Bug fixes vs previous version:
  #1: Stale state from previous session cleared neutrally
  #2: Starting capital always matches actual capital on new session
  #3: Demo trades saved to DB (History page works)
  #4: Close All handles current_price=0 positions
  #5: Capital field shows actual capital, not config value
  #6: Streaks reset on new session
  #7: Equity curve only loads recent data (no stale jumps)
  #8: Session ID includes timestamp for uniqueness
  #9: Fresh start always — old positions cleared neutrally
  #10: _close_by_pnl re-snapshots for each position
  #11: Demo state snapshots handled properly
  #12: RESET clears DB snapshot
"""
from __future__ import annotations

import datetime
import os
import threading
import time as _time
import tkinter as tk
from tkinter import ttk, messagebox
from typing import Optional, List

import customtkinter as ctk

from core.config import load_config, Config
from core.state import StateManager
from db.repository import TradeRepository
from models.signals import BotState

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

C = {
    "bg": "#0b0b1a", "surface": "#141428", "surface2": "#1e1e3a",
    "border": "#2d2d5e", "text": "#e0e0ff", "dim": "#6e6e9a",
    "accent": "#5b5bf7", "green": "#00e676", "red": "#ff1744",
    "yellow": "#ffea00", "purple": "#d500f9", "cyan": "#00e5ff",
    "green_bg": "#0a2e1a", "red_bg": "#2e0a1a",
    "orange": "#ff9100",
}

TRADE_MODE_INFO = {
    "paper": {"name": "Paper (Yahoo)", "data": "Yahoo (15min delayed)", "exec": "Simulated", "risk": "None", "desc": "Safe testing. Works weekends. No real money at risk."},
    "angel_paper": {"name": "Angel Paper", "data": "Angel One (Real-time)", "exec": "Simulated", "risk": "None", "desc": "See real prices but no real money at risk."},
    "s_mode": {"name": "Shoonya Paper", "data": "Shoonya (Real-time)", "exec": "Simulated", "risk": "None", "desc": "Low-latency paper trading with Shoonya data."},
    "live": {"name": "Live (Shoonya)", "data": "Shoonya (Real-time)", "exec": "Shoonya Real", "risk": "HIGH", "desc": "Real money. Requires funded Shoonya account."},
    "dual": {"name": "Dual", "data": "Angel One (Real-time)", "exec": "Shoonya Real", "risk": "HIGH", "desc": "Best data + best execution. Two broker accounts needed."},
    "hybrid": {"name": "Hybrid (Angel)", "data": "Angel One (Real-time)", "exec": "Angel One Real", "risk": "HIGH", "desc": "All Angel One ecosystem. Real money."},
}


class UltraBotApp:
    NSE_UNIVERSE = [
        "RELIANCE", "TCS", "HDFCBANK", "INFY", "ICICIBANK", "SBIN",
        "KOTAKBANK", "ITC", "HINDUNILVR", "TATAMOTORS", "BAJFINANCE",
        "MARUTI", "SUNPHARMA", "TATASTEEL", "WIPRO", "HCLTECH",
        "ASIANPAINT", "LT", "AXISBANK", "BHARTIARTL",
    ]
    STRATEGIES = ["momentum", "mean_reversion", "supertrend", "vwap", "breakout", "rsi_divergence"]

    # ══════════════════════════════════════════════════
    # INITIALIZATION
    # ══════════════════════════════════════════════════
    def __init__(self):
        self.cfg = load_config()
        self.db = TradeRepository(self.cfg.database.path)

        # FIX #1,#2,#9: Always start fresh — restore capital only, clear stale positions
        self.state = self._create_fresh_state()

        self.demo_engine = None
        self.engine_thread = None
        self.is_running = False

        self.market_data = {
            "NIFTY50": {"price": 0, "change": 0, "pct": 0},
            "SENSEX": {"price": 0, "change": 0, "pct": 0},
            "BANKNIFTY": {"price": 0, "change": 0, "pct": 0},
            "VIX": {"price": 0, "change": 0, "pct": 0},
        }

        # FIX #7: Don't load old equity curve — start fresh for this session
        snap = self.state.snapshot()
        self.ui_equity_curve = [(datetime.datetime.now(), snap.capital)]

        self.chart_timeframe = "All"
        self._last_db_save_time = 0.0
        # FIX #8: Unique session ID with timestamp
        self._session_id = f"{datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')}_paper"

        # Build UI
        self.root = ctk.CTk()
        self.root.title("UltraBot — Kronos AI Trading Terminal")
        self.root.geometry("1500x920")
        self.root.minsize(1200, 750)
        self.root.configure(fg_color=C["bg"])
        self._build_sidebar()
        self._build_main_area()
        self._show_page("dashboard")
        self._refresh_loop()
        self._fetch_market_data()

    def _create_fresh_state(self) -> StateManager:
        """
        FIX #1,#2,#9: Create fresh state, restoring only capital from DB.
        Old positions from previous sessions are cleared neutrally (zero P&L).
        Daily counters are always reset for a new session.
        """
        if self.cfg.database.auto_restore:
            saved = self.db.restore_latest_state()
            if saved:
                # Check if snapshot is from today
                snap_time = saved.get("timestamp", 0)
                snap_dt = datetime.datetime.fromtimestamp(snap_time) if snap_time > 0 else datetime.datetime.min
                is_today = snap_dt.date() == datetime.date.today()

                if is_today and saved.get("warmup_complete", False):
                    # Same day, mid-session restore — keep everything
                    sm = StateManager.from_saved_state(saved)
                    self._log_init(f"Mid-session restore | capital=₹{saved['capital']:,.0f}")
                    return sm
                else:
                    # Previous session — restore capital, clear stale positions
                    capital = saved.get("capital", self.cfg.capital)
                    # If there were open positions, their cost was already deducted from capital
                    # Close them neutrally to get the money back
                    sm = StateManager(capital, self.cfg.broker.mode)
                    # Restore positions and close them at entry price (zero P&L)
                    positions_data = saved.get("positions", {})
                    if positions_data:
                        from models.signals import Position
                        for sym, pdata in positions_data.items():
                            pos = Position(
                                symbol=pdata.get("symbol", sym),
                                direction=pdata.get("direction", "LONG"),
                                instrument=pdata.get("instrument", "EQ"),
                                entry_price=float(pdata.get("entry_price", 0)),
                                quantity=float(pdata.get("quantity", 0)),
                                stop_loss=float(pdata.get("stop_loss", 0)),
                                target=float(pdata.get("target", 0)),
                                strategy_tag=pdata.get("strategy_tag", ""),
                                current_price=float(pdata.get("current_price", 0)),
                                timestamp=float(pdata.get("timestamp", 0)),
                            )
                            sm._state.positions[sym] = pos
                        # Close all at entry price (neutral — no fake P&L)
                        sm.clear_positions_neutral()
                    # FIX #2,#6: Reset all daily counters for fresh session
                    sm.start_new_session()
                    self._log_init(f"Fresh session from DB | capital=₹{sm.snapshot().capital:,.0f}")
                    return sm

        sm = StateManager(self.cfg.capital, self.cfg.broker.mode)
        self._log_init(f"Fresh state | capital=₹{self.cfg.capital:,.0f}")
        return sm

    @staticmethod
    def _log_init(msg: str):
        import logging
        logging.getLogger(__name__).info(msg)

    # ══════════════════════════════════════════════════
    # THEME
    # ══════════════════════════════════════════════════
    def _toggle_theme(self):
        if ctk.get_appearance_mode() == "Dark":
            ctk.set_appearance_mode("Light")
            self.theme_switch.configure(text="☀️ Dark")
        else:
            ctk.set_appearance_mode("Dark")
            self.theme_switch.configure(text="🌙 Light")

    # ══════════════════════════════════════════════════
    # SIDEBAR
    # ══════════════════════════════════════════════════
    def _build_sidebar(self):
        self.sidebar = ctk.CTkFrame(self.root, fg_color=C["surface"], width=190, corner_radius=0)
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self.sidebar.pack_propagate(False)

        ctk.CTkLabel(self.sidebar, text="⚡ UltraBot", font=("Segoe UI", 20, "bold"), text_color=C["accent"]).pack(pady=(20, 0), padx=15, anchor="w")
        ctk.CTkLabel(self.sidebar, text="Kronos AI", font=("Segoe UI", 10), text_color=C["dim"]).pack(pady=(0, 15), padx=15, anchor="w")

        pages = [
            ("dashboard", "📊  Dashboard"),
            ("trading", "⚡  Trading"),
            ("scanner", "🧠  AI Scanner"),
            ("backtest", "🧪  Backtest"),
            ("pnl", "📈  P&L"),
            ("history", "📋  History"),
            ("settings", "⚙️  Settings"),
        ]
        self.nav_buttons = {}
        for key, label in pages:
            btn = ctk.CTkButton(
                self.sidebar, text=label, fg_color="transparent",
                hover_color=C["surface2"], text_color=C["text"],
                font=("Segoe UI", 12), anchor="w",
                command=lambda k=key: self._show_page(k)
            )
            btn.pack(fill=tk.X, padx=8, pady=1)
            self.nav_buttons[key] = btn

        bottom = ctk.CTkFrame(self.sidebar, fg_color=C["surface"])
        bottom.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=10)
        self.theme_switch = ctk.CTkSwitch(
            bottom, text="🌙 Light", command=self._toggle_theme,
            fg_color=C["accent"], button_color=C["yellow"], font=("Segoe UI", 10)
        )
        self.theme_switch.pack(anchor="w", pady=3)
        self.sidebar_clock = ctk.CTkLabel(bottom, text="", font=("Segoe UI", 11), text_color=C["dim"])
        self.sidebar_clock.pack(anchor="w", pady=1)
        self.sidebar_status = ctk.CTkLabel(bottom, text="● IDLE", font=("Segoe UI", 11, "bold"), text_color=C["dim"])
        self.sidebar_status.pack(anchor="w")
        self.sidebar_db = ctk.CTkLabel(bottom, text="", font=("Segoe UI", 9), text_color=C["dim"])
        self.sidebar_db.pack(anchor="w")

    def _build_main_area(self):
        self.main = ctk.CTkFrame(self.root, fg_color=C["bg"])
        self.main.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=10, pady=10)
        self.pages = {}
        self._build_dashboard()
        self._build_trading()
        self._build_scanner()
        self._build_backtest()
        self._build_pnl_chart()
        self._build_history()
        self._build_settings()

    def _show_page(self, p):
        for n, f in self.pages.items():
            f.pack_forget()
        self.pages[p].pack(fill=tk.BOTH, expand=True)
        for k, btn in self.nav_buttons.items():
            btn.configure(
                fg_color=C["accent"] if k == p else "transparent",
                text_color="white" if k == p else C["text"]
            )
        if p == "history":
            self._refresh_history()

    # ══════════════════════════════════════════════════
    # DASHBOARD
    # ══════════════════════════════════════════════════
    def _build_dashboard(self):
        page = ctk.CTkFrame(self.main, fg_color=C["bg"])
        self.pages["dashboard"] = page

        # Market Indices Bar
        indices_frame = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        indices_frame.pack(fill=tk.X, pady=(0, 8))
        indices_inner = ctk.CTkFrame(indices_frame, fg_color=C["surface"])
        indices_inner.pack(fill=tk.X, padx=12, pady=8)
        self.idx_labels = {}
        idx_items = [("NIFTY50", "NIFTY 50"), ("SENSEX", "SENSEX"), ("BANKNIFTY", "BANK NIFTY"), ("VIX", "INDIA VIX")]
        for i, (key, name) in enumerate(idx_items):
            card = ctk.CTkFrame(indices_inner, fg_color=C["surface2"], corner_radius=6)
            card.grid(row=0, column=i, padx=4, sticky="nsew")
            indices_inner.columnconfigure(i, weight=1)
            ctk.CTkLabel(card, text=name, font=("Segoe UI", 9), text_color=C["dim"]).pack(pady=(6, 0), padx=8)
            price_lbl = ctk.CTkLabel(card, text="--", font=("Segoe UI", 14, "bold"), text_color=C["text"])
            price_lbl.pack(padx=8)
            change_lbl = ctk.CTkLabel(card, text="", font=("Segoe UI", 9, "bold"), text_color=C["dim"])
            change_lbl.pack(pady=(0, 6), padx=8)
            self.idx_labels[key] = {"price": price_lbl, "change": change_lbl}
        self.lbl_market_status = ctk.CTkLabel(indices_inner, text="CLOSED", font=("Segoe UI", 10, "bold"), text_color=C["red"])
        self.lbl_market_status.grid(row=0, column=len(idx_items), padx=10)
        self.lbl_time = ctk.CTkLabel(indices_inner, text="", font=("Segoe UI", 10), text_color=C["dim"])
        self.lbl_time.grid(row=0, column=len(idx_items) + 1, padx=10)

        # Middle
        mid = ctk.CTkFrame(page, fg_color=C["bg"])
        mid.pack(fill=tk.BOTH, expand=True)
        mid.columnconfigure(0, weight=1)
        mid.columnconfigure(1, weight=2)

        # LEFT: Portfolio
        left = ctk.CTkFrame(mid, fg_color=C["bg"])
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        pf_card = ctk.CTkFrame(left, fg_color=C["surface"], corner_radius=8)
        pf_card.pack(fill=tk.X, pady=(0, 8))
        ctk.CTkLabel(pf_card, text="Portfolio Value", font=("Segoe UI", 11), text_color=C["dim"]).pack(pady=(10, 0), padx=12, anchor="w")
        self.dash_big_pnl = ctk.CTkLabel(pf_card, text="Rs. 100,000.00", font=("Segoe UI", 32, "bold"), text_color=C["text"])
        self.dash_big_pnl.pack(padx=12, anchor="w")
        self.dash_pnl_change = ctk.CTkLabel(pf_card, text="Rs. 0.00 (0.00%) today", font=("Segoe UI", 11), text_color=C["dim"])
        self.dash_pnl_change.pack(pady=(0, 2), padx=12, anchor="w")
        self.dash_unrealized = ctk.CTkLabel(pf_card, text="Unrealized: Rs. 0.00", font=("Segoe UI", 10, "bold"), text_color=C["cyan"])
        self.dash_unrealized.pack(pady=(0, 10), padx=12, anchor="w")

        stats_card = ctk.CTkFrame(left, fg_color=C["surface"], corner_radius=8)
        stats_card.pack(fill=tk.X, pady=(0, 8))
        self.dash_stats = {}
        stat_items = [
            ("free_cash", "Free Cash", "Rs.0"), ("in_market", "In Market", "Rs.0"),
            ("unrealized_pnl", "Unrealized", "Rs.0"), ("realized_pnl", "Realized", "Rs.0"),
            ("total_return", "Total Return", "Rs.0"), ("total_return_pct", "Return %", "0%"),
            ("positions", "Open Pos", "0"), ("drawdown", "Drawdown", "0%"),
        ]
        for i, (k, l, d) in enumerate(stat_items):
            r, c = divmod(i, 2)
            f = ctk.CTkFrame(stats_card, fg_color=C["surface2"], corner_radius=4)
            f.grid(row=r, column=c, padx=4, pady=3, sticky="nsew")
            stats_card.columnconfigure(c, weight=1)
            ctk.CTkLabel(f, text=l, font=("Segoe UI", 9), text_color=C["dim"]).pack(pady=(4, 0), padx=6)
            lbl = ctk.CTkLabel(f, text=d, font=("Segoe UI", 12, "bold"), text_color=C["cyan"])
            lbl.pack(pady=(0, 4), padx=6)
            self.dash_stats[k] = lbl

        ai_card = ctk.CTkFrame(left, fg_color=C["surface"], corner_radius=8)
        ai_card.pack(fill=tk.BOTH, expand=True)
        ctk.CTkLabel(ai_card, text="🧠 Kronos AI Picks", font=("Segoe UI", 12, "bold"), text_color=C["accent"]).pack(pady=(8, 4), padx=10, anchor="w")
        self.lbl_pick1 = ctk.CTkLabel(ai_card, text="1. Run AI Scanner →", font=("Segoe UI", 10), text_color=C["text"])
        self.lbl_pick1.pack(anchor="w", padx=10, pady=1)
        self.lbl_pick2 = ctk.CTkLabel(ai_card, text="2. Run AI Scanner →", font=("Segoe UI", 10), text_color=C["text"])
        self.lbl_pick2.pack(anchor="w", padx=10, pady=1)
        self.lbl_pick3 = ctk.CTkLabel(ai_card, text="3. Run AI Scanner →", font=("Segoe UI", 10), text_color=C["text"])
        self.lbl_pick3.pack(anchor="w", padx=10, pady=(1, 8))

        # RIGHT: Holdings + Risk
        right = ctk.CTkFrame(mid, fg_color=C["bg"])
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        hold_card = ctk.CTkFrame(right, fg_color=C["surface"], corner_radius=8)
        hold_card.pack(fill=tk.BOTH, expand=True, pady=(0, 8))
        hold_header = ctk.CTkFrame(hold_card, fg_color=C["surface"])
        hold_header.pack(fill=tk.X, padx=10, pady=(8, 4))
        ctk.CTkLabel(hold_header, text="📋 Holdings", font=("Segoe UI", 13, "bold"), text_color=C["accent"]).pack(side=tk.LEFT)
        ctk.CTkLabel(hold_header, text="Double-click to exit", font=("Segoe UI", 9), text_color=C["dim"]).pack(side=tk.RIGHT)

        style = ttk.Style()
        style.configure("M.Treeview", background=C["surface2"], foreground=C["text"], fieldbackground=C["surface2"], font=("Segoe UI", 9), rowheight=30, borderwidth=0)
        style.configure("M.Treeview.Heading", background=C["surface"], foreground=C["accent"], font=("Segoe UI", 9, "bold"), borderwidth=0)
        style.map("M.Treeview", background=[("selected", C["accent"])])

        hold_cols = ("symbol", "qty", "avg", "ltp", "pnl", "pnl_pct", "unrealized")
        self.hold_tree = ttk.Treeview(hold_card, columns=hold_cols, show="headings", height=6, style="M.Treeview")
        for c, w, h_text in zip(hold_cols, [80, 50, 80, 80, 90, 60, 90], ["Stock", "Qty", "Avg", "LTP", "Realized", "P&L %", "Unrealized"]):
            self.hold_tree.heading(c, text=h_text)
            self.hold_tree.column(c, width=w, anchor="center")
        self.hold_tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=(0, 5))
        self.hold_tree.bind("<Double-1>", self._exit_selected_position)

        risk_card = ctk.CTkFrame(right, fg_color=C["surface"], corner_radius=8)
        risk_card.pack(fill=tk.X)
        ctk.CTkLabel(risk_card, text="🛡️ Risk Gates", font=("Segoe UI", 12, "bold"), text_color=C["accent"]).pack(pady=(6, 4), padx=10, anchor="w")
        gates_inner = ctk.CTkFrame(risk_card, fg_color=C["surface"])
        gates_inner.pack(fill=tk.X, padx=10, pady=(0, 8))
        self.dash_gates = {}
        for g in ["G1:Not Halted", "G2:Market Hrs", "G4:Daily Loss", "G5:Max Pos", "G7:Streak", "G8:Confidence", "G9:VIX", "G13:VaR"]:
            f = ctk.CTkFrame(gates_inner, fg_color=C["surface2"], corner_radius=3)
            f.pack(fill=tk.X, padx=2, pady=1)
            ctk.CTkLabel(f, text=g, font=("Segoe UI", 8), text_color=C["text"]).pack(side=tk.LEFT, padx=4, pady=1)
            lbl = ctk.CTkLabel(f, text="OK", font=("Segoe UI", 8, "bold"), text_color=C["green"])
            lbl.pack(side=tk.RIGHT, padx=4, pady=1)
            self.dash_gates[g] = lbl

        self.dash_log = tk.Text(page, bg=C["surface"], fg=C["text"], font=("Consolas", 8), insertbackground="white", borderwidth=0, height=4, wrap=tk.WORD)
        self.dash_log.pack(fill=tk.X, pady=(8, 0))
        self._log("UltraBot AI Terminal ready.")

    # ══════════════════════════════════════════════════
    # TRADING
    # ══════════════════════════════════════════════════
    def _build_trading(self):
        page = ctk.CTkFrame(self.main, fg_color=C["bg"])
        self.pages["trading"] = page
        ctk.CTkLabel(page, text="Trading Control", font=("Segoe UI", 24, "bold"), text_color=C["text"]).pack(anchor="w")

        cf = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        cf.pack(fill=tk.X, pady=10)
        r1 = ctk.CTkFrame(cf, fg_color=C["surface"])
        r1.pack(fill=tk.X, padx=15, pady=10)

        ctk.CTkLabel(r1, text="Mode:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.trade_mode_var = ctk.StringVar(value=self.cfg.broker.mode)
        ctk.CTkOptionMenu(r1, variable=self.trade_mode_var, width=130, values=list(TRADE_MODE_INFO.keys()), fg_color=C["surface2"], button_color=C["accent"], command=self._update_mode_info).pack(side=tk.LEFT, padx=(0, 15))

        ctk.CTkLabel(r1, text="Instrument:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.trade_instrument_var = ctk.StringVar(value="EQ")
        ctk.CTkOptionMenu(r1, variable=self.trade_instrument_var, width=80, values=["EQ", "FUT", "OPT"], fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 15))

        # FIX #5: Capital field shows actual capital
        snap = self.state.snapshot()
        ctk.CTkLabel(r1, text="Capital:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.trade_capital_var = ctk.StringVar(value=str(int(snap.capital)))
        ctk.CTkEntry(r1, textvariable=self.trade_capital_var, width=100, fg_color=C["surface2"], border_width=0).pack(side=tk.LEFT, padx=(0, 15))

        ctk.CTkLabel(r1, text="Risk/Trade:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.risk_per_trade_var = ctk.StringVar(value=str(self.cfg.risk.risk_per_trade_pct))
        ctk.CTkEntry(r1, textvariable=self.risk_per_trade_var, width=50, fg_color=C["surface2"], border_width=0).pack(side=tk.LEFT, padx=(0, 3))
        ctk.CTkLabel(r1, text="%", text_color=C["dim"]).pack(side=tk.LEFT)

        self.mode_info_label = ctk.CTkLabel(cf, text="", font=("Segoe UI", 10), text_color=C["green"], wraplength=800, justify="left")
        self.mode_info_label.pack(padx=15, pady=(0, 10), anchor="w")
        self._update_mode_info(self.cfg.broker.mode)

        bf = ctk.CTkFrame(page, fg_color=C["bg"])
        bf.pack(fill=tk.X, pady=5)
        self.btn_live = ctk.CTkButton(bf, text="▶ START LIVE", fg_color=C["green"], text_color="#000", font=("Segoe UI", 12, "bold"), command=self._start_live)
        self.btn_live.pack(side=tk.LEFT, padx=5)
        self.btn_demo = ctk.CTkButton(bf, text="🎬 DEMO MODE", fg_color=C["purple"], font=("Segoe UI", 12, "bold"), command=self._start_demo)
        self.btn_demo.pack(side=tk.LEFT, padx=5)
        self.btn_stop = ctk.CTkButton(bf, text="⏹ STOP", fg_color=C["yellow"], text_color="#000", font=("Segoe UI", 12, "bold"), command=self._stop_engine, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=5)
        self.btn_halt = ctk.CTkButton(bf, text="🚨 HALT", fg_color=C["red"], font=("Segoe UI", 12, "bold"), command=self._halt_engine, state=tk.DISABLED)
        self.btn_halt.pack(side=tk.LEFT, padx=5)
        self.btn_reset = ctk.CTkButton(bf, text="🔄 RESET", fg_color=C["orange"], text_color="#000", font=("Segoe UI", 12, "bold"), command=self._reset_capital)
        self.btn_reset.pack(side=tk.LEFT, padx=5)

        af = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        af.pack(fill=tk.X, pady=5)
        ai = ctk.CTkFrame(af, fg_color=C["surface"])
        ai.pack(fill=tk.X, padx=15, pady=10)
        ctk.CTkButton(ai, text="Close All", fg_color=C["red"], width=90, command=self._close_all_positions).pack(side=tk.LEFT, padx=5)
        ctk.CTkButton(ai, text="Close Profit", fg_color=C["green"], text_color="#000", width=100, command=lambda: self._close_by_pnl("profit")).pack(side=tk.LEFT, padx=5)
        ctk.CTkButton(ai, text="Close Losing", fg_color=C["yellow"], text_color="#000", width=100, command=lambda: self._close_by_pnl("loss")).pack(side=tk.LEFT, padx=5)

        cf2 = ctk.CTkFrame(page, fg_color=C["bg"])
        cf2.pack(fill=tk.X, pady=(10, 0))
        ctk.CTkLabel(cf2, text="Active Positions", font=("Segoe UI", 14, "bold"), text_color=C["text"]).pack(side=tk.LEFT)
        self.trade_unrealized_label = ctk.CTkLabel(cf2, text="Unrealized: Rs. 0.00", font=("Segoe UI", 12, "bold"), text_color=C["cyan"])
        self.trade_unrealized_label.pack(side=tk.RIGHT, padx=10)
        ctk.CTkButton(cf2, text="EXIT", fg_color=C["red"], width=70, command=self._exit_selected_position).pack(side=tk.RIGHT, padx=3)
        ctk.CTkButton(cf2, text="SET SL", fg_color=C["yellow"], text_color="#000", width=70, command=self._set_sl).pack(side=tk.RIGHT, padx=3)
        ctk.CTkButton(cf2, text="SET TARGET", fg_color=C["accent"], width=100, command=self._set_target).pack(side=tk.RIGHT, padx=3)

        cols = ("symbol", "direction", "qty", "entry", "current", "pnl", "unrealized", "sl", "target", "strategy")
        self.trade_pos_tree = ttk.Treeview(page, columns=cols, show="headings", height=6, style="M.Treeview")
        for c, w in zip(cols, [80, 80, 50, 90, 90, 90, 90, 90, 90, 100]):
            text = c.upper() if c != "unrealized" else "UNRLZD"
            self.trade_pos_tree.heading(c, text=text)
            self.trade_pos_tree.column(c, width=w, anchor="center")
        self.trade_pos_tree.pack(fill=tk.BOTH, expand=True, pady=5)
        self.trade_pos_tree.bind("<Double-1>", self._exit_selected_position)

    def _update_mode_info(self, mode):
        info = TRADE_MODE_INFO.get(mode, {})
        color = C["green"] if info.get("risk") == "None" else C["red"]
        text = (f"📊 Data: {info.get('data', '')}  |  ⚡ Exec: {info.get('exec', '')}  |  "
                f"⚠️ Risk: {info.get('risk', '')}  —  {info.get('desc', '')}")
        self.mode_info_label.configure(text=text, text_color=color)

    # ══════════════════════════════════════════════════
    # AI SCANNER
    # ══════════════════════════════════════════════════
    def _build_scanner(self):
        page = ctk.CTkFrame(self.main, fg_color=C["bg"])
        self.pages["scanner"] = page
        ctk.CTkLabel(page, text="🧠 Kronos AI Scanner", font=("Segoe UI", 24, "bold"), text_color=C["text"]).pack(anchor="w")
        ctk.CTkLabel(page, text="Reads the entire NSE market. Uses AI to find best setups.", font=("Segoe UI", 12), text_color=C["dim"]).pack(anchor="w", pady=(0, 15))

        cf = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        cf.pack(fill=tk.X, pady=5)
        ci = ctk.CTkFrame(cf, fg_color=C["surface"])
        ci.pack(fill=tk.X, padx=15, pady=10)

        ctk.CTkLabel(ci, text="Universe:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.scan_universe_var = ctk.StringVar(value="Top 50")
        ctk.CTkOptionMenu(ci, variable=self.scan_universe_var, width=130, values=["Top 50", "Nifty 50", "Bank Nifty"], fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 15))

        self.scan_ai_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(ci, text="Use AI Brain", variable=self.scan_ai_var, fg_color=C["accent"]).pack(side=tk.LEFT, padx=15)

        ctk.CTkButton(ci, text="🧠 RUN SCAN", fg_color=C["accent"], font=("Segoe UI", 12, "bold"), command=self._run_dynamic_scan).pack(side=tk.LEFT, padx=5)
        self.scan_progress = ctk.CTkLabel(ci, text="", text_color=C["dim"])
        self.scan_progress.pack(side=tk.LEFT, padx=15)

        self.scan_ai_status = ctk.CTkLabel(page, text="", font=("Segoe UI", 10), text_color=C["dim"])
        self.scan_ai_status.pack(anchor="w", pady=(5, 0))
        self._update_ai_status()

        rf = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        rf.pack(fill=tk.BOTH, expand=True, pady=5)
        sc = ("symbol", "score", "regime", "pattern", "confidence", "rationale")
        self.scan_tree = ttk.Treeview(rf, columns=sc, show="headings", height=14, style="M.Treeview")
        for c, w in zip(sc, [80, 60, 90, 120, 80, 250]):
            self.scan_tree.heading(c, text=c.upper())
            self.scan_tree.column(c, width=w, anchor="center" if c != "rationale" else "w")
        self.scan_tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def _update_ai_status(self):
        has_key = bool(self.cfg.groq_api_key or self.cfg.openai_api_key or self.cfg.anthropic_api_key or self.cfg.gemini_api_key)
        if has_key:
            self.scan_ai_status.configure(text="🟢 AI Brain: API key detected — full AI analysis available", text_color=C["green"])
        else:
            self.scan_ai_status.configure(text="🟡 AI Brain: No API key — using rule-based scanner only (set key in Settings)", text_color=C["yellow"])

    # ══════════════════════════════════════════════════
    # BACKTEST
    # ══════════════════════════════════════════════════
    def _build_backtest(self):
        page = ctk.CTkFrame(self.main, fg_color=C["bg"])
        self.pages["backtest"] = page
        ctk.CTkLabel(page, text="Backtest Engine", font=("Segoe UI", 24, "bold"), text_color=C["text"]).pack(anchor="w")

        cf = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        cf.pack(fill=tk.X, pady=10)
        ci = ctk.CTkFrame(cf, fg_color=C["surface"])
        ci.pack(fill=tk.X, padx=15, pady=10)

        ctk.CTkLabel(ci, text="Symbol:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.bt_symbol_var = ctk.StringVar(value="RELIANCE")
        ctk.CTkOptionMenu(ci, variable=self.bt_symbol_var, width=120, values=self.NSE_UNIVERSE[:20], fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 10))

        ctk.CTkLabel(ci, text="Strategy:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.bt_strategy_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(ci, variable=self.bt_strategy_var, width=150, values=["All"] + self.STRATEGIES, fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 10))

        ctk.CTkLabel(ci, text="Period:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.bt_period_var = ctk.StringVar(value="3mo")
        ctk.CTkOptionMenu(ci, variable=self.bt_period_var, width=80, values=["5d", "1mo", "3mo", "6mo", "1y"], fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 10))

        ctk.CTkLabel(ci, text="Interval:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.bt_interval_var = ctk.StringVar(value="1d")
        ctk.CTkOptionMenu(ci, variable=self.bt_interval_var, width=80, values=["5m", "15m", "1h", "1d"], fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 10))

        ctk.CTkButton(ci, text="▶ RUN", fg_color=C["green"], text_color="#000", font=("Segoe UI", 12, "bold"), command=self._run_backtest).pack(side=tk.LEFT, padx=15)
        self.bt_progress = ctk.CTkLabel(ci, text="", text_color=C["dim"])
        self.bt_progress.pack(side=tk.LEFT)

        rf = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        rf.pack(fill=tk.BOTH, expand=True, pady=5)
        bc = ("symbol", "strategy", "trades", "wins", "losses", "pnl", "winrate", "sharpe", "dd")
        self.bt_result_tree = ttk.Treeview(rf, columns=bc, show="headings", height=12, style="M.Treeview")
        for c, w in zip(bc, [90, 120, 60, 50, 50, 100, 80, 70, 70]):
            self.bt_result_tree.heading(c, text=c.upper())
            self.bt_result_tree.column(c, width=w, anchor="center")
        self.bt_result_tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    # ══════════════════════════════════════════════════
    # P&L CHART
    # ══════════════════════════════════════════════════
    def _build_pnl_chart(self):
        page = ctk.CTkFrame(self.main, fg_color=C["bg"])
        self.pages["pnl"] = page
        ctk.CTkLabel(page, text="📈 Equity Curve", font=("Segoe UI", 24, "bold"), text_color=C["text"]).pack(anchor="w")

        sr = ctk.CTkFrame(page, fg_color=C["bg"])
        sr.pack(fill=tk.X, pady=(5, 8))
        self.pnl_stat_labels = {}
        for i, (k, l) in enumerate([
            ("current", "Current Equity"), ("pnl", "Total P&L"),
            ("unrealized", "Unrealized"), ("pnl_pct", "P&L %"), ("peak", "Peak"), ("dd", "Drawdown")
        ]):
            f = ctk.CTkFrame(sr, fg_color=C["surface"], corner_radius=6)
            f.grid(row=0, column=i, padx=4, sticky="nsew")
            sr.columnconfigure(i, weight=1)
            ctk.CTkLabel(f, text=l, font=("Segoe UI", 9), text_color=C["dim"]).pack(pady=(5, 0), padx=8)
            lbl = ctk.CTkLabel(f, text="--", font=("Segoe UI", 13, "bold"), text_color=C["cyan"])
            lbl.pack(pady=(0, 5), padx=8)
            self.pnl_stat_labels[k] = lbl

        ctrl = ctk.CTkFrame(page, fg_color=C["bg"])
        ctrl.pack(fill=tk.X, pady=(0, 5))
        ctk.CTkLabel(ctrl, text="View:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.chart_tf_var = ctk.StringVar(value="All")
        for tf in ["1H", "1D", "1W", "All"]:
            ctk.CTkRadioButton(ctrl, text=tf, variable=self.chart_tf_var, value=tf, fg_color=C["accent"], hover_color=C["accent"], font=("Segoe UI", 10), command=self._chart_tf_changed).pack(side=tk.LEFT, padx=8)
        self.chart_points_label = ctk.CTkLabel(ctrl, text="", text_color=C["dim"])
        self.chart_points_label.pack(side=tk.RIGHT, padx=10)

        chart_frame = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        chart_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        self.chart_canvas = tk.Canvas(chart_frame, bg="#141428", highlightthickness=0, borderwidth=0)
        self.chart_canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def _chart_tf_changed(self):
        self.chart_timeframe = self.chart_tf_var.get()

    def _get_filtered_curve(self):
        now = datetime.datetime.now()
        tf_map = {"1H": 3600, "1D": 86400, "1W": 604800, "All": None}
        seconds = tf_map.get(self.chart_timeframe)
        if seconds is None:
            return self.ui_equity_curve[-500:]
        cutoff = now.timestamp() - seconds
        filtered = [(t, v) for t, v in self.ui_equity_curve if t.timestamp() >= cutoff]
        return filtered if filtered else self.ui_equity_curve[-50:]

    def _draw_chart(self):
        c = self.chart_canvas
        c.delete("all")
        w = c.winfo_width()
        h = c.winfo_height()
        if w < 100 or h < 80:
            return

        data = self._get_filtered_curve()
        if len(data) < 2:
            c.create_text(w // 2, h // 2, text="Waiting for data...", fill=C["dim"], font=("Segoe UI", 12))
            return

        pad_l, pad_r, pad_t, pad_b = 75, 25, 30, 40
        cw = w - pad_l - pad_r
        ch = h - pad_t - pad_b

        invested = self.state.snapshot().starting_capital
        caps = [v for _, v in data]

        min_c = min(min(caps), invested) * 0.997
        max_c = max(max(caps), invested) * 1.003
        if max_c == min_c:
            max_c = min_c + 100

        # Y grid
        for i in range(6):
            y = pad_t + ch * i / 5
            val = max_c - (max_c - min_c) * i / 5
            c.create_line(pad_l, y, w - pad_r, y, fill="#2d2d5e", width=1)
            c.create_text(pad_l - 5, y, text=f"₹{val:,.0f}", fill="#6e6e9a", font=("Consolas", 8), anchor="e")

        # Invested baseline
        inv_y = pad_t + ch * (1 - (invested - min_c) / (max_c - min_c))
        c.create_line(pad_l, inv_y, w - pad_r, inv_y, fill="#4a4a7a", width=1, dash=(6, 4))
        c.create_text(pad_l - 5, inv_y - 10, text="Invested", fill="#6e6e9a", font=("Consolas", 7), anchor="e")

        # Points
        points = []
        for i, (t, v) in enumerate(data):
            x = pad_l + cw * i / max(len(data) - 1, 1)
            y = pad_t + ch * (1 - (v - min_c) / (max_c - min_c))
            points.append((x, y, t))

        # Fill between invested and current
        for i in range(1, len(points)):
            x1, y1, _ = points[i - 1]
            x2, y2, _ = points[i]
            fill_c = "#0a3d2a" if caps[i] >= invested else "#3d0a1a"
            c.create_polygon(x1, y1, x2, y2, x2, inv_y, x1, inv_y, fill=fill_c, outline="")

        # Current line
        for i in range(1, len(points)):
            x1, y1, _ = points[i - 1]
            x2, y2, _ = points[i]
            color = "#00e676" if caps[i] >= invested else "#ff1744"
            c.create_line(x1, y1, x2, y2, fill=color, width=2.5, smooth=True)

        # Trade markers — green dots for wins, red dots for losses
        if self._trade_markers and len(data) >= 2:
            first_ts = data[0][0].timestamp()
            last_ts = data[-1][0].timestamp()
            ts_range = last_ts - first_ts if last_ts != first_ts else 1

            for m_ts, m_pnl in self._trade_markers:
                if m_ts < first_ts or m_ts > last_ts:
                    continue
                # Find x position
                x = pad_l + cw * ((m_ts - first_ts) / ts_range)
                # Find y position — look up equity at that time
                # Approximate by finding closest data point
                closest_y = inv_y
                for i, (t, v) in enumerate(data):
                    if abs(t.timestamp() - m_ts) < 5:  # within 5 seconds
                        closest_y = pad_t + ch * (1 - (v - min_c) / (max_c - min_c))
                        break

                if m_pnl >= 0:
                    c.create_oval(x - 5, closest_y - 5, x + 5, closest_y + 5,
                                  fill=C["green"], outline="white", width=1)
                    c.create_text(x, closest_y - 12, text=f"+₹{m_pnl:.0f}",
                                  fill=C["green"], font=("Segoe UI", 7, "bold"))
                else:
                    c.create_oval(x - 5, closest_y - 5, x + 5, closest_y + 5,
                                  fill=C["red"], outline="white", width=1)
                    c.create_text(x, closest_y + 12, text=f"-₹{abs(m_pnl):.0f}",
                                  fill=C["red"], font=("Segoe UI", 7, "bold"))

        # Current dot
        if points:
            lx, ly, _ = points[-1]
            c.create_oval(lx - 6, ly - 6, lx + 6, ly + 6, fill=C["cyan"], outline="white", width=2)
            pnl_val = caps[-1] - invested
            pnl_pct = (pnl_val / invested * 100) if invested > 0 else 0
            c.create_text(lx + 10, ly,
                          text=f"₹{caps[-1]:,.0f}\n{pnl_pct:+.2f}%",
                          fill=C["cyan"], font=("Segoe UI", 9, "bold"), anchor="w")

        # X labels
        if len(data) >= 2:
            step = max(len(data) // 6, 1)
            for i in range(0, len(data), step):
                t, v = data[i]
                x = pad_l + cw * i / max(len(data) - 1, 1)
                c.create_text(x, h - pad_b + 14, text=t.strftime("%H:%M"), fill="#6e6e9a", font=("Consolas", 7))

        # Legend
        c.create_oval(pad_l + 5, pad_t + 5, pad_l + 11, pad_t + 11, fill=C["green"], outline="")
        c.create_text(pad_l + 15, pad_t + 8, text="Win", fill=C["green"], font=("Segoe UI", 7), anchor="w")
        c.create_oval(pad_l + 45, pad_t + 5, pad_l + 51, pad_t + 11, fill=C["red"], outline="")
        c.create_text(pad_l + 55, pad_t + 8, text="Loss", fill=C["red"], font=("Segoe UI", 7), anchor="w")

        self.chart_points_label.configure(text=f"{len(data)} pts | {len(self._trade_markers)} trades")

    # ══════════════════════════════════════════════════
    # HISTORY
    # ══════════════════════════════════════════════════
    def _build_history(self):
        page = ctk.CTkFrame(self.main, fg_color=C["bg"])
        self.pages["history"] = page
        ctk.CTkLabel(page, text="📋 Trade History", font=("Segoe UI", 24, "bold"), text_color=C["text"]).pack(anchor="w")
        ctk.CTkLabel(page, text="All past trades from the database. Persists across restarts.", font=("Segoe UI", 11), text_color=C["dim"]).pack(anchor="w", pady=(0, 10))

        sr = ctk.CTkFrame(page, fg_color=C["bg"])
        sr.pack(fill=tk.X, pady=(0, 8))
        self.hist_stats = {}
        for i, (k, l) in enumerate([
            ("total", "Total Trades"), ("wins", "Wins"), ("losses", "Losses"),
            ("winrate", "Win Rate"), ("total_pnl", "Total P&L"), ("best", "Best Trade"),
            ("worst", "Worst Trade"), ("pf", "Profit Factor")
        ]):
            f = ctk.CTkFrame(sr, fg_color=C["surface"], corner_radius=6)
            f.grid(row=0, column=i, padx=3, sticky="nsew")
            sr.columnconfigure(i, weight=1)
            ctk.CTkLabel(f, text=l, font=("Segoe UI", 8), text_color=C["dim"]).pack(pady=(4, 0), padx=6)
            lbl = ctk.CTkLabel(f, text="--", font=("Segoe UI", 12, "bold"), text_color=C["cyan"])
            lbl.pack(pady=(0, 4), padx=6)
            self.hist_stats[k] = lbl

        cf = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        cf.pack(fill=tk.X, pady=5)
        ci = ctk.CTkFrame(cf, fg_color=C["surface"])
        ci.pack(fill=tk.X, padx=10, pady=8)

        ctk.CTkLabel(ci, text="Period:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.hist_period_var = ctk.StringVar(value="Last 30 Days")
        ctk.CTkOptionMenu(ci, variable=self.hist_period_var, width=130, values=["Today", "Last 7 Days", "Last 30 Days", "All Time"], fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 15))

        ctk.CTkLabel(ci, text="Symbol:", text_color=C["dim"]).pack(side=tk.LEFT, padx=(0, 5))
        self.hist_symbol_var = ctk.StringVar(value="All")
        ctk.CTkOptionMenu(ci, variable=self.hist_symbol_var, width=100, values=["All"] + self.NSE_UNIVERSE, fg_color=C["surface2"], button_color=C["accent"]).pack(side=tk.LEFT, padx=(0, 15))

        ctk.CTkButton(ci, text="🔄 Refresh", fg_color=C["accent"], width=90, command=self._refresh_history).pack(side=tk.LEFT, padx=5)

        rf = ctk.CTkFrame(page, fg_color=C["surface"], corner_radius=8)
        rf.pack(fill=tk.BOTH, expand=True, pady=5)
        hc = ("date", "symbol", "dir", "entry", "exit", "qty", "pnl", "pnl_pct", "strategy", "reason", "mode")
        self.hist_tree = ttk.Treeview(rf, columns=hc, show="headings", height=14, style="M.Treeview")
        for c, w in zip(hc, [80, 80, 50, 80, 80, 50, 90, 60, 90, 80, 60]):
            self.hist_tree.heading(c, text=c.upper())
            self.hist_tree.column(c, width=w, anchor="center")
        self.hist_tree.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

    def _refresh_history(self):
        for row in self.hist_tree.get_children():
            self.hist_tree.delete(row)

        period_map = {"Today": 1, "Last 7 Days": 7, "Last 30 Days": 30, "All Time": 3650}
        days = period_map.get(self.hist_period_var.get(), 30)

        stats = self.db.get_trade_stats(days=days)
        self.hist_stats["total"].configure(text=str(stats.get("total_trades", 0)))
        self.hist_stats["wins"].configure(text=str(stats.get("wins", 0)), text_color=C["green"])
        self.hist_stats["losses"].configure(text=str(stats.get("losses", 0)), text_color=C["red"])
        self.hist_stats["winrate"].configure(text=f"{stats.get('win_rate', 0)}%")
        total_pnl = stats.get("total_pnl", 0)
        self.hist_stats["total_pnl"].configure(text=f"Rs.{total_pnl:+,.2f}", text_color=C["green"] if total_pnl >= 0 else C["red"])
        self.hist_stats["best"].configure(text=f"Rs.{stats.get('best_trade', 0):+,.2f}", text_color=C["green"])
        self.hist_stats["worst"].configure(text=f"Rs.{stats.get('worst_trade', 0):+,.2f}", text_color=C["red"])
        self.hist_stats["pf"].configure(text=f"{stats.get('profit_factor', 0):.2f}")

        symbol = self.hist_symbol_var.get()
        sym_filter = None if symbol == "All" else symbol
        trades = self.db.get_trades(symbol=sym_filter, limit=200)
        cutoff = _time.time() - (days * 86400)
        trades = [t for t in trades if t.get("exit_time", 0) >= cutoff or t.get("created_at", "") >= "2000"]

        for t in trades[-100:]:
            try:
                exit_dt = datetime.datetime.fromtimestamp(t.get("exit_time", 0)).strftime("%Y-%m-%d %H:%M")
            except (OSError, ValueError):
                exit_dt = str(t.get("created_at", ""))[:16]
            pnl = t.get("pnl", 0)
            self.hist_tree.insert("", tk.END, values=(
                exit_dt, t.get("symbol", ""), t.get("direction", ""),
                f"Rs.{t.get('entry_price', 0):,.2f}", f"Rs.{t.get('exit_price', 0):,.2f}",
                t.get("quantity", 0), f"Rs.{pnl:+,.2f}", f"{t.get('pnl_pct', 0):+.2f}%",
                t.get("strategy_tag", ""), t.get("exit_reason", ""), t.get("mode", ""),
            ))

    # ══════════════════════════════════════════════════
    # SETTINGS
    # ══════════════════════════════════════════════════
    def _build_settings(self):
        page = ctk.CTkFrame(self.main, fg_color=C["bg"])
        self.pages["settings"] = page
        ctk.CTkLabel(page, text="Settings & API Connections", font=("Segoe UI", 24, "bold"), text_color=C["text"]).pack(anchor="w")

        scroll = ctk.CTkScrollableFrame(page, fg_color=C["bg"])
        scroll.pack(fill=tk.BOTH, expand=True, pady=10)

        # AI Provider
        af = ctk.CTkFrame(scroll, fg_color=C["surface"], corner_radius=8)
        af.pack(fill=tk.X, pady=5)
        ctk.CTkLabel(af, text="🤖 AI Provider (Kronos Brain)", font=("Segoe UI", 16, "bold"), text_color=C["accent"]).pack(pady=10, padx=15, anchor="w")

        pr = ctk.CTkFrame(af, fg_color=C["surface"])
        pr.pack(fill=tk.X, padx=15, pady=5)
        ctk.CTkLabel(pr, text="Provider:", text_color=C["dim"], width=80).pack(side=tk.LEFT, padx=(0, 10))
        self.ai_provider_var = ctk.StringVar(value="Groq")
        ctk.CTkOptionMenu(pr, variable=self.ai_provider_var, width=150, values=["Groq", "OpenAI", "Anthropic", "Gemini"], fg_color=C["surface2"], button_color=C["accent"], command=self._update_ai_key_placeholder).pack(side=tk.LEFT)

        kr = ctk.CTkFrame(af, fg_color=C["surface"])
        kr.pack(fill=tk.X, padx=15, pady=5)
        ctk.CTkLabel(kr, text="API Key:", text_color=C["dim"], width=80).pack(side=tk.LEFT, padx=(0, 10))
        self.ai_api_key_entry = ctk.CTkEntry(kr, width=350, fg_color=C["surface2"], border_width=1, placeholder_text="gsk_...")
        self.ai_api_key_entry.pack(side=tk.LEFT, padx=(0, 10))
        ctk.CTkButton(kr, text="🔑 Test AI", fg_color=C["accent"], width=80, command=self._test_ai_connection).pack(side=tk.LEFT)
        self.ai_test_status = ctk.CTkLabel(kr, text="", text_color=C["dim"], wraplength=200)
        self.ai_test_status.pack(side=tk.LEFT, padx=10)

        if self.cfg.groq_api_key:
            self.ai_api_key_entry.insert(0, self.cfg.groq_api_key)

        self.ai_models_label = ctk.CTkLabel(af, text="Models: llama-3.1-70b, llama-3.1-8b, mixtral-8x7b", font=("Segoe UI", 9), text_color=C["dim"])
        self.ai_models_label.pack(padx=15, pady=(0, 10), anchor="w")

        # Risk Settings
        rsf = ctk.CTkFrame(scroll, fg_color=C["surface"], corner_radius=8)
        rsf.pack(fill=tk.X, pady=5)
        ctk.CTkLabel(rsf, text="🛡️ Risk Settings", font=("Segoe UI", 16, "bold"), text_color=C["accent"]).pack(pady=10, padx=15, anchor="w")

        rr = ctk.CTkFrame(rsf, fg_color=C["surface"])
        rr.pack(fill=tk.X, padx=15, pady=5)
        ctk.CTkLabel(rr, text="Risk/Trade %:", text_color=C["dim"], width=100).pack(side=tk.LEFT, padx=(0, 10))
        self.settings_risk_pct_var = ctk.StringVar(value=str(self.cfg.risk.risk_per_trade_pct))
        ctk.CTkEntry(rr, textvariable=self.settings_risk_pct_var, width=80, fg_color=C["surface2"], border_width=1).pack(side=tk.LEFT, padx=(0, 5))
        ctk.CTkLabel(rr, text="% of capital risked per trade (default: 2%)", text_color=C["dim"]).pack(side=tk.LEFT, padx=5)

        rr2 = ctk.CTkFrame(rsf, fg_color=C["surface"])
        rr2.pack(fill=tk.X, padx=15, pady=5)
        ctk.CTkLabel(rr2, text="Max Positions:", text_color=C["dim"], width=100).pack(side=tk.LEFT, padx=(0, 10))
        self.settings_max_pos_var = ctk.StringVar(value=str(self.cfg.risk.max_positions))
        ctk.CTkEntry(rr2, textvariable=self.settings_max_pos_var, width=80, fg_color=C["surface2"], border_width=1).pack(side=tk.LEFT, padx=(0, 5))

        rr3 = ctk.CTkFrame(rsf, fg_color=C["surface"])
        rr3.pack(fill=tk.X, padx=15, pady=(5, 10))
        ctk.CTkLabel(rr3, text="Daily Loss %:", text_color=C["dim"], width=100).pack(side=tk.LEFT, padx=(0, 10))
        self.settings_daily_loss_var = ctk.StringVar(value=str(self.cfg.risk.daily_loss_limit_pct))
        ctk.CTkEntry(rr3, textvariable=self.settings_daily_loss_var, width=80, fg_color=C["surface2"], border_width=1).pack(side=tk.LEFT, padx=(0, 5))

        # Broker
        bf = ctk.CTkFrame(scroll, fg_color=C["surface"], corner_radius=8)
        bf.pack(fill=tk.X, pady=5)
        ctk.CTkLabel(bf, text="🏦 Broker Connection", font=("Segoe UI", 16, "bold"), text_color=C["accent"]).pack(pady=10, padx=15, anchor="w")

        bpr = ctk.CTkFrame(bf, fg_color=C["surface"])
        bpr.pack(fill=tk.X, padx=15, pady=5)
        ctk.CTkLabel(bpr, text="Broker:", text_color=C["dim"], width=80).pack(side=tk.LEFT, padx=(0, 10))
        self.broker_provider_var = ctk.StringVar(value="Shoonya")
        ctk.CTkOptionMenu(bpr, variable=self.broker_provider_var, width=150, values=["Shoonya", "Angel One"], fg_color=C["surface2"], button_color=C["accent"], command=self._update_broker_fields).pack(side=tk.LEFT)

        self.broker_fields_frame = ctk.CTkFrame(bf, fg_color=C["surface"])
        self.broker_fields_frame.pack(fill=tk.X, padx=15, pady=5)
        self.broker_entries = {}

        btr = ctk.CTkFrame(bf, fg_color=C["surface"])
        btr.pack(fill=tk.X, padx=15, pady=(0, 10))
        ctk.CTkButton(btr, text="📡 Test Connection", fg_color=C["accent"], width=140, command=self._test_broker_connection).pack(side=tk.LEFT)
        self.broker_test_status = ctk.CTkLabel(btr, text="", text_color=C["yellow"], wraplength=300)
        self.broker_test_status.pack(side=tk.LEFT, padx=10)
        self._update_broker_fields("Shoonya")

        # DB Info
        dbf = ctk.CTkFrame(scroll, fg_color=C["surface"], corner_radius=8)
        dbf.pack(fill=tk.X, pady=5)
        ctk.CTkLabel(dbf, text="💾 Database", font=("Segoe UI", 16, "bold"), text_color=C["accent"]).pack(pady=10, padx=15, anchor="w")
        db_info = ctk.CTkFrame(dbf, fg_color=C["surface"])
        db_info.pack(fill=tk.X, padx=15, pady=(0, 10))
        db_size = self.db.get_db_size_mb()
        counts = self.db.table_counts()
        ctk.CTkLabel(db_info, text=f"Path: {self.cfg.database.path}  |  Size: {db_size} MB  |  Trades: {counts.get('trades', 0)}  |  Signals: {counts.get('signals', 0)}", font=("Segoe UI", 9), text_color=C["dim"]).pack(anchor="w")

        ctk.CTkButton(scroll, text="💾 Save All Settings", fg_color=C["green"], text_color="#000", font=("Segoe UI", 13, "bold"), command=self._save_all_settings).pack(pady=15)

    def _update_ai_key_placeholder(self, provider):
        self.ai_api_key_entry.delete(0, tk.END)
        ph = {"Groq": "gsk_...", "OpenAI": "sk-...", "Anthropic": "sk-ant-...", "Gemini": "AIza..."}
        self.ai_api_key_entry.configure(placeholder_text=ph.get(provider, ""))
        models = {"Groq": "llama-3.1-70b, llama-3.1-8b, mixtral-8x7b", "OpenAI": "gpt-4o-mini, gpt-4o", "Anthropic": "claude-3-haiku, claude-3.5-sonnet", "Gemini": "gemini-1.5-flash, gemini-1.5-pro"}
        self.ai_models_label.configure(text=f"Models: {models.get(provider, '')}")

    def _update_broker_fields(self, broker):
        for w in self.broker_fields_frame.winfo_children():
            w.destroy()
        self.broker_entries = {}
        fields = {
            "Shoonya": [("user", "User ID", self.cfg.shoonya_user, False), ("password", "Password", self.cfg.shoonya_password, True), ("totp_key", "TOTP Key", self.cfg.shoonya_totp_key, True)],
            "Angel One": [("api_key", "API Key", self.cfg.angel_api_key, False), ("client_id", "Client ID", self.cfg.angel_client_id, False), ("password", "Password", self.cfg.angel_password, True), ("totp_key", "TOTP Key", self.cfg.angel_totp_key, True)],
        }
        for key, label, default, hidden in fields.get(broker, []):
            r = ctk.CTkFrame(self.broker_fields_frame, fg_color=C["surface"])
            r.pack(fill=tk.X, pady=2)
            ctk.CTkLabel(r, text=label + ":", text_color=C["dim"], width=80).pack(side=tk.LEFT, padx=(0, 10))
            entry = ctk.CTkEntry(r, width=300, fg_color=C["surface2"], border_width=1, show="*" if hidden else "")
            entry.pack(side=tk.LEFT)
            if default:
                entry.insert(0, default)
            self.broker_entries[key] = entry

    # ══════════════════════════════════════════════════
    # CONNECTION TESTS
    # ══════════════════════════════════════════════════
    def _test_ai_connection(self):
        api_key = self.ai_api_key_entry.get()
        provider = self.ai_provider_var.get()
        if not api_key:
            self.ai_test_status.configure(text="❌ Enter a key first", text_color=C["red"])
            return
        self.ai_test_status.configure(text="⏳ Testing...", text_color=C["yellow"])

        def worker():
            try:
                from kronos.llm_brain import test_api_key
                result = test_api_key(provider, api_key)
                if result["success"]:
                    self.ai_test_status.configure(text=f"✅ {result['message'][:40]}", text_color=C["green"])
                else:
                    self.ai_test_status.configure(text=f"❌ {result['message'][:40]}", text_color=C["red"])
            except ImportError:
                self.ai_test_status.configure(text="❌ llm_brain.py not found", text_color=C["red"])
            except Exception as e:
                self.ai_test_status.configure(text=f"❌ {str(e)[:40]}", text_color=C["red"])

        threading.Thread(target=worker, daemon=True).start()

    def _test_broker_connection(self):
        has_creds = any(e.get() for e in self.broker_entries.values())
        if not has_creds:
            self.broker_test_status.configure(text="⏳ Testing Yahoo fallback...", text_color=C["yellow"])

            def worker_yahoo():
                try:
                    import yfinance as yf
                    price = yf.Ticker("RELIANCE.NS").fast_info.last_price
                    if price > 0:
                        self.broker_test_status.configure(text=f"✅ Yahoo OK (₹{price:.0f})", text_color=C["green"])
                    else:
                        self.broker_test_status.configure(text="❌ Yahoo failed", text_color=C["red"])
                except Exception as e:
                    self.broker_test_status.configure(text=f"❌ {str(e)[:30]}", text_color=C["red"])

            threading.Thread(target=worker_yahoo, daemon=True).start()
        else:
            self.broker_test_status.configure(text="✅ Credentials saved", text_color=C["green"])

    # ══════════════════════════════════════════════════
    # MARKET DATA
    # ══════════════════════════════════════════════════
    def _fetch_market_data(self):
        def worker():
            try:
                import yfinance as yf
                for key, ticker in [("NIFTY50", "^NSEI"), ("SENSEX", "^BSESN"), ("BANKNIFTY", "^NSEBANK"), ("VIX", "^INDIAVIX")]:
                    try:
                        info = yf.Ticker(ticker).fast_info
                        self.market_data[key]["price"] = round(info.last_price, 2) if info.last_price else 0
                    except Exception:
                        pass
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()
        self.root.after(60000, self._fetch_market_data)

    # ══════════════════════════════════════════════════
    # TRADING ACTIONS — all fixes applied
    # ══════════════════════════════════════════════════
    def _start_live(self):
        mode = self.trade_mode_var.get()
        if mode in ("live", "dual", "hybrid"):
            if not messagebox.askyesno("⚠️ LIVE TRADING", f"Mode: {mode}\nReal money!\n\nAre you sure?"):
                return

        self.cfg.broker.mode = mode
        try:
            self.cfg.capital = float(self.trade_capital_var.get())
        except ValueError:
            pass
        try:
            self.cfg.risk.risk_per_trade_pct = float(self.risk_per_trade_var.get())
        except ValueError:
            pass

        # FIX #8: Unique session ID
        self._session_id = f"{datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')}_{mode}"

        # FIX #1,#2,#6: Always start fresh session
        self.state.start_new_session()
        self.ui_equity_curve = [(datetime.datetime.now(), self.state.snapshot().capital)]

        self._log(f"Starting LIVE | mode={mode} | capital=₹{self.state.snapshot().capital:,.0f}")

        from core.engine import TradingEngine
        self.engine_thread = TradingEngine(self.cfg)
        self.state = self.engine_thread.state
        self.is_running = True

        threading.Thread(target=self.engine_thread.run, daemon=True).start()

        self.btn_live.configure(state=tk.DISABLED)
        self.btn_demo.configure(state=tk.DISABLED)
        self.btn_stop.configure(state=tk.NORMAL)
        self.btn_halt.configure(state=tk.NORMAL)
        self.btn_reset.configure(state=tk.DISABLED)
        self.sidebar_status.configure(text="● LIVE", text_color=C["green"])
        self.db.save_audit("GUI_START_LIVE", f"mode={mode}", "INFO")

    def _start_demo(self):
        self._log("Starting DEMO...")
        try:
            self.cfg.risk.risk_per_trade_pct = float(self.risk_per_trade_var.get())
        except ValueError:
            pass

        # FIX #8: Unique session ID
        self._session_id = f"{datetime.datetime.now().strftime('%Y-%m-%d_%H%M%S')}_demo"

        # FIX #1,#2,#6: Always start fresh session
        self.state.start_new_session()
        self.ui_equity_curve = [(datetime.datetime.now(), self.state.snapshot().capital)]

        # FIX #3: Pass db and session_id to demo engine
        from gui.demo import DemoEngine
        self.demo_engine = DemoEngine(
            state=self.state,
            db=self.db,
            session_id=self._session_id,
        )
        self.demo_engine.start()
        self.is_running = True

        self.btn_live.configure(state=tk.DISABLED)
        self.btn_demo.configure(state=tk.DISABLED)
        self.btn_stop.configure(state=tk.NORMAL)
        self.btn_halt.configure(state=tk.NORMAL)
        self.btn_reset.configure(state=tk.DISABLED)
        self.sidebar_status.configure(text="● DEMO", text_color=C["purple"])
        self.db.save_audit("GUI_START_DEMO", f"capital=₹{self.state.snapshot().capital:,.0f}", "INFO")

    def _stop_engine(self):
        self._log("Stopping...")
        if self.demo_engine:
            self.demo_engine.stop()
        if self.engine_thread:
            self.engine_thread.stop()

        # Save state to DB
        try:
            snap = self.state.snapshot()
            self.db.save_state_snapshot(snap)
            self.db.save_equity_point(self._session_id, snap.capital, "STOP")
        except Exception as e:
            self._log(f"DB save on stop error: {e}")

        self.is_running = False
        self.btn_live.configure(state=tk.NORMAL)
        self.btn_demo.configure(state=tk.NORMAL)
        self.btn_stop.configure(state=tk.DISABLED)
        self.btn_halt.configure(state=tk.DISABLED)
        self.btn_reset.configure(state=tk.NORMAL)
        self.sidebar_status.configure(text="● STOPPED", text_color=C["yellow"])
        self.db.save_audit("GUI_STOP", "Engine stopped", "INFO")

    def _halt_engine(self):
        self._log("🚨 HALT!")
        self.state.halt("Manual halt from GUI")
        self.sidebar_status.configure(text="● HALTED", text_color=C["red"])
        self.db.save_audit("GUI_HALT", "Manual halt", "WARNING")

    def _reset_capital(self):
        """FIX #12: Reset capital AND clear DB snapshot."""
        if not messagebox.askyesno("🔄 Reset Capital", "Reset capital and clear all positions?"):
            return
        try:
            new_cap = float(self.trade_capital_var.get())
        except ValueError:
            new_cap = self.cfg.capital

        # FIX #4: Close all positions (even with price=0)
        snap = self.state.snapshot()
        for sym in list(snap.positions.keys()):
            pos = snap.positions.get(sym)
            if pos:
                exit_price = pos.current_price if pos.current_price > 0 else pos.entry_price
                self.state.close_position(sym, exit_price)

        # Create fresh state
        self.state = StateManager(new_cap, self.cfg.broker.mode)
        self.ui_equity_curve = [(datetime.datetime.now(), new_cap)]
        self.trade_capital_var.set(str(int(new_cap)))

        # FIX #12: Clear DB snapshot so old state doesn't restore
        try:
            self.db.save_state_snapshot(self.state.snapshot())
        except Exception:
            pass

        self._log(f"Capital reset to Rs. {new_cap:,.0f}")
        self.db.save_audit("GUI_RESET", f"Reset to Rs. {new_cap:,.0f}", "WARNING")

    def _close_all_positions(self):
        """FIX #4: Handle positions with current_price=0."""
        snap = self.state.snapshot()
        for sym in list(snap.positions.keys()):
            pos = snap.positions.get(sym)
            if pos:
                # Use entry price as fallback if current_price is 0
                exit_price = pos.current_price if pos.current_price > 0 else pos.entry_price
                pnl = self.state.close_position(sym, exit_price)
                self.db.save_trade(pos, exit_price, pnl, self._session_id, self.cfg.broker.mode, exit_reason="MANUAL_CLOSE_ALL")
        self._log("All positions closed")

    def _close_by_pnl(self, d):
        """FIX #10: Re-snapshot for each position close."""
        while True:
            snap = self.state.snapshot()
            closed_any = False
            for sym, pos in list(snap.positions.items()):
                if pos.current_price <= 0:
                    continue
                if d == "profit" and pos.unrealized_pnl >= 0:
                    pnl = self.state.close_position(sym, pos.current_price)
                    self.db.save_trade(pos, pos.current_price, pnl, self._session_id, self.cfg.broker.mode, exit_reason="MANUAL_CLOSE_PROFIT")
                    closed_any = True
                    break  # Re-snapshot after each close
                elif d == "loss" and pos.unrealized_pnl < 0:
                    pnl = self.state.close_position(sym, pos.current_price)
                    self.db.save_trade(pos, pos.current_price, pnl, self._session_id, self.cfg.broker.mode, exit_reason="MANUAL_CLOSE_LOSS")
                    closed_any = True
                    break
            if not closed_any:
                break

    def _exit_selected_position(self, event=None):
        for tree in [self.hold_tree, self.trade_pos_tree]:
            sel = tree.selection()
            if sel:
                vals = tree.item(sel[0])["values"]
                if vals:
                    sym = str(vals[0])
                    snap = self.state.snapshot()
                    if sym in snap.positions:
                        pos = snap.positions[sym]
                        exit_price = pos.current_price if pos.current_price > 0 else pos.entry_price
                        pnl = self.state.close_position(sym, exit_price)
                        self.db.save_trade(pos, exit_price, pnl, self._session_id, self.cfg.broker.mode, exit_reason="MANUAL_EXIT")
                        self._log(f"EXITED: {sym} | PnL: Rs.{pnl:+,.2f}")
                return

    def _set_target(self):
        sel = self.trade_pos_tree.selection()
        if not sel:
            return
        sym = self.trade_pos_tree.item(sel[0])["values"][0]
        if sym:
            d = ctk.CTkInputDialog(text=f"New TARGET for {sym}:", title="Set Target")
            v = d.get_input()
            if v:
                try:
                    self.state._state.positions[str(sym)].target = float(v)
                    self._log(f"Target: {sym} → Rs. {v}")
                except (KeyError, ValueError):
                    pass

    def _set_sl(self):
        sel = self.trade_pos_tree.selection()
        if not sel:
            return
        sym = self.trade_pos_tree.item(sel[0])["values"][0]
        if sym:
            d = ctk.CTkInputDialog(text=f"New SL for {sym}:", title="Set Stop Loss")
            v = d.get_input()
            if v:
                try:
                    self.state._state.positions[str(sym)].stop_loss = float(v)
                    self._log(f"SL: {sym} → Rs. {v}")
                except (KeyError, ValueError):
                    pass

    # ══════════════════════════════════════════════════
    # SCANNER ACTIONS
    # ══════════════════════════════════════════════════
    def _run_dynamic_scan(self):
        for r in self.scan_tree.get_children():
            self.scan_tree.delete(r)

        def worker():
            try:
                from kronos.scanner import KronosScanner
            except ImportError:
                self.scan_progress.configure(text="❌ scanner.py not found")
                return
            try:
                from data.feeds.yahoo_feed import YahooFeed
            except ImportError:
                self.scan_progress.configure(text="❌ yahoo_feed.py not found")
                return

            self._log(f"Scanning {len(self.NSE_UNIVERSE)} stocks...")
            self.scan_progress.configure(text="Fetching data...")

            try:
                feed = YahooFeed(symbols=self.NSE_UNIVERSE, timeframe="1d")
                feed.connect()
            except Exception as e:
                self.scan_progress.configure(text=f"❌ Feed: {str(e)[:30]}")
                return

            self.scan_progress.configure(text="Analyzing...")
            try:
                scanner = KronosScanner()
                results = scanner.scan(self.NSE_UNIVERSE, feed)
            except Exception as e:
                self.scan_progress.configure(text=f"❌ Scan: {str(e)[:30]}")
                return

            if self.scan_ai_var.get():
                self.scan_progress.configure(text="AI analyzing...")
                try:
                    from kronos.llm_brain import KronosLLMBrain
                    brain = KronosLLMBrain(self.cfg)
                    if brain.is_ai_ready:
                        for r in sorted(results, key=lambda x: x.score, reverse=True)[:5]:
                            try:
                                bars = feed.get_history(r.symbol, 50)
                                if len(bars) >= 20:
                                    sig = brain.analyze_symbol(r.symbol, bars)
                                    if sig and sig.confidence > 0.5:
                                        r.score = sig.confidence
                                        r.top_pattern = sig.pattern
                                        r.top_confidence = sig.confidence
                                        r.notes = sig.rationale
                            except Exception:
                                pass
                        self._log("AI analysis complete ✅")
                    else:
                        self._log("AI Brain not ready — no API key. Rules only.")
                except ImportError:
                    self._log("AI Brain not found — llm_brain.py missing. Rules only.")
                except Exception as e:
                    self._log(f"AI error: {e}")

            passed = sorted([r for r in results if r.score >= 0.4], key=lambda x: x.score, reverse=True)
            for r in passed[:15]:
                self.scan_tree.insert("", tk.END, values=(r.symbol, f"{r.score:.2f}", r.regime, r.top_pattern, f"{r.top_confidence:.2f}", r.notes))

            if len(passed) >= 1:
                self.lbl_pick1.configure(text=f"1. {passed[0].symbol} ({passed[0].top_pattern}) {passed[0].score:.0%}")
            if len(passed) >= 2:
                self.lbl_pick2.configure(text=f"2. {passed[1].symbol} ({passed[1].top_pattern}) {passed[1].score:.0%}")
            if len(passed) >= 3:
                self.lbl_pick3.configure(text=f"3. {passed[2].symbol} ({passed[2].top_pattern}) {passed[2].score:.0%}")

            self.scan_progress.configure(text=f"Done. {len(passed)} setups.")
            self._log(f"Scan: {len(passed)} setups")

        threading.Thread(target=worker, daemon=True).start()

    # ══════════════════════════════════════════════════
    # BACKTEST
    # ══════════════════════════════════════════════════
    def _run_backtest(self):
        sym = self.bt_symbol_var.get()
        strat = None if self.bt_strategy_var.get() == "All" else self.bt_strategy_var.get()
        per = self.bt_period_var.get()
        intv = self.bt_interval_var.get()
        self.bt_progress.configure(text="Running...")

        def worker():
            try:
                from backtest.engine import BacktestEngine
                cfg = load_config()
                cfg.force_market_open = True
                r = BacktestEngine(cfg).run(sym, period=per, interval=intv, strategy_name=strat)
                for row in self.bt_result_tree.get_children():
                    self.bt_result_tree.delete(row)
                self.bt_result_tree.insert("", tk.END, values=(
                    r.symbol, r.strategy_name, r.total_trades, r.wins, r.losses,
                    f"Rs.{r.total_pnl:+,.2f}", f"{r.win_rate}%", f"{r.sharpe_ratio:.2f}", f"{r.max_drawdown_pct:.2f}%"
                ))
                self.bt_progress.configure(text="Done!")
                self._log(f"Backtest: {sym} PnL=Rs.{r.total_pnl:+,.2f}")
            except Exception as e:
                self.bt_progress.configure(text=f"Error: {str(e)[:30]}")

        threading.Thread(target=worker, daemon=True).start()

    # ══════════════════════════════════════════════════
    # SETTINGS SAVE
    # ══════════════════════════════════════════════════
    def _save_all_settings(self):
        provider = self.ai_provider_var.get()
        key = self.ai_api_key_entry.get()
        if provider == "Groq":
            self.cfg.groq_api_key = key
        elif provider == "OpenAI":
            self.cfg.openai_api_key = key
        elif provider == "Anthropic":
            self.cfg.anthropic_api_key = key
        elif provider == "Gemini":
            self.cfg.gemini_api_key = key

        broker = self.broker_provider_var.get()
        if broker == "Shoonya":
            self.cfg.shoonya_user = self.broker_entries.get("user", ctk.CTkEntry()).get() if "user" in self.broker_entries else ""
            self.cfg.shoonya_password = self.broker_entries.get("password", ctk.CTkEntry()).get() if "password" in self.broker_entries else ""
            self.cfg.shoonya_totp_key = self.broker_entries.get("totp_key", ctk.CTkEntry()).get() if "totp_key" in self.broker_entries else ""
        elif broker == "Angel One":
            self.cfg.angel_api_key = self.broker_entries.get("api_key", ctk.CTkEntry()).get() if "api_key" in self.broker_entries else ""
            self.cfg.angel_client_id = self.broker_entries.get("client_id", ctk.CTkEntry()).get() if "client_id" in self.broker_entries else ""
            self.cfg.angel_password = self.broker_entries.get("password", ctk.CTkEntry()).get() if "password" in self.broker_entries else ""
            self.cfg.angel_totp_key = self.broker_entries.get("totp_key", ctk.CTkEntry()).get() if "totp_key" in self.broker_entries else ""

        try:
            self.cfg.risk.risk_per_trade_pct = float(self.settings_risk_pct_var.get())
            self.cfg.risk.max_positions = int(self.settings_max_pos_var.get())
            self.cfg.risk.daily_loss_limit_pct = float(self.settings_daily_loss_var.get())
        except ValueError:
            pass

        self.risk_per_trade_var.set(str(self.cfg.risk.risk_per_trade_pct))

        env_map = {
            "GROQ_API_KEY": self.cfg.groq_api_key, "OPENAI_API_KEY": self.cfg.openai_api_key,
            "ANTHROPIC_API_KEY": self.cfg.anthropic_api_key, "GEMINI_API_KEY": self.cfg.gemini_api_key,
            "SHOONYA_USER": self.cfg.shoonya_user, "SHOONYA_PASSWORD": self.cfg.shoonya_password,
            "SHOONYA_TOTP_KEY": self.cfg.shoonya_totp_key,
            "ANGEL_API_KEY": self.cfg.angel_api_key, "ANGEL_CLIENT_ID": self.cfg.angel_client_id,
            "ANGEL_PASSWORD": self.cfg.angel_password, "ANGEL_TOTP_KEY": self.cfg.angel_totp_key,
        }
        with open(".env", "w") as f:
            for k, v in env_map.items():
                f.write(f"{k}={v}\n")
        self._log("Settings saved!")
        self._update_ai_status()
        messagebox.showinfo("Saved", "Settings saved. Restart to apply connections.")

    # ══════════════════════════════════════════════════
    # REFRESH LOOP — with correct equity math
    # ══════════════════════════════════════════════════
    def _refresh_loop(self):
        snap = self.state.snapshot()

        # ── ACCURATE P&L CALCULATIONS ──
        try:
            realized_pnl = snap.daily_pnl
            unrealized = 0.0
            total_entry_cost = 0.0

            for p in snap.positions.values():
                total_entry_cost += p.entry_price * p.quantity
                price = p.current_price if p.current_price > 0 else p.entry_price
                if p.direction == "LONG":
                    unrealized += (price - p.entry_price) * p.quantity
                else:
                    unrealized += (p.entry_price - price) * p.quantity

            total_equity = snap.capital + total_entry_cost + unrealized
            total_pnl = total_equity - snap.starting_capital
            total_pnl_pct = (total_pnl / snap.starting_capital) * 100 if snap.starting_capital > 0 else 0
            total_pnl_c = C["green"] if total_pnl >= 0 else C["red"]
            realized_c = C["green"] if realized_pnl >= 0 else C["red"]
            unrealized_c = C["green"] if unrealized >= 0 else C["orange"]
        except Exception as e:
            self._log(f"PnL calc error: {e}")
            self.root.after(2000, self._refresh_loop)
            return

        # ── Dashboard labels ──
        try:
            self.dash_big_pnl.configure(text=f"Rs. {total_equity:,.2f}", text_color=C["text"])
            self.dash_pnl_change.configure(
                text=f"Total P&L: Rs. {total_pnl:+,.2f} ({total_pnl_pct:+.2f}%)",
                text_color=total_pnl_c
            )
            self.dash_unrealized.configure(
                text=f"Unrealized: Rs. {unrealized:+,.2f} | Realized: Rs. {realized_pnl:+,.2f}",
                text_color=unrealized_c
            )
            self.dash_stats["free_cash"].configure(text=f"Rs.{snap.capital:,.0f}")
            self.dash_stats["in_market"].configure(text=f"Rs.{total_entry_cost:,.0f}")
            self.dash_stats["unrealized_pnl"].configure(text=f"Rs.{unrealized:+,.2f}", text_color=unrealized_c)
            self.dash_stats["realized_pnl"].configure(text=f"Rs.{realized_pnl:+,.2f}", text_color=realized_c)
            self.dash_stats["total_return"].configure(text=f"Rs.{total_pnl:+,.2f}", text_color=total_pnl_c)
            self.dash_stats["total_return_pct"].configure(text=f"{total_pnl_pct:+.2f}%", text_color=total_pnl_c)
            self.dash_stats["positions"].configure(text=str(snap.position_count()))
            self.dash_stats["drawdown"].configure(text=f"{snap.drawdown_pct():.2f}%")
            self.trade_capital_var.set(str(int(snap.capital)))
        except Exception as e:
            self._log(f"Dashboard error: {e}")

        # ── Market Indices ──
        try:
            for key, lbls in self.idx_labels.items():
                md = self.market_data.get(key, {"price": 0, "change": 0, "pct": 0})
                if md["price"] > 0:
                    lbls["price"].configure(text=f"{md['price']:,.2f}")
                    pct = md.get("pct", 0)
                    chg = md.get("change", 0)
                    if pct != 0:
                        lbls["change"].configure(
                            text=f"{chg:+,.2f} ({pct:+.2f}%)",
                            text_color=C["green"] if pct >= 0 else C["red"]
                        )
                    else:
                        lbls["change"].configure(text="")
        except Exception as e:
            self._log(f"Indices error: {e}")

        # ── Time & Market Status ──
        is_open = False
        try:
            now = datetime.datetime.now()
            self.lbl_time.configure(text=now.strftime("%H:%M:%S IST"))
            self.sidebar_clock.configure(text=now.strftime("%d %b %H:%M"))
            mo = now.replace(hour=9, minute=15)
            mc = now.replace(hour=15, minute=30)
            is_open = mo <= now <= mc and now.weekday() < 5
            self.lbl_market_status.configure(
                text="🟢 OPEN" if is_open else "🔴 CLOSED",
                text_color=C["green"] if is_open else C["red"]
            )
        except Exception as e:
            self._log(f"Time error: {e}")

        # ── Risk Gates ──
        try:
            gc = {
                "G1:Not Halted": not snap.is_halted,
                "G2:Market Hrs": is_open or self.cfg.force_market_open,
                "G4:Daily Loss": snap.daily_loss_pct() > self.cfg.risk.daily_loss_limit_pct,
                "G5:Max Pos": snap.position_count() < self.cfg.risk.max_positions,
                "G7:Streak": snap.loss_streak < self.cfg.risk.max_loss_streak,
                "G8:Confidence": True,
                "G9:VIX": snap.vix <= self.cfg.risk.vix_halt_threshold if snap.vix > 0 else True,
                "G13:VaR": True,
            }
            for g, ok in gc.items():
                if g in self.dash_gates:
                    self.dash_gates[g].configure(
                        text="OK" if ok else "BLOCK",
                        text_color=C["green"] if ok else C["red"]
                    )
        except Exception as e:
            self._log(f"Risk gates error: {e}")

        # ── Holdings table ──
        try:
            for row in self.hold_tree.get_children():
                self.hold_tree.delete(row)
            for sym, pos in snap.positions.items():
                try:
                    upnl = pos.unrealized_pnl
                    upnl_pct = pos.unrealized_pnl_pct
                    self.hold_tree.insert("", tk.END, values=(
                        sym, int(pos.quantity),
                        f"Rs.{pos.entry_price:,.2f}",
                        f"Rs.{pos.current_price:,.2f}",
                        "Rs.0.00",
                        f"{upnl_pct:+.2f}%",
                        f"Rs.{upnl:+,.2f}"
                    ))
                except Exception as e:
                    self._log(f"Holdings row error {sym}: {e}")
        except Exception as e:
            self._log(f"Holdings error: {e}")

        # ── Trading positions table ──
        try:
            for row in self.trade_pos_tree.get_children():
                self.trade_pos_tree.delete(row)
            total_unrealized_trading = 0.0
            for sym, pos in snap.positions.items():
                try:
                    upnl = pos.unrealized_pnl
                    total_unrealized_trading += upnl
                    self.trade_pos_tree.insert("", tk.END, values=(
                        sym, pos.direction, int(pos.quantity),
                        f"Rs.{pos.entry_price:,.2f}",
                        f"Rs.{pos.current_price:,.2f}",
                        "Rs.0.00",
                        f"Rs.{upnl:+,.2f}",
                        f"Rs.{pos.stop_loss:,.2f}",
                        f"Rs.{pos.target:,.2f}",
                        pos.strategy_tag
                    ))
                except Exception as e:
                    self._log(f"Trade row error {sym}: {e}")
            ur_c = C["green"] if total_unrealized_trading >= 0 else C["orange"]
            self.trade_unrealized_label.configure(
                text=f"Total Unrealized: Rs. {total_unrealized_trading:+,.2f}", text_color=ur_c
            )
        except Exception as e:
            self._log(f"Trading table error: {e}")

        # ── Track trade markers from DB ──
        try:
            recent_trades = self.db.get_trades(limit=20)
            self._trade_markers = []
            for t in recent_trades:
                et = t.get("exit_time", 0)
                pnl = t.get("pnl", 0)
                if et > 0:
                    self._trade_markers.append((et, pnl))
        except Exception:
            pass

        # ── Equity Curve & P&L stats ──
        try:
            self.ui_equity_curve.append((datetime.datetime.now(), total_equity))
            peak = max(v for _, v in self.ui_equity_curve)
            dd = ((peak - total_equity) / peak) * 100 if peak > 0 else 0

            self.pnl_stat_labels["current"].configure(text=f"Rs.{total_equity:,.0f}")
            self.pnl_stat_labels["pnl"].configure(text=f"Rs.{total_pnl:+,.2f}", text_color=total_pnl_c)
            self.pnl_stat_labels["unrealized"].configure(text=f"Rs.{unrealized:+,.2f}", text_color=unrealized_c)
            self.pnl_stat_labels["pnl_pct"].configure(text=f"{total_pnl_pct:+.2f}%", text_color=total_pnl_c)
            self.pnl_stat_labels["peak"].configure(text=f"Rs.{peak:,.0f}")
            self.pnl_stat_labels["dd"].configure(
                text=f"{dd:.2f}%", text_color=C["red"] if dd > 1 else C["green"]
            )
        except Exception as e:
            self._log(f"Equity stats error: {e}")

        # ── Chart ──
        try:
            self._draw_chart()
        except Exception as e:
            self._log(f"Chart error: {e}")

        # ── Periodic DB Sync ──
        try:
            now_ts = _time.time()
            if now_ts - self._last_db_save_time >= 30:
                self.db.save_state_snapshot(snap)
                self.db.save_equity_point(self._session_id, total_equity, "PERIODIC")
                self._last_db_save_time = now_ts
                db_size = self.db.get_db_size_mb()
                self.sidebar_db.configure(text=f"💾 DB: {db_size} MB")
        except Exception as e:
            self._log(f"DB sync error: {e}")

        self.root.after(2000, self._refresh_loop)
        
    def _log(self, msg):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        try:
            if hasattr(self, "dash_log") and self.dash_log.winfo_exists():
                self.dash_log.insert(tk.END, f"[{ts}] {msg}\n")
                self.dash_log.see(tk.END)
        except Exception:
            pass

    def run(self):
        self.root.mainloop()


def launch_gui():
    UltraBotApp().run()


if __name__ == "__main__":
    launch_gui()