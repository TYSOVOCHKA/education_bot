from __future__ import annotations

import contextlib
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from tgbot import texts
from tgbot.filters import is_student
from tgbot.keyboards.inline import services_keyboard, skip_note_keyboard
from tgbot.keyboards.reply import BTN_SERVICES, main_menu
from tgbot.repositories import catalog, points, users
from tgbot.rules.text import escape
from tgbot.services import orders as orders_service
from tgbot.states import OrderNote

router = Router(name="student_orders")
router.message.filter(is_student)
router.callback_query.filter(is_student)

MAX_NOTE = 500
NOTE_TOO_LONG = f"Пожелание длиннее {MAX_NOTE} символов. Сократи и пришли снова."


async def _service_items(session, student) -> list[tuple[int, str, int]]:
    if student.teacher_id is None:
        return []
    services = await catalog.list_active(session, student.teacher_id)
    return [(service.id, service.title, service.price) for service in services]


@router.message(F.text == BTN_SERVICES)
async def on_services(message: Message, session, db_user) -> None:
    items = await _service_items(session, db_user)
    balance = await points.balance(session, db_user.id)
    if not items:
        await message.answer(texts.services_text([], balance))
        return
    await message.answer(
        texts.services_text(items, balance), reply_markup=services_keyboard(items)
    )


@router.callback_query(F.data.startswith("svc:"))
async def on_service_chosen(
    callback: CallbackQuery, state: FSMContext, session, db_user
) -> None:
    try:
        service_id = int(callback.data.split(":", 1)[1])
    except ValueError:
        await callback.answer("Кнопка устарела", show_alert=True)
        return
    service = await catalog.get(session, service_id)
    if service is None or not service.is_active:
        await callback.answer("Услуга недоступна", show_alert=True)
        return
    if service.teacher_id != db_user.teacher_id:
        await callback.answer("Услуга другого преподавателя", show_alert=True)
        return

    balance = await points.balance(session, db_user.id)
    if balance < service.price:
        await callback.answer(
            f"Не хватает баллов: {balance} из {service.price}", show_alert=True
        )
        return

    await state.set_state(OrderNote.waiting)
    await state.update_data(service_id=service.id)
    await callback.answer()
    await callback.message.answer(
        f"<b>{escape(service.title)}</b> — {service.price} баллов.\n\n"
        f"Напиши пожелание одним сообщением (до {MAX_NOTE} символов) "
        "или нажми «Без пожеланий».",
        reply_markup=skip_note_keyboard(),
    )


@router.message(OrderNote.waiting, F.text)
async def on_note_text(message: Message, state: FSMContext, session, db_user, bot: Bot) -> None:
    text = (message.text or "").strip()
    if len(text) > MAX_NOTE:
        await message.answer(NOTE_TOO_LONG, reply_markup=skip_note_keyboard())
        return
    data = await state.get_data()
    await state.clear()
    await _create_order(message, session, db_user, bot, data.get("service_id"), text or None)


@router.callback_query(F.data == "order_note:skip")
async def on_note_skip(
    callback: CallbackQuery, state: FSMContext, session, db_user, bot: Bot
) -> None:
    data = await state.get_data()
    await state.clear()
    await callback.answer()
    await _create_order(
        callback.message, session, db_user, bot, data.get("service_id"), None
    )


async def _create_order(
    message: Message, session, student, bot: Bot, service_id: int | None, note: str | None
) -> None:
    if service_id is None:
        await message.answer("Заявка не создана: услуга не найдена.")
        return
    service = await catalog.get(session, int(service_id))
    if service is None:
        await message.answer("Услуга больше недоступна.")
        return
    try:
        order = await orders_service.create_order(
            session, student=student, service=service, note=note, now=datetime.now(UTC)
        )
    except orders_service.NotEnoughPoints as error:
        await message.answer(
            f"Не хватает баллов: у тебя {error.balance}, нужно {error.price}."
        )
        return
    except orders_service.OrderError as error:
        await message.answer(f"Не получилось: {error}")
        return
    balance = await points.balance(session, student.id)
    await message.answer(
        texts.order_created(order, balance), reply_markup=main_menu(student.role)
    )
    await _notify_teacher(bot, session, student, order)


async def _notify_teacher(bot: Bot, session, student, order) -> None:
    if student.teacher_id is None:
        return
    teacher = await users.get_by_id(session, student.teacher_id)
    if teacher is None:
        return
    with contextlib.suppress(TelegramAPIError):
        await bot.send_message(
            teacher.telegram_id,
            f"Новая заявка №{order.id} от {escape(student.label or 'ученика')}.\n"
            f"Услуга: {escape(order.service_title)} · {order.price} баллов.",
        )
