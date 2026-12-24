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
from aiogram.filters import CommandStart, JOIN_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import ChatMemberUpdated, Message, Update, User
from fastapi import FastAPI, Header, HTTPException, Request

from automation import run_message_automation, stats, temp_mute_user
from support.support_chat import generate_support_reply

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

BAN_CMD_RE = re.compile(r"^/?(ban|mute)(?:\s+(\d+)\s*h?)?$", re.IGNORECASE)

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

DEDUPE_SECONDS = 30
recent_join: dict[tuple[int, int], float] = {}
recent_exit: dict[tuple[int, int], float] = {}


def _mention(user: User) -> str:
    return f'<a href="tg://user?id={user.id}">{html.escape(user.full_name)}</a>'


async def _is_admin_sender(message: Message) -> bool:
    if message.chat.type == "private" or not message.from_user:
        return False
    member = await bot.get_chat_member(message.chat.id, message.from_user.id)
    return member.status in {ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.CREATOR}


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
        stats.welcomes += 1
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
        stats.exits += 1
    except Exception:
        recent_exit.pop(key, None)
        log.exception("Exit message nahi gaya (chat %s)", chat_id)


@dp.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(
        "✨ AniVora Gate Bot chalu hai !\n\n"
        f"🌐 Download Website : {WEBSITE_URL}"
    )


@dp.message(F.text & F.reply_to_message)
async def on_reply_temp_ban(message: Message) -> None:
    text = (message.text or "").strip()
    m = BAN_CMD_RE.match(text)
    if not m:
        return

    if not await _is_admin_sender(message):
        return

    target = message.reply_to_message.from_user
    if not target or target.is_bot:
        await message.reply("Kisi user ke message par reply karke `ban 3h` likho.")
        return

    hours = int(m.group(2)) if m.group(2) else 3
    ok, info = await temp_mute_user(bot, message.chat.id, target.id, hours=hours)
    mention = _mention(target)
    if ok:
        await message.reply(f"⛔ {mention} ko {info}")
    else:
        await message.reply(f"⚠️ {mention} par {info}")


@dp.message(F.text & ~F.text.startswith("/"))
async def on_text_automation(message: Message) -> None:
    if await run_message_automation(message):
        return

    bot_info = await bot.me()
    text = message.text or ""
    replied_to_bot = bool(
        message.reply_to_message
        and message.reply_to_message.from_user
        and message.reply_to_message.from_user.id == bot_info.id
    )
    mentioned = bool(bot_info.username and f"@{bot_info.username}".lower() in text.lower())

    user = message.from_user
    reply = await generate_support_reply(
        text=text,
        user_name=user.full_name if user else "User",
        chat_id=message.chat.id,
        user_id=user.id if user else 0,
        is_private=(message.chat.type == "private"),
        addressed_to_bot=(replied_to_bot or mentioned),
    )
    if reply:
        await message.reply(reply)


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
    return {"status": "ok", "stats": stats.__dict__}


@app.post(WEBHOOK_PATH)
async def webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(default="")):
    if x_telegram_bot_api_secret_token != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Forbidden")
    update = Update.model_validate(await request.json(), context={"bot": bot})
    await dp.feed_update(bot, update)
    return {"ok": True}
