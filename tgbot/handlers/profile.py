from __future__ import annotations

from aiogram import F, Router
from aiogram.types import Message

from tgbot.keyboards.reply import BTN_PROFILE, main_menu
from tgbot.services.profile import build_profile
from tgbot.texts import profile_text

router = Router(name="profile")


@router.message(F.text == BTN_PROFILE)
async def on_profile(message: Message, session, db_user) -> None:
    profile = await build_profile(session, db_user)
    await message.answer(
        profile_text(profile, db_user), reply_markup=main_menu(db_user.role)
    )
