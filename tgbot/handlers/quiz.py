from __future__ import annotations

import contextlib
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from tgbot import texts
from tgbot.filters import is_student
from tgbot.keyboards.inline import (
    assessment_keyboard,
    language_keyboard,
    next_question_keyboard,
    options_keyboard,
)
from tgbot.keyboards.reply import BTN_LEARN, main_menu
from tgbot.repositories import levels
from tgbot.repositories import questions as questions_repo
from tgbot.rules.levels import level_title
from tgbot.rules.placement import PLACEMENT_QUESTIONS
from tgbot.rules.text import render_question
from tgbot.services import placement, quiz
from tgbot.states import QuestionReport

router = Router(name="quiz")
router.message.filter(is_student)
router.callback_query.filter(is_student)


def _now() -> datetime:
    return datetime.now(UTC)


async def send_placement_card(message: Message, card: placement.PlacementCard) -> None:
    text = render_question(
        text=card.text,
        code=card.code,
        language=card.language.value,
        options=card.options,
        header=texts.placement_header(card.number, PLACEMENT_QUESTIONS),
    )
    await message.answer(
        text, reply_markup=options_keyboard(card.attempt_id, len(card.options))
    )


async def show_next_question(message: Message, session, user) -> None:
    now = _now()
    run = await placement.current_run(session, user.id)
    if run is not None:
        card = await placement.next_card(session, user=user, run=run, now=now)
        if card is None:
            await message.answer(
                "Тест уровня закончен.", reply_markup=main_menu(user.role)
            )
            return
        await send_placement_card(message, card)
        return

    if user.active_language is None:
        await message.answer(texts.language_prompt(), reply_markup=language_keyboard())
        return

    level_row = await levels.get(session, user.id, user.active_language)
    if level_row is None or level_row.level is None:
        available_at = await placement.retake_available_at(
            session, user.id, user.active_language
        )
        retake_in = max(1, (available_at - now).days) if available_at else None
        await message.answer(
            texts.placement_intro(user.active_language, retake_in),
            reply_markup=assessment_keyboard(),
        )
        return

    card = await quiz.next_card(session, user, now)
    if card is None:
        await message.answer(
            "На сегодня вопросов больше нет: лимит исчерпан.\n"
            "Повторения и новые вопросы вернутся завтра."
        )
        return
    text = render_question(
        text=card.text,
        code=card.code,
        language=card.language.value,
        options=card.options,
        header=texts.question_header(card),
    )
    await message.answer(
        text, reply_markup=options_keyboard(card.attempt_id, len(card.options))
    )


@router.message(F.text == BTN_LEARN)
async def on_learn(message: Message, state: FSMContext, session, db_user) -> None:
    await state.clear()
    await show_next_question(message, session, db_user)


@router.callback_query(F.data.startswith("assess:"))
async def on_assessment(callback: CallbackQuery, session, db_user) -> None:
    """Самооценка перед тестом уровня: с неё начинается сложность вопросов."""
    try:
        index = int(callback.data.split(":", 1)[1])
    except (IndexError, ValueError):
        await callback.answer("Кнопка устарела", show_alert=True)
        return

    if db_user.active_language is None:
        await callback.answer("Сначала выбери язык", show_alert=True)
        return

    language = db_user.active_language
    started_earlier = await placement.current_run(session, db_user.id) is not None
    try:
        run = await placement.start(
            session,
            user=db_user,
            language=language,
            assessment_index=index,
            now=_now(),
        )
    except placement.RetakeTooEarly as error:
        await callback.answer(
            f"Пересдача будет доступна через {error.days_left} дн.", show_alert=True
        )
        return
    except placement.PlacementError as error:
        await callback.answer(str(error), show_alert=True)
        return
    except ValueError:
        await callback.answer("Кнопка устарела", show_alert=True)
        return

    await callback.answer()
    with contextlib.suppress(TelegramBadRequest):
        await callback.message.edit_reply_markup(reply_markup=None)
    if not started_earlier:
        await callback.message.answer(texts.placement_intro(language))

    card = await placement.next_card(session, user=db_user, run=run, now=_now())
    if card is None:
        await callback.message.answer(
            "В банке пока нет вопросов для теста уровня. Напиши преподавателю."
        )
        return
    await send_placement_card(callback.message, card)


@router.callback_query(F.data.startswith("ans:"))
async def on_answer(callback: CallbackQuery, session, db_user) -> None:
    try:
        _, attempt_raw, index_raw = callback.data.split(":")
        attempt_id, option_index = int(attempt_raw), int(index_raw)
    except ValueError:
        await callback.answer("Кнопка устарела", show_alert=True)
        return

    try:
        outcome = await quiz.answer(
            session,
            user=db_user,
            attempt_id=attempt_id,
            option_index=option_index,
            now=_now(),
        )
    except quiz.AlreadyAnswered:
        await callback.answer("Этот ответ уже учтён")
        return
    except quiz.AttemptNotFound:
        await callback.answer("Вопрос больше недоступен", show_alert=True)
        return
    except quiz.QuestionUnavailable:
        await callback.answer("Вопрос отключён преподавателем", show_alert=True)
        return

    with contextlib.suppress(TelegramBadRequest):
        await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Верно" if outcome.is_correct else "Неверно")

    text = texts.answer_text(outcome)
    if outcome.is_placement:
        if outcome.placement_finished and outcome.placement_level is not None:
            text += "\n\n" + texts.placement_result(
                outcome.placement_level, level_title(outcome.placement_level)
            )
            await callback.message.answer(text, reply_markup=main_menu(db_user.role))
            return
        await callback.message.answer(text)
        await show_next_question(callback.message, session, db_user)
        return

    await callback.message.answer(text, reply_markup=next_question_keyboard())


@router.callback_query(F.data == "next")
async def on_next(callback: CallbackQuery, session, db_user) -> None:
    await callback.answer()
    await show_next_question(callback.message, session, db_user)


@router.callback_query(F.data == "stop")
async def on_stop(callback: CallbackQuery, db_user) -> None:
    await callback.answer()
    await callback.message.answer(
        "Хорошо. Возвращайся, когда будет время.", reply_markup=main_menu(db_user.role)
    )


@router.callback_query(F.data.startswith("report:"))
async def on_report(callback: CallbackQuery, state: FSMContext) -> None:
    try:
        question_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("Кнопка устарела", show_alert=True)
        return
    await state.set_state(QuestionReport.waiting)
    await state.update_data(question_id=question_id)
    await callback.answer()
    await callback.message.answer("Что не так с вопросом? Напиши одним сообщением.")


@router.message(QuestionReport.waiting)
async def on_report_text(message: Message, state: FSMContext, session, db_user) -> None:
    data = await state.get_data()
    question_id = data.get("question_id")
    text = (message.text or "").strip()
    await state.clear()
    if not question_id or not text:
        await message.answer("Не получилось: вопрос не найден.", reply_markup=main_menu(db_user.role))
        return
    question = await questions_repo.get(session, int(question_id))
    if question is None:
        await message.answer("Вопрос уже удалён.", reply_markup=main_menu(db_user.role))
        return
    await questions_repo.create_report(
        session, question_id=question.id, reporter_id=db_user.id, text=text[:1000]
    )
    await session.commit()
    await message.answer(
        "Спасибо, передал преподавателю.", reply_markup=main_menu(db_user.role)
    )
