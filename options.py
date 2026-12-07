"""Option strike / expiry selection, Black-Scholes delta, premium lookup."""
import math
import datetime as dt
from zoneinfo import ZoneInfo

import config as C

IST = ZoneInfo("Asia/Kolkata")


def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def years_to_expiry(expiry: dt.date, now=None):
    now = now or dt.datetime.now(IST)
    exp_dt = dt.datetime.combine(expiry, dt.time(15, 30), IST)
    return max((exp_dt - now).total_seconds(), 300) / (365 * 24 * 3600)


def bs_price_delta(spot, strike, t, iv, opt_type, r=C.RISK_FREE_RATE):
    iv = max(iv, 0.05)
    d1 = (math.log(spot / strike) + (r + iv * iv / 2) * t) / (iv * math.sqrt(t))
    d2 = d1 - iv * math.sqrt(t)
    if opt_type == "CE":
        price = spot * _ncdf(d1) - strike * math.exp(-r * t) * _ncdf(d2)
        delta = _ncdf(d1)
    else:
        price = strike * math.exp(-r * t) * _ncdf(-d2) - spot * _ncdf(-d1)
        delta = _ncdf(d1) - 1
    return price, abs(delta)


def pick_expiry(expiries, today=None):
    """Nearest expiry; expiry wale din next week ki expiry."""
    today = today or dt.datetime.now(IST).date()
    future = [e for e in expiries if e >= today]
    if not future:
        return None
    if future[0] == today and len(future) > 1:
        return future[1]
    return future[0]


def pick_strike(chain, spot, opt_type, vix):
    """ATM ya 1-step ITM, jiska delta 0.50-0.60 ke beech (0.55 ke sabse paas).
    chain: dict from NSE.option_chain() ya None (tab estimate)."""
    atm = round(spot / C.STRIKE_STEP) * C.STRIKE_STEP
    itm = atm - C.STRIKE_STEP if opt_type == "CE" else atm + C.STRIKE_STEP
    expiry = pick_expiry(chain["expiries"]) if chain else None
    if expiry is None:  # fallback: agla Tuesday (estimate)
        today = dt.datetime.now(IST).date()
        days = (1 - today.weekday()) % 7
        expiry = today + dt.timedelta(days=days or 7)
    t = years_to_expiry(expiry)
    best = None
    for k in (atm, itm):
        prem, iv, src = quote(chain, expiry, k, opt_type, spot, vix)
        _, delta = bs_price_delta(spot, k, t, iv, opt_type)
        score = abs(delta - 0.55) if C.DELTA_MIN <= delta <= C.DELTA_MAX else 1 + abs(delta - 0.55)
        if best is None or score < best["score"]:
            best = {"strike": k, "expiry": expiry, "type": opt_type, "premium": prem,
                    "delta": round(delta, 2), "iv": iv, "src": src, "score": score}
    return best


def quote(chain, expiry, strike, opt_type, spot, vix):
    """Premium + IV. NSE chain mila to real LTP, warna Black-Scholes estimate (VIX se)."""
    if chain is not None and len(chain["rows"]):
        df = chain["rows"]
        m = df[(df.expiry == expiry) & (df.strike == strike) & (df.type == opt_type)]
        if len(m) and m.iloc[0].ltp > 0:
            iv = (m.iloc[0].iv or vix) / 100
            return float(m.iloc[0].ltp), iv, "NSE"
    iv = max(vix, 8) / 100
    price, _ = bs_price_delta(spot, strike, years_to_expiry(expiry), iv, opt_type)
    return round(price, 2), iv, "EST"


def oi_pressure(chain, spot, expiry, n=C.S2_OI_STRIKES_EACH_SIDE):
    """ATM +- n strikes: CE OI addition, PE OI addition, PCR (Put OI / Call OI)."""
    df = chain["rows"]
    atm = round(spot / C.STRIKE_STEP) * C.STRIKE_STEP
    ks = [atm + i * C.STRIKE_STEP for i in range(-n, n + 1)]
    d = df[(df.expiry == expiry) & (df.strike.isin(ks))]
    ce, pe = d[d.type == "CE"], d[d.type == "PE"]
    ce_add = ce.chg_oi.clip(lower=0).sum()
    pe_add = pe.chg_oi.clip(lower=0).sum()
    pcr = pe.oi.sum() / ce.oi.sum() if ce.oi.sum() > 0 else 0
    return ce_add, pe_add, pcr
