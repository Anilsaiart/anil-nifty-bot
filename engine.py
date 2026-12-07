"""Paper-trading engine: har 1 minute chalta hai."""
import os
import logging
import datetime as dt
from zoneinfo import ZoneInfo

import pandas as pd

import config as C
import data as D
import indicators as I
import options as O
import wallet as W
from strategies import STRATEGY_FUNCS

IST = ZoneInfo("Asia/Kolkata")
os.makedirs(C.LOG_DIR, exist_ok=True)
log = logging.getLogger("engine")
siglog = logging.getLogger("signals")
_h = logging.FileHandler(os.path.join(C.LOG_DIR, "signals.log"), encoding="utf-8")
_h.setFormatter(logging.Formatter("%(asctime)s | %(message)s"))
siglog.addHandler(_h)
siglog.setLevel(logging.INFO)


def hm(t):
    return t.strftime("%H:%M")


def is_trading_day(d):
    return d.weekday() < 5 and d.isoformat() not in C.NSE_HOLIDAYS


class Engine:
    def __init__(self):
        self.nse = D.NSE()
        self.chain = None
        self.chain_err = None
        self.last_candle = None
        self.last_vol_boundary = None
        self.vix = None

    # ------------------------------------------------------------ helpers
    def _refresh_chain(self, now, force=False):
        if (not force and self.chain is not None
                and (now - self.chain["fetched_at"]).total_seconds() < 170):
            return
        try:
            self.chain = self.nse.option_chain()
            self.chain_err = None
        except Exception as e:  # noqa
            self.chain_err = str(e)
            log.warning("Option chain fail: %s", e)

    def _sample_volume(self, now):
        m = now.minute - now.minute % 5
        boundary = now.replace(minute=m, second=0, microsecond=0)
        if self.last_vol_boundary == boundary:
            return
        try:
            cum = self.nse.futures_cum_volume()
            W.save_cum_volume(boundary.isoformat(), cum)
            self.last_vol_boundary = boundary
        except Exception as e:  # noqa
            log.warning("Futures volume fail: %s", e)

    def _fut_vol_series(self, d5):
        if C.DATA_MODE != "NSE":
            return pd.Series(float("nan"), index=d5.index)
        bars = W.volume_bars(200)
        s = pd.Series({pd.Timestamp(ts) - pd.Timedelta(minutes=5): v for ts, v in bars}, dtype=float)
        if len(s):
            s.index = s.index.tz_convert(IST) if s.index.tz is not None else s.index.tz_localize(IST)
        return s.reindex(d5.index)

    def _option_price(self, t, spot):
        exp = dt.date.fromisoformat(t["expiry"])
        fresh = self.chain is not None and (dt.datetime.now(IST) - self.chain["fetched_at"]).total_seconds() < 300
        prem, _, _ = O.quote(self.chain if fresh else None, exp, t["strike"], t["side"], spot, self.vix or 13)
        return prem

    def build_ctx(self, now):
        d5 = D.nifty("5m", "10d")
        d15 = D.nifty("15m", "1mo")
        d60 = D.nifty("60m", "3mo")
        today = now.date()
        prev_days = sorted({d for d in d5.index.date if d < today})
        pd_ = d5[d5.index.date == prev_days[-1]] if prev_days else d5.iloc[:0]
        t5 = d5[d5.index.date == today]
        fv = self._fut_vol_series(d5)
        vwap, up, lo = I.vwap_bands(t5, fv.reindex(t5.index), C.S2_VWAP_SD)
        return {"d5": d5, "d15": d15, "d60": d60, "vix": self.vix, "chain": self.chain,
                "now": now, "today": today, "fut_vol": fv,
                "pdh": float(pd_.high.max()) if len(pd_) else None,
                "pdl": float(pd_.low.min()) if len(pd_) else None,
                "vwap": vwap, "vwap_up": up, "vwap_lo": lo}

    # ------------------------------------------------------------ main tick
    def tick(self):
        """Returns list of Telegram messages."""
        msgs = []
        now = dt.datetime.now(IST)
        if not is_trading_day(now.date()):
            return msgs
        t = hm(now)
        if t < C.MARKET_OPEN or t > C.MARKET_CLOSE:
            return msgs

        opens = W.all_open()
        if C.DATA_MODE == "NSE":
            self._sample_volume(now)
            self._refresh_chain(now, force=bool(opens))
        try:
            self.vix = D.vix_now()
            spot = D.yahoo_last_price("^NSEI")
        except Exception as e:  # noqa
            log.warning("Yahoo fail: %s", e)
            return msgs

        # ---------- manage open positions
        for tr in opens:
            msgs += self._manage(tr, spot, now)

        # ---------- new 5-min candle -> evaluate strategies
        if t >= C.AUTO_EXIT_TIME:
            return msgs
        try:
            ctx = self.build_ctx(now)
        except Exception as e:  # noqa
            log.warning("ctx fail: %s", e)
            return msgs
        if not len(ctx["d5"]):
            return msgs
        last_ts = ctx["d5"].index[-1]
        if last_ts.date() != now.date() or last_ts == self.last_candle:
            return msgs
        self.last_candle = last_ts

        blocked = self._time_block(t)
        for s in W.active_strategies():
            if W.open_trade(s):
                continue
            if blocked:
                siglog.info("%s skip: %s", s, blocked)
                continue
            n, consec = W.day_stats(s, now.date().isoformat())
            if n >= C.MAX_TRADES_PER_DAY:
                siglog.info("%s skip: aaj ke max %d trades ho gaye", s, C.MAX_TRADES_PER_DAY)
                continue
            if consec >= C.MAX_CONSECUTIVE_SL:
                siglog.info("%s paused: lagatar %d SL", s, consec)
                continue
            try:
                sig, why = STRATEGY_FUNCS[s](ctx)
            except Exception as e:  # noqa
                log.exception("strategy %s error", s)
                siglog.info("%s error: %s", s, e)
                continue
            siglog.info("%s | candle %s | %s", s, hm(last_ts), why if not sig else sig["reason"])
            if sig:
                msgs += self._enter(s, sig, spot, ctx)
        return msgs

    def _time_block(self, t):
        for a, b in C.NO_ENTRY_WINDOWS:
            if a <= t < b:
                return f"no-entry window {a}-{b}"
        if t >= C.LAST_ENTRY_TIME:
            return f"{C.LAST_ENTRY_TIME} ke baad nayi entry nahi"
        return None

    def _enter(self, s, sig, spot, ctx):
        opt = O.pick_strike(self.chain, spot, sig["side"], self.vix or 13)
        if opt["premium"] <= 0:
            return []
        res = W.enter(s, sig, opt, spot)
        if not res:
            siglog.info("%s skip: wallet mein 1 lot ka paisa nahi", s)
            return []
        d = opt["delta"]
        opt_sl = res["price"] - abs(spot - sig["sl"]) * d
        opt_t1 = res["price"] + abs(sig["t1"] - spot) * d
        opt_t2 = res["price"] + abs(sig["t2"] - spot) * d
        src = "" if opt["src"] == "NSE" else "\n(Premium estimate hai - NSE chain nahi mila)"
        return [f"\U0001F7E2 ENTRY | {W.NAMES[s]}\n{res['symbol']}  (Delta {d})\n"
                f"Buy @ {res['price']:.2f}  Qty {res['qty']}\n"
                f"Spot {spot:.1f} | SL {sig['sl']:.1f} | T1 {sig['t1']:.1f} | T2 {sig['t2']:.1f}\n"
                f"Option SL ~{opt_sl:.1f} | T1 ~{opt_t1:.1f} | T2 ~{opt_t2:.1f}\n"
                f"Reason: {sig['reason']}{src}"]

    def _manage(self, tr, spot, now):
        up = tr["side"] == "CE"
        hit_sl = spot <= tr["spot_sl"] if up else spot >= tr["spot_sl"]
        hit_t1 = spot >= tr["spot_t1"] if up else spot <= tr["spot_t1"]
        hit_t2 = spot >= tr["spot_t2"] if up else spot <= tr["spot_t2"]
        price = self._option_price(tr, spot)
        name = W.NAMES[tr["strategy"]]
        if hm(now) >= C.AUTO_EXIT_TIME:
            p, net = W.close(tr, price, "AUTO 3:15")
            return [f"\u23F0 AUTO EXIT 3:15 | {name}\n{tr['symbol']} @ {p:.2f}\nNet P&L: \u20b9{net:,.0f}"]
        if hit_t2:
            p, net = W.close(tr, price, "T2")
            return [f"\U0001F3AF T2 HIT | {name}\n{tr['symbol']} @ {p:.2f}\nNet P&L: \u20b9{net:,.0f}"]
        if hit_sl:
            reason = "COST" if tr["t1_done"] else "SL"
            p, net = W.close(tr, price, reason)
            tag = "Cost-to-cost exit" if reason == "COST" else "\U0001F534 SL HIT"
            return [f"{tag} | {name}\n{tr['symbol']} @ {p:.2f}\nNet P&L: \u20b9{net:,.0f}"]
        if hit_t1 and not tr["t1_done"]:
            lots = tr["qty_open"] // C.LOT_SIZE
            if lots >= 2:
                q = (lots // 2) * C.LOT_SIZE
                p, net = W.partial_exit(tr, q, price, "T1")
                return [f"\u2705 T1 HIT | {name}\n{q} qty book @ {p:.2f} (\u20b9{net:,.0f})\n"
                        f"Baaki qty ka SL ab cost-to-cost (spot {tr['spot_entry']:.1f})"]
            # sirf 1 lot: book nahi kar sakte, SL cost pe
            with W.con() as c:
                c.execute("UPDATE trades SET t1_done=1, spot_sl=spot_entry WHERE id=?", (tr["id"],))
            return [f"\u2705 T1 HIT | {name}\n1 lot hai, isliye SL cost-to-cost pe shift"]
        return []

    def stop_all(self):
        msgs = []
        try:
            spot = D.yahoo_last_price("^NSEI")
        except Exception:  # noqa
            return ["Spot price nahi mila, positions band nahi hui. Thodi der baad try karein."]
        for tr in W.all_open():
            p, net = W.close(tr, self._option_price(tr, spot), "MANUAL STOP")
            msgs.append(f"\u26D4 STOP | {W.NAMES[tr['strategy']]} {tr['symbol']} @ {p:.2f}  Net \u20b9{net:,.0f}")
        return msgs or ["Koi open position nahi thi."]
