"""Free data sources: Yahoo Finance (Nifty, VIX candles) + NSE website (option chain, futures volume)."""
import time
import logging
import datetime as dt
from zoneinfo import ZoneInfo

import requests
import pandas as pd

IST = ZoneInfo("Asia/Kolkata")
log = logging.getLogger("data")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


# ------------------------------------------------------------------ Yahoo
def yahoo_candles(symbol: str, interval: str, rng: str) -> pd.DataFrame:
    """Return OHLC candles (IST index). Only fully CLOSED candles are kept."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol)}"
    r = requests.get(url, params={"interval": interval, "range": rng},
                     headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame({
        "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"],
    }, index=pd.to_datetime(res["timestamp"], unit="s", utc=True).tz_convert(IST))
    df = df.dropna()
    mins = {"1m": 1, "5m": 5, "15m": 15, "60m": 60, "1h": 60, "1d": 1440}[interval]
    if mins < 1440:
        now = dt.datetime.now(IST)
        df = df[df.index + pd.Timedelta(minutes=mins) <= now]
        # 60m candles of NSE: 15:15 bar is only 15 min long - keep it if closed at 15:30
    return df


def yahoo_last_price(symbol: str) -> float:
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(symbol)}"
    r = requests.get(url, params={"interval": "1m", "range": "1d"},
                     headers={"User-Agent": UA}, timeout=15)
    r.raise_for_status()
    return float(r.json()["chart"]["result"][0]["meta"]["regularMarketPrice"])


def nifty(interval, rng):
    return yahoo_candles("^NSEI", interval, rng)


def vix_now() -> float:
    return yahoo_last_price("^INDIAVIX")


# ------------------------------------------------------------------ NSE
class NSE:
    """NSE website ka free data. Indian internet (ghar/office) se best chalta hai.
    Cloud/foreign server pe NSE block kar sakta hai."""

    BASE = "https://www.nseindia.com"

    def __init__(self):
        self.s = None
        self.last_init = 0

    def _session(self):
        if self.s is None or time.time() - self.last_init > 600:
            s = requests.Session()
            s.headers.update({"User-Agent": UA, "Accept": "*/*",
                              "Accept-Language": "en-US,en;q=0.9",
                              "Referer": "https://www.nseindia.com/option-chain"})
            s.get(self.BASE + "/option-chain", timeout=15)
            self.s, self.last_init = s, time.time()
        return self.s

    def _get(self, path, params=None):
        for attempt in range(3):
            try:
                r = self._session().get(self.BASE + path, params=params, timeout=15)
                if r.status_code == 200 and r.text.strip().startswith("{"):
                    return r.json()
                self.s = None
            except Exception as e:  # noqa
                log.warning("NSE fetch fail %s: %s", path, e)
                self.s = None
            time.sleep(2 * (attempt + 1))
        raise RuntimeError(f"NSE data nahi mila: {path}")

    def option_chain(self, symbol="NIFTY"):
        """Returns dict: spot, expiries(list[date]), rows(DataFrame), fetched_at."""
        js = self._get("/api/option-chain-indices", {"symbol": symbol})
        rec = js["records"]
        rows = []
        for d in rec["data"]:
            for side in ("CE", "PE"):
                if side in d:
                    x = d[side]
                    rows.append({
                        "expiry": dt.datetime.strptime(d["expiryDate"], "%d-%b-%Y").date(),
                        "strike": float(d["strikePrice"]), "type": side,
                        "ltp": float(x.get("lastPrice") or 0),
                        "iv": float(x.get("impliedVolatility") or 0),
                        "oi": float(x.get("openInterest") or 0),
                        "chg_oi": float(x.get("changeinOpenInterest") or 0),
                    })
        exps = sorted({dt.datetime.strptime(e, "%d-%b-%Y").date() for e in rec["expiryDates"]})
        return {"spot": float(rec.get("underlyingValue") or 0), "expiries": exps,
                "rows": pd.DataFrame(rows), "fetched_at": dt.datetime.now(IST)}

    def futures_cum_volume(self):
        """Current-month Nifty futures: total traded volume today (contracts)."""
        js = self._get("/api/quote-derivative", {"symbol": "NIFTY"})
        futs = []
        for st in js.get("stocks", []):
            md = st.get("metadata", {})
            if md.get("instrumentType") == "Index Futures":
                exp = dt.datetime.strptime(md["expiryDate"], "%d-%b-%Y").date()
                vol = (st.get("marketDeptOrderBook", {}).get("tradeInfo", {})
                       .get("tradedVolume")) or md.get("numberOfContractsTraded") or 0
                futs.append((exp, float(vol)))
        if not futs:
            raise RuntimeError("Futures volume nahi mila")
        futs.sort()
        return futs[0][1]
