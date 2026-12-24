"""AniVora Gate Bot - aiogram v3 + FastAPI (webhook mode)."""
import hashlib
import html
import logging
import os
import time
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart, JOIN_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import (
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    Update,
    User,
)
from fastapi import FastAPI, Header, HTTPException, Request

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("anivora")

DEFAULT_BOT_TOKEN = "9070985122:AAHEpZs1TYASAz6XqMuBJwkwix2PT-n4ZD0"
BOT_TOKEN = (os.getenv("BOT_TOKEN") or DEFAULT_BOT_TOKEN).strip()
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN set nahi hai")

BASE_URL = (os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
WEBHOOK_PATH = "/webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET") or hashlib.sha256(BOT_TOKEN.encode()).hexdigest()

WEBSITE_URL = "http://anivora.ct.ws"
CHANNEL_URL = "https://t.me/anivoraofficial6"

WELCOME_TEXT = (
    "Welcome {name}! AniVoraApp ग्रुप में आपका स्वागत है। "
    "यहाँ आपको Anime, Hollywood, Bollywood, South Movies और Live TV के अपडेट्स मिलेंगे।\n\n"
    f"🌐 Download Website: {WEBSITE_URL}\n"
    f"📢 Channel: {CHANNEL_URL}"
)

KEYBOARD = InlineKeyboardMarkup(
    inline_keyboard=[
        [InlineKeyboardButton(text="AniVora Official Channel", url=CHANNEL_URL)],
    ]
)

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

DEDUPE_SECONDS = 30
recent: dict[tuple[int, int], float] = {}


async def welcome(chat_id: int, user: User) -> None:
    if user.is_bot:
        return

    now = time.monotonic()
    for key, seen in list(recent.items()):
        if now - seen > DEDUPE_SECONDS:
            del recent[key]

    key = (chat_id, user.id)
    if key in recent:
        return
    recent[key] = now

    name = f'<a href="tg://user?id={user.id}">{html.escape(user.full_name)}</a>'
    try:
        await bot.send_message(chat_id, WELCOME_TEXT.format(name=name), reply_markup=KEYBOARD)
    except Exception:
        recent.pop(key, None)
        log.exception("Welcome message nahi gaya (chat %s)", chat_id)


@dp.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(
        "AniVora Gate Bot चालू है!\n\n"
        f"🌐 Download Website: {WEBSITE_URL}\n"
        f"📢 Channel: {CHANNEL_URL}",
        reply_markup=KEYBOARD,
    )


@dp.chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION))
async def on_chat_member(event: ChatMemberUpdated) -> None:
    await welcome(event.chat.id, event.new_chat_member.user)


@dp.message(F.new_chat_members)
async def on_new_members(message: Message) -> None:
    for user in message.new_chat_members:
        await welcome(message.chat.id, user)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if BASE_URL:
        await bot.set_webhook(
            url=BASE_URL + WEBHOOK_PATH,
            secret_token=WEBHOOK_SECRET,
            allowed_updates=["message", "chat_member"],
        )
        log.info("Webhook set: %s", BASE_URL + WEBHOOK_PATH)
    else:
        log.warning("WEBHOOK_URL nahi mila, webhook set nahi hua")
    yield
    await bot.session.close()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def root():
    return {"status": "ok", "bot": "AniVora Gate Bot"}


@app.api_route("/health", methods=["GET", "HEAD"])
async def health():
    return {"status": "ok"}


@app.post(WEBHOOK_PATH)
async def webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(default="")):
    if x_telegram_bot_api_secret_token != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Forbidden")
    update = Update.model_validate(await request.json(), context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}
