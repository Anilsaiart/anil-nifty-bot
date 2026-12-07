"""ANIL NIFTY PAPER BOT - Telegram bot. Chalane ke liye: python bot.py"""
import asyncio
import logging
import datetime as dt
from zoneinfo import ZoneInfo

from telegram import Update, ReplyKeyboardMarkup, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, MessageHandler, CallbackQueryHandler,
                          ContextTypes, filters)

import config as C
import wallet as W
import status as ST
import cloud
from engine import Engine, is_trading_day

IST = ZoneInfo("Asia/Kolkata")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler("logs/bot.log", encoding="utf-8"), logging.StreamHandler()])
log = logging.getLogger("bot")

BTN_MODE, BTN_REPORT, BTN_WALLET, BTN_TRADES, BTN_STOP = (
    "\u2699\ufe0f Strategy Mode", "\U0001F4CA Live Report", "\U0001F4B0 Wallet Status",
    "\U0001F4DC Aaj ke Trades", "\u26D4 Stop All")
BTN_NIFTY, BTN_BANK = "\U0001F4C8 Nifty Haal", "\U0001F3E6 Bank Nifty Haal"
KEYBOARD = ReplyKeyboardMarkup([[BTN_NIFTY, BTN_BANK], [BTN_MODE],
                                [BTN_REPORT, BTN_WALLET], [BTN_TRADES, BTN_STOP]],
                               resize_keyboard=True, is_persistent=True)
MODE_LABEL = {"S1": "\U0001F7E2 Strategy 1: Trend & Momentum (Safe Breakout)",
              "S2": "\U0001F535 Strategy 2: Pro Institutional (OI + Liquidity Trap)",
              "S3": "\U0001F7E1 Strategy 3: Classic Setup (2-Candle + EMA)",
              "PARALLEL": "\U0001F7E3 Parallel Mode (Teeno ek saath, alag wallets)"}
engine = Engine()


def allowed(update: Update):
    return update.effective_chat and update.effective_chat.id == C.ALLOWED_CHAT_ID


def fmt_table(title, since=None):
    lines = [f"<b>{title}</b>", "<pre>"]
    lines.append(f"{'':4}{'Balance':>10}{'Net P&L':>10}{'%':>7}{'Trd':>5}{'Win%':>6}{'MaxDD':>7}")
    for s in W.STRATS:
        r = W.report(s, since)
        lines.append(f"{s:4}{r['balance']:>10,.0f}{r['net']:>10,.0f}{r['pct']:>6.1f}%"
                     f"{r['trades']:>5}{r['win']:>5.0f}%{r['max_dd']:>6.1f}%")
    lines.append("</pre>")
    lines.append("S1 Trend&Momentum | S2 Pro OI+Liquidity | S3 Classic")
    lines.append("Sab Net P&L charges + slippage kaatne ke baad. Start \u20b950,000 har wallet.")
    return "\n".join(lines)


async def send(app, text, html=False):
    await app.bot.send_message(C.ALLOWED_CHAT_ID, text, parse_mode="HTML" if html else None,
                               reply_markup=KEYBOARD)


# ---------------------------------------------------------------- handlers
async def start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    mode = W.get_setting("mode")
    await update.message.reply_text(
        f"Anil Nifty Paper Bot chalu hai (sirf PAPER TRADING).\nCurrent mode: {MODE_LABEL[mode]}",
        reply_markup=KEYBOARD)


async def reply_status(update: Update, key):
    msg = await update.message.reply_text("Live market check kar raha hoon...")
    try:
        nse = engine.nse if C.DATA_MODE == "NSE" else None
        text = await asyncio.to_thread(ST.market_status, key, nse)
    except Exception as e:  # noqa
        log.exception("status fail")
        text = f"Abhi data nahi mila ({e}). Thodi der baad dobara try karein."
    await msg.edit_text(text)


async def cmd_nifty(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if allowed(update):
        await reply_status(update, "NIFTY")


async def cmd_banknifty(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if allowed(update):
        await reply_status(update, "BANKNIFTY")


async def on_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    t = update.message.text
    if t == BTN_NIFTY:
        await reply_status(update, "NIFTY")
    elif t == BTN_BANK:
        await reply_status(update, "BANKNIFTY")
    elif t == BTN_MODE:
        cur = W.get_setting("mode")
        kb = [[InlineKeyboardButton(("\u2714 " if k == cur else "") + v, callback_data=f"mode:{k}")]
              for k, v in MODE_LABEL.items()]
        await update.message.reply_text("Strategy Mode chuniye:", reply_markup=InlineKeyboardMarkup(kb))
    elif t == BTN_REPORT:
        month = dt.datetime.now(IST).date().replace(day=1).isoformat()
        await update.message.reply_text(fmt_table("Live Report (is mahine)", month), parse_mode="HTML")
    elif t == BTN_WALLET:
        lines = ["<b>Wallet Status</b>"]
        for s in W.STRATS:
            w = W.wallet(s)
            o = W.open_trade(s)
            pos = f"\n   Open: {o['symbol']} x{o['qty_open']} @ {o['entry_price']:.2f}" if o else ""
            lines.append(f"{W.NAMES[s]}\n   \u20b9{w['balance']:,.0f}  "
                         f"({w['balance'] - w['start_capital']:+,.0f}){pos}")
        await update.message.reply_text("\n".join(lines), parse_mode="HTML")
    elif t == BTN_TRADES:
        day = dt.datetime.now(IST).date().isoformat()
        with W.con() as c:
            rows = c.execute("SELECT * FROM trades WHERE day=? ORDER BY id", (day,)).fetchall()
        if not rows:
            await update.message.reply_text("Aaj abhi tak koi trade nahi.")
            return
        out = []
        for r in rows:
            st = (f"{r['exit_reason']} @ {r['exit_price']:.2f}  Net \u20b9{r['net_pnl']:,.0f}"
                  if r["status"] == "CLOSED" else "OPEN")
            out.append(f"{r['strategy']} {r['symbol']} x{r['qty']} @ {r['entry_price']:.2f} -> {st}")
        await update.message.reply_text("\n".join(out))
    elif t == BTN_STOP:
        kb = [[InlineKeyboardButton("Haan, sab band karo", callback_data="stop:yes"),
               InlineKeyboardButton("Nahi", callback_data="stop:no")]]
        await update.message.reply_text("Sab open positions band karke trading pause karein?",
                                        reply_markup=InlineKeyboardMarkup(kb))
    else:
        key = ST.detect(t)
        if key:
            await reply_status(update, key)
        else:
            await update.message.reply_text("Nifty ya Bank Nifty ka haal poochiye, ya neeche ke buttons use karein.",
                                            reply_markup=KEYBOARD)


async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    if not allowed(update):
        return
    q = update.callback_query
    await q.answer()
    kind, val = q.data.split(":", 1)
    if kind == "mode":
        W.set_setting("mode", val)
        W.set_setting("paused", "0")
        await cloud.backup_db(ctx.bot)
        await q.edit_message_text(f"Mode set: {MODE_LABEL[val]}\n"
                                  "(Jo strategy band hui uski open position apne SL/target tak chalegi.)")
    elif kind == "stop":
        if val == "yes":
            msgs = await asyncio.to_thread(engine.stop_all)
            W.set_setting("paused", "1")
            await q.edit_message_text("\n".join(msgs) + "\n\nTrading PAUSED. Strategy Mode se dobara chalu karein.")
        else:
            await q.edit_message_text("Theek hai, kuch band nahi kiya.")


async def cmd_reset(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    """/reset S1  (wallet wapas 50,000 aur us strategy ke trades delete)"""
    if not allowed(update):
        return
    s = (ctx.args[0].upper() if ctx.args else "")
    if s not in W.STRATS:
        await update.message.reply_text("Use: /reset S1  ya  /reset S2  ya  /reset S3")
        return
    W.reset_wallet(s)
    await update.message.reply_text(f"{W.NAMES[s]} wallet reset: \u20b950,000")
    await cloud.backup_db(ctx.bot)


# ---------------------------------------------------------------- jobs
async def job_tick(ctx: ContextTypes.DEFAULT_TYPE):
    if W.get_setting("paused") == "1":
        return
    try:
        msgs = await asyncio.to_thread(engine.tick)
    except Exception:  # noqa
        log.exception("tick error")
        return
    for m in msgs:
        await send(ctx.application, m)
    if msgs:
        await cloud.backup_db(ctx.bot)


async def job_ping(ctx: ContextTypes.DEFAULT_TYPE):
    await asyncio.to_thread(cloud.self_ping)


async def job_backup(ctx: ContextTypes.DEFAULT_TYPE):
    await cloud.backup_db(ctx.bot)


async def post_init(app):
    await cloud.restore_db(app.bot)
    W.init()
    if C.TELEGRAM_DB_BACKUP:
        await cloud.backup_db(app.bot)
    mode = "YAHOO (cloud)" if C.DATA_MODE != "NSE" else "NSE"
    try:
        await app.bot.send_message(C.ALLOWED_CHAT_ID, f"\u2705 Bot chalu ho gaya. Data mode: {mode}. /start dabaiye.",
                                   reply_markup=KEYBOARD, disable_notification=True)
    except Exception:  # noqa
        pass


def is_last_trading_day_of_month(d):
    n = d + dt.timedelta(days=1)
    while not is_trading_day(n):
        n += dt.timedelta(days=1)
    return n.month != d.month


async def job_daily(ctx: ContextTypes.DEFAULT_TYPE):
    d = dt.datetime.now(IST).date()
    if is_trading_day(d):
        await send(ctx.application, fmt_table(f"Daily Report {d:%d %b %Y}", d.isoformat()), html=True)


async def job_weekly(ctx: ContextTypes.DEFAULT_TYPE):
    d = dt.datetime.now(IST).date()
    if d.weekday() == 4:
        since = (d - dt.timedelta(days=4)).isoformat()
        await send(ctx.application, fmt_table(f"Weekly Report (week ending {d:%d %b})", since), html=True)
    if is_trading_day(d) and is_last_trading_day_of_month(d):
        await send(ctx.application, fmt_table(f"Monthly Report {d:%B %Y}", d.replace(day=1).isoformat()),
                   html=True)


def t_of(s):
    h, m = map(int, s.split(":"))
    return dt.time(h, m, tzinfo=IST)


def main():
    if "YAHAN" in C.BOT_TOKEN or not C.ALLOWED_CHAT_ID:
        raise SystemExit("BOT_TOKEN aur ALLOWED_CHAT_ID set kariye (config.py ya environment variables).")
    cloud.start_web()
    app = Application.builder().token(C.BOT_TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", cmd_reset))
    app.add_handler(CommandHandler("nifty", cmd_nifty))
    app.add_handler(CommandHandler("banknifty", cmd_banknifty))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    jq = app.job_queue
    jq.run_repeating(job_tick, interval=60, first=5)
    jq.run_daily(job_daily, t_of(C.DAILY_REPORT_TIME))
    jq.run_daily(job_weekly, t_of(C.WEEKLY_REPORT_TIME))
    if C.PUBLIC_URL:
        jq.run_repeating(job_ping, interval=600, first=60)
    if C.TELEGRAM_DB_BACKUP:
        jq.run_daily(job_backup, t_of("15:45"))
    log.info("Bot started")
    app.run_polling()


if __name__ == "__main__":
    import os
    os.makedirs("logs", exist_ok=True)
    main()
