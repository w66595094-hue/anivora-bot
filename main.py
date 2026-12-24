"""AniVora Gate Bot - aiogram v3 + FastAPI (webhook mode)."""
import hashlib
import html
import logging
import os
import re
import time
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import Command, CommandStart, JOIN_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import ChatMemberUpdated, Message, Update, User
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

WEBSITE_URL = "https://anivora.ct.ws"

WELCOME_TEXT = (
    "👋 Welcome {name} ! ✨\n"
    "\u200b\n"
    "AniVoraApp group mein aapka swagat hai .\n"
    "\u200b\n"
    "🎬 Yahan aapko Anime , Hollywood , Bollywood , South \n"
    "\u200b\n"
    "Movies aur Live TV ke updates milenge .\n"
    "\u200b\n"
    f"🌐 Download Website : {WEBSITE_URL}\n"
    "\u200b\n"
    "\u200b"
)

LEFT_TEXT = "👋 Bye {name} ! Group chhodne ke liye dhanyavaad , phir milenge ."
KICKED_TEXT = "🚨 Alert : {name} ko group se kick / remove kar diya gaya hai ."

LINK_REPLY_TEXT = (
    "🔗 AniVoraApp Download Link:\n"
    f"{WEBSITE_URL}"
)

LINK_KEYWORDS_RE = re.compile(
    r"\b(apk|app|download|link|links|install|file|setup|website|site|url)\b",
    re.IGNORECASE,
)

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

DEDUPE_SECONDS = 30
LINK_COOLDOWN_SECONDS = 20
recent_join: dict[tuple[int, int], float] = {}
recent_exit: dict[tuple[int, int], float] = {}
recent_link_reply: dict[tuple[int, int], float] = {}


def _mention(user: User) -> str:
    return f'<a href="tg://user?id={user.id}">{html.escape(user.full_name)}</a>'


async def welcome(chat_id: int, user: User) -> None:
    if user.is_bot:
        return

    now = time.monotonic()
    for key, seen in list(recent_join.items()):
        if now - seen > DEDUPE_SECONDS:
            del recent_join[key]

    key = (chat_id, user.id)
    if key in recent_join:
        return
    recent_join[key] = now

    name = _mention(user)
    try:
        await bot.send_message(chat_id, WELCOME_TEXT.format(name=name))
    except Exception:
        recent_join.pop(key, None)
        log.exception("Welcome message nahi gaya (chat %s)", chat_id)


async def notify_exit(chat_id: int, user: User, kicked: bool) -> None:
    if user.is_bot:
        return

    now = time.monotonic()
    for key, seen in list(recent_exit.items()):
        if now - seen > DEDUPE_SECONDS:
            del recent_exit[key]

    key = (chat_id, user.id)
    if key in recent_exit:
        return
    recent_exit[key] = now

    name = _mention(user)
    text = KICKED_TEXT.format(name=name) if kicked else LEFT_TEXT.format(name=name)
    try:
        await bot.send_message(chat_id, text)
    except Exception:
        recent_exit.pop(key, None)
        log.exception("Exit message nahi gaya (chat %s)", chat_id)


@dp.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(
        "✨ AniVora Gate Bot chalu hai !\n\n"
        f"🌐 Download Website : {WEBSITE_URL}"
    )


@dp.message(Command("link", "website"))
async def on_link_cmd(message: Message) -> None:
    await message.reply(LINK_REPLY_TEXT)


@dp.message(F.text & ~F.text.startswith("/"))
async def on_link_keywords(message: Message) -> None:
    text = (message.text or "").strip()
    if not text or not LINK_KEYWORDS_RE.search(text):
        return

    if message.chat.type != "private" and message.from_user:
        now = time.monotonic()
        for key, seen in list(recent_link_reply.items()):
            if now - seen > LINK_COOLDOWN_SECONDS:
                del recent_link_reply[key]
        key = (message.chat.id, message.from_user.id)
        if key in recent_link_reply:
            return
        recent_link_reply[key] = now

    await message.reply(LINK_REPLY_TEXT)


@dp.chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION))
async def on_chat_member_join(event: ChatMemberUpdated) -> None:
    await welcome(event.chat.id, event.new_chat_member.user)


@dp.chat_member()
async def on_chat_member_exit(event: ChatMemberUpdated) -> None:
    old_status = event.old_chat_member.status
    new_status = event.new_chat_member.status
    user = event.old_chat_member.user

    if old_status in {ChatMemberStatus.MEMBER, ChatMemberStatus.RESTRICTED, ChatMemberStatus.ADMINISTRATOR}:
        if new_status == ChatMemberStatus.KICKED:
            await notify_exit(event.chat.id, user, kicked=True)
        elif new_status == ChatMemberStatus.LEFT:
            await notify_exit(event.chat.id, user, kicked=False)


@dp.message(F.new_chat_members)
async def on_new_members(message: Message) -> None:
    for user in message.new_chat_members:
        await welcome(message.chat.id, user)


@dp.message(F.left_chat_member)
async def on_left_member(message: Message) -> None:
    await notify_exit(message.chat.id, message.left_chat_member, kicked=False)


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
