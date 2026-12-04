from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.types import CallbackQuery

from tgbot.db.enums import UserRole
from tgbot.filters import is_owner
from tgbot.handlers.admin.panel import show
from tgbot.keyboards.admin import back_to, teacher_card, teachers_list
from tgbot.repositories import users as users_repo
from tgbot.rules.text import escape
from tgbot.services import admin
from tgbot.services.scope import AccessDenied

router = Router(name="admin_teachers")
router.message.filter(is_owner)
router.callback_query.filter(is_owner)

ROLE_NAMES = {UserRole.OWNER: "владелец", UserRole.TEACHER: "преподаватель"}


@router.callback_query(F.data == "adm:teachers")
async def on_teachers(callback: CallbackQuery, session, db_user) -> None:
    teachers = await users_repo.list_teachers(session)
    counts = {
        teacher.id: await users_repo.count_students_of_teacher(session, teacher.id)
        for teacher in teachers
    }
    await callback.answer()
    lines = ["Преподаватели:", ""]
    for teacher in teachers:
        lines.append(
            f"• {escape(teacher.label or 'владелец')} — {ROLE_NAMES[teacher.role]}, "
            f"учеников {counts.get(teacher.id, 0)}"
        )
    await show(callback, "\n".join(lines), teachers_list(teachers, counts, db_user.id))


@router.callback_query(F.data.regexp(r"^adm:t:\d+$"))
async def on_teacher_card(callback: CallbackQuery, session, db_user) -> None:
    teacher_id = int(callback.data.split(":")[2])
    teacher = await users_repo.get_by_id(session, teacher_id)
    if teacher is None:
        await callback.answer("Не найден", show_alert=True)
        return
    students = await users_repo.count_students_of_teacher(session, teacher.id)
    await callback.answer()
    text = (
        f"{escape(teacher.label or 'владелец')}\n"
        f"Роль: {ROLE_NAMES[teacher.role]}\n"
        f"Учеников: {students}\n"
        f"Статус: {'активен' if teacher.status.value == 'active' else 'заблокирован'}"
    )
    if teacher.role is UserRole.OWNER:
        text += "\n\nВладельца заблокировать нельзя."
    await show(callback, text, teacher_card(teacher, students, db_user.id))


@router.callback_query(F.data.regexp(r"^adm:t:\d+:block$"))
async def on_teacher_block(callback: CallbackQuery, session, db_user) -> None:
    teacher_id = int(callback.data.split(":")[2])
    try:
        teacher = await admin.set_teacher_blocked(
            session, db_user, teacher_id, datetime.now(UTC)
        )
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    except ValueError as error:
        await callback.answer(str(error)[:190], show_alert=True)
        return
    await callback.answer("Заблокирован")
    await show(
        callback,
        f"{escape(teacher.label or 'Преподаватель')} заблокирован.",
        back_to("adm:teachers"),
    )
