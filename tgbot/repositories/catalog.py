from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Service


async def get(session: AsyncSession, service_id: int) -> Service | None:
    return await session.get(Service, service_id)


async def list_active(session: AsyncSession, teacher_id: int) -> list[Service]:
    rows = await session.scalars(
        select(Service)
        .where(Service.teacher_id == teacher_id, Service.is_active.is_(True))
        .order_by(Service.price, Service.id)
    )
    return list(rows)


async def list_all(session: AsyncSession, teacher_id: int) -> list[Service]:
    rows = await session.scalars(
        select(Service).where(Service.teacher_id == teacher_id).order_by(Service.id)
    )
    return list(rows)


async def create(
    session: AsyncSession,
    *,
    teacher_id: int,
    title: str,
    description: str,
    price: int,
) -> Service:
    service = Service(
        teacher_id=teacher_id, title=title, description=description, price=price
    )
    session.add(service)
    await session.flush()
    return service


async def set_active(session: AsyncSession, service: Service, is_active: bool) -> None:
    service.is_active = is_active
    await session.flush()
