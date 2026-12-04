from __future__ import annotations

from aiogram import F, Router
from aiogram.types import Message

from tgbot.db.enums import UserRole
from tgbot.keyboards.reply import main_menu
from tgbot.texts import ACCESS_DENIED

router = Router(name="fallback")


@router.message(F.text.startswith("/admin"))
async def on_admin_denied(message: Message) -> None:
    # К администраторам команда попадает раньше, в роутере админки.
    await message.answer(ACCESS_DENIED)


@router.message(F.text)
async def on_unknown(message: Message, db_user) -> None:
    if db_user.role is UserRole.STUDENT:
        hint = "Кнопки ниже: «Учить», «Мой профиль», «Услуги»."
    else:
        hint = "Кнопка «Админка» открывает панель."
    await message.answer(f"Не понял. {hint}", reply_markup=main_menu(db_user.role))


@router.message()
async def on_other(message: Message, db_user) -> None:
    await message.answer(
        "Пока понимаю только текст и кнопки меню.",
        reply_markup=main_menu(db_user.role),
    )
