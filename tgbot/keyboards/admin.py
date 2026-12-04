from __future__ import annotations

from collections.abc import Sequence

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from tgbot.db.enums import OrderStatus
from tgbot.db.models import Invite, Order, Service, User

BACK_MAIN = "adm:menu"


def _row(*buttons: InlineKeyboardButton) -> list[InlineKeyboardButton]:
    return list(buttons)


def _nav(page: int, pages: int, prefix: str) -> list[InlineKeyboardButton]:
    return [
        InlineKeyboardButton(text="◀", callback_data=f"{prefix}:{max(0, page - 1)}"),
        InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data="adm:noop"),
        InlineKeyboardButton(
            text="▶", callback_data=f"{prefix}:{min(pages - 1, page + 1)}"
        ),
    ]


def admin_main(is_owner: bool) -> InlineKeyboardMarkup:
    rows = [
        _row(
            InlineKeyboardButton(text="Ученики", callback_data="adm:students:0"),
            InlineKeyboardButton(text="Заявки", callback_data="adm:orders:new:0"),
        ),
        _row(
            InlineKeyboardButton(text="Приглашения", callback_data="adm:invites"),
            InlineKeyboardButton(text="Услуги", callback_data="adm:services"),
        ),
    ]
    if is_owner:
        rows.append(
            _row(
                InlineKeyboardButton(text="Вопросы", callback_data="adm:q:menu"),
                InlineKeyboardButton(text="Преподаватели", callback_data="adm:teachers"),
            )
        )
        rows.append(_row(InlineKeyboardButton(text="Журнал", callback_data="adm:audit")))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def students_list(
    students: Sequence[User], page: int, pages: int
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"{student.label or 'без подписи'}",
                callback_data=f"adm:st:{student.id}",
            )
        ]
        for student in students
    ]
    if pages > 1:
        rows.append(_nav(page, pages, "adm:students"))
    rows.append(
        _row(
            InlineKeyboardButton(text="Поиск", callback_data="adm:search"),
            InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN),
        )
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def student_card(student: User, *, is_owner: bool) -> InlineKeyboardMarkup:
    blocked = student.status == "blocked"
    rows = [
        _row(
            InlineKeyboardButton(
                text="Разблокировать" if blocked else "Заблокировать",
                callback_data=f"adm:st:{student.id}:toggle",
            )
        ),
        _row(
            InlineKeyboardButton(
                text="Баллы вручную", callback_data=f"adm:st:{student.id}:points"
            )
        ),
    ]
    if is_owner:
        rows.append(
            _row(
                InlineKeyboardButton(
                    text="Перевести к другому", callback_data=f"adm:st:{student.id}:transfer"
                )
            )
        )
    rows.append(_row(InlineKeyboardButton(text="Назад", callback_data="adm:students:0")))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def transfer_targets(student_id: int, teachers: Sequence[User]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=teacher.label or f"ID {teacher.id}",
                callback_data=f"adm:st:{student_id}:move:{teacher.id}",
            )
        ]
        for teacher in teachers
    ]
    rows.append(
        _row(InlineKeyboardButton(text="Назад", callback_data=f"adm:st:{student_id}"))
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def invite_teacher_targets(teachers: Sequence[User]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=teacher.label or f"ID {teacher.id}",
                callback_data=f"adm:invite:new:student:{teacher.id}",
            )
        ]
        for teacher in teachers
    ]
    rows.append(_row(InlineKeyboardButton(text="Назад", callback_data="adm:invites")))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def orders_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            _row(
                InlineKeyboardButton(text="Новые", callback_data="adm:orders:new:0"),
                InlineKeyboardButton(text="В работе", callback_data="adm:orders:progress:0"),
                InlineKeyboardButton(text="Завершённые", callback_data="adm:orders:done:0"),
            ),
            _row(InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN)),
        ]
    )


def orders_list(
    orders: Sequence[Order], page: int, pages: int, section: str
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"№{order.id} · {order.service_title} ({(order.price)} б.)",
                callback_data=f"adm:order:{order.id}",
            )
        ]
        for order in orders
    ]
    if pages > 1:
        rows.append(_nav(page, pages, f"adm:orders:{section}"))
    rows.append(
        _row(
            InlineKeyboardButton(text="Разделы", callback_data="adm:orders:new:0"),
            InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN),
        )
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def order_card(order: Order) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if order.status is OrderStatus.NEW:
        rows.append(
            _row(
                InlineKeyboardButton(
                    text="В работу", callback_data=f"adm:order:{order.id}:to:in_progress"
                ),
                InlineKeyboardButton(
                    text="Отменить", callback_data=f"adm:order:{order.id}:cancel"
                ),
            )
        )
    elif order.status is OrderStatus.IN_PROGRESS:
        rows.append(
            _row(
                InlineKeyboardButton(
                    text="Выполнена", callback_data=f"adm:order:{order.id}:to:done"
                ),
                InlineKeyboardButton(
                    text="Отменить", callback_data=f"adm:order:{order.id}:cancel"
                ),
            )
        )
    section = (
        "new"
        if order.status is OrderStatus.NEW
        else "progress"
        if order.status is OrderStatus.IN_PROGRESS
        else "done"
    )
    rows.append(
        _row(InlineKeyboardButton(text="Назад", callback_data=f"adm:orders:{section}:0"))
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def invites_menu(is_owner: bool) -> InlineKeyboardMarkup:
    rows = [
        _row(
            InlineKeyboardButton(
                text="Новый ученик", callback_data="adm:invite:new:student"
            )
        )
    ]
    if is_owner:
        rows.append(
            _row(
                InlineKeyboardButton(
                    text="Новый преподаватель", callback_data="adm:invite:new:teacher"
                )
            )
        )
    rows.append(
        _row(
            InlineKeyboardButton(text="Список", callback_data="adm:invites"),
            InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN),
        )
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def invites_list(invites: Sequence[Invite]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"Отозвать {invite.code[:8]}… ({invite.label})",
                callback_data=f"adm:invite:revoke:{invite.id}",
            )
        ]
        for invite in invites
        if invite.used_at is None and invite.revoked_at is None
    ]
    rows.append(
        _row(
            InlineKeyboardButton(text="Создать", callback_data="adm:invite:new:student"),
            InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN),
        )
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def services_menu(services: Sequence[Service]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=("Выключить" if service.is_active else "Включить")
                + f" · {service.title} ({(service.price)} б.)",
                callback_data=(
                    f"adm:svc:{service.id}:" + ("off" if service.is_active else "on")
                ),
            )
        ]
        for service in services
    ]
    rows.append(
        _row(
            InlineKeyboardButton(text="Новая услуга", callback_data="adm:svc:new"),
            InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN),
        )
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def service_cancel() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            _row(InlineKeyboardButton(text="Отменить", callback_data="adm:services"))
        ]
    )


def questions_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            _row(
                InlineKeyboardButton(text="Импорт файла", callback_data="adm:q:import"),
                InlineKeyboardButton(text="Отключить вопрос", callback_data="adm:q:off"),
            ),
            _row(
                InlineKeyboardButton(text="Отчёты об ошибках", callback_data="adm:q:reports"),
                InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN),
            ),
        ]
    )


def reports_list(reports) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"#{report.id} · вопрос {report.question_id}",
                callback_data=f"adm:q:report:{report.id}",
            )
        ]
        for report in reports
    ]
    rows.append(
        _row(InlineKeyboardButton(text="Назад", callback_data="adm:q:menu"))
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def report_card(report) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            _row(
                InlineKeyboardButton(
                    text="Исправлено",
                    callback_data=f"adm:q:report:{report.id}:fixed",
                ),
                InlineKeyboardButton(
                    text="Отклонить",
                    callback_data=f"adm:q:report:{report.id}:rejected",
                ),
            ),
            _row(InlineKeyboardButton(text="Назад", callback_data="adm:q:reports")),
        ]
    )


def teachers_list(
    teachers: Sequence[User], counts: dict[int, int], viewer_id: int
) -> InlineKeyboardMarkup:
    rows = []
    for teacher in teachers:
        suffix = f" ({counts.get(teacher.id, 0)} уч.)"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{teacher.label or 'владелец'}{suffix}",
                    callback_data=f"adm:t:{teacher.id}",
                )
            ]
        )
    rows.append(
        _row(
            InlineKeyboardButton(text="Пригласить", callback_data="adm:invite:new:teacher"),
        )
    )
    rows.append(_row(InlineKeyboardButton(text="Назад", callback_data=BACK_MAIN)))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def teacher_card(teacher: User, students: int, viewer_id: int) -> InlineKeyboardMarkup:
    rows = []
    if teacher.role == "teacher" and students == 0:
        rows.append(
            _row(
                InlineKeyboardButton(
                    text="Заблокировать", callback_data=f"adm:t:{teacher.id}:block"
                )
            )
        )
    rows.append(
        _row(InlineKeyboardButton(text="Назад", callback_data="adm:teachers"))
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def back_to(where: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Назад", callback_data=where)]]
    )
