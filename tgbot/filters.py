from __future__ import annotations

from aiogram.types import Message

from tgbot.db.enums import UserRole, UserStatus


async def is_student(event: Message, db_user: object = None) -> bool:
    return getattr(db_user, "role", None) is UserRole.STUDENT


async def is_staff(event: Message, db_user: object = None) -> bool:
    return getattr(db_user, "role", None) in (UserRole.OWNER, UserRole.TEACHER)


async def is_owner(event: Message, db_user: object = None) -> bool:
    return getattr(db_user, "role", None) is UserRole.OWNER


async def is_active(event: Message, db_user: object = None) -> bool:
    return getattr(db_user, "status", None) is UserStatus.ACTIVE
