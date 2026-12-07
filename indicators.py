"""Technical indicators (pure pandas)."""
import numpy as np
import pandas as pd


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(close, n=14):
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return (100 - 100 / (1 + rs)).fillna(50)


def atr(df, n=14):
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx(df, n=14):
    up = df["high"].diff()
    dn = -df["low"].diff()
    plus_dm = np.where((up > dn) & (up > 0), up, 0.0)
    minus_dm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = atr(df, 1)  # raw true range
    atr_n = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(plus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_n
    mdi = 100 * pd.Series(minus_dm, index=df.index).ewm(alpha=1 / n, adjust=False).mean() / atr_n
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean().fillna(0)


def supertrend(df, n=10, mult=2.0):
    """Returns Series of +1 (green/up) / -1 (red/down)."""
    a = atr(df, n)
    hl2 = (df["high"] + df["low"]) / 2
    ub = (hl2 + mult * a).values
    lb = (hl2 - mult * a).values
    c = df["close"].values
    fub, flb = ub.copy(), lb.copy()
    dirn = np.ones(len(df))
    for i in range(1, len(df)):
        fub[i] = ub[i] if (ub[i] < fub[i - 1] or c[i - 1] > fub[i - 1]) else fub[i - 1]
        flb[i] = lb[i] if (lb[i] > flb[i - 1] or c[i - 1] < flb[i - 1]) else flb[i - 1]
        if dirn[i - 1] == 1:
            dirn[i] = -1 if c[i] < flb[i] else 1
        else:
            dirn[i] = 1 if c[i] > fub[i] else -1
    return pd.Series(dirn, index=df.index)


def vwap_bands(day_df, vol=None, sd=2.0):
    """Session VWAP + SD bands. Index ka volume nahi hota, isliye futures volume
    (agar mila) se weight, warna equal weight."""
    tp = (day_df["high"] + day_df["low"] + day_df["close"]) / 3
    w = pd.Series(1.0, index=day_df.index)
    if vol is not None and len(vol):
        v = vol.reindex(day_df.index)
        if v.notna().sum() >= len(day_df) * 0.6:
            w = v.fillna(v.mean()).clip(lower=1)
    cw = w.cumsum()
    vwap = (tp * w).cumsum() / cw
    var = ((tp ** 2) * w).cumsum() / cw - vwap ** 2
    std = np.sqrt(var.clip(lower=0))
    return vwap, vwap + sd * std, vwap - sd * std


def trend(df):
    """Up / Down / Sideways  (Close > EMA21 and EMA9 > EMA21 = Up)."""
    if len(df) < 25:
        return "Sideways"
    c = df["close"]
    e9, e21 = ema(c, 9).iloc[-1], ema(c, 21).iloc[-1]
    if c.iloc[-1] > e21 and e9 > e21:
        return "Up"
    if c.iloc[-1] < e21 and e9 < e21:
        return "Down"
    return "Sideways"


def pivots(series, left=2, right=2, kind="high"):
    idx = []
    v = series.values
    for i in range(left, len(v) - right):
        win = v[i - left:i + right + 1]
        if kind == "high" and v[i] == win.max():
            idx.append(i)
        if kind == "low" and v[i] == win.min():
            idx.append(i)
    return idx
