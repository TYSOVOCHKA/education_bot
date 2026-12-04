from __future__ import annotations

from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from tgbot.filters import is_owner, is_staff
from tgbot.handlers.admin.panel import show
from tgbot.keyboards.admin import (
    back_to,
    invite_teacher_targets,
    invites_list,
    invites_menu,
)
from tgbot.repositories import users as users_repo
from tgbot.rules.text import escape
from tgbot.services import admin
from tgbot.services.scope import AccessDenied
from tgbot.states import InviteLabel

router = Router(name="admin_invites")
router.message.filter(is_staff)
router.callback_query.filter(is_staff)

ROLE_TITLES = {"student": "ученика", "teacher": "преподавателя"}


@router.callback_query(F.data == "adm:invites")
async def on_invites(callback: CallbackQuery, session, db_user) -> None:
    invites = await admin.list_invites(session, db_user, limit=8)
    await callback.answer()
    if not invites:
        await show(
            callback,
            "Приглашений пока нет. Создай первое — оно живёт 7 дней.",
            invites_menu(is_owner(db_user)),
        )
        return
    lines = ["Приглашения:", ""]
    for invite in invites:
        if invite.used_at is not None:
            state = f"использовано {invite.used_at:%d.%m}"
        elif invite.revoked_at is not None:
            state = "отозвано"
        elif invite.expires_at <= datetime.now(UTC):
            state = "просрочено"
        else:
            state = f"действует до {invite.expires_at:%d.%m}"
        lines.append(f"• {escape(invite.label)} — {ROLE_TITLES[invite.role.value]}, {state}")
    await show(callback, "\n".join(lines), invites_list(invites))


@router.callback_query(F.data == "adm:invite:new:student")
async def on_invite_student(callback: CallbackQuery, state: FSMContext, session, db_user) -> None:
    if is_owner(db_user):
        teachers = await users_repo.list_teachers(session)
        await callback.answer()
        await show(
            callback,
            "К какому преподавателю приглашаем ученика?",
            invite_teacher_targets(teachers),
        )
        return
    await callback.answer()
    await _ask_label(callback.message, state, role="student", teacher_id=db_user.id)


@router.callback_query(F.data.regexp(r"^adm:invite:new:student:\d+$"))
async def on_invite_teacher_choice(callback: CallbackQuery, state: FSMContext) -> None:
    teacher_id = int(callback.data.split(":")[-1])
    await callback.answer()
    await _ask_label(callback.message, state, role="student", teacher_id=teacher_id)


async def _ask_label(message: Message, state: FSMContext, *, role: str, teacher_id: int | None) -> None:
    await state.set_state(InviteLabel.waiting)
    await state.update_data(role=role, teacher_id=teacher_id)
    await message.answer(
        "Как подписать приглашение? Подпись увидит только преподаватель, "
        "например «Иван Петров, 9 класс».",
        reply_markup=back_to("adm:invites"),
    )


@router.callback_query(F.data == "adm:invite:new:teacher")
async def on_invite_teacher(callback: CallbackQuery, state: FSMContext, db_user) -> None:
    if not is_owner(db_user):
        await callback.answer("Приглашать преподавателей может владелец", show_alert=True)
        return
    await callback.answer()
    await _ask_label(callback.message, state, role="teacher", teacher_id=None)


@router.message(InviteLabel.waiting, F.text)
async def on_invite_label(message: Message, state: FSMContext, session, db_user, bot) -> None:
    data = await state.get_data()
    label = (message.text or "").strip()
    await state.clear()
    if not label:
        await message.answer("Нужна подпись одной строкой.")
        return
    role_raw = data.get("role", "student")
    teacher_id = data.get("teacher_id")
    from tgbot.db.enums import UserRole

    role = UserRole(role_raw)
    try:
        code = await admin.create_invite(
            session,
            db_user,
            role=role,
            label=label,
            teacher_id=teacher_id,
            now=datetime.now(UTC),
        )
    except AccessDenied:
        await message.answer("Нет доступа")
        return
    except ValueError as error:
        await message.answer(f"Не получилось: {error}")
        return
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start={code}"
    await message.answer(
        f"Приглашение для {ROLE_TITLES[role.value]}: «{escape(label)}».\n"
        f"Ссылка (живёт 7 дней):\n{link}"
    )


@router.callback_query(F.data.regexp(r"^adm:invite:revoke:\d+$"))
async def on_invite_revoke(callback: CallbackQuery, session, db_user) -> None:
    invite_id = int(callback.data.split(":")[-1])
    try:
        ok = await admin.revoke_invite(session, db_user, invite_id, datetime.now(UTC))
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer("Отозвано" if ok else "Уже использовано")
    invites = await admin.list_invites(session, db_user, limit=8)
    await show(callback, "Приглашение отозвано." if ok else "Код уже использован.", invites_list(invites))
