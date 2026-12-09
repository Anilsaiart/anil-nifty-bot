"""Render free ke liye: health web server, self keep-alive ping, aur ledger (JSON) ka
Telegram mein backup/restore (free server ki disk restart pe mit jaati hai)."""
import os
import hashlib
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

import config as C

log = logging.getLogger("cloud")
BACKUP_NAME = "anil_ledger_backup.json"


class _H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Anil Paper Trading Bot v2: OK")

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


def _hash():
    if not os.path.exists(C.LEDGER_FILE):
        return None
    with open(C.LEDGER_FILE, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


async def restore(bot):
    global _last_hash
    if not C.TELEGRAM_BACKUP or os.path.exists(C.LEDGER_FILE):
        return
    try:
        chat = await bot.get_chat(C.CHAT_ID)
        pm = chat.pinned_message
        if pm and pm.document and pm.document.file_name == BACKUP_NAME:
            f = await bot.get_file(pm.document.file_id)
            await f.download_to_drive(C.LEDGER_FILE)
            _last_hash = _hash()
            log.info("Ledger restored from Telegram backup")
    except Exception as e:  # noqa
        log.warning("restore fail: %s", e)


async def backup(bot, force=False):
    global _last_hash
    if not C.TELEGRAM_BACKUP:
        return
    h = _hash()
    if h is None or (h == _last_hash and not force):
        return
    try:
        with open(C.LEDGER_FILE, "rb") as f:
            m = await bot.send_document(C.CHAT_ID, f, filename=BACKUP_NAME,
                                        caption="Wallet backup (ise delete mat karein)",
                                        disable_notification=True)
        try:
            await bot.unpin_all_chat_messages(C.CHAT_ID)
        except Exception:  # noqa
            pass
        await bot.pin_chat_message(C.CHAT_ID, m.message_id, disable_notification=True)
        _last_hash = h
    except Exception as e:  # noqa
        log.warning("backup fail: %s", e)
