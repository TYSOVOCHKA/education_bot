from __future__ import annotations

import logging
from datetime import UTC, datetime

from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from tgbot.db.enums import Language, UserRole
from tgbot.handlers.quiz import send_placement_card
from tgbot.keyboards.inline import assessment_keyboard, language_keyboard
from tgbot.keyboards.reply import main_menu
from tgbot.repositories import attempts, levels
from tgbot.services import placement, registration
from tgbot.texts import (
    ACCESS_CLOSED,
    access_denied,
    greeting,
    help_text,
    language_prompt,
    placement_intro,
)

log = logging.getLogger(__name__)
router = Router(name="start")


@router.message(CommandStart())
async def on_start(message: Message, state: FSMContext, session) -> None:
    await state.clear()
    payload = message.text.split(maxsplit=1)[1].strip() if message.text and " " in message.text else None
    outcome = await registration.resolve_start(
        session,
        telegram_id=message.from_user.id,
        code=payload,
        now=datetime.now(UTC),
    )
    if outcome.kind is registration.StartKind.DENIED:
        await message.answer(access_denied(message.from_user.id))
        return
    if outcome.kind is registration.StartKind.BLOCKED:
        await message.answer(ACCESS_CLOSED)
        return

    user = outcome.user
    assert user is not None
    if user.role is UserRole.STUDENT and user.active_language is None:
        await message.answer(language_prompt(), reply_markup=language_keyboard())
        return

    await message.answer(greeting(user), reply_markup=main_menu(user.role))


@router.message(Command("help"))
async def on_help(message: Message, db_user) -> None:
    await message.answer(help_text(db_user.role))


@router.callback_query(lambda c: c.data and c.data.startswith("lang:"))
async def on_language(callback, state: FSMContext, session, db_user) -> None:
    await state.clear()
    raw = callback.data.split(":", 1)[1]
    try:
        language = Language(raw)
    except ValueError:
        await callback.answer("Неизвестный язык", show_alert=True)
        return

    if db_user.role is UserRole.STUDENT:
        open_attempt = await attempts.get_open(session, db_user.id)
        if open_attempt is not None:
            await callback.answer("Сначала ответь на текущий вопрос", show_alert=True)
            return

    db_user.active_language = language
    await session.commit()
    await callback.answer()
    if db_user.role is UserRole.STUDENT:
        now = datetime.now(UTC)
        run = await placement.current_run(session, db_user.id)
        if run is not None:
            await callback.message.answer(placement_intro(run.language))
            card = await placement.next_card(session, user=db_user, run=run, now=now)
            if card is not None:
                await send_placement_card(callback.message, card)
            return
        level_row = await levels.get(session, db_user.id, language)
        if level_row is None or level_row.level is None:
            available_at = await placement.retake_available_at(session, db_user.id, language)
            retake_in = max(1, (available_at - now).days) if available_at else None
            await callback.message.answer(
                placement_intro(language, retake_in), reply_markup=assessment_keyboard()
            )
            return
    await callback.message.answer(greeting(db_user), reply_markup=main_menu(db_user.role))


@router.message(Command("language"))
async def on_language_command(message: Message, db_user) -> None:
    await message.answer(language_prompt(), reply_markup=language_keyboard())
