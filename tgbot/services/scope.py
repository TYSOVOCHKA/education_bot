from __future__ import annotations

from tgbot.db.enums import UserRole
from tgbot.db.models import User


class AccessDenied(Exception):
    """Действие вне области видимости: преподаватель трогает чужого ученика."""


def is_owner(viewer: User) -> bool:
    return viewer.role is UserRole.OWNER


def is_teacher(viewer: User) -> bool:
    return viewer.role is UserRole.TEACHER


def is_staff(viewer: User) -> bool:
    return viewer.role in (UserRole.OWNER, UserRole.TEACHER)


def require_staff(viewer: User) -> None:
    if not is_staff(viewer):
        raise AccessDenied


def can_see_student(viewer: User, student: User) -> bool:
    """owner — все ученики, teacher — только teacher_id = viewer.id, остальные — никто."""
    if is_owner(viewer):
        return True
    if is_teacher(viewer):
        return student.teacher_id == viewer.id
    return False


def require_student(viewer: User, student: User) -> None:
    if not can_see_student(viewer, student):
        raise AccessDenied


def can_manage_teacher(viewer: User, teacher_id: int) -> bool:
    """Услуги и приглашения: teacher — только свои, owner — любые."""
    return is_owner(viewer) or (is_teacher(viewer) and teacher_id == viewer.id)


def require_manage_teacher(viewer: User, teacher_id: int) -> None:
    if not can_manage_teacher(viewer, teacher_id):
        raise AccessDenied
