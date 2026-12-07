"""
ANIL NIFTY PAPER BOT - SETTINGS
Sirf is file mein apni details bhariye. Baaki code ko chhedne ki zaroorat nahi.
"""

import os

# ---------------- TELEGRAM ----------------
# Cloud (Render) pe ye Environment Variables se aate hain: BOT_TOKEN, ALLOWED_CHAT_ID
BOT_TOKEN = os.environ.get("BOT_TOKEN", "YAHAN_APNA_BOT_TOKEN_DAALEIN")
ALLOWED_CHAT_ID = int(os.environ.get("ALLOWED_CHAT_ID", "0") or 0)

# ---------------- DATA MODE ----------------
# "NSE"   = Yahoo candles + NSE option chain/OI/futures volume (Indian ghar ka internet)
# "YAHOO" = sirf Yahoo (cloud server). OI aur futures volume nahi milte:
#           Strategy 2 band rehti hai, S1 ka volume filter skip, premium estimate.
# Baad mein "SHOONYA" mode add hoga (broker API se real-time OI + volume).
DATA_MODE = os.environ.get("DATA_MODE", "NSE").upper()

# Cloud keep-alive + Telegram DB backup
PORT = int(os.environ.get("PORT", "0") or 0)
PUBLIC_URL = os.environ.get("RENDER_EXTERNAL_URL", "")
TELEGRAM_DB_BACKUP = os.environ.get("TELEGRAM_DB_BACKUP", "1" if PORT else "0") == "1"

# ---------------- CAPITAL ----------------
START_CAPITAL = 50000.0          # har strategy ka alag virtual wallet
MAX_CAPITAL_PER_TRADE = 20000.0  # ek trade mein max itna premium lagega
MIN_CAPITAL_PER_TRADE = 15000.0  # koshish isse upar rahe (agar lots fit hon)

# ---------------- NIFTY CONTRACT ----------------
LOT_SIZE = 65            # NSE badalta rehta hai - NSE website pe check karke update karein
STRIKE_STEP = 50
RISK_FREE_RATE = 0.065   # delta calculation ke liye

# ---------------- CHARGES (per order) ----------------
BROKERAGE_PER_ORDER = 20.0
STT_SELL_PCT = 0.10          # % of sell premium value (options) - current rate check karein
EXCHANGE_TXN_PCT = 0.03503   # % of premium value (NSE options), dono side
SEBI_FEE_PER_CRORE = 10.0
STAMP_DUTY_BUY_PCT = 0.003   # % of buy value
GST_PCT = 18.0               # brokerage + exchange + sebi pe
SLIPPAGE_POINTS = 0.5        # har fill pe

# ---------------- TIME RULES (IST) ----------------
NO_ENTRY_WINDOWS = [("09:15", "09:30"), ("12:00", "13:30")]
LAST_ENTRY_TIME = "14:45"
AUTO_EXIT_TIME = "15:15"
MARKET_OPEN = "09:15"
MARKET_CLOSE = "15:30"

# ---------------- DAILY LIMITS ----------------
MAX_TRADES_PER_DAY = 3
MAX_CONSECUTIVE_SL = 2

# ---------------- STRATEGY 1 ----------------
S1_ADX_MIN = 22
S1_ADX_TIMEFRAME = "5m"      # "5m" ya "15m"
S1_VIX_MIN = 11.5
S1_RSI_CALL = (55, 75)
S1_RSI_PUT = (25, 45)
S1_BREAKOUT_LOOKBACK = 5
S1_VOL_MULT = 1.5
S1_VOL_SMA = 20
S1_SL_ATR_MULT = 1.5
S1_T1_MULT = 1.5
S1_T2_MULT = 2.5

# ---------------- STRATEGY 2 ----------------
S2_ORB_END = "09:45"
S2_OI_STRIKES_EACH_SIDE = 2
S2_OI_RATIO = 1.5
S2_PCR_CALL_MIN = 1.15
S2_PCR_PUT_MAX = 0.85
S2_OI_STALE_MIN = 5
S2_SL_ATR_BUFFER = 0.5
S2_RR_T2 = 2.5
S2_VWAP_SD = 2.0

# ---------------- STRATEGY 3 ----------------
S3_RR = 2.0

# ---------------- OPTION SELECTION ----------------
DELTA_MIN = 0.50
DELTA_MAX = 0.60

# ---------------- REPORTS ----------------
DAILY_REPORT_TIME = "15:35"
WEEKLY_REPORT_TIME = "15:40"   # Friday
MONTHLY_REPORT_TIME = "15:40"  # mahine ka last trading day

# NSE holidays (YYYY-MM-DD) - har saal NSE ki list se update karein
NSE_HOLIDAYS = [
    "2026-12-25",
]

DB_PATH = "anil_bot.db"
LOG_DIR = "logs"
