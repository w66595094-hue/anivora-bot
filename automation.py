"""Automation rules for AniVora Gate Bot (anti-spam, flood guard, smart replies, temp mute)."""
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.types import ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, Message

WEBSITE_URL = "https://anivora.ct.ws"

AUTO_DELETE_INVITES = (os.getenv("AUTO_DELETE_INVITES") or "true").lower() in {"1", "true", "yes"}
FLOOD_LIMIT = int(os.getenv("FLOOD_LIMIT") or "6")
FLOOD_WINDOW_SEC = int(os.getenv("FLOOD_WINDOW_SEC") or "8")
LINK_COOLDOWN_SEC = int(os.getenv("LINK_COOLDOWN_SEC") or "20")

INVITE_RE = re.compile(r"(https?://)?(t\.me|telegram\.me|telegram\.dog)/(joinchat|\+)[\w-]+", re.I)
DOWNLOAD_RE = re.compile(r"\b(apk|app|download|link|links|install|file|setup|website|site|url)\b", re.I)
CONTENT_RE = re.compile(r"\b(anime|movie|movies|bollywood|hollywood|south|live\s*tv|episode)\b", re.I)


@dataclass
class BotStats:
    welcomes: int = 0
    exits: int = 0
    auto_replies: int = 0
    spam_deleted: int = 0
    temp_mutes: int = 0


stats = BotStats()
_user_hits: dict[tuple[int, int], list[float]] = {}
_reply_cooldown: dict[tuple[int, int], float] = {}


def cta_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🌐 Open AniVora Website", url=WEBSITE_URL)]
        ]
    )


def _is_group_admin(message: Message) -> bool:
    if message.chat.type == "private":
        return True
    if not message.from_user:
        return False
    if message.sender_chat and message.sender_chat.id == message.chat.id:
        return True
    return False


async def run_message_automation(message: Message) -> bool:
    """Returns True if message was handled/blocked by automation."""
    if message.chat.type == "private":
        text = (message.text or "").strip()
        if text and (DOWNLOAD_RE.search(text) or CONTENT_RE.search(text)):
            stats.auto_replies += 1
            await message.reply(
                f"🔗 AniVoraApp Link:\n{WEBSITE_URL}",
                reply_markup=cta_keyboard(),
            )
            return True
        return False

    if _is_group_admin(message):
        return False

    text = (message.text or message.caption or "").strip()
    user_id = message.from_user.id if message.from_user else 0
    chat_id = message.chat.id
    now = time.monotonic()

    if AUTO_DELETE_INVITES and text and INVITE_RE.search(text):
        try:
            await message.delete()
            stats.spam_deleted += 1
            return True
        except Exception:
            pass

    if user_id:
        key = (chat_id, user_id)
        hits = [t for t in _user_hits.get(key, []) if now - t <= FLOOD_WINDOW_SEC]
        hits.append(now)
        _user_hits[key] = hits
        if len(hits) >= FLOOD_LIMIT:
            _user_hits[key] = []
            try:
                await message.delete()
                stats.spam_deleted += 1
            except Exception:
                pass
            await message.answer(
                f'⚠️ <a href="tg://user?id={user_id}">User</a> slow down—spam/flood allowed nahi hai.'
            )
            return True

    if text and (DOWNLOAD_RE.search(text) or CONTENT_RE.search(text)):
        key = (chat_id, user_id)
        last = _reply_cooldown.get(key, 0.0)
        if now - last >= LINK_COOLDOWN_SEC:
            _reply_cooldown[key] = now
            stats.auto_replies += 1
            await message.reply(
                f"🔗 AniVoraApp Download:\n{WEBSITE_URL}",
                reply_markup=cta_keyboard(),
            )
            return True

    return False


async def temp_mute_user(
    bot: Bot,
    chat_id: int,
    user_id: int,
    hours: int = 3,
) -> tuple[bool, str]:
    """Temporarily mutes a user in a group for `hours` (1 to 720)."""
    hours = max(1, min(int(hours), 720))
    until_dt = datetime.now(timezone.utc) + timedelta(hours=hours)
    permissions = ChatPermissions(
        can_send_messages=False,
        can_send_audios=False,
        can_send_documents=False,
        can_send_photos=False,
        can_send_videos=False,
        can_send_video_notes=False,
        can_send_voice_notes=False,
        can_send_polls=False,
        can_send_other_messages=False,
        can_add_web_page_previews=False,
    )
    try:
        await bot.restrict_chat_member(
            chat_id=chat_id,
            user_id=user_id,
            permissions=permissions,
            until_date=until_dt,
        )
        stats.temp_mutes += 1
        return True, f"{hours} ghante ke liye mute/ban kar diya gaya hai."
    except Exception as exc:
        return False, f"Action fail: {exc}"
