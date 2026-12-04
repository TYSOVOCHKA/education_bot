from __future__ import annotations

import contextlib
from datetime import UTC, datetime

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from tgbot.db.enums import OrderStatus
from tgbot.filters import is_staff
from tgbot.handlers.admin.panel import show
from tgbot.keyboards.admin import back_to, order_card, orders_list
from tgbot.rules.text import escape
from tgbot.services import admin
from tgbot.services import orders as orders_service
from tgbot.services.scope import AccessDenied
from tgbot.states import OrderComment
from tgbot.texts import ORDER_STATUS_NAMES

router = Router(name="admin_orders")
router.message.filter(is_staff)
router.callback_query.filter(is_staff)

SECTIONS = {
    "new": admin.NEW_ORDERS,
    "progress": admin.IN_PROGRESS_ORDERS,
    "done": admin.FINISHED_ORDERS,
}


@router.callback_query(F.data.regexp(r"^adm:orders:(new|progress|done):\d+$"))
async def on_orders(callback: CallbackQuery, session, db_user) -> None:
    _, _, section, page_raw = callback.data.split(":")
    statuses = SECTIONS[section]
    try:
        result = await admin.list_orders(
            session, db_user, statuses=statuses, page=int(page_raw)
        )
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer()
    title = {"new": "Новые заявки", "progress": "В работе", "done": "Завершённые"}[section]
    text = f"{title}: {result.total}"
    if not result.items:
        text += "\n\nПусто."
    await show(callback, text, orders_list(result.items, result.number, result.pages, section))


@router.callback_query(F.data.regexp(r"^adm:order:\d+$"))
async def on_order(callback: CallbackQuery, session, db_user) -> None:
    order_id = int(callback.data.split(":")[2])
    try:
        order, student = await admin.order_with_student(session, db_user, order_id)
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer()
    note = f"\nПожелание: {escape(order.student_note)}" if order.student_note else ""
    comment = (
        f"\nКомментарий: {escape(order.teacher_comment)}" if order.teacher_comment else ""
    )
    text = (
        f"Заявка №{order.id}\n"
        f"Ученик: {escape(student.label or str(student.telegram_id))}\n"
        f"Услуга: {escape(order.service_title)} · {order.price} баллов\n"
        f"Статус: {ORDER_STATUS_NAMES[order.status]}\n"
        f"Создана: {order.created_at:%d.%m.%Y %H:%M}{note}{comment}"
    )
    await show(callback, text, order_card(order))


@router.callback_query(F.data.regexp(r"^adm:order:\d+:to:(in_progress|done)$"))
async def on_order_move(callback: CallbackQuery, session, db_user, bot) -> None:
    _, _, order_raw, _, status_raw = callback.data.split(":")
    to_status = OrderStatus(status_raw)
    try:
        order = await orders_service.change_status(
            session,
            actor=db_user,
            order_id=int(order_raw),
            to_status=to_status,
            comment=None,
            now=datetime.now(UTC),
        )
    except (AccessDenied, orders_service.OrderNotAvailable):
        await callback.answer("Нет доступа", show_alert=True)
        return
    except orders_service.OrderAlreadyProcessed:
        await callback.answer("Заявку уже обработали", show_alert=True)
        return
    except orders_service.OrderError as error:
        await callback.answer(str(error)[:190], show_alert=True)
        return
    await callback.answer("Статус обновлён")
    await _notify_student(bot, session, order)
    await show(callback, f"Заявка №{order.id}: {ORDER_STATUS_NAMES[to_status]}.", order_card(order))


@router.callback_query(F.data.regexp(r"^adm:order:\d+:cancel$"))
async def on_order_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    order_id = int(callback.data.split(":")[2])
    await state.set_state(OrderComment.waiting)
    await state.update_data(order_id=order_id)
    await callback.answer()
    await callback.message.answer(
        "Отмена вернёт ученику баллы. Напиши комментарий для ученика.",
        reply_markup=back_to(f"adm:order:{order_id}"),
    )


@router.message(OrderComment.waiting, F.text)
async def on_order_cancel_comment(
    message: Message, state: FSMContext, session, db_user, bot
) -> None:
    data = await state.get_data()
    order_id = data.get("order_id")
    comment = (message.text or "").strip()
    if not order_id or not comment:
        await message.answer("Нужен комментарий одной строкой.")
        return
    await state.clear()
    try:
        order = await orders_service.change_status(
            session,
            actor=db_user,
            order_id=int(order_id),
            to_status=OrderStatus.CANCELLED,
            comment=comment,
            now=datetime.now(UTC),
        )
    except (AccessDenied, orders_service.OrderNotAvailable):
        await message.answer("Нет доступа к этой заявке.")
        return
    except orders_service.OrderAlreadyProcessed:
        await message.answer("Заявка уже обработана.")
        return
    except orders_service.OrderError as error:
        await message.answer(f"Не получилось: {error}")
        return
    await _notify_student(bot, session, order)
    await message.answer(
        f"Заявка №{order.id} отменена, баллы возвращены.",
        reply_markup=back_to("adm:orders:new:0"),
    )


async def _notify_student(bot, session, order) -> None:
    from aiogram.exceptions import TelegramAPIError

    from tgbot.repositories import users as users_repo
    from tgbot.texts import order_status_changed

    student = await users_repo.get_by_id(session, order.student_id)
    if student is None:
        return
    with contextlib.suppress(TelegramAPIError):
        await bot.send_message(student.telegram_id, order_status_changed(order))
