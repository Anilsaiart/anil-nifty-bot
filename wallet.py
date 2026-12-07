"""Virtual wallets, trades, settings - SQLite."""
import sqlite3
import datetime as dt
from zoneinfo import ZoneInfo

import config as C

IST = ZoneInfo("Asia/Kolkata")
STRATS = ["S1", "S2", "S3"]
NAMES = {"S1": "Strategy 1 (Trend & Momentum)",
         "S2": "Strategy 2 (Pro OI + Liquidity)",
         "S3": "Strategy 3 (Classic 2-Candle + EMA)"}


def con():
    c = sqlite3.connect(C.DB_PATH)
    c.row_factory = sqlite3.Row
    return c


def init():
    with con() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS wallets(strategy TEXT PRIMARY KEY, start_capital REAL,
            balance REAL, peak REAL, max_dd REAL);
        CREATE TABLE IF NOT EXISTS trades(id INTEGER PRIMARY KEY AUTOINCREMENT,
            strategy TEXT, day TEXT, side TEXT, symbol TEXT, expiry TEXT, strike REAL,
            qty INTEGER, qty_open INTEGER, entry_time TEXT, entry_price REAL, delta REAL,
            spot_entry REAL, spot_sl REAL, spot_t1 REAL, spot_t2 REAL, t1_done INTEGER DEFAULT 0,
            exit_time TEXT, exit_price REAL, gross_pnl REAL DEFAULT 0, charges REAL DEFAULT 0,
            net_pnl REAL DEFAULT 0, status TEXT, exit_reason TEXT, price_src TEXT, reason TEXT);
        CREATE TABLE IF NOT EXISTS volbars(ts TEXT PRIMARY KEY, cum REAL, vol REAL);
        """)
        for s in STRATS:
            c.execute("INSERT OR IGNORE INTO wallets VALUES(?,?,?,?,0)",
                      (s, C.START_CAPITAL, C.START_CAPITAL, C.START_CAPITAL))
        c.execute("INSERT OR IGNORE INTO settings VALUES('mode','PARALLEL')")


def get_setting(k, default=None):
    with con() as c:
        r = c.execute("SELECT v FROM settings WHERE k=?", (k,)).fetchone()
        return r["v"] if r else default


def set_setting(k, v):
    with con() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (k, str(v)))


def active_strategies():
    m = get_setting("mode", "PARALLEL")
    return STRATS if m == "PARALLEL" else [m]


# ---------------------------------------------------------------- charges
def order_charges(price, qty, side):
    value = price * qty
    brokerage = C.BROKERAGE_PER_ORDER
    exch = value * C.EXCHANGE_TXN_PCT / 100
    sebi = value * C.SEBI_FEE_PER_CRORE / 1e7
    stt = value * C.STT_SELL_PCT / 100 if side == "SELL" else 0
    stamp = value * C.STAMP_DUTY_BUY_PCT / 100 if side == "BUY" else 0
    gst = (brokerage + exch + sebi) * C.GST_PCT / 100
    return round(brokerage + exch + sebi + stt + stamp + gst, 2)


def wallet(s):
    with con() as c:
        return dict(c.execute("SELECT * FROM wallets WHERE strategy=?", (s,)).fetchone())


def open_trade(s):
    with con() as c:
        r = c.execute("SELECT * FROM trades WHERE strategy=? AND status='OPEN'", (s,)).fetchone()
        return dict(r) if r else None


def all_open():
    with con() as c:
        return [dict(r) for r in c.execute("SELECT * FROM trades WHERE status='OPEN'")]


def size_qty(s, premium):
    bal = wallet(s)["balance"]
    budget = min(C.MAX_CAPITAL_PER_TRADE, bal)
    lots = int(budget // (premium * C.LOT_SIZE))
    return lots * C.LOT_SIZE


def enter(s, sig, opt, spot):
    price = round(opt["premium"] + C.SLIPPAGE_POINTS, 2)
    qty = size_qty(s, price)
    if qty <= 0:
        return None
    ch = order_charges(price, qty, "BUY")
    now = dt.datetime.now(IST)
    sym = f"NIFTY {opt['expiry']:%d%b} {int(opt['strike'])} {opt['type']}"
    with con() as c:
        cur = c.execute("""INSERT INTO trades(strategy,day,side,symbol,expiry,strike,qty,qty_open,
            entry_time,entry_price,delta,spot_entry,spot_sl,spot_t1,spot_t2,charges,status,price_src,reason)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (s, now.date().isoformat(), opt["type"], sym, opt["expiry"].isoformat(),
                         opt["strike"], qty, qty, now.isoformat(timespec="seconds"), price, opt["delta"],
                         spot, sig["sl"], sig["t1"], sig["t2"], ch, "OPEN", opt["src"], sig["reason"]))
        tid = cur.lastrowid
    return {"id": tid, "symbol": sym, "qty": qty, "price": price, "charges": ch}


def partial_exit(t, qty, price, reason):
    price = round(price - C.SLIPPAGE_POINTS, 2)
    gross = (price - t["entry_price"]) * qty
    ch = order_charges(price, qty, "SELL")
    with con() as c:
        c.execute("""UPDATE trades SET qty_open=qty_open-?, gross_pnl=gross_pnl+?, charges=charges+?,
                     t1_done=1, spot_sl=spot_entry WHERE id=?""", (qty, gross, ch, t["id"]))
    return price, gross - ch


def close(t, price, reason):
    price = round(max(price - C.SLIPPAGE_POINTS, 0.05), 2)
    qty = t["qty_open"]
    gross = (price - t["entry_price"]) * qty
    ch = order_charges(price, qty, "SELL")
    now = dt.datetime.now(IST)
    with con() as c:
        c.execute("""UPDATE trades SET qty_open=0, gross_pnl=gross_pnl+?, charges=charges+?,
                     exit_time=?, exit_price=?, status='CLOSED', exit_reason=? WHERE id=?""",
                  (gross, ch, now.isoformat(timespec="seconds"), price, reason, t["id"]))
        r = c.execute("SELECT gross_pnl, charges FROM trades WHERE id=?", (t["id"],)).fetchone()
        net = round(r["gross_pnl"] - r["charges"], 2)
        c.execute("UPDATE trades SET net_pnl=? WHERE id=?", (net, t["id"]))
        w = c.execute("SELECT * FROM wallets WHERE strategy=?", (t["strategy"],)).fetchone()
        bal = w["balance"] + net
        peak = max(w["peak"], bal)
        dd = max(w["max_dd"], (peak - bal) / peak * 100 if peak else 0)
        c.execute("UPDATE wallets SET balance=?, peak=?, max_dd=? WHERE strategy=?",
                  (round(bal, 2), peak, round(dd, 2), t["strategy"]))
    return price, net


def day_stats(s, day):
    with con() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM trades WHERE strategy=? AND day=? ORDER BY id", (s, day))]
    consec = 0
    for r in reversed([r for r in rows if r["status"] == "CLOSED"]):
        if r["exit_reason"] == "SL":
            consec += 1
        else:
            break
    return len(rows), consec


def report(s, since=None):
    with con() as c:
        q = "SELECT * FROM trades WHERE strategy=? AND status='CLOSED'"
        args = [s]
        if since:
            q += " AND day>=?"
            args.append(since)
        rows = [dict(r) for r in c.execute(q, args)]
    w = wallet(s)
    n = len(rows)
    wins = sum(1 for r in rows if r["net_pnl"] > 0)
    net = sum(r["net_pnl"] for r in rows)
    return {"balance": w["balance"], "net": net, "pct": net / C.START_CAPITAL * 100,
            "trades": n, "win": (wins / n * 100) if n else 0, "max_dd": w["max_dd"],
            "total_net": w["balance"] - w["start_capital"]}


def reset_wallet(s):
    with con() as c:
        c.execute("UPDATE wallets SET balance=?, start_capital=?, peak=?, max_dd=0 WHERE strategy=?",
                  (C.START_CAPITAL, C.START_CAPITAL, C.START_CAPITAL, s))
        c.execute("DELETE FROM trades WHERE strategy=?", (s,))


# ---------------------------------------------------------------- futures volume bars
def save_cum_volume(bar_ts, cum):
    """bar_ts = 5-min boundary (jaise 09:20). vol = pichle boundary se ab tak ka volume,
    yaani candle jo (bar_ts - 5 min) pe shuru hui."""
    with con() as c:
        prev = c.execute("SELECT cum, ts FROM volbars ORDER BY ts DESC LIMIT 1").fetchone()
        vol = None
        if prev and prev["ts"][:10] == bar_ts[:10] and cum >= prev["cum"]:
            vol = cum - prev["cum"]
        # din ka pehla sample sirf baseline hai (vol = None)
        c.execute("INSERT OR REPLACE INTO volbars VALUES(?,?,?)", (bar_ts, cum, vol))


def volume_bars(limit=60):
    with con() as c:
        rows = c.execute("SELECT ts, vol FROM volbars WHERE vol IS NOT NULL ORDER BY ts DESC LIMIT ?",
                         (limit,)).fetchall()
    return [(r["ts"], r["vol"]) for r in reversed(rows)]
