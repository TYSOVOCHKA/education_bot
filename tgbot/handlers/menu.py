from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from tgbot.db.enums import UserRole
from tgbot.keyboards.inline import language_keyboard
from tgbot.keyboards.reply import BTN_CHANGE_LANGUAGE, BTN_HELP
from tgbot.texts import help_text, language_prompt

router = Router(name="menu")


@router.message(F.text == BTN_HELP)
async def on_help(message: Message, db_user) -> None:
    await message.answer(help_text(db_user.role))


@router.message(F.text == BTN_CHANGE_LANGUAGE)
async def on_change_language(message: Message, state: FSMContext, db_user) -> None:
    await state.clear()
    if db_user.role is not UserRole.STUDENT:
        await message.answer(
            "Язык выбирает ученик. В карточке ученика видны оба языка."
        )
        return
    await message.answer(language_prompt(), reply_markup=language_keyboard())
