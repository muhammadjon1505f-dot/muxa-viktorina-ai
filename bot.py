#!/usr/bin/env python3
"""
Telegram controller bot for Muxa Viktorina AI (@Muxatwjshsbisbot).

- Full inline button interface (Status, Channel, Help, Back)
- Automatically saves chat_id for live monitor.py notifications
- Send any Telegram post link (e.g. https://t.me/channel/123) or @botusername
  to run solver.py via the @xua202 Telethon session.
"""

import base64
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request

import requests

BOT_TOKEN = os.getenv("QUIZ_BOT_TOKEN", "")
if not BOT_TOKEN:
    raise RuntimeError("QUIZ_BOT_TOKEN environment variable is required")
API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"
FILE_BASE = f"https://api.telegram.org/file/bot{BOT_TOKEN}"
SOLVER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "solver.py")
NOTIFY_CHAT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "notify_chat_id.txt")
MONITOR_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "monitor.log")
MONITOR_CHANNEL = os.getenv("MONITOR_CHANNEL", "fartifbqishkitatil")

AI_CHAT_ACTIVE: set[int] = set()
AI_CHAT_HISTORY: dict[int, list[dict]] = {}

MAIN_MENU_KB = {
    "inline_keyboard": [
        [
            {"text": "🤖 AI bilan suhbat", "callback_data": "ai_chat"},
        ],
        [
            {"text": "📊 Holat (Status)", "callback_data": "status"},
            {"text": "📡 Kanal", "url": f"https://t.me/{MONITOR_CHANNEL}"},
        ],
        [
            {"text": "🧠 AI Ma'lumot", "callback_data": "ai_info"},
            {"text": "❓ Yordam", "callback_data": "help"},
        ],
    ]
}

AI_EXIT_KB = {
    "inline_keyboard": [
        [
            {"text": "🗑 Suhbatni tozalash", "callback_data": "ai_clear"},
            {"text": "❌ AI suhbatdan chiqish", "callback_data": "ai_exit"},
        ]
    ]
}

BACK_KB = {
    "inline_keyboard": [
        [
            {"text": "🔄 Yangilash", "callback_data": "status"},
            {"text": "⬅️ Bosh menyu", "callback_data": "home"},
        ]
    ]
}

HOME_BACK_KB = {
    "inline_keyboard": [
        [{"text": "⬅️ Bosh menyu", "callback_data": "home"}]
    ]
}


def save_notify_chat_id(chat_id: int) -> None:
    try:
        with open(NOTIFY_CHAT_FILE, "w", encoding="utf-8") as f:
            f.write(str(chat_id))
    except Exception:
        pass


def tg_call(method: str, payload: dict) -> dict:
    try:
        r = requests.post(f"{API_BASE}/{method}", json=payload, timeout=15)
        return r.json()
    except Exception as e:
        print(f"[!] {method} error: {e}")
        return {}


def tg_send(chat_id: int, text: str, reply_markup: dict | None = None) -> None:
    chunks = [text[i:i + 3900] for i in range(0, len(text), 3900)] or ["(bo'sh javob)"]
    for idx, chunk in enumerate(chunks):
        payload: dict = {"chat_id": chat_id, "text": chunk}
        if reply_markup and idx == len(chunks) - 1:
            payload["reply_markup"] = reply_markup
        tg_call("sendMessage", payload)


def tg_edit(chat_id: int, message_id: int, text: str, reply_markup: dict | None = None) -> None:
    payload: dict = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    res = tg_call("editMessageText", payload)
    if not res.get("ok"):
        tg_send(chat_id, text, reply_markup=reply_markup)


def get_status_text() -> str:
    last_lines = "(log topilmadi)"
    if os.path.exists(MONITOR_LOG):
        try:
            with open(MONITOR_LOG, "r", encoding="utf-8") as f:
                lines = [ln.strip() for ln in f.readlines() if ln.strip()]
            last_lines = "\n".join(lines[-5:]) if lines else "(bo'sh)"
        except Exception as e:
            last_lines = f"(xatolik: {e})"

    return (
        "📊 Muxa Viktorina AI — Holat\n\n"
        f"📡 Kanal: @{MONITOR_CHANNEL}\n"
        "👤 Sessiya: @xua202\n"
        "🔔 Jonli hisobot: Yoqilgan\n\n"
        "📝 Oxirgi loglar:\n"
        f"{last_lines}"
    )


def get_home_text() -> str:
    return (
        "👋 Salom! Men Muxa Viktorina AI ⚡\n\n"
        f"📡 Kuzatilayotgan kanal: @{MONITOR_CHANNEL}\n"
        "Yangi viktorina yoki ro'yxatdan o'tish posti chiqishi bilan "
        "avtomatik qo'shilib, natijani shu yerda yuboraman.\n\n"
        "Shuningdek, istalgan post havolasi (https://t.me/...) "
        "yoki @botusername yuborsangiz, darhol yechib beraman!"
    )


def get_ai_info_text() -> str:
    return (
        "🧠 MEGA AI Ansambl\n\n"
        "Parallel ishlaydigan modellar (Weighted Voting):\n"
        "• deepseek-r1 (og'irlik: 3.0)\n"
        "• o3-mini (og'irlik: 3.0)\n"
        "• gpt-4o (og'irlik: 2.5)\n"
        "• claude-3.5-sonnet (og'irlik: 2.5)\n"
        "• deepseek-chat (og'irlik: 2.0)\n"
        "• gemini-2.0-flash (og'irlik: 2.0)\n"
        "• llama-3.3-70b (og'irlik: 1.8)\n"
        "• gpt-4o-mini (og'irlik: 1.2)\n\n"
        "⚡ API kalit berilsa, Gemini/OpenAI eng yuqori og'irlik (3.5) bilan qo'shiladi."
    )


def get_help_text() -> str:
    return (
        "❓ Yordam va qo'llanma\n\n"
        "1. Bot avtomatik ravishda @" + MONITOR_CHANNEL + " kanalini kuzatadi.\n"
        "2. Viktorina / ro'yxatdan o'tish chiqsa darhol kiradi.\n"
        "3. Har bir natija shu chatga yuboriladi.\n"
        "4. Qo'lda tekshirish uchun post havolasi yoki @botusername yuboring."
    )


def run_solver(chat_id: int, target: str) -> None:
    tg_send(chat_id, f"🚀 Boshlandi (@xua202 sessiyasi):\n{target}\n\nAI viktorinani avtomatik yechmoqda...")
    try:
        proc = subprocess.run(
            [sys.executable, SOLVER_PATH, target],
            capture_output=True,
            text=True,
            timeout=600,
        )
        output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        output = output.strip() or "(Natija chiqmadi)"
        status = "✅ Yakunlandi!" if proc.returncode == 0 else f"⚠️ Xatolik (kod {proc.returncode})"
        tg_send(chat_id, f"{status}\n\n{output}", reply_markup=HOME_BACK_KB)
    except subprocess.TimeoutExpired:
        tg_send(chat_id, "⏱ Vaqt tugadi (10 daqiqa limit).", reply_markup=HOME_BACK_KB)
    except Exception as e:
        tg_send(chat_id, f"❌ Xatolik: {e}", reply_markup=HOME_BACK_KB)


def download_tg_file(file_id: str) -> tuple[bytes | None, str]:
    info = tg_call("getFile", {"file_id": file_id})
    file_path = (info.get("result") or {}).get("file_path", "")
    if not file_path:
        return None, ""
    try:
        r = requests.get(f"{FILE_BASE}/{file_path}", timeout=30)
        if r.status_code == 200:
            return r.content, file_path
    except Exception as e:
        print(f"[!] download_tg_file error: {e}")
    return None, file_path


def ask_ai_chat(chat_id: int, user_text: str, media_bytes: bytes | None = None, mime_type: str | None = None) -> str:
    history = AI_CHAT_HISTORY.setdefault(chat_id, [])
    history.append({"role": "user", "content": user_text})
    if len(history) > 12:
        history = history[-12:]
        AI_CHAT_HISTORY[chat_id] = history

    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if gemini_key:
        parts: list[dict] = [{"text": user_text}]
        if media_bytes and mime_type:
            parts.append({
                "inline_data": {
                    "mime_type": mime_type,
                    "data": base64.b64encode(media_bytes).decode("ascii"),
                }
            })
        for model in ("gemini-flash-lite-latest", "gemini-3-flash-preview", "gemini-flash-latest", "gemini-2.5-flash"):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
                payload = json.dumps({"contents": [{"parts": parts}]}).encode("utf-8")
                req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
                with urllib.request.urlopen(req, timeout=25) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                answer = data["candidates"][0]["content"]["parts"][0]["text"]
                history.append({"role": "assistant", "content": answer})
                return answer
            except Exception as e:
                print(f"[AI chat gemini:{model}] {e}")

    try:
        from g4f.client import Client
        client = Client()
        for model in ("gpt-4o-mini", "gpt-4o", "deepseek-chat", "llama-3.3-70b"):
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "system", "content": "Sen foydalanuvchiga o'zbek tilida aniq, tez va foydali javob beruvchi daho AI yordamchisan."},
                        *history,
                    ],
                )
                answer = (resp.choices[0].message.content or "").strip()
                if answer:
                    history.append({"role": "assistant", "content": answer})
                    return answer
            except Exception as e:
                print(f"[AI chat {model}] {e}")
    except Exception as e:
        return f"AI bilan bog'lanishda xatolik: {e}"

    return "Hozircha AI dan javob olib bo'lmadi, yana bir bor urinib ko'ring."


def tg_send_photo(chat_id: int, photo_bytes: bytes, caption: str = "", reply_markup: dict | None = None) -> None:
    files = {"photo": ("image.png", photo_bytes, "image/png")}
    data: dict = {"chat_id": str(chat_id)}
    if caption:
        data["caption"] = caption[:1000]
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)
    try:
        requests.post(f"{API_BASE}/sendPhoto", data=data, files=files, timeout=30)
    except Exception as e:
        print(f"[!] sendPhoto error: {e}")


IMAGE_EDIT_KEYWORDS = (
    "fon", "olib tashla", "tahrir", "o'zgartir", "ozgartir", "qil", "qo'sh", "qosh",
    "rang", "chiz", "yasa", "yarat", "edit", "remove", "background", "bg",
    "stiker", "sticker", "kes", "kesib", "almashtir", "yozib", "blur", "xira",
)

IMAGE_GEN_KEYWORDS = (
    "rasm chiz", "rasm yarat", "rasm yasa", "rasm qil", "logotip", "logo",
    "avatar", "poster", "banner", "draw ", "generate image", "create image",
)


def generate_or_edit_image_gemini(prompt: str, media_bytes: bytes | None = None, mime_type: str | None = None) -> tuple[bytes | None, str]:
    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not gemini_key:
        return None, "GEMINI_API_KEY topilmadi."

    parts: list[dict] = [{"text": prompt}]
    if media_bytes and mime_type:
        parts.append({
            "inline_data": {
                "mime_type": mime_type,
                "data": base64.b64encode(media_bytes).decode("ascii"),
            }
        })

    for model in ("gemini-2.5-flash-image", "gemini-3.1-flash-image-preview", "gemini-3-pro-image-preview"):
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
            payload = json.dumps({
                "contents": [{"parts": parts}],
                "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
            }).encode("utf-8")
            req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=45) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            cand_parts = data["candidates"][0]["content"]["parts"]
            text_out = ""
            img_out = None
            for p in cand_parts:
                if "inlineData" in p and p["inlineData"].get("data"):
                    img_out = base64.b64decode(p["inlineData"]["data"])
                elif "text" in p:
                    text_out += p["text"]
            if img_out:
                return img_out, text_out.strip()
        except Exception as e:
            print(f"[AI image {model}] {e}")

    return None, "Rasmni tahrirlash/yaratishda xatolik yuz berdi."


def handle_ai_message(chat_id: int, msg: dict) -> None:
    caption = (msg.get("caption") or "").strip()

    if "photo" in msg and msg["photo"]:
        file_id = msg["photo"][-1]["file_id"]
        data, path = download_tg_file(file_id)
        cap_l = caption.lower()
        if data and caption and any(kw in cap_l for kw in IMAGE_EDIT_KEYWORDS):
            tg_send(chat_id, "🎨 Rasm tahrirlanmoqda (Gemini Image AI)...", reply_markup=AI_EXIT_KB)
            img_out, txt_out = generate_or_edit_image_gemini(caption, media_bytes=data, mime_type="image/jpeg")
            if img_out:
                tg_send_photo(chat_id, img_out, caption=txt_out or "✅ Tayyor!", reply_markup=AI_EXIT_KB)
                return
            tg_send(chat_id, txt_out, reply_markup=AI_EXIT_KB)
            return

        prompt = caption or "Bu rasmni tahlil qilib, o'zbek tilida tushuntirib ber."
        tg_send(chat_id, "🖼 Rasm qabul qilindi, AI tahlil qilmoqda...", reply_markup=AI_EXIT_KB)
        ans = ask_ai_chat(chat_id, prompt, media_bytes=data, mime_type="image/jpeg")
        tg_send(chat_id, ans, reply_markup=AI_EXIT_KB)
        return

    if "voice" in msg:
        file_id = msg["voice"]["file_id"]
        data, _ = download_tg_file(file_id)
        prompt = caption or "Ushbu ovozli xabarni tinglab, o'zbek tilida javob ber."
        gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not gemini_key:
            tg_send(
                chat_id,
                "🎤 Ovozli xabar qabul qilindi!\nTo'g'ridan-to'g'ri ovozni tushunish uchun serverda `GEMINI_API_KEY` kerak. Hozircha matn, rasm yoki matnli fayl yuborishingiz mumkin.",
                reply_markup=AI_EXIT_KB,
            )
            return
        tg_send(chat_id, "🎤 Ovozli xabar tahlil qilinmoqda...", reply_markup=AI_EXIT_KB)
        ans = ask_ai_chat(chat_id, prompt, media_bytes=data, mime_type="audio/ogg")
        tg_send(chat_id, ans, reply_markup=AI_EXIT_KB)
        return

    if "document" in msg:
        doc = msg["document"]
        file_id = doc["file_id"]
        fname = doc.get("file_name", "fayl")
        mime = doc.get("mime_type") or "application/octet-stream"
        data, _ = download_tg_file(file_id)
        tg_send(chat_id, f"📄 Fayl qabul qilindi: {fname}\nAI o'qimoqda...", reply_markup=AI_EXIT_KB)
        if data:
            try:
                decoded = data.decode("utf-8", errors="ignore").strip()
            except Exception:
                decoded = ""
            if decoded and (mime.startswith("text/") or fname.endswith((".txt", ".py", ".js", ".json", ".csv", ".md", ".html", ".css"))):
                prompt = f"{caption or 'Ushbu faylni tahlil qilib ber:'}\n\nFayl nomi: {fname}\n```\n{decoded[:6000]}\n```"
                ans = ask_ai_chat(chat_id, prompt)
            else:
                ans = ask_ai_chat(chat_id, f"{caption or 'Ushbu faylni tahlil qilib ber:'} ({fname})", media_bytes=data, mime_type=mime)
        else:
            ans = "Faylni yuklab olishda xatolik yuz berdi."
        tg_send(chat_id, ans, reply_markup=AI_EXIT_KB)
        return

    text = (msg.get("text") or "").strip()
    if text:
        if any(kw in text.lower() for kw in IMAGE_GEN_KEYWORDS):
            tg_send(chat_id, "🎨 Rasm chizilmoqda (Gemini Image AI)...", reply_markup=AI_EXIT_KB)
            img_out, txt_out = generate_or_edit_image_gemini(text)
            if img_out:
                tg_send_photo(chat_id, img_out, caption=txt_out or "✅ Tayyor!", reply_markup=AI_EXIT_KB)
                return
            tg_send(chat_id, txt_out, reply_markup=AI_EXIT_KB)
            return
        ans = ask_ai_chat(chat_id, text)
        tg_send(chat_id, ans, reply_markup=AI_EXIT_KB)


def handle_callback(cq: dict) -> None:
    cq_id = cq.get("id")
    data = cq.get("data", "")
    msg = cq.get("message") or {}
    chat_id = (msg.get("chat") or {}).get("id")
    msg_id = msg.get("message_id")

    if cq_id:
        tg_call("answerCallbackQuery", {"callback_query_id": cq_id})
    if not chat_id or not msg_id:
        return

    save_notify_chat_id(chat_id)

    if data == "ai_chat":
        AI_CHAT_ACTIVE.add(chat_id)
        tg_edit(
            chat_id,
            msg_id,
            "🤖 AI suhbat rejimi YOQILDI!\n\n"
            "Menga istagan narsangizni yuboring:\n"
            "• 💬 Matnli savol\n"
            "• 🖼 Rasm\n"
            "• 📄 Fayl / hujjat\n"
            "• 🎤 Ovozli xabar\n\n"
            "Chiqish uchun pastdagi tugmani bosing.",
            reply_markup=AI_EXIT_KB,
        )
    elif data == "ai_clear":
        AI_CHAT_HISTORY.pop(chat_id, None)
        tg_edit(chat_id, msg_id, "🗑 Suhbat tarixi tozalandi! Yangi savol yuborishingiz mumkin.", reply_markup=AI_EXIT_KB)
    elif data == "ai_exit":
        AI_CHAT_ACTIVE.discard(chat_id)
        tg_edit(chat_id, msg_id, get_home_text(), reply_markup=MAIN_MENU_KB)
    elif data == "status":
        tg_edit(chat_id, msg_id, get_status_text(), reply_markup=BACK_KB)
    elif data == "ai_info":
        tg_edit(chat_id, msg_id, get_ai_info_text(), reply_markup=HOME_BACK_KB)
    elif data == "help":
        tg_edit(chat_id, msg_id, get_help_text(), reply_markup=HOME_BACK_KB)
    else:
        AI_CHAT_ACTIVE.discard(chat_id)
        tg_edit(chat_id, msg_id, get_home_text(), reply_markup=MAIN_MENU_KB)


def start_health_server() -> None:
    port = os.getenv("PORT")
    if not port:
        return
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/emaktab"):
                html_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "webapp.html")
                if os.path.exists(html_path):
                    with open(html_path, "rb") as f:
                        body = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(body)
                    return
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, format, *args):
            pass

    def _serve():
        try:
            HTTPServer(("0.0.0.0", int(port)), Handler).serve_forever()
        except Exception as e:
            print(f"[!] Health server error: {e}")

    threading.Thread(target=_serve, daemon=True).start()


def main() -> None:
    start_health_server()
    print("[*] Quiz Controller Bot (inline UI) ishga tushmoqda...")
    offset = 0
    while True:
        try:
            r = requests.get(
                f"{API_BASE}/getUpdates",
                params={"timeout": 30, "offset": offset},
                timeout=40,
            )
            data = r.json()
            if not data.get("ok"):
                time.sleep(3)
                continue

            for upd in data.get("result", []):
                offset = upd["update_id"] + 1

                if "callback_query" in upd:
                    handle_callback(upd["callback_query"])
                    continue

                msg = upd.get("message") or {}
                chat_id = (msg.get("chat") or {}).get("id")
                text = (msg.get("text") or "").strip()
                if not chat_id:
                    continue

                save_notify_chat_id(chat_id)

                if text in ("/start", "/menu"):
                    AI_CHAT_ACTIVE.discard(chat_id)
                    tg_send(chat_id, get_home_text(), reply_markup=MAIN_MENU_KB)
                    continue

                if chat_id in AI_CHAT_ACTIVE:
                    threading.Thread(
                        target=handle_ai_message,
                        args=(chat_id, msg),
                        daemon=True,
                    ).start()
                    continue

                if not text:
                    continue

                if text == "/status":
                    tg_send(chat_id, get_status_text(), reply_markup=BACK_KB)
                    continue

                if text == "/help":
                    tg_send(chat_id, get_help_text(), reply_markup=HOME_BACK_KB)
                    continue

                if "t.me/" in text or text.startswith("@"):
                    target = text.split()[0]
                    threading.Thread(
                        target=run_solver,
                        args=(chat_id, target),
                        daemon=True,
                    ).start()
                else:
                    tg_send(
                        chat_id,
                        "Iltimos, tugmalardan foydalaning yoki Telegram post havolasi (https://t.me/...) yuboring.",
                        reply_markup=MAIN_MENU_KB,
                    )
        except Exception as e:
            print(f"[!] Polling error: {e}")
            time.sleep(3)


if __name__ == "__main__":
    main()
