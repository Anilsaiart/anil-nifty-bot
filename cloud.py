"""Cloud helpers (Render free): health-check web server, self keep-alive ping,
aur SQLite DB ka Telegram mein backup/restore (free server ki disk restart pe mit jaati hai)."""
import os
import hashlib
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

import config as C

log = logging.getLogger("cloud")


class _H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Anil Nifty Paper Bot: OK")

    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


def start_web():
    if not C.PORT:
        return
    srv = HTTPServer(("0.0.0.0", C.PORT), _H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log.info("Health server on port %s", C.PORT)


def self_ping():
    if C.PUBLIC_URL:
        try:
            requests.get(C.PUBLIC_URL, timeout=20)
        except Exception as e:  # noqa
            log.warning("self ping fail: %s", e)


_last_hash = None


def _db_hash():
    if not os.path.exists(C.DB_PATH):
        return None
    with open(C.DB_PATH, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


async def restore_db(bot):
    """Startup pe: DB file nahi hai to chat ke pinned backup se download."""
    global _last_hash
    if not C.TELEGRAM_DB_BACKUP or os.path.exists(C.DB_PATH):
        return
    try:
        chat = await bot.get_chat(C.ALLOWED_CHAT_ID)
        pm = chat.pinned_message
        if pm and pm.document and pm.document.file_name == "anil_bot_backup.db":
            f = await bot.get_file(pm.document.file_id)
            await f.download_to_drive(C.DB_PATH)
            _last_hash = _db_hash()
            log.info("DB restored from Telegram backup")
    except Exception as e:  # noqa
        log.warning("DB restore fail: %s", e)


async def backup_db(bot, force=False):
    """DB badla ho to chat mein file bhejkar pin (silent)."""
    global _last_hash
    if not C.TELEGRAM_DB_BACKUP:
        return
    h = _db_hash()
    if h is None or (h == _last_hash and not force):
        return
    try:
        with open(C.DB_PATH, "rb") as f:
            m = await bot.send_document(C.ALLOWED_CHAT_ID, f, filename="anil_bot_backup.db",
                                        caption="Wallet backup (ise delete mat karein)",
                                        disable_notification=True)
        try:
            await bot.unpin_all_chat_messages(C.ALLOWED_CHAT_ID)
        except Exception:  # noqa
            pass
        await bot.pin_chat_message(C.ALLOWED_CHAT_ID, m.message_id, disable_notification=True)
        _last_hash = h
    except Exception as e:  # noqa
        log.warning("DB backup fail: %s", e)
