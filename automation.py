from datetime import datetime, timedelta, timezone
from aiogram import Bot
from aiogram.types import ChatPermissions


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
        return True, f"{hours} ghante ke liye mute/ban kar diya gaya hai."
    except Exception as exc:
        return False, f"Action fail: {exc}"
