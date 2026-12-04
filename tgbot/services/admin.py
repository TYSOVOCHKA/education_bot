from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import OrderStatus, PointReason, ReportStatus, UserRole, UserStatus
from tgbot.db.models import Invite, Order, QuestionReport, Service, User
from tgbot.repositories import audit, catalog, points, users
from tgbot.repositories import invites as invites_repo
from tgbot.repositories import orders as orders_repo
from tgbot.repositories import questions as questions_repo
from tgbot.services import registration
from tgbot.services.orders import ALLOWED_TRANSITIONS
from tgbot.services.profile import ProfileView, build_profile
from tgbot.services.scope import (
    AccessDenied,
    is_owner,
    require_manage_teacher,
    require_staff,
    require_student,
)

T = TypeVar("T")

PAGE_SIZE = 5
ORDER_PAGE_SIZE = 5

NEW_ORDERS = (OrderStatus.NEW,)
IN_PROGRESS_ORDERS = (OrderStatus.IN_PROGRESS,)
FINISHED_ORDERS = (OrderStatus.DONE, OrderStatus.CANCELLED)


@dataclass(slots=True)
class Page(Generic[T]):
    items: list[T]
    total: int
    number: int
    pages: int

    @property
    def has_prev(self) -> bool:
        return self.number > 0

    @property
    def has_next(self) -> bool:
        return self.number + 1 < self.pages


def _paginate(total: int, page: int, size: int) -> tuple[int, int]:
    pages = max(1, (total + size - 1) // size)
    number = max(0, min(page, pages - 1))
    return number, pages


async def list_students(
    session: AsyncSession, viewer: User, *, search: str | None = None, page: int = 0
) -> Page[User]:
    require_staff(viewer)
    teacher_id = None if is_owner(viewer) else viewer.id
    total = await users.count_students(session, teacher_id=teacher_id, search=search)
    number, pages = _paginate(total, page, PAGE_SIZE)
    items = await users.list_students(
        session,
        teacher_id=teacher_id,
        search=search,
        offset=number * PAGE_SIZE,
        limit=PAGE_SIZE,
    )
    return Page(items=items, total=total, number=number, pages=pages)


async def student_card(
    session: AsyncSession, viewer: User, student_id: int
) -> tuple[User, ProfileView]:
    require_staff(viewer)
    student = await users.get_by_id(session, student_id)
    if student is None or student.role is not UserRole.STUDENT:
        raise AccessDenied
    require_student(viewer, student)
    profile = await build_profile(session, student)
    return student, profile


async def set_blocked(
    session: AsyncSession, viewer: User, student_id: int, blocked: bool, now: datetime
) -> User:
    require_staff(viewer)
    student = await users.get_by_id(session, student_id)
    if student is None or student.role is not UserRole.STUDENT:
        raise AccessDenied
    require_student(viewer, student)
    await users.set_status(
        session, student, UserStatus.BLOCKED if blocked else UserStatus.ACTIVE
    )
    await audit.log(
        session,
        actor_id=viewer.id,
        action="student.block" if blocked else "student.unblock",
        target_type="user",
        target_id=student.id,
        details={"label": student.label},
    )
    await session.commit()
    return student


async def transfer_student(
    session: AsyncSession,
    viewer: User,
    *,
    student_id: int,
    new_teacher_id: int,
    now: datetime,
) -> int:
    """Перевод ученика: открытые заявки отменяются с возвратом баллов."""
    if not is_owner(viewer):
        raise AccessDenied
    student = await users.get_by_id(session, student_id)
    if student is None or student.role is not UserRole.STUDENT:
        raise AccessDenied
    teacher = await users.get_by_id(session, new_teacher_id)
    if teacher is None or teacher.role not in (UserRole.TEACHER, UserRole.OWNER):
        raise AccessDenied
    if student.teacher_id == new_teacher_id:
        return 0

    old_teacher_id = student.teacher_id
    cancelled = 0
    for order in await orders_repo.open_for_student(session, student.id):
        changed = await orders_repo.transition(
            session,
            order_id=order.id,
            from_statuses=(order.status,),
            to_status=OrderStatus.CANCELLED,
            comment="Услуга принадлежит прежнему преподавателю",
            actor_id=viewer.id,
            now=now,
        )
        if changed:
            cancelled += 1
            await points.add(
                session,
                user_id=student.id,
                amount=order.price,
                reason=PointReason.ORDER_REFUND,
                idempotency_key=f"order:{order.id}:refund",
                order_id=order.id,
            )
    await users.set_teacher(session, student, new_teacher_id)
    await audit.log(
        session,
        actor_id=viewer.id,
        action="student.transfer",
        target_type="user",
        target_id=student.id,
        details={
            "from_teacher_id": old_teacher_id,
            "to_teacher_id": new_teacher_id,
            "cancelled_orders": cancelled,
        },
    )
    await session.commit()
    return cancelled


async def manual_points(
    session: AsyncSession,
    viewer: User,
    *,
    student_id: int,
    amount: int,
    comment: str,
    now: datetime,
) -> int:
    require_staff(viewer)
    student = await users.get_by_id(session, student_id)
    if student is None or student.role is not UserRole.STUDENT:
        raise AccessDenied
    require_student(viewer, student)
    if amount == 0:
        raise ValueError("сумма не может быть нулевой")
    cleaned = comment.strip()
    if not cleaned:
        raise ValueError("нужен комментарий")
    await points.add(
        session,
        user_id=student.id,
        amount=amount,
        reason=PointReason.MANUAL,
        idempotency_key=f"manual:{uuid.uuid4()}",
        created_by=viewer.id,
        comment=cleaned,
    )
    await audit.log(
        session,
        actor_id=viewer.id,
        action="points.manual",
        target_type="user",
        target_id=student.id,
        details={"amount": amount, "comment": cleaned},
    )
    await session.commit()
    return await points.balance(session, student.id)


async def list_orders(
    session: AsyncSession, viewer: User, *, statuses: tuple[OrderStatus, ...], page: int = 0
) -> Page[Order]:
    require_staff(viewer)
    total = await orders_repo.count_in_scope(session, viewer, statuses=statuses)
    number, pages = _paginate(total, page, ORDER_PAGE_SIZE)
    items = await orders_repo.list_in_scope(
        session,
        viewer,
        statuses=statuses,
        offset=number * ORDER_PAGE_SIZE,
        limit=ORDER_PAGE_SIZE,
    )
    return Page(items=items, total=total, number=number, pages=pages)


async def order_with_student(
    session: AsyncSession, viewer: User, order_id: int
) -> tuple[Order, User]:
    require_staff(viewer)
    order = await orders_repo.get_in_scope(session, order_id, viewer)
    if order is None:
        raise AccessDenied
    student = await users.get_by_id(session, order.student_id)
    if student is None:
        raise AccessDenied
    return order, student


async def create_service(
    session: AsyncSession,
    viewer: User,
    *,
    teacher_id: int,
    title: str,
    description: str,
    price: int,
) -> Service:
    require_manage_teacher(viewer, teacher_id)
    if price <= 0:
        raise ValueError("цена должна быть больше нуля")
    if not title.strip():
        raise ValueError("нужно название")
    service = await catalog.create(
        session,
        teacher_id=teacher_id,
        title=title.strip(),
        description=description.strip(),
        price=price,
    )
    await audit.log(
        session,
        actor_id=viewer.id,
        action="service.create",
        target_type="service",
        target_id=service.id,
        details={"title": service.title, "price": service.price},
    )
    await session.commit()
    return service


async def toggle_service(
    session: AsyncSession, viewer: User, service_id: int, is_active: bool
) -> Service:
    service = await catalog.get(session, service_id)
    if service is None:
        raise AccessDenied
    require_manage_teacher(viewer, service.teacher_id)
    await catalog.set_active(session, service, is_active)
    await audit.log(
        session,
        actor_id=viewer.id,
        action="service.enable" if is_active else "service.disable",
        target_type="service",
        target_id=service.id,
    )
    await session.commit()
    return service


async def create_invite(
    session: AsyncSession,
    viewer: User,
    *,
    role: UserRole,
    label: str,
    teacher_id: int | None,
    now: datetime,
) -> str:
    require_staff(viewer)
    if role is UserRole.TEACHER and not is_owner(viewer):
        raise AccessDenied
    if role is UserRole.STUDENT:
        if teacher_id is None:
            raise AccessDenied
        require_manage_teacher(viewer, teacher_id)
    if role is UserRole.OWNER:
        raise ValueError("владельца пригласить нельзя")
    if not label.strip():
        raise ValueError("нужна подпись")
    code = await registration.create_invite(
        session,
        role=role,
        label=label.strip(),
        teacher_id=teacher_id,
        created_by=viewer.id,
        now=now,
    )
    await audit.log(
        session,
        actor_id=viewer.id,
        action="invite.create",
        target_type="invite",
        details={"role": role.value, "label": label.strip()},
    )
    await session.commit()
    return code or ""


async def list_invites(
    session: AsyncSession, viewer: User, *, limit: int = 10
) -> list[Invite]:
    require_staff(viewer)
    return await invites_repo.list_for(
        session, created_by=None if is_owner(viewer) else viewer.id, limit=limit
    )


async def revoke_invite(
    session: AsyncSession, viewer: User, invite_id: int, now: datetime
) -> bool:
    require_staff(viewer)
    invite = await session.get(Invite, invite_id)
    if invite is None:
        raise AccessDenied
    if not is_owner(viewer) and invite.created_by != viewer.id:
        raise AccessDenied
    ok = await invites_repo.revoke(session, invite, now)
    if ok:
        await audit.log(
            session,
            actor_id=viewer.id,
            action="invite.revoke",
            target_type="invite",
            target_id=invite.id,
        )
    await session.commit()
    return ok


async def set_teacher_blocked(
    session: AsyncSession, viewer: User, teacher_id: int, now: datetime
) -> User:
    if not is_owner(viewer):
        raise AccessDenied
    teacher = await users.get_by_id(session, teacher_id)
    if teacher is None or teacher.role not in (UserRole.TEACHER, UserRole.OWNER):
        raise AccessDenied
    if teacher.role is UserRole.OWNER:
        raise AccessDenied
    students = await users.count_students_of_teacher(session, teacher.id)
    if students:
        raise ValueError(
            f"у преподавателя {students} учеников: сначала переведи их к другому"
        )
    await users.set_status(session, teacher, UserStatus.BLOCKED)
    await audit.log(
        session,
        actor_id=viewer.id,
        action="teacher.block",
        target_type="user",
        target_id=teacher.id,
        details={"label": teacher.label},
    )
    await session.commit()
    return teacher


async def list_teachers_for_transfer(session: AsyncSession, viewer: User) -> list[User]:
    if not is_owner(viewer):
        raise AccessDenied
    return await users.list_teachers(session)


async def open_reports(session: AsyncSession, viewer: User) -> list[QuestionReport]:
    if not is_owner(viewer):
        raise AccessDenied
    return await questions_repo.list_reports(session, ReportStatus.OPEN)


async def resolve_report(
    session: AsyncSession,
    viewer: User,
    report_id: int,
    status: ReportStatus,
    now: datetime,
) -> QuestionReport:
    if not is_owner(viewer):
        raise AccessDenied
    report = await session.get(QuestionReport, report_id)
    if report is None:
        raise AccessDenied
    await questions_repo.set_report_status(session, report, status, viewer.id)
    await audit.log(
        session,
        actor_id=viewer.id,
        action=f"report.{status.value}",
        target_type="question_report",
        target_id=report.id,
    )
    await session.commit()
    return report


async def allowed_statuses(session: AsyncSession, viewer: User, order_id: int) -> tuple[OrderStatus, ...]:
    order = await orders_repo.get_in_scope(session, order_id, viewer)
    if order is None:
        return ()
    return ALLOWED_TRANSITIONS[order.status]
