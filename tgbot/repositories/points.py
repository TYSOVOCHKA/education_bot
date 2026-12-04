from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import PointReason
from tgbot.db.models import PointTransaction


async def balance(session: AsyncSession, user_id: int) -> int:
    value = await session.scalar(
        select(func.coalesce(func.sum(PointTransaction.amount), 0)).where(
            PointTransaction.user_id == user_id
        )
    )
    return int(value or 0)


async def add(
    session: AsyncSession,
    *,
    user_id: int,
    amount: int,
    reason: PointReason,
    idempotency_key: str,
    attempt_id: int | None = None,
    order_id: int | None = None,
    created_by: int | None = None,
    comment: str | None = None,
) -> bool:
    """Пишет операцию журнала. Повторный вызов с тем же ключом ничего не делает."""
    stmt = (
        insert(PointTransaction)
        .values(
            user_id=user_id,
            amount=amount,
            reason=reason,
            idempotency_key=idempotency_key,
            attempt_id=attempt_id,
            order_id=order_id,
            created_by=created_by,
            comment=comment,
        )
        .on_conflict_do_nothing(index_elements=[PointTransaction.idempotency_key])
        .returning(PointTransaction.id)
    )
    inserted = await session.scalar(stmt)
    return inserted is not None
