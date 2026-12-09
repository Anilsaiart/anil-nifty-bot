"""
ANIL PAPER TRADING BOT v2 - SETTINGS
Token aur Chat ID kabhi code mein mat likhiye: .env file (PC) ya Render ke Environment Variables.
"""
import os

try:  # PC pe .env file se load (Render pe env vars pehle se hote hain)
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # noqa
    pass

# ---------------- TELEGRAM ----------------
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
# Purane setup mein naam ALLOWED_CHAT_ID tha; dono chalenge
CHAT_ID = int(os.getenv("CHAT_ID") or os.getenv("ALLOWED_CHAT_ID") or 0)

# ---------------- CLOUD ----------------
PORT = int(os.getenv("PORT", "0") or 0)
PUBLIC_URL = os.getenv("RENDER_EXTERNAL_URL", "")
TELEGRAM_BACKUP = os.getenv("TELEGRAM_BACKUP", "1" if PORT else "0") == "1"
SEND_TEST_REPORT_ON_START = os.getenv("SEND_TEST_REPORT_ON_START", "1") == "1"

# ---------------- CAPITAL ----------------
INITIAL_CAPITAL = 50000.0     # har strategy ka alag virtual wallet

# Lot size: NSE badalta rehta hai, NSE website se check karke yahan update karein
LOT_SIZES = {"NIFTY": 65, "BANKNIFTY": 30}

# Ek strategy din mein max kitne trade le (0 = koi limit nahi)
MAX_TRADES_PER_DAY = 3

# ---------------- TIME RULES (IST) ----------------
ENTRY_START = "09:25"
NO_ENTRY = ("12:30", "13:30")
SQUARE_OFF = "15:15"
DAILY_REPORT = "15:30"     # Mon-Fri (trading day)
WEEKLY_REPORT = "16:00"    # Friday
MONTHLY_REPORT = "16:30"   # mahine ka aakhri din

NSE_HOLIDAYS = ["2026-12-25"]   # har saal NSE ki list se update karein

LEDGER_FILE = "paper_trading_ledger.json"

# /nifty status ke liye (options.py use karta hai)
STRIKE_STEP = 50
RISK_FREE_RATE = 0.065
DELTA_MIN, DELTA_MAX = 0.50, 0.60
S2_OI_STRIKES_EACH_SIDE = 2
DATA_MODE = os.getenv("DATA_MODE", "YAHOO").upper()
