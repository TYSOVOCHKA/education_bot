from __future__ import annotations

import json
from io import BytesIO

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from tgbot.db.enums import Language
from tgbot.filters import is_owner
from tgbot.handlers.admin.panel import show
from tgbot.keyboards.admin import back_to, questions_menu, reports_list
from tgbot.repositories import questions as questions_repo
from tgbot.rules.text import escape
from tgbot.services import admin
from tgbot.services.importer import import_payload
from tgbot.services.scope import AccessDenied
from tgbot.states import QuestionOff

router = Router(name="admin_questions")
router.message.filter(is_owner)
router.callback_query.filter(is_owner)


@router.callback_query(F.data == "adm:q:menu")
async def on_questions(callback: CallbackQuery, session) -> None:
    python_count = await questions_repo.count_active(session, Language.PYTHON)
    csharp_count = await questions_repo.count_active(session, Language.CSHARP)
    await callback.answer()
    await show(
        callback,
        "Вопросы\n\n"
        f"Активных: Python — {python_count}, C# — {csharp_count}.\n\n"
        "Импорт принимает JSON-файл и обновляет вопросы по external_key, "
        "не теряя историю ответов.",
        questions_menu(),
    )


@router.callback_query(F.data == "adm:q:off")
async def on_question_off_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(QuestionOff.waiting)
    await callback.answer()
    await callback.message.answer(
        "Пришли номер вопроса, который надо отключить.", reply_markup=back_to("adm:q:menu")
    )


@router.message(QuestionOff.waiting, F.text)
async def on_question_off(message: Message, state: FSMContext, session) -> None:
    raw = (message.text or "").strip()
    await state.clear()
    if not raw.isdigit():
        await message.answer("Нужен номер вопроса.", reply_markup=back_to("adm:q:menu"))
        return
    question = await questions_repo.get(session, int(raw))
    if question is None:
        await message.answer("Такого вопроса нет.", reply_markup=back_to("adm:q:menu"))
        return
    await questions_repo.set_active(session, question, False)
    await session.commit()
    await message.answer(
        f"Вопрос {question.id} («{escape(question.text[:60])}») отключён.",
        reply_markup=back_to("adm:q:menu"),
    )


@router.callback_query(F.data == "adm:q:reports")
async def on_reports(callback: CallbackQuery, session, db_user) -> None:
    try:
        reports = await admin.open_reports(session, db_user)
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer()
    if not reports:
        await show(callback, "Открытых отчётов нет.", back_to("adm:q:menu"))
        return
    lines = ["Открытые отчёты:", ""]
    for report in reports:
        lines.append(f"#{report.id} · вопрос {report.question_id}: {escape(report.text[:80])}")
    await show(callback, "\n".join(lines), reports_list(reports))


@router.message(F.document)
async def on_import_document(message: Message, session, bot) -> None:
    document = message.document
    if document is None or not (document.file_name or "").lower().endswith(".json"):
        await message.answer("Нужен файл .json с вопросами.")
        return
    buffer = BytesIO()
    await bot.download(document, destination=buffer)
    try:
        payload = json.loads(buffer.getvalue().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        await message.answer(f"Файл не разобрался: {error}")
        return
    result = await import_payload(session, payload, source=document.file_name or "файл")
    lines = [
        f"Импорт: создано {result.created}, обновлено {result.updated}, "
        f"ошибок {len(result.errors)}."
    ]
    if result.errors:
        lines.append("")
        lines.extend(result.errors[:10])
    await message.answer("\n".join(lines), reply_markup=back_to("adm:q:menu"))
