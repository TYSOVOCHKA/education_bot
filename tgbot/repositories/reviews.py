from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import ReviewStatus
from tgbot.db.models import ReviewItem


async def get(
    session: AsyncSession, user_id: int, question_id: int
) -> ReviewItem | None:
    return await session.get(ReviewItem, (user_id, question_id))


async def due(
    session: AsyncSession,
    *,
    user_id: int,
    now: datetime,
    min_stage: int = 0,
    max_stage: int = 4,
) -> list[ReviewItem]:
    rows = await session.scalars(
        select(ReviewItem)
        .where(
            ReviewItem.user_id == user_id,
            ReviewItem.status == ReviewStatus.ACTIVE,
            ReviewItem.due_at <= now,
            ReviewItem.stage >= min_stage,
            ReviewItem.stage <= max_stage,
        )
        .order_by(ReviewItem.due_at.asc())
    )
    return list(rows)


async def has_due(session: AsyncSession, *, user_id: int, now: datetime) -> bool:
    found = await session.scalar(
        select(ReviewItem.question_id)
        .where(
            ReviewItem.user_id == user_id,
            ReviewItem.status == ReviewStatus.ACTIVE,
            ReviewItem.due_at <= now,
        )
        .limit(1)
    )
    return found is not None


async def save(
    session: AsyncSession,
    *,
    user_id: int,
    question_id: int,
    stage: int,
    due_at: datetime,
    is_done: bool,
) -> ReviewItem:
    item = await get(session, user_id, question_id)
    status = ReviewStatus.DONE if is_done else ReviewStatus.ACTIVE
    if item is None:
        item = ReviewItem(
            user_id=user_id,
            question_id=question_id,
            stage=stage,
            due_at=due_at,
            status=status,
        )
        session.add(item)
    else:
        item.stage = stage
        item.due_at = due_at
        item.status = status
    await session.flush()
    return item


async def postpone(
    session: AsyncSession, *, user_id: int, now: datetime, new_due_at: datetime
) -> int:
    """Переносит просроченные повторения на следующий день, когда лимит исчерпан."""
    from sqlalchemy import update

    result = await session.execute(
        update(ReviewItem)
        .where(
            ReviewItem.user_id == user_id,
            ReviewItem.status == ReviewStatus.ACTIVE,
            ReviewItem.due_at <= now,
        )
        .values(due_at=new_due_at)
    )
    return int(result.rowcount or 0)


async def active_count(session: AsyncSession, user_id: int) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(ReviewItem)
            .where(
                ReviewItem.user_id == user_id,
                ReviewItem.status == ReviewStatus.ACTIVE,
            )
        )
        or 0
    )
