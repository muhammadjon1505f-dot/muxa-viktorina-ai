#!/usr/bin/env python3
"""
Telegram Quiz (Viktorina) Solver using @xua202 Telethon session.

Usage:
    python3 solver.py https://t.me/channel/123
    python3 solver.py @some_quiz_bot
    python3 solver.py https://t.me/some_quiz_bot?start=abc123
"""

import asyncio
import os
import re
import sys
from urllib.parse import parse_qs, urlparse

from telethon import TelegramClient
from telethon.errors import FloodWaitError
from telethon.tl.functions.messages import SendVoteRequest
from telethon.tl.types import (
    Message,
    ReplyInlineMarkup,
    ReplyKeyboardMarkup,
)

from ai_solver import choose_answer_index
from webapp_solver import solve_webapp

API_ID = int(os.getenv("TG_API_ID", "0"))
API_HASH = os.getenv("TG_API_HASH", "")
SESSION_PATH = os.getenv("TG_SESSION", "acc_session")

QUIZ_KEYWORDS = ("viktorina", "виктоина", "викторина", "quiz", "test", "savol", "boshlash", "start", "javob")
_CONV_LOCKS: dict[str, asyncio.Lock] = {}


def _get_conv_lock(key: str) -> asyncio.Lock:
    k = key.lower().lstrip("@")
    lock = _CONV_LOCKS.get(k)
    if lock is None:
        lock = asyncio.Lock()
        _CONV_LOCKS[k] = lock
    return lock


def parse_target(raw: str) -> dict:
    """Parse a Telegram post link, bot link, or @username."""
    raw = raw.strip()
    if raw.startswith("@"):
        return {"type": "bot", "username": raw[1:], "start": None}

    if not raw.startswith(("http://", "https://")):
        if "/" in raw:
            raw = "https://" + raw
        else:
            return {"type": "bot", "username": raw, "start": None}

    parsed = urlparse(raw)
    path_parts = [p for p in parsed.path.strip("/").split("/") if p]
    qs = parse_qs(parsed.query)
    start_param = qs.get("start", [None])[0]

    # Channel post: https://t.me/channel/123
    if len(path_parts) == 2 and path_parts[1].isdigit():
        return {
            "type": "post",
            "channel": path_parts[0],
            "message_id": int(path_parts[1]),
        }

    # Private channel post: https://t.me/c/123456/789
    if len(path_parts) == 3 and path_parts[0] == "c" and path_parts[1].isdigit() and path_parts[2].isdigit():
        return {
            "type": "post",
            "channel": int("-100" + path_parts[1]),
            "message_id": int(path_parts[2]),
        }

    # Bot link: https://t.me/botname?start=xyz
    if len(path_parts) == 1:
        return {
            "type": "bot",
            "username": path_parts[0],
            "start": start_param,
        }

    return {"type": "unknown", "raw": raw}


def list_buttons(msg: Message) -> list[dict]:
    """Extract all inline and reply buttons from a message."""
    buttons = []
    if not msg or not msg.reply_markup:
        return buttons

    if isinstance(msg.reply_markup, (ReplyInlineMarkup, ReplyKeyboardMarkup)):
        for r_idx, row in enumerate(msg.reply_markup.rows):
            for c_idx, btn in enumerate(row.buttons):
                btn_inner = getattr(btn, "type", btn)
                btn_type = type(btn_inner).__name__
                info = {
                    "row": r_idx,
                    "col": c_idx,
                    "text": btn.text,
                    "type": btn_type,
                }
                url = getattr(btn_inner, "url", None) or getattr(btn, "url", None)
                data = getattr(btn_inner, "data", None)
                if data is None:
                    data = getattr(btn, "data", None)
                if url:
                    info["url"] = url
                elif data is not None:
                    info["data"] = data
                buttons.append(info)
    return buttons


def find_quiz_button(buttons: list[dict]) -> dict | None:
    """Return the first button matching quiz/viktorina keywords."""
    for btn in buttons:
        text_l = btn["text"].lower()
        if any(kw in text_l for kw in QUIZ_KEYWORDS):
            return btn
    # Fallback: if there is a t.me bot URL button, return it
    for btn in buttons:
        if "url" in btn and "t.me/" in btn["url"]:
            return btn
    return None


def extract_bot_links_from_text(text: str) -> list[str]:
    """Find t.me/...bot links or @...bot mentions in text."""
    if not text:
        return []
    links = re.findall(r"https?://t\.me/[A-Za-z0-9_]+(?:\?start=[A-Za-z0-9_\-]+)?", text)
    mentions = [f"@{m}" for m in re.findall(r"@([A-Za-z0-9_]*bot)\b", text, re.IGNORECASE)]
    return links + mentions


async def solve_target(client: TelegramClient, raw_target: str, interactive: bool = True) -> None:
    target = parse_target(raw_target)
    print(f"[*] Target parsed: {target}")

    if target["type"] == "post":
        print(f"[*] Fetching post {target['channel']}/{target['message_id']}...")
        msg = await client.get_messages(target["channel"], ids=target["message_id"])
        if not msg:
            print("[!] Post topilmadi (Message not found).")
            return

        print("\n--- POST MATNI ---")
        print(msg.text or "(Matn yo'q)")
        print("------------------\n")

        buttons = list_buttons(msg)
        if buttons:
            print("[*] Tugmalar:")
            for b in buttons:
                extra = f" -> {b['url']}" if "url" in b else ""
                print(f"  [{b['row']},{b['col']}] {b['text']} ({b['type']}){extra}")

        quiz_btn = find_quiz_button(buttons)
        if quiz_btn and "url" in quiz_btn:
            print(f"\n[+] Viktorina/bot tugmasi topildi: {quiz_btn['text']} -> {quiz_btn['url']}")
            await solve_target(client, quiz_btn["url"], interactive=interactive)
            return

        if quiz_btn and "data" in quiz_btn:
            print(f"\n[+] Inline tugma bosilmoqda: {quiz_btn['text']}")
            res = await msg.click(quiz_btn["row"], quiz_btn["col"])
            print(f"[+] Natija: {res}")
            return

        # Try extracting bot link from text
        text_links = extract_bot_links_from_text(msg.text or "")
        if text_links:
            print(f"\n[+] Matndan bot havolasi topildi: {text_links[0]}")
            await solve_target(client, text_links[0], interactive=interactive)
            return

        print("[!] Postda bot yoki viktorina tugmasi topilmadi.")
        return

    if target["type"] == "bot":
        username = target["username"]
        start_param = target.get("start")
        start_cmd = f"/start {start_param}" if start_param else "/start"

        print(f"[*] Botga kirilmoqda: @{username} ({start_cmd})")
        conv_lock = _get_conv_lock(username)
        await conv_lock.acquire()
        try:
          async with client.conversation(username, timeout=20, exclusive=False) as conv:
            await conv.send_message(start_cmd)
            try:
                reply = await conv.get_response()
            except asyncio.TimeoutError:
                print("[!] Bot javob bermadi (timeout).")
                return

            while reply:
                print("\n--- BOT JAVOBI ---")
                print(reply.text or "(Matn yo'q)")
                print("------------------")

                # 1. Agar savol Telegram Poll ko'rinishida kelsa
                if reply.poll and getattr(reply.poll, "poll", None):
                    poll = reply.poll.poll
                    q_text = getattr(poll.question, "text", str(poll.question))
                    options = [
                        getattr(a.text, "text", str(a.text))
                        for a in poll.answers
                    ]
                    print(f"\n[POLL SAVOL] {q_text}")
                    for i, opt in enumerate(options):
                        print(f"  {i}: {opt}")
                    idx = choose_answer_index(q_text, options)
                    chosen_option = poll.answers[idx].option
                    await client(SendVoteRequest(
                        peer=username,
                        msg_id=reply.id,
                        options=[chosen_option],
                    ))
                    print(f"[+] Poll javobi yuborildi: {options[idx]}")
                    try:
                        reply = await conv.get_response(timeout=15)
                    except asyncio.TimeoutError:
                        break
                    continue

                buttons = list_buttons(reply)
                if not buttons:
                    print("[*] Tugmalar yo'q.")
                    break

                print("[*] Mavjud tugmalar:")
                for i, b in enumerate(buttons):
                    extra = f" -> {b['url']}" if "url" in b else ""
                    print(f"  {i}: {b['text']} ({b['type']}){extra}")

                # 2. Avval viktorina/boshlash tugmasini tekshiramiz
                quiz_btn = find_quiz_button(buttons)
                if quiz_btn and "data" in quiz_btn:
                    print(f"\n[+] Avtomatik bosilmoqda: {quiz_btn['text']}")
                    await reply.click(quiz_btn["row"], quiz_btn["col"])
                    await asyncio.sleep(0.15)
                    try:
                        reply = await conv.get_response(timeout=15)
                    except asyncio.TimeoutError:
                        reply = await client.get_messages(username, ids=reply.id)
                        break
                    continue

                if quiz_btn and quiz_btn["type"] == "KeyboardButton":
                    print(f"\n[+] Reply tugma yuborilmoqda: {quiz_btn['text']}")
                    await conv.send_message(quiz_btn["text"])
                    try:
                        reply = await conv.get_response(timeout=15)
                    except asyncio.TimeoutError:
                        break
                    continue

                # 3. Inline javob variantlari bo'lsa (AI orqali tanlash)
                data_buttons = [b for b in buttons if "data" in b]
                if len(data_buttons) >= 2 and reply.text:
                    opt_texts = [b["text"] for b in data_buttons]
                    idx = choose_answer_index(reply.text, opt_texts)
                    chosen = data_buttons[idx]
                    print(f"\n[+] AI tanlagan tugma bosilmoqda: {chosen['text']}")
                    await reply.click(chosen["row"], chosen["col"])
                    await asyncio.sleep(0.15)
                    try:
                        reply = await conv.get_response(timeout=15)
                    except asyncio.TimeoutError:
                        reply = await client.get_messages(username, ids=reply.id)
                        break
                    continue

                if quiz_btn and "url" in quiz_btn:
                    if "WebView" in quiz_btn["type"] or "t.me/" not in quiz_btn["url"]:
                        print(f"\n[+] Web App tugmasi topildi: {quiz_btn['text']} -> {quiz_btn['url']}")
                        await solve_webapp(client, username, quiz_btn["url"])
                    else:
                        print(f"\n[+] Tashqi havola: {quiz_btn['text']} -> {quiz_btn['url']}")
                    break

                break
        finally:
            conv_lock.release()
        return

    print(f"[!] Noma'lum havola formati: {raw_target}")


async def main() -> None:
    if len(sys.argv) < 2:
        print("Foydalanish: python3 solver.py <post_havolasi_yoki_bot>")
        sys.exit(1)

    target = sys.argv[1]
    client = TelegramClient(SESSION_PATH, API_ID, API_HASH)
    await client.start()

    me = await client.get_me()
    print(f"[+] Ulangan akkaunt: {me.first_name} (@{me.username}, id={me.id})")

    try:
        await solve_target(client, target)
    except FloodWaitError as e:
        print(f"[!] FloodWait: {e.seconds} soniya kutish kerak.")
    finally:
        await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
