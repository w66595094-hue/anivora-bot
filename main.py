"""AniVora Gate Bot - aiogram v3 + FastAPI (webhook mode) + Private Admin Panel."""
import hashlib
import html
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import Command, CommandStart, JOIN_TRANSITION, ChatMemberUpdatedFilter
from aiogram.types import (
    CallbackQuery,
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

ADMIN_IDS = {
    int(x.strip())
    for x in (os.getenv("ADMIN_IDS") or "").split(",")
    if x.strip().isdigit()
}

BASE_URL = (os.getenv("WEBHOOK_URL") or os.getenv("RENDER_EXTERNAL_URL") or "").rstrip("/")
WEBHOOK_PATH = "/webhook"
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET") or hashlib.sha256(BOT_TOKEN.encode()).hexdigest()

WEBSITE_URL = "https://anivora.ct.ws"
STATE_FILE = Path("/tmp/anivora_admin_state.json")

WELCOME_TEXT = (
    "Welcome {name} !  AniVoraApp group mein aapka swagat hai . "
    "Yahan aapko Anime , Hollywood , Bollywood , South Movies aur Live TV ke updates milenge .\n\n"
    f"Download Website : {WEBSITE_URL}\n"
    "APK chahiye to /apk likhein ."
)

LEFT_TEXT = "Bye {name} !  Group chhodne ke liye dhanyavaad , phir milenge ."
KICKED_TEXT = "Alert :  {name} ko group se kick / remove kar diya gaya hai ."

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

DEDUPE_SECONDS = 30
recent_join: dict[tuple[int, int], float] = {}
recent_exit: dict[tuple[int, int], float] = {}


def _is_admin(user_id: int | None) -> bool:
    if user_id is None:
        return False
    if ADMIN_IDS:
        return user_id in ADMIN_IDS
    return False


def _load_state() -> dict:
    data = {
        "apk_file_id": (os.getenv("APK_FILE_ID") or "").strip(),
        "apk_filename": (os.getenv("APK_FILENAME") or "AniVora-3.5.0.apk").strip(),
        "target_chat_id": (os.getenv("TARGET_CHAT_ID") or "").strip(),
    }
    try:
        if STATE_FILE.exists():
            saved = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            for k in ("apk_file_id", "apk_filename", "target_chat_id"):
                if saved.get(k):
                    data[k] = str(saved[k]).strip()
    except Exception:
        log.exception("State file read error")
    return data


def _save_state(current: dict) -> None:
    try:
        STATE_FILE.write_text(json.dumps(current), encoding="utf-8")
    except Exception:
        log.exception("State file write error")


state = _load_state()


def _mention(user: User) -> str:
    return f'<a href="tg://user?id={user.id}">{html.escape(user.full_name)}</a>'


def _admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="APK Status", callback_data="adm:status")],
            [InlineKeyboardButton(text="Drop APK to Target Group", callback_data="adm:drop")],
            [InlineKeyboardButton(text="Clear Saved APK", callback_data="adm:clear")],
        ]
    )


async def drop_apk_to_chat(chat_id: int | str, reply_to_message_id: int | None = None) -> bool:
    file_id = state.get("apk_file_id", "")
    filename = state.get("apk_filename") or "AniVora-3.5.0.apk"
    if not file_id:
        return False
    await bot.send_document(
        chat_id=chat_id,
        document=file_id,
        caption=f"{filename}\nWebsite : {WEBSITE_URL}",
        reply_to_message_id=reply_to_message_id,
    )
    return True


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
        "AniVora Gate Bot chalu hai !\n\n"
        f"Download Website : {WEBSITE_URL}\n"
        "APK ke liye /apk bhejein ."
    )


@dp.message(Command("admin"))
async def on_admin(message: Message) -> None:
    if message.chat.type != "private":
        return
    uid = message.from_user.id if message.from_user else None
    if not _is_admin(uid):
        await message.answer("Access denied . Yeh admin panel sirf owner ke liye hai .")
        return

    txt = (
        "<b>AniVora Admin Panel</b>\n\n"
        f"APK Set : {'Yes' if state.get('apk_file_id') else 'No'}\n"
        f"File Name : <code>{html.escape(state.get('apk_filename', ''))}</code>\n"
        f"Target Group : <code>{html.escape(state.get('target_chat_id') or 'Not set')}</code>\n\n"
        "Commands:\n"
        "• APK file bhejkar uspar <code>/setapk</code> reply karein\n"
        "• <code>/setgroup -100xxxxxxxxxx</code>\n"
        "• <code>/drop -100xxxxxxxxxx</code>"
    )
    await message.answer(txt, reply_markup=_admin_keyboard())


@dp.message(Command("setapk"))
async def on_setapk(message: Message) -> None:
    if message.chat.type != "private":
        return
    uid = message.from_user.id if message.from_user else None
    if not _is_admin(uid):
        return

    doc = (
        message.reply_to_message.document
        if (message.reply_to_message and message.reply_to_message.document)
        else None
    )
    if doc:
        state["apk_file_id"] = doc.file_id
        state["apk_filename"] = doc.file_name or "AniVora-3.5.0.apk"
        _save_state(state)
        await message.reply(f"APK save ho gaya : <code>{html.escape(state['apk_filename'])}</code>")
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) == 2 and parts[1].strip():
        state["apk_file_id"] = parts[1].strip()
        _save_state(state)
        await message.reply("APK file_id save ho gaya .")
        return

    await message.reply("Pehle APK file bhejein, phir us file par reply karke /setapk likhein .")


@dp.message(Command("setgroup"))
async def on_setgroup(message: Message) -> None:
    if message.chat.type != "private":
        return
    uid = message.from_user.id if message.from_user else None
    if not _is_admin(uid):
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) != 2 or not parts[1].strip():
        await message.reply("Usage : /setgroup -100xxxxxxxxxx")
        return

    state["target_chat_id"] = parts[1].strip()
    _save_state(state)
    await message.reply(f"Target group set : <code>{html.escape(state['target_chat_id'])}</code>")


@dp.message(Command("drop"))
async def on_drop(message: Message) -> None:
    if message.chat.type != "private":
        return
    uid = message.from_user.id if message.from_user else None
    if not _is_admin(uid):
        return

    parts = (message.text or "").split(maxsplit=1)
    target = parts[1].strip() if len(parts) == 2 and parts[1].strip() else state.get("target_chat_id", "")
    if not target:
        await message.reply("Pehle /setgroup -100xxxxxxxxxx karein ya /drop -100xxxxxxxxxx likhein .")
        return

    try:
        ok = await drop_apk_to_chat(int(target))
        if ok:
            await message.reply(f"APK group <code>{html.escape(target)}</code> mein drop ho gaya .")
        else:
            await message.reply("Pehle APK set karein (/setapk) .")
    except Exception as exc:
        await message.reply(f"Drop fail : <code>{html.escape(str(exc))}</code>")


@dp.callback_query(F.data.startswith("adm:"))
async def on_admin_cb(callback: CallbackQuery) -> None:
    uid = callback.from_user.id if callback.from_user else None
    if not _is_admin(uid):
        await callback.answer("Not allowed", show_alert=True)
        return

    action = (callback.data or "").split(":", 1)[1]
    if action == "status":
        await callback.message.answer(
            f"APK Set : {'Yes' if state.get('apk_file_id') else 'No'}\n"
            f"File : <code>{html.escape(state.get('apk_filename', ''))}</code>\n"
            f"Group : <code>{html.escape(state.get('target_chat_id') or 'Not set')}</code>"
        )
        await callback.answer()
    elif action == "clear":
        state["apk_file_id"] = ""
        _save_state(state)
        await callback.message.answer("Saved APK clear ho gaya .")
        await callback.answer()
    elif action == "drop":
        target = state.get("target_chat_id", "")
        if not target:
            await callback.answer("Target group set nahi hai", show_alert=True)
            return
        try:
            ok = await drop_apk_to_chat(int(target))
            await callback.answer("APK drop ho gaya !" if ok else "APK set nahi hai", show_alert=True)
        except Exception as exc:
            await callback.answer(f"Error: {exc}", show_alert=True)


@dp.message(Command("apk"))
async def on_apk_cmd(message: Message) -> None:
    if not state.get("apk_file_id"):
        await message.answer(f"APK abhi set nahi hai .\nWebsite : {WEBSITE_URL}")
        return
    await drop_apk_to_chat(message.chat.id, reply_to_message_id=message.message_id)


@dp.message(F.text.casefold().in_({"apk", "app", "download"}))
async def on_apk_text(message: Message) -> None:
    if not state.get("apk_file_id"):
        return
    await drop_apk_to_chat(message.chat.id, reply_to_message_id=message.message_id)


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
            allowed_updates=["message", "chat_member", "callback_query"],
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
