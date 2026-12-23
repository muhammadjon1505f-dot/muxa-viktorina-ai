"""
MEGA AI Ensemble answer chooser for Telegram quizzes (viktorina).

Features:
- Parallel multi-model querying (fast + high accuracy)
- Chain-of-thought reasoning prompt with strict FINAL: <index> extraction
- Weighted majority voting across top reasoning & general models
- Supports GEMINI_API_KEY / OPENAI_API_KEY (highest weight) + keyless g4f ensemble
"""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import urllib.request

# (model_name, weight)
G4F_WEIGHTED_MODELS = [
    ("deepseek-r1", 3.0),
    ("o3-mini", 3.0),
    ("gpt-4o", 2.5),
    ("claude-3.5-sonnet", 2.5),
    ("deepseek-chat", 2.0),
    ("gemini-2.0-flash", 2.0),
    ("llama-3.3-70b", 1.8),
    ("gpt-4o-mini", 1.2),
]

MAX_PARALLEL_G4F = 8
ENSEMBLE_TIMEOUT = float(os.getenv("AI_ENSEMBLE_TIMEOUT", "8"))


def _build_prompt(question: str, options: list[str]) -> str:
    opts = "\n".join(f"{i}. {opt}" for i, opt in enumerate(options))
    max_i = len(options) - 1
    return (
        "Sen O'zbek, Rus va Ingliz tillaridagi har qanday murakkab viktorina, "
        "olimpiada, matematika, mantiq, tarix, geografiya, til, fan, IT va "
        "umumiy bilim savollarini eng yuqori aniqlik bilan yechuvchi daho AI eksperti san.\n\n"
        "Vazifa:\n"
        "1. Savolni juda diqqat bilan o'qi va qisqa, aniq tahlil qil (hisob-kitob bo'lsa tekshir).\n"
        "2. Barcha variantlarni solishtir va chalg'ituvchi noto'g'ri variantlarni chiqarib tashla.\n"
        f"3. Oxirgi qatorda FAQAT shu formatda javob ber: FINAL: <raqam> (0 dan {max_i} gacha).\n\n"
        f"Savol:\n{question}\n\n"
        f"Variantlar:\n{opts}\n\n"
        "Tahlil va oxirgi qatorda FINAL: <raqam>"
    )


def _extract_index(raw: str, options: list[str]) -> int | None:
    if not raw:
        return None
    text = raw.strip()
    count = len(options)

    # 1. Preferred explicit FINAL: <idx> tag
    m = re.search(r"FINAL\s*[:=\-]\s*\**\s*(\d+)\b", text, re.IGNORECASE)
    if m:
        idx = int(m.group(1))
        if 0 <= idx < count:
            return idx

    # 2. Pure number match (0-based)
    m = re.match(r"^(\d+)[\).\s]*$", text)
    if m:
        idx = int(m.group(1))
        if 0 <= idx < count:
            return idx

    # 3. Last standalone number on last non-empty line
    last_line = [ln.strip() for ln in text.splitlines() if ln.strip()][-1]
    nums = re.findall(r"\b(\d+)\b", last_line)
    if nums:
        idx = int(nums[-1])
        if 0 <= idx < count:
            return idx

    # 4. Letter match (A/B/C/D...) on last line
    m = re.match(r"^(?:FINAL\s*[:=\-]\s*)?([A-Za-z])[\).\s]*$", last_line, re.IGNORECASE)
    if m:
        idx = ord(m.group(1).upper()) - ord("A")
        if 0 <= idx < count:
            return idx

    # 5. Exact/substring option text match in last line
    last_l = last_line.lower()
    for i, opt in enumerate(options):
        opt_l = opt.strip().lower()
        if opt_l and (opt_l == last_l or opt_l in last_l):
            return i

    return None


def _ask_gemini(prompt: str, api_key: str) -> str:
    models = ("gemini-flash-lite-latest", "gemini-3-flash-preview", "gemini-flash-latest", "gemini-2.5-flash")
    last_err = None
    for model in models:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={api_key}"
        )
        payload = json.dumps({
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 512},
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            return data["candidates"][0]["content"]["parts"][0]["text"]
        except Exception as e:
            last_err = e
    raise last_err or RuntimeError("Gemini request failed")


def _ask_openai(prompt: str, api_key: str) -> str:
    url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1") + "/chat/completions"
    model = os.getenv("OPENAI_MODEL", "gpt-4o")
    payload = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
        "max_tokens": 512,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data["choices"][0]["message"]["content"]


def _ask_g4f_model(prompt: str, model: str) -> str:
    from g4f.client import Client

    client = Client()
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
    )
    return resp.choices[0].message.content or ""


def choose_answer_index(question: str, options: list[str]) -> int:
    """Return the 0-based index of the best answer option using weighted parallel voting."""
    if not options:
        return 0
    if len(options) == 1:
        return 0

    prompt = _build_prompt(question, options)
    scores: dict[int, float] = defaultdict(float)
    best_single_weight: dict[int, float] = defaultdict(float)
    vote_details: list[str] = []

    tasks: list[tuple[str, float, callable]] = []

    gemini_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if gemini_key:
        tasks.append(("gemini-2.0-flash-api", 3.5, lambda: _ask_gemini(prompt, gemini_key)))

    openai_key = os.getenv("OPENAI_API_KEY")
    if openai_key:
        tasks.append(("openai-api", 3.5, lambda: _ask_openai(prompt, openai_key)))

    for model, weight in G4F_WEIGHTED_MODELS:
        tasks.append((f"g4f:{model}", weight, lambda m=model: _ask_g4f_model(prompt, m)))

    def _run_task(name: str, weight: float, fn):
        raw = fn()
        idx = _extract_index(raw, options)
        return name, weight, idx

    with ThreadPoolExecutor(max_workers=MAX_PARALLEL_G4F) as pool:
        futures = [pool.submit(_run_task, name, w, fn) for name, w, fn in tasks]
        try:
            for fut in as_completed(futures, timeout=ENSEMBLE_TIMEOUT):
                try:
                    name, weight, idx = fut.result()
                    if idx is not None:
                        scores[idx] += weight
                        if weight > best_single_weight[idx]:
                            best_single_weight[idx] = weight
                        vote_details.append(f"{name}={idx}(w={weight})")
                        print(f"[AI:{name}] -> {idx} ({options[idx]}) [w={weight}]")

                        # TURBO early stop: if 2 models agree OR a top model (w>=2.5) answers first
                        top_idx = max(scores, key=lambda i: (scores[i], best_single_weight[i]))
                        if weight >= 2.5 or scores[top_idx] >= 3.5:
                            print(f"[AI:TURBO-FAST] {top_idx} -> {options[top_idx]} ({', '.join(vote_details)})")
                            return top_idx
                except Exception as e:
                    print(f"[AI:task] Xato: {e}")
        except TimeoutError:
            print(f"[AI] Timeout ({ENSEMBLE_TIMEOUT}s) — hozirgacha olingan eng yaxshi javob ishlatiladi.")

    if scores:
        best = max(scores, key=lambda i: (scores[i], best_single_weight[i]))
        print(
            f"[AI:ENSEMBLE] Tanlangan javob: {best} -> {options[best]} "
            f"(ball={scores[best]:.1f}, ovozlar: {', '.join(vote_details)})"
        )
        return best

    print("[AI] Aniq javob olinmadi, 0-variant tanlanmoqda.")
    return 0
