"""Live market haal: /nifty, /banknifty, text ya button se."""
import datetime as dt
from zoneinfo import ZoneInfo

import data as D
import indicators as I
import options as O

IST = ZoneInfo("Asia/Kolkata")
INDEX = {
    "NIFTY": {"yahoo": "^NSEI", "nse": "NIFTY", "step": 50, "name": "NIFTY 50"},
    "BANKNIFTY": {"yahoo": "^NSEBANK", "nse": "BANKNIFTY", "step": 100, "name": "BANK NIFTY"},
}
EMOJI = {"Up": "\U0001F7E2 Up", "Down": "\U0001F534 Down", "Sideways": "\U0001F7E1 Sideways"}


def est_expiry(key, today):
    """Bina option chain ke expiry ka andaza: Nifty = agla Tuesday (weekly),
    Bank Nifty = mahine ka last Tuesday (monthly). Holiday adjust nahi hota."""
    if key == "NIFTY":
        return today + dt.timedelta(days=(1 - today.weekday()) % 7)
    d = today
    while True:
        nxt = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        last = nxt - dt.timedelta(days=1)
        last_tue = last - dt.timedelta(days=(last.weekday() - 1) % 7)
        if last_tue >= today:
            return last_tue
        d = nxt


def detect(text):
    t = text.lower().replace(" ", "")
    if "bank" in t:
        return "BANKNIFTY"
    if "nifty" in t or "nifti" in t:
        return "NIFTY"
    return None


def market_status(key, nse=None):
    cfg = INDEX[key]
    sym = cfg["yahoo"]
    price = D.yahoo_last_price(sym)
    d5 = D.yahoo_candles(sym, "5m", "10d")
    d15 = D.yahoo_candles(sym, "15m", "1mo")
    d60 = D.yahoo_candles(sym, "60m", "3mo")
    vix = D.vix_now()
    today = dt.datetime.now(IST).date()
    t5 = d5[d5.index.date == today]
    prev = d5[d5.index.date < today]
    prev_close = prev.close.iloc[-1] if len(prev) else None

    adx = I.adx(d5).iloc[-1]
    rsi = I.rsi(d5["close"]).iloc[-1]
    if len(t5):
        vwap = I.vwap_bands(t5, None, 2)[0].iloc[-1]
        vw_txt = f"{vwap:,.1f} (price {'upar' if price > vwap else 'neeche'})"
    else:
        vw_txt = "aaj ka session abhi shuru nahi"

    chg = f"  ({price - prev_close:+,.1f}, {(price / prev_close - 1) * 100:+.2f}%)" if prev_close else ""
    step = cfg["step"]
    atm = round(price / step) * step
    chain = None
    if nse is not None:
        try:
            chain = nse.option_chain(cfg["nse"])
        except Exception:  # noqa
            chain = None
    exp = O.pick_expiry(chain["expiries"], today - dt.timedelta(days=1)) if chain else None
    if not (chain and exp):
        chain = None
        exp = est_expiry(key, today)
    ce, _, s1 = O.quote(chain, exp, atm, "CE", price, vix)
    pe, _, s2 = O.quote(chain, exp, atm, "PE", price, vix)
    src = "NSE live" if s1 == s2 == "NSE" else "estimate, VIX se"
    exp_txt = f"{exp:%d %b}"

    adx_txt = "trending" if adx > 22 else "sideways/weak"
    rsi_txt = "overbought" if rsi >= 75 else "oversold" if rsi <= 25 else "bullish zone" if rsi >= 55 else "bearish zone" if rsi <= 45 else "neutral"
    lines = [
        f"\U0001F4C8 {cfg['name']}: {price:,.2f}{chg}",
        f"Time: {dt.datetime.now(IST):%d %b %H:%M} IST",
        "",
        f"Trend 5m : {EMOJI[I.trend(d5)]}",
        f"Trend 15m: {EMOJI[I.trend(d15)]}",
        f"Trend 1h : {EMOJI[I.trend(d60)]}",
        f"ADX(14, 5m): {adx:.1f} ({adx_txt})",
        f"RSI(14, 5m): {rsi:.1f} ({rsi_txt})",
        f"VWAP: {vw_txt}",
        f"India VIX: {vix:.2f}",
        "",
        f"ATM {int(atm)} | Expiry {exp_txt}",
        f"CE: {ce:,.2f} | PE: {pe:,.2f}  ({src})",
    ]
    return "\n".join(lines)
