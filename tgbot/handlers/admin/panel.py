from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from tgbot import texts
from tgbot.db.enums import ReportStatus, UserStatus
from tgbot.db.models import QuestionReport
from tgbot.filters import is_owner, is_staff
from tgbot.keyboards.admin import (
    admin_main,
    back_to,
    report_card,
    student_card,
    students_list,
    transfer_targets,
)
from tgbot.repositories import audit
from tgbot.repositories import users as users_repo
from tgbot.rules.text import escape
from tgbot.services import admin
from tgbot.services.scope import AccessDenied
from tgbot.states import ManualPoints, StudentSearch

router = Router(name="admin_panel")
router.message.filter(is_staff)
router.callback_query.filter(is_staff)


async def show(callback: CallbackQuery, text: str, keyboard) -> None:
    """Обновляет сообщение панели, чтобы не плодить копии в чате."""
    try:
        await callback.message.edit_text(
            text, reply_markup=keyboard, disable_web_page_preview=True
        )
    except TelegramBadRequest:
        await callback.message.answer(text, reply_markup=keyboard)


@router.message(Command("admin"))
@router.message(F.text == "Админка")
async def on_admin(message: Message, db_user) -> None:
    await message.answer(
        "Админка. Разделы ниже.",
        reply_markup=admin_main(is_owner(db_user)),
    )


@router.callback_query(F.data == "adm:menu")
async def on_menu(callback: CallbackQuery, db_user) -> None:
    await callback.answer()
    await show(callback, "Админка. Разделы ниже.", admin_main(is_owner(db_user)))


@router.callback_query(F.data == "adm:noop")
async def on_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(F.data.regexp(r"^adm:students:\d+$"))
async def on_students(callback: CallbackQuery, session, db_user) -> None:
    page = int(callback.data.split(":")[2])
    try:
        result = await admin.list_students(session, db_user, page=page)
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer()
    header = f"Ученики: {result.total}"
    if not result.items:
        header += "\n\nПока никого нет. Создай приглашение в разделе «Приглашения»."
    await show(callback, header, students_list(result.items, result.number, result.pages))


@router.callback_query(F.data == "adm:search")
async def on_search(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(StudentSearch.waiting)
    await callback.answer()
    await callback.message.answer(
        "Введи часть подписи ученика.", reply_markup=back_to("adm:students:0")
    )


@router.message(StudentSearch.waiting, F.text)
async def on_search_text(message: Message, state: FSMContext, session, db_user) -> None:
    query = (message.text or "").strip()
    await state.clear()
    try:
        result = await admin.list_students(session, db_user, search=query, page=0)
    except AccessDenied:
        await message.answer("Нет доступа")
        return
    if not result.items:
        await message.answer(
            f"По «{escape(query)}» никого не нашлось.", reply_markup=back_to("adm:students:0")
        )
        return
    await message.answer(
        f"Найдено: {result.total}",
        reply_markup=students_list(result.items, result.number, result.pages),
    )


@router.callback_query(F.data.regexp(r"^adm:st:\d+$"))
async def on_student_card(callback: CallbackQuery, session, db_user) -> None:
    student_id = int(callback.data.split(":")[2])
    try:
        student, profile = await admin.student_card(session, db_user, student_id)
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer()
    await show(
        callback,
        texts.student_card_text(student, profile),
        student_card(student, is_owner=is_owner(db_user)),
    )


@router.callback_query(F.data.regexp(r"^adm:st:\d+:toggle$"))
async def on_toggle_block(callback: CallbackQuery, session, db_user) -> None:
    student_id = int(callback.data.split(":")[2])
    student = await users_repo.get_by_id(session, student_id)
    if student is None:
        await callback.answer("Ученик не найден", show_alert=True)
        return
    was_blocked = student.status is UserStatus.BLOCKED
    try:
        student = await admin.set_blocked(
            session, db_user, student_id, not was_blocked, datetime.now(UTC)
        )
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer("Заблокирован" if not was_blocked else "Разблокирован")
    await show(
        callback,
        f"Ученик {escape(student.label or str(student.telegram_id))}: "
        f"{'заблокирован' if not was_blocked else 'активен'}.",
        back_to("adm:students:0"),
    )


@router.callback_query(F.data.regexp(r"^adm:st:\d+:points$"))
async def on_points_start(callback: CallbackQuery, state: FSMContext) -> None:
    student_id = int(callback.data.split(":")[2])
    await state.set_state(ManualPoints.amount)
    await state.update_data(student_id=student_id)
    await callback.answer()
    await callback.message.answer(
        "Сколько баллов начислить? Можно минус, например −5 для списания.",
        reply_markup=back_to(f"adm:st:{student_id}"),
    )


@router.message(ManualPoints.amount, F.text)
async def on_points_amount(message: Message, state: FSMContext, db_user) -> None:
    raw = (message.text or "").replace("−", "-").replace("+", "").strip()
    try:
        amount = int(raw)
    except ValueError:
        await message.answer("Нужно целое число, например 10 или -5.")
        return
    if amount == 0:
        await message.answer("Ноль не подходит: сумма не может быть нулевой.")
        return
    data = await state.get_data()
    await state.set_state(ManualPoints.comment)
    await state.update_data(student_id=data.get("student_id"), amount=amount)
    await message.answer("Теперь комментарий: за что начисление.")


@router.message(ManualPoints.comment, F.text)
async def on_points_comment(message: Message, state: FSMContext, session, db_user) -> None:
    data = await state.get_data()
    await state.clear()
    student_id = data.get("student_id")
    amount = data.get("amount")
    comment = (message.text or "").strip()
    if not student_id or not amount:
        await message.answer("Не получилось: данные формы потерялись.")
        return
    try:
        balance = await admin.manual_points(
            session,
            db_user,
            student_id=int(student_id),
            amount=int(amount),
            comment=comment,
            now=datetime.now(UTC),
        )
    except AccessDenied:
        await message.answer("Нет доступа")
        return
    except ValueError as error:
        await message.answer(f"Не получилось: {error}")
        return
    await message.answer(
        f"Готово. Баланс ученика: {balance}.",
        reply_markup=back_to(f"adm:st:{student_id}"),
    )


@router.callback_query(F.data.regexp(r"^adm:st:\d+:transfer$"))
async def on_transfer(callback: CallbackQuery, session, db_user) -> None:
    student_id = int(callback.data.split(":")[2])
    try:
        teachers = await admin.list_teachers_for_transfer(session, db_user)
    except AccessDenied:
        await callback.answer("Только владелец", show_alert=True)
        return
    await callback.answer()
    await show(
        callback,
        "К кому перевести ученика? Открытые заявки будут отменены с возвратом баллов.",
        transfer_targets(student_id, teachers),
    )


@router.callback_query(F.data.regexp(r"^adm:st:\d+:move:\d+$"))
async def on_transfer_do(callback: CallbackQuery, session, db_user) -> None:
    _, _, student_raw, _, teacher_raw = callback.data.split(":")
    try:
        cancelled = await admin.transfer_student(
            session,
            db_user,
            student_id=int(student_raw),
            new_teacher_id=int(teacher_raw),
            now=datetime.now(UTC),
        )
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer("Переведён")
    await show(
        callback,
        f"Ученик переведён. Отменено заявок: {cancelled}, баллы возвращены.",
        back_to("adm:students:0"),
    )


@router.callback_query(F.data == "adm:audit")
async def on_audit(callback: CallbackQuery, session, db_user) -> None:
    if not is_owner(db_user):
        await callback.answer("Журнал видит владелец", show_alert=True)
        return
    entries = await audit.recent(session, limit=10)
    await callback.answer()
    if not entries:
        text = "Журнал пуст."
    else:
        lines = ["Последние действия:", ""]
        for entry in entries:
            lines.append(
                f"{entry.created_at:%d.%m %H:%M} · {escape(entry.action)} · "
                f"actor {entry.actor_id}"
            )
        text = "\n".join(lines)
    await show(callback, text, back_to("adm:menu"))


@router.callback_query(F.data.regexp(r"^adm:q:report:\d+$"))
async def on_report_card(callback: CallbackQuery, session, db_user) -> None:
    report_id = int(callback.data.split(":")[3])
    report = await session.get(QuestionReport, report_id)
    if report is None:
        await callback.answer("Отчёт не найден", show_alert=True)
        return
    await callback.answer()
    await show(
        callback,
        f"Отчёт #{report.id} о вопросе {report.question_id}:\n"
        f"{escape(report.text)}\nСтатус: {report.status.value}",
        report_card(report),
    )


@router.callback_query(F.data.regexp(r"^adm:q:report:\d+:(fixed|rejected)$"))
async def on_report_resolve(callback: CallbackQuery, session, db_user) -> None:
    _, _, _, report_raw, status_raw = callback.data.split(":")
    status = ReportStatus(status_raw)
    try:
        await admin.resolve_report(
            session, db_user, int(report_raw), status, datetime.now(UTC)
        )
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer("Отмечено")
    await show(callback, "Готово.", back_to("adm:q:reports"))
