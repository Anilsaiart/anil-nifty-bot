"""Teeno strategies. Har function (signal, reason) return karta hai.
signal = {"side": "CE"/"PE", "sl": spot, "t1": spot, "t2": spot, "reason": str} ya None.
Saare SL/targets Nifty SPOT points mein hain; option mein delta se convert hota hai."""
import pandas as pd

import config as C
import indicators as I
import options as O


def _today(df, day):
    return df[df.index.date == day]


# ===================================================================== S1
def strategy1(ctx):
    d5, d15, d60 = ctx["d5"], ctx["d15"], ctx["d60"]
    t5, t15, t60 = I.trend(d5), I.trend(d15), I.trend(d60)
    if t15 == "Sideways" or t60 == "Sideways":
        return None, f"S1 block: 15m={t15}, 1h={t60} sideways"
    if not (t5 == t15 == t60):
        return None, f"S1 block: trend mismatch 5m={t5} 15m={t15} 1h={t60}"
    side = "CE" if t5 == "Up" else "PE"

    adx_df = d5 if C.S1_ADX_TIMEFRAME == "5m" else d15
    adx = I.adx(adx_df).iloc[-1]
    if adx <= C.S1_ADX_MIN:
        return None, f"S1 block: ADX {adx:.1f} <= {C.S1_ADX_MIN}"
    if ctx["vix"] < C.S1_VIX_MIN:
        return None, f"S1 block: VIX {ctx['vix']:.2f} < {C.S1_VIX_MIN}"

    st = I.supertrend(d15, 10, 2.0).iloc[-1]
    if (side == "CE" and st != 1) or (side == "PE" and st != -1):
        return None, "S1 block: 15m Supertrend(10,2) alignment nahi"

    last = d5.iloc[-1]
    vwap = ctx["vwap"].iloc[-1]
    r = I.rsi(d5["close"]).iloc[-1]
    if side == "CE" and not (last.close > vwap and C.S1_RSI_CALL[0] <= r <= C.S1_RSI_CALL[1]):
        return None, f"S1 block: CE entry filter fail (close {last.close:.1f}, VWAP {vwap:.1f}, RSI {r:.1f})"
    if side == "PE" and not (last.close < vwap and C.S1_RSI_PUT[0] <= r <= C.S1_RSI_PUT[1]):
        return None, f"S1 block: PE entry filter fail (close {last.close:.1f}, VWAP {vwap:.1f}, RSI {r:.1f})"

    prev = d5.iloc[-1 - C.S1_BREAKOUT_LOOKBACK:-1]
    if side == "CE" and not last.close > prev.high.max():
        return None, "S1 block: 5-candle high breakout nahi"
    if side == "PE" and not last.close < prev.low.min():
        return None, "S1 block: 5-candle low breakdown nahi"

    vol = ctx["fut_vol"]  # Series aligned to d5 index (NaN jahan data nahi)
    if C.DATA_MODE != "NSE":  # Yahoo mode: futures volume available nahi, filter skip
        a = I.atr(d5).iloc[-1]
        sl_pts = C.S1_SL_ATR_MULT * a
        e = last.close
        sgn = 1 if side == "CE" else -1
        return {"side": side, "sl": e - sgn * sl_pts, "t1": e + sgn * C.S1_T1_MULT * sl_pts,
                "t2": e + sgn * C.S1_T2_MULT * sl_pts,
                "reason": f"S1 {side}: trend {t5} all TF, ADX {adx:.1f}, VIX {ctx['vix']:.1f}, RSI {r:.1f} (volume filter off - Yahoo mode)"}, "ok"
    v_last = vol.iloc[-1] if len(vol) else float("nan")
    v_hist = vol.iloc[:-1].dropna().tail(C.S1_VOL_SMA)
    if pd.isna(v_last) or len(v_hist) < C.S1_VOL_SMA:
        return None, f"S1 block: futures volume data kam hai ({len(v_hist)}/{C.S1_VOL_SMA} bars)"
    if v_last < C.S1_VOL_MULT * v_hist.mean():
        return None, f"S1 block: volume {v_last:.0f} < 1.5x avg {v_hist.mean():.0f}"

    a = I.atr(d5).iloc[-1]
    sl_pts = C.S1_SL_ATR_MULT * a
    e = last.close
    sgn = 1 if side == "CE" else -1
    return {"side": side, "sl": e - sgn * sl_pts, "t1": e + sgn * C.S1_T1_MULT * sl_pts,
            "t2": e + sgn * C.S1_T2_MULT * sl_pts,
            "reason": f"S1 {side}: trend {t5} all TF, ADX {adx:.1f}, VIX {ctx['vix']:.1f}, RSI {r:.1f}, vol {v_last/v_hist.mean():.1f}x"}, "ok"


# ===================================================================== S2
def _divergence(day5, rsi, kind):
    """kind='bear': last candle high > pichla pivot high, RSI kam. 'bull' mirror."""
    look = day5.iloc[-30:-1]
    if len(look) < 8:
        return False
    if kind == "bear":
        piv = I.pivots(look["high"], 2, 2, "high")
        if not piv:
            return False
        p = look.index[piv[-1]]
        return day5.high.iloc[-1] > look.high.loc[p] and rsi.iloc[-1] < rsi.loc[p]
    piv = I.pivots(look["low"], 2, 2, "low")
    if not piv:
        return False
    p = look.index[piv[-1]]
    return day5.low.iloc[-1] < look.low.loc[p] and rsi.iloc[-1] > rsi.loc[p]


def strategy2(ctx):
    d5, day = ctx["d5"], ctx["today"]
    t5 = _today(d5, day)
    orb = t5.between_time("09:15", "09:44")
    if ctx["now"].strftime("%H:%M") < "09:50" or len(orb) < 6:
        return None, "S2 wait: ORB (9:15-9:45) abhi complete nahi"
    levels = {"ORB High": orb.high.max(), "ORB Low": orb.low.min(),
              "PDH": ctx["pdh"], "PDL": ctx["pdl"]}
    c = t5.iloc[-1]
    side, lvl_name = None, None
    for name in ("ORB High", "PDH"):
        L = levels[name]
        if L and c.high > L and c.close < L:
            side, lvl_name = "PE", name
    for name in ("ORB Low", "PDL"):
        L = levels[name]
        if L and c.low < L and c.close > L:
            side, lvl_name = "CE", name
    if not side:
        return None, "S2: koi liquidity sweep / wick rejection nahi"

    ch = ctx["chain"]
    if C.DATA_MODE != "NSE":
        return None, "S2 off: Yahoo mode mein OI data nahi (Shoonya API ke baad chalu hogi)"
    if ch is None:
        return None, "S2 block: option chain data nahi mila"
    age = (ctx["now"] - ch["fetched_at"]).total_seconds() / 60
    if age > C.S2_OI_STALE_MIN:
        return None, f"S2 block: OI data {age:.0f} min purana"
    near = min(e for e in ch["expiries"] if e >= day)  # OI hamesha current expiry ka
    ce_add, pe_add, pcr = O.oi_pressure(ch, c.close, near)
    if side == "PE" and not (ce_add >= C.S2_OI_RATIO * max(pe_add, 1) and pcr < C.S2_PCR_PUT_MAX):
        return None, f"S2 block: PE ke liye OI pressure nahi (CE add {ce_add:.0f}, PE add {pe_add:.0f}, PCR {pcr:.2f})"
    if side == "CE" and not (pe_add >= C.S2_OI_RATIO * max(ce_add, 1) and pcr > C.S2_PCR_CALL_MIN):
        return None, f"S2 block: CE ke liye OI pressure nahi (CE add {ce_add:.0f}, PE add {pe_add:.0f}, PCR {pcr:.2f})"

    vwap, up, lo = ctx["vwap"], ctx["vwap_up"], ctx["vwap_lo"]
    rsi = I.rsi(d5["close"])
    if side == "PE":
        band = c.high >= up.iloc[-1] and c.close < up.iloc[-1]
        div = _divergence(t5, rsi, "bear")
    else:
        band = c.low <= lo.iloc[-1] and c.close > lo.iloc[-1]
        div = _divergence(t5, rsi, "bull")
    if not (band or div):
        return None, "S2 block: VWAP 2SD band rejection / RSI divergence confirmation nahi"

    a = I.atr(d5).iloc[-1]
    e = c.close
    if side == "PE":
        sl = c.high + C.S2_SL_ATR_BUFFER * a
        risk = sl - e
        t1 = vwap.iloc[-1] if vwap.iloc[-1] < e - 0.5 * risk else e - 1.5 * risk
        t2 = max(lo.iloc[-1], e - C.S2_RR_T2 * risk)
        t2 = min(t2, t1 - 0.5 * risk)
    else:
        sl = c.low - C.S2_SL_ATR_BUFFER * a
        risk = e - sl
        t1 = vwap.iloc[-1] if vwap.iloc[-1] > e + 0.5 * risk else e + 1.5 * risk
        t2 = min(up.iloc[-1], e + C.S2_RR_T2 * risk)
        t2 = max(t2, t1 + 0.5 * risk)
    conf = "+".join(x for x, ok in (("2SD band", band), ("RSI div", div)) if ok)
    return {"side": side, "sl": sl, "t1": t1, "t2": t2,
            "reason": f"S2 {side}: {lvl_name} sweep, CE add {ce_add:.0f} / PE add {pe_add:.0f}, PCR {pcr:.2f}, {conf}"}, "ok"


# ===================================================================== S3
def strategy3(ctx):
    """Classic: 2-candle (Traffic Light: ek red + ek green) breakout + EMA 9/21."""
    d5 = ctx["d5"]
    if len(d5) < 25:
        return None, "S3: data kam"
    a, b, c = d5.iloc[-3], d5.iloc[-2], d5.iloc[-1]
    green = lambda x: x.close > x.open  # noqa
    if green(a) == green(b):
        return None, "S3: traffic light (red+green) pair nahi"
    hi, lo = max(a.high, b.high), min(a.low, b.low)
    e9 = I.ema(d5["close"], 9).iloc[-1]
    e21 = I.ema(d5["close"], 21).iloc[-1]
    if c.close > hi and e9 > e21:
        side, sl = "CE", lo
    elif c.close < lo and e9 < e21:
        side, sl = "PE", hi
    else:
        return None, "S3: breakout + EMA cross alignment nahi"
    e = c.close
    risk = abs(e - sl)
    if risk < 5:
        return None, "S3: SL bahut chhota"
    sgn = 1 if side == "CE" else -1
    return {"side": side, "sl": sl, "t1": e + sgn * risk * 1.0, "t2": e + sgn * risk * C.S3_RR,
            "reason": f"S3 {side}: 2-candle breakout, EMA9 {'>' if sgn > 0 else '<'} EMA21"}, "ok"


STRATEGY_FUNCS = {"S1": strategy1, "S2": strategy2, "S3": strategy3}
