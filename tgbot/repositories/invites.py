from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import UserRole
from tgbot.db.models import Invite


async def create(
    session: AsyncSession,
    *,
    code: str,
    role: UserRole,
    label: str,
    teacher_id: int | None,
    created_by: int,
    expires_at: datetime,
) -> Invite:
    invite = Invite(
        code=code,
        role=role,
        label=label,
        teacher_id=teacher_id,
        created_by=created_by,
        expires_at=expires_at,
    )
    session.add(invite)
    await session.flush()
    return invite


async def get_by_code(session: AsyncSession, code: str) -> Invite | None:
    return await session.scalar(select(Invite).where(Invite.code == code))


async def activate(
    session: AsyncSession, *, code: str, user_id: int, now: datetime
) -> Invite | None:
    """Один UPDATE закрывает гонку: код нельзя использовать дважды."""
    result = await session.execute(
        update(Invite)
        .where(
            Invite.code == code,
            Invite.used_at.is_(None),
            Invite.revoked_at.is_(None),
            Invite.expires_at > now,
        )
        .values(used_by=user_id, used_at=now)
        .returning(Invite.id)
    )
    invite_id = result.scalar_one_or_none()
    if invite_id is None:
        return None
    return await session.get(Invite, invite_id)


async def list_for(
    session: AsyncSession, *, created_by: int | None, limit: int = 10
) -> list[Invite]:
    stmt = select(Invite).order_by(Invite.id.desc()).limit(limit)
    if created_by is not None:
        stmt = stmt.where(Invite.created_by == created_by)
    return list(await session.scalars(stmt))


async def revoke(session: AsyncSession, invite: Invite, now: datetime) -> bool:
    result = await session.execute(
        update(Invite)
        .where(Invite.id == invite.id, Invite.used_at.is_(None), Invite.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    return bool(result.rowcount)


async def is_valid(session: AsyncSession, invite: Invite, now: datetime) -> bool:
    return (
        invite.used_at is None
        and invite.revoked_at is None
        and invite.expires_at > now
    )
