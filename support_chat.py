import asyncio
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

log = logging.getLogger("anivora.support")

WEBSITE_URL = "https://anivora.ct.ws"
AI_API_URL = (
    os.getenv("AI_API_URL")
    or "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
).strip()
AI_API_KEY = (os.getenv("AI_API_KEY") or "").strip()
AI_MODEL = (os.getenv("AI_MODEL") or "gemini-2.5-flash").strip()
CHAT_COOLDOWN_SEC = int(os.getenv("CHAT_COOLDOWN_SEC") or "8")

_last_chat: dict[tuple[int, int], float] = {}

ISSUE_RULES: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"\b(buffer|buffering|lag|slow|stuck|load|loading|play\s*nahi)\b", re.I),
        f"Playback/loading issue ke liye network switch karo (Wi-Fi ↔ Mobile Data), cache clear karo, aur latest update ke liye dekho:\n{WEBSITE_URL}",
    ),
    (
        re.compile(r"\b(login|sign\s*in|otp|password|account|guest)\b", re.I),
        "Login ya account dikkat mein app restart karke dobara try karo. Error aa raha ho to exact message yahin likh do.",
    ),
    (
        re.compile(r"\b(install|parse|package|not\s*installed|update|version)\b", re.I),
        f"Install/update issue ke liye purana build hata kar fresh file yahan se lo:\n{WEBSITE_URL}",
    ),
    (
        re.compile(r"\b(audio|sound|voice|dub|hindi|subtitle|sub)\b", re.I),
        "Audio/subtitle ke liye player ke andar track/language change karke dekho.",
    ),
    (
        re.compile(r"\b(live\s*tv|channel|tv)\b", re.I),
        "Live TV load hone mein kabhi-kabhi time lagta hai, thodi der baad refresh karke check karo.",
    ),
]

TRIGGER_RE = re.compile(
    r"(\?|kaise|kyun|kyu|kahan|kaha|problem|dikkat|issue|error|help|madad|nahi\s*chal|achcha\s*nahin|link|ling)",
    re.I,
)


def _rule_reply(text: str) -> str:
    for pattern, reply in ISSUE_RULES:
        if pattern.search(text):
            return reply
    if re.search(r"\b(link|ling|download|app)\b", text, re.I):
        return f"AniVoraApp link yahan hai:\n{WEBSITE_URL}"
    return (
        f"Batao bhai kya dikkat aa rahi hai? Movie/anime/section aur error likh do, "
        f"aur updates ke liye: {WEBSITE_URL}"
    )


def _call_gemini_openai_compat(user_text: str, user_name: str) -> str | None:
    if not AI_API_KEY or not AI_API_URL:
        return None

    payload = {
        "model": AI_MODEL,
        "temperature": 0.6,
        "max_tokens": 220,
        "messages": [
            {
                "role": "system",
                "content": (
                    f"You are AniVora Gate Bot support for AniVoraApp ({WEBSITE_URL}). "
                    "Reply in short, polite, natural Hinglish without hurting anyone's feelings."
                ),
            },
            {"role": "user", "content": f"{user_name}: {user_text}"},
        ],
    }

    req = urllib.request.Request(
        AI_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {AI_API_KEY}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        choices = data.get("choices") or []
        if not choices:
            return None
        content = ((choices[0].get("message") or {}).get("content") or "").strip()
        return content or None
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="ignore")[:250]
        log.warning("AI API HTTP %s: %s", e.code, body)
        return None
    except Exception as e:
        log.warning("AI API error: %s", e)
        return None


async def generate_support_reply(
    text: str,
    user_name: str,
    chat_id: int,
    user_id: int,
    is_private: bool,
    addressed_to_bot: bool,
) -> str | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None

    if not is_private and not addressed_to_bot and not TRIGGER_RE.search(cleaned):
        return None

    now = time.monotonic()
    key = (chat_id, user_id)
    if now - _last_chat.get(key, 0.0) < CHAT_COOLDOWN_SEC:
        return None
    _last_chat[key] = now

    ai_reply = await asyncio.to_thread(_call_gemini_openai_compat, cleaned, user_name)
    if ai_reply:
        return ai_reply

    return _rule_reply(cleaned)
