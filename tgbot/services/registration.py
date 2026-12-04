from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, auto

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import UserRole, UserStatus
from tgbot.db.models import User
from tgbot.repositories import invites as invites_repo
from tgbot.repositories import users as users_repo

ACCESS_DENIED = "Бот доступен по приглашению"
INVITE_TTL = timedelta(days=7)

log = logging.getLogger(__name__)


class StartKind(Enum):
    NEW_USER = auto()
    EXISTING = auto()
    DENIED = auto()
    BLOCKED = auto()


@dataclass(frozen=True, slots=True)
class StartOutcome:
    kind: StartKind
    user: User | None = None


async def bootstrap_owner(session: AsyncSession, owner_id: int) -> User:
    current = await users_repo.get_owner(session)
    previous_id = current.telegram_id if current is not None else None
    owner = await users_repo.ensure_owner(session, owner_id)
    await session.commit()
    if previous_id is not None and previous_id != owner.telegram_id:
        log.warning("владелец в базе обновлён: %s -> %s", previous_id, owner.telegram_id)
    return owner


async def resolve_start(
    session: AsyncSession,
    *,
    telegram_id: int,
    code: str | None,
    now: datetime,
) -> StartOutcome:
    """Старт по ссылке или без неё. Возвращает решение по таблице из SPEC.

    - активный пользователь открыл любую ссылку: меню, код не активируется;
    - заблокированный: отказ, код не тратится;
    - новый человек с действующим кодом: создаётся пользователь;
    - новый человек с использованным, просроченным или отозванным кодом: отказ.
    """
    existing = await users_repo.get_by_telegram_id(session, telegram_id)
    if existing is not None:
        if existing.status is UserStatus.BLOCKED:
            return StartOutcome(kind=StartKind.BLOCKED)
        return StartOutcome(kind=StartKind.EXISTING, user=existing)

    if not code:
        return StartOutcome(kind=StartKind.DENIED)

    invite = await invites_repo.get_by_code(session, code)
    if invite is None or not await invites_repo.is_valid(session, invite, now):
        return StartOutcome(kind=StartKind.DENIED)

    user = await users_repo.create(
        session,
        telegram_id=telegram_id,
        role=invite.role,
        label=invite.label,
        teacher_id=invite.teacher_id,
    )
    activated = await invites_repo.activate(session, code=code, user_id=user.id, now=now)
    if activated is None:
        # Код успели использовать между чтением и записью: пользователя не создаём.
        await session.rollback()
        return StartOutcome(kind=StartKind.DENIED)

    await session.commit()
    return StartOutcome(kind=StartKind.NEW_USER, user=user)


async def create_invite(
    session: AsyncSession,
    *,
    role: UserRole,
    label: str,
    teacher_id: int | None,
    created_by: int,
    now: datetime,
    ttl: timedelta = INVITE_TTL,
) -> str | None:
    """Создаёт код приглашения. Для ученика нужен teacher_id, для owner — нельзя."""
    if role is UserRole.OWNER:
        raise ValueError("владельца пригласить нельзя")
    if role is UserRole.STUDENT and teacher_id is None:
        raise ValueError("ученику нужен преподаватель")
    code = secrets.token_urlsafe(24)
    await invites_repo.create(
        session,
        code=code,
        role=role,
        label=label,
        teacher_id=teacher_id,
        created_by=created_by,
        expires_at=now + ttl,
    )
    await session.commit()
    return code
