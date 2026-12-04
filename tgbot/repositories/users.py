from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import UserRole, UserStatus
from tgbot.db.models import User


async def get_by_telegram_id(session: AsyncSession, telegram_id: int) -> User | None:
    return await session.scalar(select(User).where(User.telegram_id == telegram_id))


async def get_by_id(session: AsyncSession, user_id: int) -> User | None:
    return await session.get(User, user_id)


async def lock_by_id(session: AsyncSession, user_id: int) -> User | None:
    """Блокировка строки ученика: вокруг неё считаем баланс и выдаём вопросы."""
    return await session.scalar(select(User).where(User.id == user_id).with_for_update())


async def create(
    session: AsyncSession,
    *,
    telegram_id: int,
    role: UserRole,
    label: str | None,
    teacher_id: int | None,
) -> User:
    user = User(telegram_id=telegram_id, role=role, label=label, teacher_id=teacher_id)
    session.add(user)
    await session.flush()
    return user


async def get_owner(session: AsyncSession) -> User | None:
    return await session.scalar(select(User).where(User.role == UserRole.OWNER))


async def ensure_owner(session: AsyncSession, owner_id: int) -> User:
    """Владелец из OWNER_ID.

    `.env` — источник истины: если владелец уже есть, его telegram_id
    синхронизируется с настройкой. Иначе после правки OWNER_ID в базе остаётся
    старый ID, и настоящий владелец получает «Бот доступен по приглашению».
    """
    owner = await get_owner(session)
    if owner is not None:
        if owner.telegram_id == owner_id:
            return owner
        conflict = await get_by_telegram_id(session, owner_id)
        if conflict is not None and conflict.id != owner.id:
            raise RuntimeError(
                f"OWNER_ID={owner_id} уже занят пользователем id={conflict.id} "
                f"({conflict.role}). Владелец в базе — {owner.telegram_id}. "
                "Освободи ID вручную или верни прежнее значение в .env."
            )
        owner.telegram_id = owner_id
        await session.flush()
        return owner

    existing = await get_by_telegram_id(session, owner_id)
    if existing is not None:
        existing.role = UserRole.OWNER
        existing.label = None
        existing.teacher_id = None
        await session.flush()
        return existing
    return await create(
        session, telegram_id=owner_id, role=UserRole.OWNER, label=None, teacher_id=None
    )


async def list_students(
    session: AsyncSession,
    *,
    teacher_id: int | None,
    search: str | None = None,
    offset: int = 0,
    limit: int = 5,
) -> list[User]:
    stmt = select(User).where(User.role == UserRole.STUDENT)
    if teacher_id is not None:
        stmt = stmt.where(User.teacher_id == teacher_id)
    if search:
        stmt = stmt.where(User.label.ilike(f"%{search}%"))
    stmt = stmt.order_by(User.label.asc().nulls_last(), User.id).offset(offset).limit(limit)
    return list(await session.scalars(stmt))


async def count_students(
    session: AsyncSession, *, teacher_id: int | None, search: str | None = None
) -> int:
    stmt = select(func.count()).select_from(User).where(User.role == UserRole.STUDENT)
    if teacher_id is not None:
        stmt = stmt.where(User.teacher_id == teacher_id)
    if search:
        stmt = stmt.where(User.label.ilike(f"%{search}%"))
    return int(await session.scalar(stmt) or 0)


async def list_teachers(session: AsyncSession) -> list[User]:
    stmt = (
        select(User)
        .where(User.role.in_([UserRole.OWNER, UserRole.TEACHER]))
        .order_by(User.role, User.label.asc().nulls_last(), User.id)
    )
    return list(await session.scalars(stmt))


async def count_students_of_teacher(session: AsyncSession, teacher_id: int) -> int:
    stmt = (
        select(func.count())
        .select_from(User)
        .where(User.teacher_id == teacher_id, User.role == UserRole.STUDENT)
    )
    return int(await session.scalar(stmt) or 0)


async def list_reminder_candidates(session: AsyncSession) -> list[User]:
    """Ученики, которым можно напомнить: активны, выбрали язык, не блокировали бота."""
    rows = await session.scalars(
        select(User).where(
            User.role == UserRole.STUDENT,
            User.status == UserStatus.ACTIVE,
            User.active_language.is_not(None),
            User.bot_blocked_at.is_(None),
        )
    )
    return list(rows)


async def mark_bot_blocked(session: AsyncSession, user: User, moment) -> None:
    user.bot_blocked_at = moment
    await session.commit()


async def set_status(session: AsyncSession, user: User, status: UserStatus) -> None:
    user.status = status
    await session.flush()


async def set_teacher(session: AsyncSession, user: User, teacher_id: int | None) -> None:
    user.teacher_id = teacher_id
    await session.flush()
