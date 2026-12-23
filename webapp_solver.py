"""
Telegram Web App (Mini App) quiz solver helper.

Gets the authenticated WebView URL via Telethon's RequestWebViewRequest,
then inspects/solves the Web App using Playwright (if installed) or HTTP fallback.
"""

import re
from urllib.parse import urlparse

import requests
from telethon import TelegramClient
from telethon.tl.functions.messages import RequestWebViewRequest

from ai_solver import choose_answer_index


async def open_webapp_url(client: TelegramClient, peer, url: str, from_bot_menu: bool = False) -> str | None:
    """Request an authenticated Telegram WebView URL for the given peer & URL."""
    try:
        res = await client(
            RequestWebViewRequest(
                peer=peer,
                bot=peer,
                platform="android",
                from_bot_menu=from_bot_menu,
                url=url,
            )
        )
        return getattr(res, "url", None)
    except Exception as e:
        print(f"[WebApp] RequestWebViewRequest xato: {e}")
        return url


def _solve_with_http(webapp_url: str) -> None:
    """Lightweight HTTP inspection fallback when Playwright is not installed."""
    print(f"[WebApp:HTTP] Sahifa ochilmoqda: {urlparse(webapp_url).netloc}")
    try:
        r = requests.get(
            webapp_url,
            headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"},
            timeout=20,
        )
        print(f"[WebApp:HTTP] Status: {r.status_code}, hajmi: {len(r.text)} bayt")
        title_m = re.search(r"<title[^>]*>(.*?)</title>", r.text, re.IGNORECASE | re.DOTALL)
        if title_m:
            print(f"[WebApp:HTTP] Sarlavha: {title_m.group(1).strip()}")
        # Hint if it's a SPA that requires a headless browser
        if "id=\"root\"" in r.text or "id=\"app\"" in r.text or "__NEXT_DATA__" in r.text:
            print("[WebApp:HTTP] Bu SPA (JavaScript) ilova. To'liq bosish uchun playwright o'rnatish tavsiya etiladi.")
    except Exception as e:
        print(f"[WebApp:HTTP] Xato: {e}")


def _solve_with_playwright(webapp_url: str, max_questions: int = 30) -> bool:
    """Render and interact with a Telegram Web App quiz using Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False

    print(f"[WebApp:Playwright] Brauzerda ochilmoqda...")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 412, "height": 915})
            page.goto(webapp_url, wait_until="networkidle", timeout=30000)
            page.wait_for_timeout(1500)

            for step in range(max_questions):
                body_text = page.inner_text("body").strip()
                buttons = page.locator("button:visible, [role='button']:visible")
                count = buttons.count()
                if count == 0:
                    print(f"[WebApp] Qadam {step}: ko'rinadigan tugma topilmadi.")
                    break

                btn_texts = []
                for i in range(count):
                    txt = (buttons.nth(i).inner_text() or "").strip()
                    if txt:
                        btn_texts.append((i, txt))

                if not btn_texts:
                    break

                # Check if there's a start/quiz button first
                start_match = None
                for i, txt in btn_texts:
                    tl = txt.lower()
                    if any(k in tl for k in ("boshlash", "start", "viktorina", "qatnashish", "davom", "keyingi", "next")):
                        start_match = (i, txt)
                        break

                if start_match:
                    print(f"[WebApp] Tugma bosilmoqda: {start_match[1]}")
                    buttons.nth(start_match[0]).click()
                    page.wait_for_timeout(1500)
                    continue

                # Otherwise treat buttons as answer options and ask AI
                if len(btn_texts) >= 2:
                    options = [t for _, t in btn_texts]
                    idx = choose_answer_index(body_text[:1500], options)
                    btn_i, chosen_text = btn_texts[idx]
                    print(f"[WebApp] AI tanlagan javob bosilmoqda: {chosen_text}")
                    buttons.nth(btn_i).click()
                    page.wait_for_timeout(1500)
                    continue

                break

            browser.close()
        return True
    except Exception as e:
        print(f"[WebApp:Playwright] Xato: {e}")
        return False


async def solve_webapp(client: TelegramClient, peer, url: str) -> None:
    """Resolve authenticated WebView URL and solve the quiz inside it."""
    auth_url = await open_webapp_url(client, peer, url)
    if not auth_url:
        print("[WebApp] Web App havolasini olib bo'lmadi.")
        return

    print(f"[WebApp] Autentifikatsiya qilingan havola olindi: {urlparse(auth_url).netloc}")
    if not _solve_with_playwright(auth_url):
        _solve_with_http(auth_url)
