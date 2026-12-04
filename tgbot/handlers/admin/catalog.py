from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from tgbot.filters import is_staff
from tgbot.handlers.admin.panel import show
from tgbot.keyboards.admin import back_to, service_cancel, services_menu
from tgbot.repositories import catalog
from tgbot.rules.text import escape
from tgbot.services import admin
from tgbot.services.scope import AccessDenied
from tgbot.states import ServiceForm

router = Router(name="admin_services")
router.message.filter(is_staff)
router.callback_query.filter(is_staff)


@router.callback_query(F.data == "adm:services")
async def on_services(callback: CallbackQuery, session, db_user) -> None:
    services = await catalog.list_all(session, db_user.id)
    await callback.answer()
    if not services:
        await show(
            callback,
            "Услуг пока нет. Создай первую: название, описание и цена в баллах.",
            services_menu([]),
        )
        return
    lines = ["Услуги и цены:", ""]
    for service in services:
        state = "включена" if service.is_active else "выключена"
        lines.append(
            f"• {escape(service.title)} — {service.price} б., {state}\n"
            f"   {escape(service.description)}"
        )
    await show(callback, "\n".join(lines), services_menu(services))


@router.callback_query(F.data == "adm:svc:new")
async def on_new_service(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(ServiceForm.title)
    await callback.answer()
    await callback.message.answer(
        "Название услуги, например «Выбор темы занятия».",
        reply_markup=service_cancel(),
    )


@router.message(ServiceForm.title, F.text)
async def on_service_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Нужно название.")
        return
    await state.update_data(title=title)
    await state.set_state(ServiceForm.description)
    await message.answer(
        "Короткое описание: что именно получит ученик.", reply_markup=service_cancel()
    )


@router.message(ServiceForm.description, F.text)
async def on_service_description(message: Message, state: FSMContext) -> None:
    description = (message.text or "").strip()
    if not description:
        await message.answer("Нужно описание.")
        return
    await state.update_data(description=description)
    await state.set_state(ServiceForm.price)
    await message.answer(
        "Цена в баллах: целое число больше нуля. Ученик зарабатывает около 150 баллов в месяц.",
        reply_markup=service_cancel(),
    )


@router.message(ServiceForm.price, F.text)
async def on_service_price(message: Message, state: FSMContext, session, db_user) -> None:
    raw = (message.text or "").strip()
    try:
        price = int(raw)
    except ValueError:
        await message.answer("Нужно целое число, например 30.")
        return
    data = await state.get_data()
    await state.clear()
    try:
        service = await admin.create_service(
            session,
            db_user,
            teacher_id=db_user.id,
            title=str(data.get("title", "")),
            description=str(data.get("description", "")),
            price=price,
        )
    except ValueError as error:
        await message.answer(f"Не получилось: {error}")
        return
    await message.answer(
        f"Услуга «{escape(service.title)}» создана за {service.price} баллов.",
        reply_markup=back_to("adm:services"),
    )


@router.callback_query(F.data.regexp(r"^adm:svc:\d+:(on|off)$"))
async def on_toggle_service(callback: CallbackQuery, session, db_user) -> None:
    _, _, service_raw, action = callback.data.split(":")
    try:
        await admin.toggle_service(
            session, db_user, int(service_raw), is_active=action == "on"
        )
    except AccessDenied:
        await callback.answer("Нет доступа", show_alert=True)
        return
    await callback.answer("Готово")
    services = await catalog.list_all(session, db_user.id)
    await show(callback, "Список услуг обновлён.", services_menu(services))
