from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import Streak


async def get_or_create_locked(session: AsyncSession, user_id: int) -> Streak:
    """Строка стрика под блокировкой: два одновременных ответа не должны её разойтись."""
    streak = await session.scalar(
        select(Streak).where(Streak.user_id == user_id).with_for_update()
    )
    if streak is not None:
        return streak
    await session.execute(
        insert(Streak)
        .values(user_id=user_id, current_days=0, max_days=0)
        .on_conflict_do_nothing(index_elements=[Streak.user_id])
    )
    streak = await session.scalar(
        select(Streak).where(Streak.user_id == user_id).with_for_update()
    )
    if streak is None:  # pragma: no cover - защита от неверной схемы
        raise RuntimeError("не удалось создать строку стрика")
    return streak


async def get(session: AsyncSession, user_id: int) -> Streak | None:
    return await session.scalar(select(Streak).where(Streak.user_id == user_id))
