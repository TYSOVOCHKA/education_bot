from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.models import AdminAuditLog


async def log(
    session: AsyncSession,
    *,
    actor_id: int,
    action: str,
    target_type: str | None = None,
    target_id: int | None = None,
    details: dict[str, Any] | None = None,
) -> AdminAuditLog:
    entry = AdminAuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )
    session.add(entry)
    await session.flush()
    return entry


async def recent(session: AsyncSession, limit: int = 10) -> list[AdminAuditLog]:
    rows = await session.scalars(
        select(AdminAuditLog).order_by(AdminAuditLog.id.desc()).limit(limit)
    )
    return list(rows)
