from __future__ import annotations

from datetime import datetime

from sqlalchemy import false, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import OrderStatus
from tgbot.db.models import Order, User

OPEN_STATUSES = (OrderStatus.NEW, OrderStatus.IN_PROGRESS)


def _scope(stmt, viewer: User):
    """Одна функция области видимости: owner — всё, teacher — только свои ученики."""
    if viewer.role == "owner":
        return stmt
    if viewer.role == "teacher":
        return stmt.join(User, User.id == Order.student_id).where(
            User.teacher_id == viewer.id
        )
    return stmt.where(false())


async def create(
    session: AsyncSession,
    *,
    student_id: int,
    service_id: int,
    service_title: str,
    price: int,
    note: str | None,
) -> Order:
    order = Order(
        student_id=student_id,
        service_id=service_id,
        service_title=service_title,
        price=price,
        student_note=note,
        status=OrderStatus.NEW,
    )
    session.add(order)
    await session.flush()
    return order


async def get(session: AsyncSession, order_id: int) -> Order | None:
    return await session.get(Order, order_id)


async def get_in_scope(session: AsyncSession, order_id: int, viewer: User) -> Order | None:
    stmt = _scope(select(Order).where(Order.id == order_id), viewer)
    return await session.scalar(stmt)


async def list_in_scope(
    session: AsyncSession,
    viewer: User,
    *,
    statuses: tuple[OrderStatus, ...],
    offset: int = 0,
    limit: int = 5,
) -> list[Order]:
    stmt = _scope(
        select(Order).where(Order.status.in_(statuses)), viewer
    ).order_by(Order.created_at.desc())
    stmt = stmt.offset(offset).limit(limit)
    return list(await session.scalars(stmt))


async def count_in_scope(
    session: AsyncSession, viewer: User, *, statuses: tuple[OrderStatus, ...]
) -> int:
    stmt = select(func.count()).select_from(Order).where(Order.status.in_(statuses))
    if viewer.role == "owner":
        pass
    elif viewer.role == "teacher":
        stmt = stmt.join(User, User.id == Order.student_id).where(
            User.teacher_id == viewer.id
        )
    else:
        return 0
    return int(await session.scalar(stmt) or 0)


async def open_for_student(session: AsyncSession, student_id: int) -> list[Order]:
    rows = await session.scalars(
        select(Order)
        .where(Order.student_id == student_id, Order.status.in_(OPEN_STATUSES))
        .order_by(Order.created_at.desc())
    )
    return list(rows)


async def by_student(session: AsyncSession, student_id: int, limit: int = 10) -> list[Order]:
    rows = await session.scalars(
        select(Order)
        .where(Order.student_id == student_id)
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    return list(rows)


async def transition(
    session: AsyncSession,
    *,
    order_id: int,
    from_statuses: tuple[OrderStatus, ...],
    to_status: OrderStatus,
    comment: str | None,
    actor_id: int,
    now: datetime,
) -> int:
    result = await session.execute(
        update(Order)
        .where(Order.id == order_id, Order.status.in_(from_statuses))
        .values(
            status=to_status,
            teacher_comment=comment,
            updated_at=now,
            updated_by=actor_id,
        )
    )
    return int(result.rowcount or 0)
