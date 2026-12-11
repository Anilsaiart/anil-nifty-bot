"""
Anil ki 4 indicator strategies (Nifty + Bank Nifty options, PAPER TRADING).
Logic Anil ke diye code jaisa hai; chhote bug-fix comments mein "FIX" likhe hain.
Ye file Telegram ko seedha message nahi bhejti: functions messages ki list lautate hain,
bot.py unhe bhejta hai.
"""
import json
import os
import datetime as dt
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

import config as C

IST = ZoneInfo("Asia/Kolkata")
STRATEGIES = [
    "Strat_1_Scalping_5m",
    "Strat_2_Momentum_5m",
    "Strat_3_Pullback_10m",
    "Strat_4_ORB_Trend_15m",
    "Strat_5_Hedged_Spread_15m",
    "Strat_6_Credit_Spread_15m",
]
TICKERS = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"


def _t(s):
    h, m = map(int, s.split(":"))
    return dtime(h, m)


def is_trading_day(d):
    return d.weekday() < 5 and d.isoformat() not in C.NSE_HOLIDAYS


# ==========================================
# LEDGER
# ==========================================
def _new_strat():
    return {"capital": C.INITIAL_CAPITAL, "daily_pnl": 0.0, "weekly_pnl": 0.0, "monthly_pnl": 0.0,
            "total_trades": 0, "wins": 0, "losses": 0, "active_trade": None,
            "day": "", "trades_today": 0, "last_signal": "", "sl_streak": 0,
            "w_trades": 0, "w_wins": 0, "w_losses": 0, "w_peak": 0.0, "w_maxdd": 0.0}


def load_ledger():
    if os.path.exists(C.LEDGER_FILE):
        with open(C.LEDGER_FILE, "r", encoding="utf-8") as f:
            led = json.load(f)
    else:
        led = {}
    led.setdefault("strategies", {})
    for s in STRATEGIES:
        led["strategies"].setdefault(s, _new_strat())
        for k, v in _new_strat().items():
            led["strategies"][s].setdefault(k, v)
    led.setdefault("log", [])
    led.setdefault("paused", False)
    return led


def save_ledger(led):
    led["log"] = led["log"][-300:]
    with open(C.LEDGER_FILE, "w", encoding="utf-8") as f:
        json.dump(led, f, indent=2, ensure_ascii=False)


# ==========================================
# DATA + INDICATORS
# ==========================================
def fetch_data(ticker, interval="5m", rng="5d"):
    """Yahoo chart API (yfinance jaisa data, cloud pe zyada reliable). Last row = chalu candle."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(ticker)}"
    r = requests.get(url, params={"interval": interval, "range": rng}, headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({"Open": q["open"], "High": q["high"], "Low": q["low"], "Close": q["close"],
                       "Volume": q.get("volume") or [0] * len(res["timestamp"])},
                      index=pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(IST))
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    df["Volume"] = df["Volume"].fillna(0)
    return df if len(df) else None


def add_indicators(df):
    df = df.copy()
    df["EMA9"] = df["Close"].ewm(span=9, adjust=False).mean()
    df["EMA20"] = df["Close"].ewm(span=20, adjust=False).mean()
    df["EMA21"] = df["Close"].ewm(span=21, adjust=False).mean()
    df["EMA50"] = df["Close"].ewm(span=50, adjust=False).mean()

    delta = df["Close"].diff()
    gain = delta.where(delta > 0, 0).rolling(window=14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
    rs = gain / loss
    df["RSI"] = 100 - (100 / (1 + rs))

    df["BB_Mid"] = df["Close"].rolling(window=20).mean()
    df["BB_Std"] = df["Close"].rolling(window=20).std()
    df["BB_Upper"] = df["BB_Mid"] + 2 * df["BB_Std"]
    df["BB_Lower"] = df["BB_Mid"] - 2 * df["BB_Std"]

    ema12 = df["Close"].ewm(span=12, adjust=False).mean()
    ema26 = df["Close"].ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["MACD_Signal"] = df["MACD"].ewm(span=9, adjust=False).mean()

    # ATR(14) aur candle body (range/momentum filter ke liye)
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    df["ATR"] = tr.rolling(14).mean()
    df["Range"] = df["High"] - df["Low"]
    df["Body"] = (df["Close"] - df["Open"]).abs()
    df["BB_Width"] = (df["BB_Upper"] - df["BB_Lower"]) / df["BB_Mid"]

    # 2026-12-11: Supertrend(10,3) aur ADX(14) - Strat 2 / Strat 5 ke naye design ke liye
    atr_w = tr.ewm(alpha=1 / 10, adjust=False).mean()
    hl2 = (df["High"] + df["Low"]) / 2
    ub, lb = (hl2 + 3 * atr_w).values, (hl2 - 3 * atr_w).values
    c = df["Close"].values
    fu, fl = ub.copy(), lb.copy()
    sdir, st = [1.0] * len(df), [float("nan")] * len(df)
    for i in range(1, len(df)):
        fu[i] = ub[i] if (ub[i] < fu[i - 1] or c[i - 1] > fu[i - 1]) else fu[i - 1]
        fl[i] = lb[i] if (lb[i] > fl[i - 1] or c[i - 1] < fl[i - 1]) else fl[i - 1]
        if sdir[i - 1] == 1 and c[i] < fl[i]:
            sdir[i] = -1.0
        elif sdir[i - 1] == -1 and c[i] > fu[i]:
            sdir[i] = 1.0
        else:
            sdir[i] = sdir[i - 1]
        st[i] = fl[i] if sdir[i] == 1 else fu[i]
    df["ST_dir"], df["ST"] = sdir, st
    up_m, dn_m = df["High"].diff(), -df["Low"].diff()
    pdm = up_m.where((up_m > dn_m) & (up_m > 0), 0.0)
    ndm = dn_m.where((dn_m > up_m) & (dn_m > 0), 0.0)
    atr14 = tr.ewm(alpha=1 / 14, adjust=False).mean()
    pdi = 100 * pdm.ewm(alpha=1 / 14, adjust=False).mean() / atr14
    ndi = 100 * ndm.ewm(alpha=1 / 14, adjust=False).mean() / atr14
    df["PDI"], df["NDI"] = pdi, ndi
    df["ADX"] = (100 * (pdi - ndi).abs() / (pdi + ndi)).ewm(alpha=1 / 14, adjust=False).mean()

    # VWAP. Index (^NSEI) ka volume Yahoo pe 0 aata hai, isliye ye asal mein
    # din ka average typical price ban jaata hai (Anil ke code jaisa: 0 -> 1).
    # FIX: groupby(...).replace() pandas mein error deta tha.
    df["Date"] = df.index.date
    vol = df["Volume"].replace(0, 1)
    tp = (df["High"] + df["Low"] + df["Close"]) / 3
    df["VWAP"] = (tp * vol).groupby(df["Date"]).cumsum() / vol.groupby(df["Date"]).cumsum()
    return df


def resample(df, rule, offset=None):
    agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    return df.resample(rule, offset=offset).agg(agg).dropna()


# ==========================================
# PAPER TRADE
# ==========================================
def can_open(d, strat, signal_key):
    """Common guards: ek trade, same candle dobara nahi, daily limit, 2 SL streak."""
    if d["active_trade"] is not None or d["last_signal"] == signal_key:
        return False
    limit = C.MAX_TRADES_PER_STRAT.get(strat, C.MAX_TRADES_PER_DAY)
    if limit and d["trades_today"] >= limit:
        return False
    if strat in C.SL_STREAK_STRATS and d["sl_streak"] >= C.SL_STREAK_STOP:
        return False
    win = C.ENTRY_WINDOW.get(strat)
    if win and not (_t(win[0]) <= datetime.now(IST).time() <= _t(win[1])):
        return False
    return True


def _book(d, pnl, reason):
    """Har exit ka hisab ek jagah: capital, daily/weekly/monthly, W/L, weekly drawdown, SL streak."""
    d["capital"] = round(d["capital"] + pnl, 2)
    for k in ("daily_pnl", "weekly_pnl", "monthly_pnl"):
        d[k] = round(d[k] + pnl, 2)
    d["total_trades"] += 1
    d["wins" if pnl > 0 else "losses"] += 1
    d["w_trades"] += 1
    d["w_wins" if pnl > 0 else "w_losses"] += 1
    d["w_peak"] = max(d["w_peak"], d["weekly_pnl"])
    d["w_maxdd"] = round(max(d["w_maxdd"], d["w_peak"] - d["weekly_pnl"]), 2)
    if "SL" in reason or "STOP LOSS" in reason:
        d["sl_streak"] += 1
    elif pnl > 0:
        d["sl_streak"] = 0
    d["active_trade"] = None


def risk_lots(risk_per_qty, lot):
    """₹RISK_PER_TRADE ke hisab se lots (kam se kam 1)."""
    if risk_per_qty <= 0:
        return 1
    return max(1, int(C.RISK_PER_TRADE // (risk_per_qty * lot)))


def get_atm_strike(index_name, spot):
    step = 50 if index_name == "NIFTY" else 100
    return int(round(spot / step) * step)


def enter_virtual_trade(led, strat, index_name, action, spot, sl, tp1, tp2, signal_key):
    d = led["strategies"][strat]
    if not can_open(d, strat, signal_key):      # FIX: same candle, daily limit, SL streak
        return None

    strike = get_atm_strike(index_name, spot)
    opt_type = "CE" if "CE" in action else "PE"
    est_premium = round(spot * 0.006, 2)
    lot = C.LOT_SIZES[index_name]
    # Barabar risk: SL lagne par ~₹RISK_PER_TRADE nuksan; ₹50,000 base se zyada paisa nahi lagta
    lots = min(risk_lots(sl, lot), max(1, int(C.INITIAL_CAPITAL // (est_premium * lot))))
    qty = lots * lot
    now = datetime.now(IST)

    trade = {"index": index_name, "strike": f"{strike} {opt_type}", "action": action,
             "entry_spot": round(spot, 2), "entry_premium": est_premium,
             "current_sl_premium": round(est_premium - sl, 2),
             "tp1_premium": round(est_premium + tp1, 2), "tp2_premium": round(est_premium + tp2, 2),
             "qty": qty, "tp1_hit": False, "entry_time": now.strftime("%I:%M %p")}
    d["active_trade"] = trade
    d["last_signal"] = signal_key
    d["trades_today"] += 1
    led["log"].append({"day": now.date().isoformat(), "strat": strat, "index": index_name,
                       "strike": trade["strike"], "entry": est_premium, "time": trade["entry_time"],
                       "exit": None, "pnl": None, "reason": "OPEN"})
    return f"""🟢 <b>PAPER TRADE ENTRY | {strat}</b>

📊 <b>Index:</b> {index_name} | <b>Action:</b> {action}
🎯 <b>Strike:</b> <code>{trade['strike']}</code>
📦 <b>Qty:</b> {qty} ({lots} Lots)
💰 <b>Entry Premium (est.):</b> ₹{est_premium}

🛑 <b>SL:</b> ₹{trade['current_sl_premium']} (-{sl} pts) | Risk ~₹{round(sl * qty):,}
🏆 <b>Target 1:</b> ₹{trade['tp1_premium']} (+{tp1} pts)
🚀 <b>Target 2:</b> ₹{trade['tp2_premium']} (+{tp2} pts)
💼 <b>Available Capital:</b> ₹{round(d['capital'], 2)}"""


def enter_hedged_spread(led, index_name, direction, spot, signal_key, atr15=None):
    strat = "Strat_5_Hedged_Spread_15m"
    d = led["strategies"][strat]
    if not can_open(d, strat, signal_key):
        return None
    atm = get_atm_strike(index_name, spot)
    lot = C.LOT_SIZES[index_name]
    gap = 200 if index_name == "NIFTY" else 500
    if direction == "BULLISH":
        buy_leg, sell_leg = f"{atm} CE", f"{atm + gap} CE"
    else:
        buy_leg, sell_leg = f"{atm} PE", f"{atm - gap} PE"
    buy_prem = round(spot * 0.006, 2)
    sell_prem = round(spot * 0.0025, 2)
    net_debit = round(buy_prem - sell_prem, 2)
    # 2026-12-11: SL = 1.5 x ATR(15m) spot, net delta 0.25 -> per qty. Target = 2R (1:2)
    atr15 = atr15 or spot * 0.0015
    sl_q = round(min(0.25 * 1.5 * atr15, net_debit * 0.40), 2)
    tp_q = round(min(2 * sl_q, (gap - net_debit) * 0.6), 2)
    if sl_q <= 0 or tp_q < sl_q * 1.5:     # spread ki max profit target ke laayak nahi -> skip
        return None
    lots = risk_lots(sl_q, lot)
    qty = lots * lot
    now = datetime.now(IST)
    trade = {"index": index_name, "type": "HEDGED_SPREAD", "sl_q": sl_q, "tp_q": tp_q, "direction": direction,
             "buy_leg": buy_leg, "sell_leg": sell_leg, "entry_spot": round(spot, 2),
             "buy_entry_prem": buy_prem, "sell_entry_prem": sell_prem, "net_debit": net_debit,
             "qty": qty, "entry_time": now.strftime("%I:%M %p")}
    d["active_trade"] = trade
    d["last_signal"] = signal_key
    d["trades_today"] += 1
    led["log"].append({"day": now.date().isoformat(), "strat": strat, "index": index_name,
                       "strike": f"{buy_leg} / -{sell_leg}", "entry": net_debit, "time": trade["entry_time"],
                       "exit": None, "pnl": None, "reason": "OPEN"})
    return f"""🛡️ <b>HEDGED SPREAD ENTRY | {strat}</b>

📊 <b>Index:</b> {index_name} (15m) | <b>View:</b> {direction}
🟢 <b>BUY Leg:</b> <code>{buy_leg}</code> @ ₹{buy_prem}
🔴 <b>SELL Hedge:</b> <code>{sell_leg}</code> @ ₹{sell_prem}
💰 <b>Net Cost (Max Risk):</b> ₹{net_debit}/qty | <b>Qty:</b> {qty}

🎯 <b>Target:</b> +₹{tp_q}/qty ({round(tp_q / net_debit * 100)}%) | 🛑 <b>SL:</b> -₹{sl_q}/qty ({round(sl_q / net_debit * 100)}%)
⚖️ <b>R:R</b> 1:{round(tp_q / sl_q, 1)} | Risk ~₹{round(sl_q * qty):,} | Max profit (spread) ₹{round(gap - net_debit, 2)}/qty
💼 <b>Capital Allocated:</b> ₹{d['capital']}"""


def _close_spread(led, strat, trade, net_pnl_per_qty, reason):
    d = led["strategies"][strat]
    pnl = round(net_pnl_per_qty * trade["qty"], 2)
    _book(d, pnl, reason)
    exit_val = round(trade["net_debit"] + net_pnl_per_qty, 2)
    for row in reversed(led["log"]):
        if row["strat"] == strat and row["exit"] is None:
            row.update(exit=exit_val, pnl=pnl, reason=reason)
            break
    icon = "💰 PROFIT" if pnl >= 0 else "🔻 LOSS"
    return f"""{reason} | <b>{strat}</b>

🛡️ <b>Spread:</b> {trade['index']} BUY {trade['buy_leg']} / SELL {trade['sell_leg']}
📥 <b>Net Debit:</b> ₹{trade['net_debit']} | 📤 <b>Exit Value:</b> ₹{exit_val}
{icon}: <b>₹{pnl}</b>
🏦 <b>Updated Capital:</b> ₹{d['capital']}"""


def enter_credit_spread(led, index_name, direction, spot, signal_key):
    strat = "Strat_6_Credit_Spread_15m"
    d = led["strategies"][strat]
    if not can_open(d, strat, signal_key):
        return None
    atm = get_atm_strike(index_name, spot)
    qty = 1 * C.LOT_SIZES[index_name]
    sell_gap = 100 if index_name == "NIFTY" else 200
    hedge_gap = 400 if index_name == "NIFTY" else 800
    if direction == "BULLISH":                       # Bull Put Spread
        sell_leg, buy_leg = f"{atm - sell_gap} PE", f"{atm - hedge_gap} PE"
    else:                                            # Bear Call Spread
        sell_leg, buy_leg = f"{atm + sell_gap} CE", f"{atm + hedge_gap} CE"
    sell_prem = round(spot * 0.0042, 2)
    buy_prem = round(spot * 0.0015, 2)
    net_credit = round(sell_prem - buy_prem, 2)
    now = datetime.now(IST)
    trade = {"index": index_name, "type": "CREDIT_SPREAD", "direction": direction,
             "sell_leg": sell_leg, "buy_leg": buy_leg, "entry_spot": round(spot, 2),
             "sell_entry_prem": sell_prem, "buy_entry_prem": buy_prem, "net_credit": net_credit,
             "qty": qty, "entry_time": now.strftime("%I:%M %p"), "entry_ts": now.isoformat()}
    d["active_trade"] = trade
    d["last_signal"] = signal_key
    d["trades_today"] += 1
    led["log"].append({"day": now.date().isoformat(), "strat": strat, "index": index_name,
                       "strike": f"-{sell_leg} / +{buy_leg}", "entry": net_credit, "time": trade["entry_time"],
                       "exit": None, "pnl": None, "reason": "OPEN"})
    return f"""🏦 <b>PRO CREDIT SPREAD ENTRY | {strat}</b>

📊 <b>Index:</b> {index_name} (15m) | <b>View:</b> {direction}
🔴 <b>SELL Main Leg:</b> <code>{sell_leg}</code> @ ₹{sell_prem}
🟢 <b>BUY Hedge Leg:</b> <code>{buy_leg}</code> @ ₹{buy_prem}
💰 <b>Net Credit Received:</b> ₹{net_credit}/qty | <b>Qty:</b> {qty}

🎯 <b>Target:</b> +50% of Net Credit | 🛑 <b>SL:</b> -100% of Net Credit (1:1)
💼 <b>Wallet Capital:</b> ₹{d['capital']}"""


def credit_pnl_now(trade, spot_now, now=None):
    diff = spot_now - trade["entry_spot"]
    if trade["direction"] == "BEARISH":
        diff = -diff
    now = now or datetime.now(IST)
    mins = max(0.0, (now - datetime.fromisoformat(trade["entry_ts"])).total_seconds() / 60)
    theta = (int(mins // 15)) * trade["net_credit"] * 0.03   # har poore 15 min pe 3% decay
    return round(diff * 0.20 + theta, 2)                     # net delta 0.35 - 0.15


def _close_credit(led, strat, trade, pnl_q, reason):
    d = led["strategies"][strat]
    pnl = round(pnl_q * trade["qty"], 2)
    _book(d, pnl, reason)
    exit_val = round(trade["net_credit"] - pnl_q, 2)      # spread wapas khareedne ki keemat
    for row in reversed(led["log"]):
        if row["strat"] == strat and row["exit"] is None:
            row.update(exit=exit_val, pnl=pnl, reason=reason)
            break
    icon = "💰 PROFIT" if pnl >= 0 else "🔻 LOSS"
    return f"""{reason} | <b>{strat}</b>

🏦 <b>Spread:</b> {trade['index']} SELL {trade['sell_leg']} / BUY {trade['buy_leg']}
📥 <b>Net Credit:</b> ₹{trade['net_credit']} | 📤 <b>Exit Cost:</b> ₹{exit_val}
{icon}: <b>₹{pnl}</b>
🏦 <b>Updated Capital:</b> ₹{d['capital']}"""


def spread_pnl_now(trade, spot_now):
    diff = spot_now - trade["entry_spot"]
    if trade["direction"] == "BEARISH":
        diff = -diff
    return round(diff * 0.25, 2)     # net delta 0.50 - 0.25


def _close(led, strat, trade, price, reason):
    d = led["strategies"][strat]
    pnl = round((price - trade["entry_premium"]) * trade["qty"], 2)
    _book(d, pnl, reason)
    for row in reversed(led["log"]):
        if row["strat"] == strat and row["exit"] is None:
            row.update(exit=price, pnl=pnl, reason=reason)
            break
    icon = "💰 PROFIT" if pnl >= 0 else "🔻 LOSS"
    return f"""{reason} | <b>{strat}</b>

🎯 <b>Strike:</b> {trade['index']} {trade['strike']}
📥 <b>Entry:</b> ₹{trade['entry_premium']} | 📤 <b>Exit:</b> ₹{price}
{icon}: <b>₹{pnl}</b>
🏦 <b>Updated Capital:</b> ₹{d['capital']}"""


def est_premium_now(trade, spot_now):
    diff = spot_now - trade["entry_spot"]
    if "PE" in trade["action"]:
        diff = -diff
    return round(max(0.05, trade["entry_premium"] + diff * 0.5), 2)


def monitor_active_trades(led, spots, now_t):
    msgs = []
    for strat, d in led["strategies"].items():
        trade = d["active_trade"]
        if not trade or trade["index"] not in spots:
            continue
        if trade.get("type") == "CREDIT_SPREAD":
            cpl = credit_pnl_now(trade, spots[trade["index"]])
            reason = None
            if cpl >= trade["net_credit"] * 0.50:
                reason = "🏆 CREDIT SPREAD TARGET (+50%)"
            elif cpl <= -trade["net_credit"] * 1.00:
                reason = "🛑 CREDIT SPREAD SL HIT"
            elif now_t >= _t(C.SQUARE_OFF):
                reason = "⏰ 3:15 PM AUTO SQUARE-OFF"
            if reason:
                msgs.append(_close_credit(led, strat, trade, cpl, reason))
            continue
        if trade.get("type") == "HEDGED_SPREAD":
            npl = spread_pnl_now(trade, spots[trade["index"]])
            reason = None
            tp_q = trade.get("tp_q", trade["net_debit"] * 0.35)
            sl_q = trade.get("sl_q", trade["net_debit"] * 0.25)
            if npl >= tp_q:
                reason = "🚀 HEDGED TARGET HIT"
            elif npl <= -sl_q:
                reason = "🛑 HEDGED SL HIT"
            elif now_t >= _t(C.SQUARE_OFF):
                reason = "⏰ 3:15 PM AUTO SQUARE-OFF"
            if reason:
                msgs.append(_close_spread(led, strat, trade, npl, reason))
            continue
        p = est_premium_now(trade, spots[trade["index"]])
        if not trade["tp1_hit"] and p >= trade["tp1_premium"]:
            trade["tp1_hit"] = True
            trade["current_sl_premium"] = trade["entry_premium"]
            msgs.append(f"🔔 <b>TARGET 1 HIT ({strat})!</b>\nSL ko Cost (₹{trade['entry_premium']}) "
                        f"pe trail kar diya. Target 2 ke liye hold jaari...")
        reason = None
        if p >= trade["tp2_premium"]:
            reason = "🚀 TARGET 2 ACHIEVED"
        elif p <= trade["current_sl_premium"]:
            reason = "🛑 STOP LOSS HIT" if not trade["tp1_hit"] else "⚖️ COST-TO-COST TRAIL EXIT"
        elif now_t >= _t(C.SQUARE_OFF):
            reason = "⏰ 3:15 PM AUTO SQUARE-OFF"
        if reason:
            msgs.append(_close(led, strat, trade, p, reason))
    return msgs


def square_off_all(reason="⛔ MANUAL STOP"):
    led = load_ledger()
    spots = {}
    for k, sym in TICKERS.items():
        df = fetch_data(sym, "5m", "1d")
        if df is not None:
            spots[k] = float(df["Close"].iloc[-1])
    msgs = []
    for strat, d in led["strategies"].items():
        tr = d["active_trade"]
        if tr and tr["index"] in spots and tr.get("type") == "CREDIT_SPREAD":
            msgs.append(_close_credit(led, strat, tr, credit_pnl_now(tr, spots[tr["index"]]), reason))
        elif tr and tr["index"] in spots and tr.get("type") == "HEDGED_SPREAD":
            msgs.append(_close_spread(led, strat, tr, spread_pnl_now(tr, spots[tr["index"]]), reason))
        elif tr and tr["index"] in spots:
            msgs.append(_close(led, strat, tr, est_premium_now(tr, spots[tr["index"]]), reason))
    save_ledger(led)
    return msgs


# ==========================================
# STRATEGY LOOP (har minute)
# ==========================================
def evaluate_strategies():
    now = datetime.now(IST)
    t = now.time()
    if not is_trading_day(now.date()):                     # FIX: weekend/holiday pe kuch nahi
        return []
    # FIX: monitoring 3:20 tak chale taki 3:15 auto square-off sach mein ho
    if t < _t(C.ENTRY_START) or t > dtime(15, 20):
        return []

    led = load_ledger()
    today = now.date().isoformat()
    for d in led["strategies"].values():
        if d["day"] != today:
            d["day"], d["trades_today"], d["sl_streak"] = today, 0, 0
    msgs, spots = [], {}
    can_enter = not led["paused"] and t < _t(C.SQUARE_OFF) and not (_t(C.NO_ENTRY[0]) <= t <= _t(C.NO_ENTRY[1]))

    for idx, sym in TICKERS.items():
        try:
            df5 = fetch_data(sym, "5m", "5d")
        except Exception:  # noqa
            continue
        if df5 is None or len(df5) < 50:
            continue
        if df5.index[-1].date() != now.date() or (now - df5.index[-1].to_pydatetime()).total_seconds() > 900:
            continue                                        # FIX: purana/stale data pe trade nahi
        df5 = add_indicators(df5)
        spots[idx] = float(df5["Close"].iloc[-1])
        if not can_enter:
            continue

        last, prev = df5.iloc[-2], df5.iloc[-3]
        k5 = f"{idx}|{df5.index[-2]}"

        # STRATEGY 1: Super-Fast Scalping (5m)
        if last["Close"] > last["VWAP"] and prev["EMA9"] <= prev["EMA21"] and last["EMA9"] > last["EMA21"] and last["RSI"] > 55:
            msgs.append(enter_virtual_trade(led, "Strat_1_Scalping_5m", idx, "BUY CE", spots[idx], 15, 22, 35, k5))
        elif last["Close"] < last["VWAP"] and prev["EMA9"] >= prev["EMA21"] and last["EMA9"] < last["EMA21"] and last["RSI"] < 45:
            msgs.append(enter_virtual_trade(led, "Strat_1_Scalping_5m", idx, "BUY PE", spots[idx], 15, 22, 35, k5))

        # STRATEGY 2: Momentum (5m) - 2026-12-11 NAYA DESIGN (60 din backtest ke baad)
        # Entry: MACD histogram zero cross (5m) + 5m Supertrend aur 15m Supertrend dono same disha
        #        + price VWAP ke sahi taraf + EMA20/EMA50 trend. Volume use nahi (Yahoo pe 0).
        # SL: 1.5 x ATR(5m) spot -> premium (delta 0.5). Target 1 = 1.5R (SL cost pe), Target 2 = 2.5R.
        st15 = add_indicators(resample(df5, "15min")).iloc[-2]["ST_dir"]
        h_now, h_prev = last["MACD"] - last["MACD_Signal"], prev["MACD"] - prev["MACD_Signal"]
        if pd.notna(last["ATR"]):
            sl2 = round(0.5 * min(max(1.5 * last["ATR"], spots[idx] * 0.0003), spots[idx] * 0.002), 1)
            tp1_2, tp2_2 = round(sl2 * 1.5, 1), round(sl2 * 2.5, 1)
            if (h_now > 0 >= h_prev and last["ST_dir"] == 1 and st15 == 1 and last["Close"] > last["VWAP"]
                    and last["EMA20"] > last["EMA50"]):
                msgs.append(enter_virtual_trade(led, "Strat_2_Momentum_5m", idx, "BUY CE", spots[idx], sl2, tp1_2, tp2_2, k5))
            elif (h_now < 0 <= h_prev and last["ST_dir"] == -1 and st15 == -1 and last["Close"] < last["VWAP"]
                    and last["EMA20"] < last["EMA50"]):
                msgs.append(enter_virtual_trade(led, "Strat_2_Momentum_5m", idx, "BUY PE", spots[idx], sl2, tp1_2, tp2_2, k5))

        # STRATEGY 3: Intraday Pullback (10m). FIX: candles 9:15 se align (offset 5min)
        df10 = add_indicators(resample(df5, "10min", "5min"))
        if len(df10) >= 3:
            l10 = df10.iloc[-2]
            k10 = f"{idx}|{df10.index[-2]}"
            if l10["EMA20"] > l10["EMA50"] and l10["Low"] <= l10["EMA20"] and l10["Close"] > l10["EMA20"] and l10["MACD"] > l10["MACD_Signal"]:
                msgs.append(enter_virtual_trade(led, "Strat_3_Pullback_10m", idx, "BUY CE", spots[idx], 30, 60, 90, k10))
            elif l10["EMA20"] < l10["EMA50"] and l10["High"] >= l10["EMA20"] and l10["Close"] < l10["EMA20"] and l10["MACD"] < l10["MACD_Signal"]:
                msgs.append(enter_virtual_trade(led, "Strat_3_Pullback_10m", idx, "BUY PE", spots[idx], 30, 60, 90, k10))

        # STRATEGY 4: ORB Trend-Following (15m)
        df15 = add_indicators(resample(df5, "15min"))
        tc = df15[df15.index.date == now.date()]
        if len(tc) >= 2:
            orb_high, orb_low = tc.iloc[0]["High"], tc.iloc[0]["Low"]
            l15 = tc.iloc[-2]
            k15 = f"{idx}|{tc.index[-2]}"
            if l15["Close"] > orb_high:
                msgs.append(enter_virtual_trade(led, "Strat_4_ORB_Trend_15m", idx, "BUY CE", spots[idx], 35, 75, 120, k15))
            elif l15["Close"] < orb_low:
                msgs.append(enter_virtual_trade(led, "Strat_4_ORB_Trend_15m", idx, "BUY PE", spots[idx], 35, 75, 120, k15))

        # STRATEGY 5: Hedged Spread (15m) - EMA 20/50 trend + close EMA20 ke upar/neeche
        if len(df15) >= 3:
            l15 = df15.iloc[-2]
            k15s = f"{idx}|{df15.index[-2]}"
            # 2026-12-11 NAYA DESIGN: 15m Supertrend trend + ADX > 18 + EMA20 pullback ke baad
            # wapas trend ki disha mein close (VWAP ke sahi taraf). SL 1.5xATR(15m), Target 2R.
            q15 = df15.iloc[-3]
            atr15 = float(l15["ATR"]) if pd.notna(l15["ATR"]) else None
            if atr15 and l15["ADX"] > 18:
                if (l15["ST_dir"] == 1 and q15["Low"] <= q15["EMA20"] and l15["Close"] > l15["EMA20"]
                        and l15["Close"] > l15["Open"] and l15["Close"] > l15["VWAP"]):
                    msgs.append(enter_hedged_spread(led, idx, "BULLISH", spots[idx], k15s, atr15))
                elif (l15["ST_dir"] == -1 and q15["High"] >= q15["EMA20"] and l15["Close"] < l15["EMA20"]
                        and l15["Close"] < l15["Open"] and l15["Close"] < l15["VWAP"]):
                    msgs.append(enter_hedged_spread(led, idx, "BEARISH", spots[idx], k15s, atr15))

        # STRATEGY 6: Credit Spread (15m) - VWAP + EMA20 + RSI, sirf 9:45 AM - 2:00 PM
        if len(df15) >= 3 and dtime(9, 45) <= t <= dtime(14, 0):
            l15 = df15.iloc[-2]
            k15c = f"{idx}|{df15.index[-2]}"
            if l15["Close"] > l15["VWAP"] and l15["Close"] > l15["EMA20"] and l15["RSI"] > 52:
                msgs.append(enter_credit_spread(led, idx, "BULLISH", spots[idx], k15c))
            elif l15["Close"] < l15["VWAP"] and l15["Close"] < l15["EMA20"] and l15["RSI"] < 48:
                msgs.append(enter_credit_spread(led, idx, "BEARISH", spots[idx], k15c))

    msgs += monitor_active_trades(led, spots, t)
    save_ledger(led)
    return [m for m in msgs if m]


# ==========================================
# REPORTS
# ==========================================
def performance_report(period_type="DAILY", reset=True, title=None):
    led = load_ledger()
    key = f"{period_type.lower()}_pnl"
    msg = f"📊 <b>{title or period_type + ' PAPER TRADING REPORT'}</b> 📊\n"
    msg += f"📅 Date: {datetime.now(IST).strftime('%d-%b-%Y')}\n━━━━━━━━━━━━━━━━━━━━━━\n\n"
    total, rank = 0, []
    for s, d in led["strategies"].items():
        pnl = d[key]
        wr = round(d["wins"] / d["total_trades"] * 100, 1) if d["total_trades"] else 0
        icon = "🟢" if pnl >= 0 else "🔴"
        pct = round(pnl / C.INITIAL_CAPITAL * 100, 2)
        msg += (f"🔹 <b>{s}</b>\n   • {period_type} P&L: {icon} <b>₹{pnl}</b> ({pct:+}% on ₹50k)\n"
                f"   • Current Capital: ₹{d['capital']} (Start: ₹{int(C.INITIAL_CAPITAL):,})\n"
                f"   • Win Rate: {wr}% ({d['wins']}W / {d['losses']}L)\n")
        if period_type == "WEEKLY":
            wwr = round(d["w_wins"] / d["w_trades"] * 100, 1) if d["w_trades"] else 0
            msg += f"   • Is hafte: {d['w_trades']} trades, {wwr}% win, Max DD ₹{d['w_maxdd']}\n"
        msg += "\n"
        rank.append((pnl, s))
        total += d["capital"]
        if reset:
            d[key] = 0.0
            if period_type == "WEEKLY":
                d.update(w_trades=0, w_wins=0, w_losses=0, w_peak=0.0, w_maxdd=0.0)
    if reset:
        save_ledger(led)
    if period_type in ("WEEKLY", "MONTHLY") and rank:
        rank.sort(reverse=True)
        msg += "🏁 <b>Ranking (₹50k base):</b>\n" + "\n".join(
            f"{i}. {n} ₹{p}" for i, (p, n) in enumerate(rank, 1)) + "\n\n"
    net = round(total - C.INITIAL_CAPITAL * len(STRATEGIES), 2)
    msg += (f"━━━━━━━━━━━━━━━━━━━━━━\n💰 <b>Total Virtual Capital:</b> ₹{round(total, 2)}\n"
            f"📈 <b>Overall Net P&L:</b> ₹{net}\n<i>Premium estimate hai (spot ka 0.6%, delta 0.5). Charges nahi kaate.</i>")
    return msg


def wallet_status():
    led = load_ledger()
    lines = ["💼 <b>Wallet Status</b>" + ("  (⏸ PAUSED)" if led["paused"] else "")]
    for s, d in led["strategies"].items():
        lines.append(f"\n🔹 {s}: ₹{d['capital']:,.0f} ({d['capital'] - C.INITIAL_CAPITAL:+,.0f})")
        tr = d["active_trade"]
        if tr and tr.get("type") == "CREDIT_SPREAD":
            lines.append(f"   Open credit spread: {tr['index']} SELL {tr['sell_leg']} / BUY {tr['buy_leg']} "
                         f"x{tr['qty']}, net credit ₹{tr['net_credit']}")
        elif tr and tr.get("type") == "HEDGED_SPREAD":
            lines.append(f"   Open spread: {tr['index']} BUY {tr['buy_leg']} / SELL {tr['sell_leg']} "
                         f"x{tr['qty']}, net debit ₹{tr['net_debit']}")
        elif tr:
            lines.append(f"   Open: {tr['index']} {tr['strike']} x{tr['qty']} @ ₹{tr['entry_premium']} "
                         f"(SL ₹{tr['current_sl_premium']}, T2 ₹{tr['tp2_premium']})")
    return "\n".join(lines)


def todays_trades():
    led = load_ledger()
    today = datetime.now(IST).date().isoformat()
    rows = [r for r in led["log"] if r["day"] == today]
    if not rows:
        return "Aaj abhi tak koi trade nahi."
    out = ["📜 <b>Aaj ke Trades</b>"]
    for r in rows:
        st = f"{r['reason']} @ ₹{r['exit']} → ₹{r['pnl']}" if r["exit"] is not None else "OPEN"
        out.append(f"{r['time']} {r['strat']} {r['index']} {r['strike']} @ ₹{r['entry']} → {st}")
    return "\n".join(out)


def set_paused(v):
    led = load_ledger()
    led["paused"] = bool(v)
    save_ledger(led)


def is_paused():
    return load_ledger()["paused"]
