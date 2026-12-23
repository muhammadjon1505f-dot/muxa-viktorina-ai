#!/usr/bin/env python3
"""
Real-time Telegram channel monitor for https://t.me/fartifbqishkitatil.

Watches every new and edited post in the channel using the @xua202 Telethon
session. As soon as a quiz / viktorina / registration post appears, it
immediately attempts to join/participate via solver.py.
"""

import asyncio
import contextlib
import io
import os
import time
from datetime import datetime, timezone

import requests
from telethon import TelegramClient, events
from telethon.errors import FloodWaitError
from telethon.tl.functions.channels import JoinChannelRequest

from solver import (
    API_HASH,
    API_ID,
    SESSION_PATH,
    extract_bot_links_from_text,
    find_quiz_button,
    list_buttons,
    solve_target,
)

CHANNEL_USERNAME = os.getenv("MONITOR_CHANNEL", "fartifbqishkitatil")
BOT_TOKEN = os.getenv("QUIZ_BOT_TOKEN", "")
API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"
NOTIFY_CHAT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notify_chat_id.txt")


def get_notify_chat_id() -> str | None:
    env_id = os.getenv("NOTIFY_CHAT_ID", "").strip()
    if env_id:
        return env_id
    if os.path.exists(NOTIFY_CHAT_FILE):
        try:
            with open(NOTIFY_CHAT_FILE, "r", encoding="utf-8") as f:
                cid = f.read().strip()
                if cid:
                    return cid
        except Exception:
            pass
    return None


def notify_user(text: str) -> None:
    chat_id = get_notify_chat_id()
    if not chat_id:
        return
    chunks = [text[i:i + 3800] for i in range(0, len(text), 3800)] or [text]
    for chunk in chunks:
        try:
            requests.post(
                f"{API_BASE}/sendMessage",
                json={"chat_id": chat_id, "text": chunk},
                timeout=15,
            )
        except Exception as e:
            log(f"[ERR] Botga xabar yuborib bo'lmadi: {e}")

TRIGGER_KEYWORDS = (
    "viktorina",
    "виктоина",
    "викторина",
    "quiz",
    "qatnash",
    "ro'yxatdan",
    "royxatdan",
    "yozil",
    "oldindan",
    "boshlan",
    "test",
    "savol",
    "konkurs",
    "tanlov",
    "ishtirok",
    "registr",
    "регистр",
    "участ",
    "начал",
    "старт",
)


def log(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    line = f"[{ts}] {msg}"
    print(line, flush=True)


def is_quiz_or_registration_post(text: str, buttons: list[dict]) -> bool:
    """Return True if the post text or buttons look like a quiz or registration."""
    haystack = (text or "").lower()
    for b in buttons:
        haystack += " " + (b.get("text") or "").lower()

    if any(kw in haystack for kw in TRIGGER_KEYWORDS):
        return True

    # Also trigger if there is a bot/start link button
    for b in buttons:
        url = b.get("url", "")
        if "t.me/" in url and ("bot" in url.lower() or "start=" in url.lower()):
            return True

    return False


async def handle_post(client: TelegramClient, msg, reason: str = "new") -> None:
    msg_id = msg.id
    text = msg.text or ""
    buttons = list_buttons(msg)
    btn_summary = ", ".join(
        f"{b['text']} ({b.get('url', b['type'])})" for b in buttons
    ) or "tugma yo'q"

    preview = text.replace("\n", " ")[:180]
    log(f"[{reason.upper()}] Post #{msg_id}: {preview!r} | Tugmalar: {btn_summary}")

    if not is_quiz_or_registration_post(text, buttons):
        log(f"  -> Oddiy post (viktorina/ro'yxatdan o'tish emas), o'tkazib yuborildi.")
        return

    log(f"  -> [MATCH] Viktorina/qatnashish posti aniqlandi! Darhol kirilmoqda...")
    post_url = f"https://t.me/{CHANNEL_USERNAME}/{msg_id}"
    notify_user(
        f"🚨 Yangi viktorina/qatnashish posti topildi!\n"
        f"Kanal: @{CHANNEL_USERNAME}\n"
        f"Post: {post_url}\n\n"
        f"{preview}"
    )

    # 1. Try quiz/registration button directly
    quiz_btn = find_quiz_button(buttons)
    if quiz_btn and "url" in quiz_btn:
        log(f"  -> Tugma havolasi: {quiz_btn['text']} -> {quiz_btn['url']}")
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                await solve_target(client, quiz_btn["url"], interactive=False)
            out = buf.getvalue().strip()
            log(out)
            notify_user(f"✅ Qatnashildi / yechildi!\nHavola: {quiz_btn['url']}\n\n{out[-3000:]}")
        except Exception as e:
            log(f"  -> [ERR] solve_target(url) xatolik: {e}")
            notify_user(f"⚠️ Xatolik ({quiz_btn['url']}): {e}")
        return

    if quiz_btn and "data" in quiz_btn:
        log(f"  -> Inline tugma bosilmoqda: {quiz_btn['text']}")
        try:
            res = await msg.click(quiz_btn["row"], quiz_btn["col"])
            log(f"  -> Tugma natijasi: {res}")
            notify_user(f"✅ Inline tugma bosildi: {quiz_btn['text']}\nNatija: {res}")
        except Exception as e:
            log(f"  -> [ERR] msg.click xatolik: {e}")
            notify_user(f"⚠️ Inline tugma xatolik: {e}")
        return

    # 2. Try bot links in text
    text_links = extract_bot_links_from_text(text)
    if text_links:
        log(f"  -> Matndan bot havolasi topildi: {text_links[0]}")
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                await solve_target(client, text_links[0], interactive=False)
            out = buf.getvalue().strip()
            log(out)
            notify_user(f"✅ Botga kirildi!\nHavola: {text_links[0]}\n\n{out[-3000:]}")
        except Exception as e:
            log(f"  -> [ERR] solve_target(text_link) xatolik: {e}")
            notify_user(f"⚠️ Botga kirishda xatolik: {e}")
        return

    # 3. Fallback: pass post URL to solve_target
    log(f"  -> Post havolasi solver'ga yuborilmoqda: {post_url}")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            await solve_target(client, post_url, interactive=False)
        out = buf.getvalue().strip()
        log(out)
        notify_user(f"✅ Post qayta ishlandi!\n{post_url}\n\n{out[-3000:]}")
    except Exception as e:
        log(f"  -> [ERR] solve_target(post_url) xatolik: {e}")
        notify_user(f"⚠️ Postni qayta ishlashda xatolik: {e}")


async def main() -> None:
    log(f"Kanal kuzatuvchisi ishga tushmoqda: @{CHANNEL_USERNAME}")
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    await client.start()

    me = await client.get_me()
    log(f"Ulangan akkaunt: {me.first_name} (@{me.username}, id={me.id})")

    try:
        entity = await client.get_entity(CHANNEL_USERNAME)
        log(f"Kanal topildi: {getattr(entity, 'title', CHANNEL_USERNAME)} (id={entity.id})")
        try:
            await client(JoinChannelRequest(entity))
            log(f"Kanalga a'zo bo'lindi / allaqachon a'zo: @{CHANNEL_USERNAME}")
        except Exception as e:
            log(f"JoinChannelRequest ogohlantirish: {e}")
    except Exception as e:
        log(f"[ERR] Kanalni ochib bo'lmadi: {e}")
        await client.disconnect()
        return

    # Log the latest 3 posts so we know current state without re-triggering old ones
    try:
        latest = await client.get_messages(entity, limit=3)
        log(f"Oxirgi {len(latest)} ta post:")
        for m in reversed(latest):
            p = (m.text or "").replace("\n", " ")[:120]
            log(f"  #{m.id}: {p!r}")
    except Exception as e:
        log(f"Oxirgi postlarni o'qishda xatolik: {e}")

    processed_keys: set[tuple[int, str]] = set()

    @client.on(events.NewMessage(chats=entity))
    async def on_new_message(event):
        key = (event.message.id, "new")
        if key in processed_keys:
            return
        processed_keys.add(key)
        try:
            await handle_post(client, event.message, reason="new")
        except FloodWaitError as e:
            log(f"[!] FloodWait: {e.seconds} soniya kutilmoqda...")
            await asyncio.sleep(e.seconds + 1)
        except Exception as e:
            log(f"[ERR] on_new_message xatolik: {e}")

    @client.on(events.MessageEdited(chats=entity))
    async def on_edited_message(event):
        key = (event.message.id, f"edit:{event.message.edit_date}")
        if key in processed_keys:
            return
        processed_keys.add(key)
        try:
            await handle_post(client, event.message, reason="edited")
        except FloodWaitError as e:
            log(f"[!] FloodWait: {e.seconds} soniya kutilmoqda...")
            await asyncio.sleep(e.seconds + 1)
        except Exception as e:
            log(f"[ERR] on_edited_message xatolik: {e}")

    log("Real-vaqt kuzatuvi faol! Yangi va tahrirlangan postlar kutilmoqda...")
    await client.run_until_disconnected()


if __name__ == "__main__":
    while True:
        try:
            asyncio.run(main())
        except KeyboardInterrupt:
            log("Foydalanuvchi tomonidan to'xtatildi.")
            break
        except Exception as e:
            log(f"[ERR] Monitor uzildi: {e}. 10 soniyadan keyin qayta ulanmoqda...")
            time.sleep(10)
