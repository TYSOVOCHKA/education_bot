from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import OrderStatus, PointReason
from tgbot.db.models import Order, Service, User
from tgbot.repositories import audit, points, users
from tgbot.repositories import orders as orders_repo
from tgbot.services.scope import AccessDenied

MAX_NOTE = 500

# Разрешённые переходы статусов заявки.
ALLOWED_TRANSITIONS: dict[OrderStatus, tuple[OrderStatus, ...]] = {
    OrderStatus.NEW: (OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED),
    OrderStatus.IN_PROGRESS: (OrderStatus.DONE, OrderStatus.CANCELLED),
    OrderStatus.DONE: (),
    OrderStatus.CANCELLED: (),
}


class OrderError(Exception):
    pass


class NotEnoughPoints(OrderError):
    def __init__(self, balance: int, price: int) -> None:
        self.balance = balance
        self.price = price
        super().__init__(f"не хватает баллов: {balance} из {price}")


class OrderNotAvailable(OrderError):
    """Заявки нет в области видимости: чужая или уже переведена другому преподавателю."""


class OrderAlreadyProcessed(OrderError):
    """Статус успели изменить между показом и нажатием."""


class InvalidTransition(OrderError):
    pass


def _validate_note(note: str | None) -> str | None:
    if note is None:
        return None
    cleaned = note.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_NOTE:
        raise OrderError(f"пожелание длиннее {MAX_NOTE} символов")
    return cleaned


async def create_order(
    session: AsyncSession,
    *,
    student: User,
    service: Service,
    note: str | None,
    now: datetime,
) -> Order:
    """Создание заявки: списание сразу, в одной транзакции с созданием."""
    if not service.is_active:
        raise OrderError("услуга выключена")
    if service.teacher_id != student.teacher_id:
        raise OrderError("услуга другого преподавателя")
    price = service.price
    locked = await users.lock_by_id(session, student.id)
    if locked is None:
        raise AccessDenied
    balance = await points.balance(session, student.id)
    if balance < price:
        await session.rollback()
        # После rollback объекты просрочены: значения берём из локальных переменных.
        raise NotEnoughPoints(balance=balance, price=price)

    order = await orders_repo.create(
        session,
        student_id=student.id,
        service_id=service.id,
        service_title=service.title,
        price=price,
        note=_validate_note(note),
    )
    await points.add(
        session,
        user_id=student.id,
        amount=-price,
        reason=PointReason.ORDER_SPEND,
        idempotency_key=f"order:{order.id}:spend",
        order_id=order.id,
        comment=None,
    )
    await session.commit()
    return order


async def _load_in_scope(session: AsyncSession, actor: User, order_id: int) -> Order:
    order = await orders_repo.get_in_scope(session, order_id, actor)
    if order is None:
        raise OrderNotAvailable
    return order


async def change_status(
    session: AsyncSession,
    *,
    actor: User,
    order_id: int,
    to_status: OrderStatus,
    comment: str | None,
    now: datetime,
) -> Order:
    """Смена статуса с проверкой прав, возвратом баллов и записью в журнал."""
    order = await _load_in_scope(session, actor, order_id)
    current = order.status
    if to_status not in ALLOWED_TRANSITIONS[current]:
        if not ALLOWED_TRANSITIONS[current]:
            raise OrderAlreadyProcessed("заявка уже в конечном статусе")
        raise InvalidTransition(f"из {current} в {to_status} нельзя")
    if to_status is OrderStatus.CANCELLED:
        cleaned = (comment or "").strip()
        if not cleaned:
            raise OrderError("для отмены нужен комментарий")
        comment = cleaned

    changed = await orders_repo.transition(
        session,
        order_id=order.id,
        from_statuses=(current,),
        to_status=to_status,
        comment=comment,
        actor_id=actor.id,
        now=now,
    )
    if changed == 0:
        await session.rollback()
        raise OrderAlreadyProcessed

    order.status = to_status
    order.teacher_comment = comment
    order.updated_at = now
    order.updated_by = actor.id

    if to_status is OrderStatus.CANCELLED:
        await points.add(
            session,
            user_id=order.student_id,
            amount=order.price,
            reason=PointReason.ORDER_REFUND,
            idempotency_key=f"order:{order.id}:refund",
            order_id=order.id,
        )
    await audit.log(
        session,
        actor_id=actor.id,
        action=f"order.{to_status.value}",
        target_type="order",
        target_id=order.id,
        details={"from": current.value, "to": to_status.value, "comment": comment},
    )
    await session.commit()
    return order
