from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import Language
from tgbot.db.models import LanguageLevel


async def get(
    session: AsyncSession, user_id: int, language: Language
) -> LanguageLevel | None:
    return await session.get(LanguageLevel, (user_id, language))


async def get_or_create(
    session: AsyncSession, user_id: int, language: Language
) -> LanguageLevel:
    row = await get(session, user_id, language)
    if row is None:
        row = LanguageLevel(user_id=user_id, language=language)
        session.add(row)
        await session.flush()
    return row


async def set_level(
    session: AsyncSession,
    row: LanguageLevel,
    level: int,
    changed_at: datetime,
    *,
    is_placement: bool = False,
) -> None:
    row.level = level
    row.level_changed_at = changed_at
    if is_placement:
        row.last_placement_at = changed_at
    await session.flush()
