"""ANIL PAPER TRADING BOT v2 - Telegram shell (menu, chat lock, schedule, backup).
Strategies paper_trading_bot.py mein hain. Chalane ke liye: python bot.py"""
import asyncio
import calendar
import logging
import os
import datetime as dt
from zoneinfo import ZoneInfo

from telegram import (Update, ReplyKeyboardRemove, InlineKeyboardButton, InlineKeyboardMarkup,
                      BotCommand, MenuButtonCommands)
from telegram.ext import (Application, CommandHandler, MessageHandler, CallbackQueryHandler,
                          ContextTypes, filters)

import config as C
import paper_trading_bot as P
import status as ST
import cloud

IST = ZoneInfo("Asia/Kolkata")
os.makedirs("logs", exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler("logs/bot.log", encoding="utf-8"), logging.StreamHandler()])
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")

BTN_NIFTY, BTN_BANK = "\U0001F4C8 Nifty Haal", "\U0001F3E6 Bank Nifty Haal"
BTN_REPORT, BTN_WALLET, BTN_TRADES = "\U0001F4CA Live Report", "\U0001F4B0 Wallet Status", "\U0001F4DC Aaj ke Trades"
BTN_STOP, BTN_RESUME = "\u26D4 Stop All", "\u25B6\ufe0f Resume"
# Neeche ka custom keyboard PURI TARAH hata diya. Sab options sirf ☰ Menu (/commands) mein.
KEYBOARD = ReplyKeyboardRemove()
MENU = [("nifty", BTN_NIFTY), ("banknifty", BTN_BANK), ("report", BTN_REPORT), ("wallet", BTN_WALLET),
        ("trades", BTN_TRADES), ("stop", BTN_STOP), ("resume", BTN_RESUME)]
CMD_TO_BTN = dict(MENU)


def allowed(update: Update):
    return update.effective_chat and update.effective_chat.id == C.CHAT_ID


async def send(app, text):
    await app.bot.send_message(C.CHAT_ID, text, parse_mode="HTML", reply_markup=KEYBOARD)


# ---------------------------------------------------------------- handlers
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    st = "PAUSED" if P.is_paused() else "CHALU"
    await update.message.reply_text(
        f"\U0001F916 Anil Paper Trading Bot v2 ({st}) - sirf PAPER TRADING.\n"
        "6 strategies (Scalping 5m, Momentum 5m, Pullback 10m, ORB 15m, Hedged Spread 15m, Credit Spread 15m), har ek \u20b950,000.\n"
        "Saare options: text box ke paas \u2630 Menu button.", reply_markup=KEYBOARD)


async def reply_status(update: Update, key):
    msg = await update.message.reply_text("Live market check kar raha hoon...")
    try:
        text = await asyncio.to_thread(ST.market_status, key, None)
    except Exception as e:  # noqa
        log.exception("status fail")
        text = f"Abhi data nahi mila ({e}). Thodi der baad dobara try karein."
    await msg.edit_text(text)


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if allowed(update):
        await handle(update, update.message.text)


async def on_menu_cmd(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    cmd = update.message.text.split()[0].lstrip("/").split("@")[0].lower()
    await handle(update, CMD_TO_BTN.get(cmd, ""))


async def handle(update: Update, t):
    r = update.message.reply_text
    if t == BTN_NIFTY:
        await reply_status(update, "NIFTY")
    elif t == BTN_BANK:
        await reply_status(update, "BANKNIFTY")
    elif t == BTN_REPORT:
        await r(P.performance_report("DAILY", reset=False, title="LIVE REPORT (aaj)"), parse_mode="HTML")
    elif t == BTN_WALLET:
        await r(P.wallet_status(), parse_mode="HTML")
    elif t == BTN_TRADES:
        await r(P.todays_trades(), parse_mode="HTML")
    elif t == BTN_STOP:
        kb = [[InlineKeyboardButton("Haan, sab band karo", callback_data="stop:yes"),
               InlineKeyboardButton("Nahi", callback_data="stop:no")]]
        await r("Sab open paper positions band karke trading pause karein?", reply_markup=InlineKeyboardMarkup(kb))
    elif t == BTN_RESUME:
        P.set_paused(False)
        await r("\u25B6\ufe0f Trading dobara chalu.")
    else:
        key = ST.detect(t)
        if key:
            await reply_status(update, key)
        else:
            await r("Nifty ya Bank Nifty ka haal poochiye, ya \u2630 Menu se option chuniye.",
                    reply_markup=KEYBOARD)


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    q = update.callback_query
    await q.answer()
    if q.data == "stop:yes":
        msgs = await asyncio.to_thread(P.square_off_all)
        P.set_paused(True)
        await q.edit_message_text("Trading PAUSED. /resume se dobara chalu karein.")
        for m in msgs:
            await send(ctx.application, m)
        await cloud.backup(ctx.bot)
    else:
        await q.edit_message_text("Theek hai, kuch band nahi kiya.")


async def cmd_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/reset_all : chhahon wallet wapas 50,000 (sab history saaf)."""
    if not allowed(update):
        return
    if os.path.exists(C.LEDGER_FILE):
        os.remove(C.LEDGER_FILE)
    P.save_ledger(P.load_ledger())
    await update.message.reply_text("Chhahon wallets reset: \u20b950,000 each.")
    await cloud.backup(ctx.bot, force=True)


# ---------------------------------------------------------------- jobs
async def job_tick(ctx: ContextTypes.DEFAULT_TYPE):
    try:
        msgs = await asyncio.to_thread(P.evaluate_strategies)
    except Exception:  # noqa
        log.exception("tick error")
        return
    for m in msgs:
        await send(ctx.application, m)
    if msgs:
        await cloud.backup(ctx.bot)


async def job_daily(ctx):
    if P.is_trading_day(dt.datetime.now(IST).date()):
        await send(ctx.application, P.performance_report("DAILY"))
        await cloud.backup(ctx.bot)


async def job_weekly(ctx):
    if dt.datetime.now(IST).weekday() == 4:
        await send(ctx.application, P.performance_report("WEEKLY"))
        await cloud.backup(ctx.bot)


async def job_monthly(ctx):
    d = dt.datetime.now(IST).date()
    if d.day == calendar.monthrange(d.year, d.month)[1]:
        await send(ctx.application, P.performance_report("MONTHLY"))
        await cloud.backup(ctx.bot)


async def job_ping(ctx):
    await asyncio.to_thread(cloud.self_ping)


async def post_init(app):
    try:
        await app.bot.set_my_commands([BotCommand(c, b) for c, b in MENU] +
                                      [BotCommand("start", "Bot chalu / status")])
        await app.bot.set_chat_menu_button(menu_button=MenuButtonCommands())
    except Exception:  # noqa
        log.exception("menu set fail")
    await cloud.restore(app.bot)
    led = P.load_ledger()
    reset_now = bool(getattr(C, "RESET_TAG", "")) and led.get("reset_tag") != C.RESET_TAG
    if reset_now:   # ek-baar ka reset (config.RESET_TAG), /reset_all jaisa
        if os.path.exists(C.LEDGER_FILE):
            os.remove(C.LEDGER_FILE)
        led = P.load_ledger()
        led["reset_tag"] = C.RESET_TAG
    P.save_ledger(led)
    await cloud.backup(app.bot, force=reset_now)
    if reset_now:
        try:
            await send(app, "🔄 <b>Saare 6 wallets reset: ₹50,000 each.</b>\nNaya comparison yahin se shuru.")
        except Exception:  # noqa
            log.exception("reset msg fail")
    try:
        await send(app, "\U0001F916 <b>Paper Trading Bot v2 Activated!</b>\n"
                        "Chhahon strategies \u20b950,000-\u20b950,000 virtual capital ke saath live. Sirf PAPER.")
        if C.SEND_TEST_REPORT_ON_START:
            await send(app, P.performance_report("DAILY", reset=False, title="TEST DAILY REPORT (sample)"))
    except Exception:  # noqa
        log.exception("startup message fail")


def t_of(s):
    h, m = map(int, s.split(":"))
    return dt.time(h, m, tzinfo=IST)


def main():
    if not C.BOT_TOKEN or not C.CHAT_ID:
        raise SystemExit("BOT_TOKEN aur CHAT_ID set kariye (.env file ya Render Environment Variables).")
    cloud.start_web()
    app = Application.builder().token(C.BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset_all", cmd_reset))
    app.add_handler(CommandHandler([c for c, _ in MENU], on_menu_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    jq = app.job_queue
    jq.run_repeating(job_tick, interval=60, first=10)
    jq.run_daily(job_daily, t_of(C.DAILY_REPORT))
    jq.run_daily(job_weekly, t_of(C.WEEKLY_REPORT))
    jq.run_daily(job_monthly, t_of(C.MONTHLY_REPORT))
    if C.PUBLIC_URL:
        jq.run_repeating(job_ping, interval=600, first=60)
    log.info("Bot v2 started")
    app.run_polling()


if __name__ == "__main__":
    main()
