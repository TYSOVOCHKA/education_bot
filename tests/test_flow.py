from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from tests.helpers import correct_index, make_question, make_service, make_user, wrong_index
from tgbot.db.enums import (
    AttemptKind,
    Language,
    OrderStatus,
    PlacementStatus,
    PointReason,
    ReviewStatus,
    UserRole,
    UserStatus,
)
from tgbot.db.models import Attempt, Order, Question, User
from tgbot.repositories import attempts, levels, points, reviews
from tgbot.services import admin, placement, quiz, registration
from tgbot.services import orders as orders_service
from tgbot.services.importer import import_payload
from tgbot.services.scope import AccessDenied

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


async def _teacher(session, telegram_id: int = 100) -> object:
    teacher = await make_user(
        session, role=UserRole.TEACHER, telegram_id=telegram_id, label="Учитель"
    )
    await session.commit()
    return teacher


async def _student(session, teacher, *, level: int | None = 0, telegram_id: int = 500):
    student = await make_user(
        session,
        role=UserRole.STUDENT,
        telegram_id=telegram_id,
        teacher_id=teacher.id,
        label="Иван",
        level=level,
    )
    await session.commit()
    return student


async def test_invite_registration_flow(session) -> None:
    teacher = await _teacher(session)
    code = await registration.create_invite(
        session,
        role=UserRole.STUDENT,
        label="Иван Петров",
        teacher_id=teacher.id,
        created_by=teacher.id,
        now=NOW,
    )
    outcome = await registration.resolve_start(
        session, telegram_id=555, code=code, now=NOW
    )
    assert outcome.kind is registration.StartKind.NEW_USER
    student = outcome.user
    assert student is not None
    assert student.role is UserRole.STUDENT
    assert student.teacher_id == teacher.id
    assert student.label == "Иван Петров"

    second = await registration.resolve_start(
        session, telegram_id=556, code=code, now=NOW
    )
    assert second.kind is registration.StartKind.DENIED

    existing = await registration.resolve_start(
        session, telegram_id=555, code=code, now=NOW
    )
    assert existing.kind is registration.StartKind.EXISTING

    student.status = UserStatus.BLOCKED
    await session.commit()
    blocked = await registration.resolve_start(
        session, telegram_id=555, code=code, now=NOW
    )
    assert blocked.kind is registration.StartKind.BLOCKED


async def test_invite_without_code_and_expired_code(session) -> None:
    teacher = await _teacher(session)
    denied = await registration.resolve_start(session, telegram_id=777, code=None, now=NOW)
    assert denied.kind is registration.StartKind.DENIED

    code = await registration.create_invite(
        session,
        role=UserRole.STUDENT,
        label="Петя",
        teacher_id=teacher.id,
        created_by=teacher.id,
        now=NOW,
    )
    late = await registration.resolve_start(
        session, telegram_id=778, code=code, now=NOW + timedelta(days=8)
    )
    assert late.kind is registration.StartKind.DENIED


async def test_answer_awards_point_once(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    await make_question(session, key="q-1", difficulty=1)
    await session.commit()

    card = await quiz.next_card(session, student, NOW)
    assert card is not None
    index = await correct_index(session, card.attempt_id)
    outcome = await quiz.answer(
        session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
    )
    assert outcome.is_correct
    assert outcome.points == 1
    assert await points.balance(session, student.id) == 1

    with pytest.raises(quiz.AlreadyAnswered):
        await quiz.answer(
            session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
        )
    assert await points.balance(session, student.id) == 1

    item = await reviews.get(session, student.id, card.question_id)
    assert item is not None
    assert item.stage == 1
    assert item.status is ReviewStatus.ACTIVE


async def test_hard_question_pays_more(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher, level=8)
    await make_question(session, key="q-hard", difficulty=8)
    await session.commit()

    card = await quiz.next_card(session, student, NOW)
    assert card is not None
    assert card.difficulty == 8

    index = await correct_index(session, card.attempt_id)
    outcome = await quiz.answer(
        session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
    )
    assert outcome.is_correct
    assert outcome.points == 8
    assert await points.balance(session, student.id) == 8


async def test_wrong_answer_returns_to_session(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    await make_question(session, key="q-1", difficulty=1)
    await session.commit()

    card = await quiz.next_card(session, student, NOW)
    index = await wrong_index(session, card.attempt_id)
    outcome = await quiz.answer(
        session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
    )
    assert not outcome.is_correct
    assert outcome.points == 0
    item = await reviews.get(session, student.id, card.question_id)
    assert item.stage == 0


async def test_daily_limit_stops_new_questions(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    for number in range(1, 9):
        await make_question(session, key=f"q-{number}", difficulty=1)
    await session.commit()

    for _ in range(5):
        card = await quiz.next_card(session, student, NOW)
        assert card is not None
        index = await correct_index(session, card.attempt_id)
        await quiz.answer(
            session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
        )

    assert await quiz.next_card(session, student, NOW) is None
    daily = await session.scalar(
        select(func.count())
        .select_from(Attempt)
        .where(Attempt.user_id == student.id, Attempt.kind == AttemptKind.DAILY)
    )
    assert daily == 5


async def test_session_errors_shown_after_new_questions(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    for number in range(1, 7):
        await make_question(session, key=f"q-{number}", difficulty=1)
    await session.commit()

    for _ in range(5):
        card = await quiz.next_card(session, student, NOW)
        assert card.kind is AttemptKind.DAILY
        index = await wrong_index(session, card.attempt_id)
        await quiz.answer(
            session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
        )

    card = await quiz.next_card(session, student, NOW)
    assert card is not None
    assert card.kind is AttemptKind.REVIEW


async def test_streak_bonus_on_third_day(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    for number in range(1, 31):
        await make_question(session, key=f"q-{number}", difficulty=1)
    await session.commit()

    total_bonus = 0
    for day in range(3):
        now = NOW + timedelta(days=day)
        for _ in range(15):
            card = await quiz.next_card(session, student, now)
            if card is None:
                break
            index = await correct_index(session, card.attempt_id)
            outcome = await quiz.answer(
                session, user=student, attempt_id=card.attempt_id, option_index=index, now=now
            )
            total_bonus += outcome.streak_bonus

    assert total_bonus == 2
    balance = await points.balance(session, student.id)
    # 15 верных ежедневных ответов дают 15 баллов, плюс 2 за серию 3 дня.
    assert balance == 17


async def test_level_rises_after_twenty_correct_answers(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    for number in range(1, 26):
        await make_question(session, key=f"q-{number}", difficulty=1)
    await session.commit()

    for day in range(4):
        now = NOW + timedelta(days=day)
        for _ in range(15):
            card = await quiz.next_card(session, student, now)
            if card is None:
                break
            index = await correct_index(session, card.attempt_id)
            await quiz.answer(
                session, user=student, attempt_id=card.attempt_id, option_index=index, now=now
            )

    row = await levels.get(session, student.id, Language.PYTHON)
    assert row is not None
    assert row.level == 1


async def test_placement_finishes_and_sets_level(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher, level=None)
    for difficulty in range(1, 11):
        for number in range(2):
            await make_question(
                session, key=f"q-{difficulty}-{number}", difficulty=difficulty
            )
    await session.commit()

    run = await placement.start(
        session,
        user=student,
        language=Language.PYTHON,
        assessment_index=0,
        now=NOW,
    )
    finished = False
    for _ in range(20):
        card = await placement.next_card(session, user=student, run=run, now=NOW)
        if card is None:
            break
        index = await correct_index(session, card.attempt_id)
        outcome = await quiz.answer(
            session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
        )
        if outcome.placement_finished:
            finished = True
            break

    assert finished
    assert run.status is PlacementStatus.FINISHED
    row = await levels.get(session, student.id, Language.PYTHON)
    assert row is not None
    assert row.level is not None
    assert row.last_placement_at is not None

    with pytest.raises(placement.RetakeTooEarly):
        await placement.start(
            session,
            user=student,
            language=Language.PYTHON,
            assessment_index=0,
            now=NOW + timedelta(days=1),
        )


async def test_order_create_and_cancel_refunds(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    service = await make_service(session, teacher_id=teacher.id, price=5)
    await points.add(
        session,
        user_id=student.id,
        amount=10,
        reason=PointReason.MANUAL,
        idempotency_key="seed:1",
        created_by=teacher.id,
        comment="стартовые баллы",
    )
    await session.commit()

    order = await orders_service.create_order(
        session, student=student, service=service, note="Хочу тему", now=NOW
    )
    assert order.status is OrderStatus.NEW
    assert order.price == service.price
    assert await points.balance(session, student.id) == 5

    cancelled = await orders_service.change_status(
        session,
        actor=teacher,
        order_id=order.id,
        to_status=OrderStatus.CANCELLED,
        comment="Не смогу",
        now=NOW,
    )
    assert cancelled.status is OrderStatus.CANCELLED
    assert await points.balance(session, student.id) == 10

    with pytest.raises(orders_service.OrderAlreadyProcessed):
        await orders_service.change_status(
            session,
            actor=teacher,
            order_id=order.id,
            to_status=OrderStatus.CANCELLED,
            comment="Ещё раз",
            now=NOW,
        )


async def test_order_not_enough_points(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    service = await make_service(session, teacher_id=teacher.id, price=50)
    await session.commit()

    with pytest.raises(orders_service.NotEnoughPoints):
        await orders_service.create_order(
            session, student=student, service=service, note=None, now=NOW
        )
    count = await session.scalar(select(func.count()).select_from(Order))
    assert count == 0


async def test_teacher_scope_limits(session) -> None:
    owner = await make_user(
        session, role=UserRole.OWNER, telegram_id=1, label=None, language=None
    )
    teacher_a = await _teacher(session, telegram_id=101)
    teacher_b = await make_user(
        session, role=UserRole.TEACHER, telegram_id=102, label="Второй"
    )
    await session.commit()
    student = await _student(session, teacher_a)

    with pytest.raises(AccessDenied):
        await admin.student_card(session, teacher_b, student.id)
    assert len((await admin.list_students(session, teacher_b)).items) == 0

    with pytest.raises(ValueError):
        await admin.set_teacher_blocked(session, owner, teacher_a.id, NOW)


async def test_observer_teacher_cannot_cancel_foreign_order(session) -> None:
    owner = await make_user(
        session, role=UserRole.OWNER, telegram_id=1, label=None, language=None
    )
    teacher_a = await _teacher(session, telegram_id=101)
    teacher_b = await make_user(
        session, role=UserRole.TEACHER, telegram_id=102, label="Второй"
    )
    await session.commit()
    student = await _student(session, teacher_a)
    service = await make_service(session, teacher_id=teacher_a.id, price=5)
    await points.add(
        session,
        user_id=student.id,
        amount=10,
        reason=PointReason.MANUAL,
        idempotency_key="seed:3",
        created_by=owner.id,
        comment="seed",
    )
    await session.commit()
    order = await orders_service.create_order(
        session, student=student, service=service, note=None, now=NOW
    )

    with pytest.raises(orders_service.OrderNotAvailable):
        await orders_service.change_status(
            session,
            actor=teacher_b,
            order_id=order.id,
            to_status=OrderStatus.CANCELLED,
            comment="чужое",
            now=NOW,
        )


async def test_transfer_cancels_open_orders_and_keeps_balance(session) -> None:
    owner = await make_user(
        session, role=UserRole.OWNER, telegram_id=1, label=None, language=None
    )
    teacher_a = await _teacher(session, telegram_id=101)
    teacher_b = await make_user(
        session, role=UserRole.TEACHER, telegram_id=102, label="Второй"
    )
    await session.commit()
    student = await _student(session, teacher_a)
    service = await make_service(session, teacher_id=teacher_a.id, price=5)
    await points.add(
        session,
        user_id=student.id,
        amount=10,
        reason=PointReason.MANUAL,
        idempotency_key="seed:4",
        created_by=owner.id,
        comment="seed",
    )
    await session.commit()
    order = await orders_service.create_order(
        session, student=student, service=service, note=None, now=NOW
    )

    cancelled = await admin.transfer_student(
        session,
        owner,
        student_id=student.id,
        new_teacher_id=teacher_b.id,
        now=NOW,
    )
    assert cancelled == 1
    refreshed = await session.get(Order, order.id)
    assert refreshed.status is OrderStatus.CANCELLED
    assert refreshed.teacher_comment is not None
    assert await points.balance(session, student.id) == 10


async def test_importer_upserts_by_external_key(session) -> None:
    payload = {
        "language": "python",
        "questions": [
            {
                "external_key": "py-test-1",
                "difficulty": 2,
                "topic": "Строки",
                "text": "Что выведет print('a' + 'b')?",
                "code": "print('a' + 'b')",
                "explanation": "Плюс склеивает строки.",
                "options": [
                    {"text": "ab", "is_correct": True},
                    {"text": "a b", "is_correct": False},
                ],
            },
            {
                "external_key": "py-test-2",
                "difficulty": 3,
                "topic": "Списки",
                "text": "Чему равно len([1, 2, 3])?",
                "code": None,
                "explanation": "В списке три элемента.",
                "options": [
                    {"text": "3", "is_correct": True},
                    {"text": "2", "is_correct": False},
                    {"text": "4", "is_correct": False},
                ],
            },
        ],
    }
    first = await import_payload(session, payload)
    assert (first.created, first.updated, first.errors) == (2, 0, [])

    payload["questions"][0]["text"] = "Что выведет print('x' + 'y')?"
    second = await import_payload(session, payload)
    assert (second.created, second.updated, second.errors) == (0, 2, [])

    count = await session.scalar(select(func.count()).select_from(Question))
    assert count == 2


async def test_importer_rejects_bad_question(session) -> None:
    payload = {
        "language": "python",
        "questions": [
            {
                "external_key": "bad-1",
                "difficulty": 11,
                "topic": "",
                "text": "Вопрос?",
                "code": None,
                "explanation": "",
                "options": [{"text": "a", "is_correct": True}],
            }
        ],
    }
    result = await import_payload(session, payload)
    assert result.created == 0
    assert result.errors


async def test_owner_id_synced_from_env(session) -> None:
    from tgbot.repositories import users as users_repo

    first = await users_repo.ensure_owner(session, 111)
    await session.commit()
    again = await users_repo.ensure_owner(session, 111)
    assert again.id == first.id

    changed = await users_repo.ensure_owner(session, 222)
    assert changed.telegram_id == 222
    await session.commit()

    owners = await session.scalar(
        select(func.count()).select_from(User).where(User.role == UserRole.OWNER)
    )
    assert owners == 1
    assert (await users_repo.get_owner(session)).telegram_id == 222


async def test_owner_id_conflict_reports_clearly(session) -> None:
    from tgbot.repositories import users as users_repo

    owner = await users_repo.ensure_owner(session, 111)
    await session.commit()
    await make_user(
        session, role=UserRole.STUDENT, telegram_id=333, teacher_id=owner.id, label="Ученик"
    )
    await session.commit()

    with pytest.raises(RuntimeError):
        await users_repo.ensure_owner(session, 333)


async def test_bank_loaded_when_database_is_empty(session) -> None:
    from tgbot.main import ensure_questions
    from tgbot.repositories import questions as questions_repo

    assert await questions_repo.count_active(session) == 0
    await ensure_questions(session)
    assert await questions_repo.count_active(session) > 0
    # Повторный запуск ничего не дублирует.
    await ensure_questions(session)
    count = await session.scalar(select(func.count()).select_from(Question))
    assert count is not None
    assert count > 0


async def test_already_answered_second_tap_does_not_double_points(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    await make_question(session, key="q-1", difficulty=1)
    await session.commit()
    card = await quiz.next_card(session, student, NOW)
    index = await correct_index(session, card.attempt_id)

    first = await quiz.answer(
        session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
    )
    second_error = None
    try:
        await quiz.answer(
            session, user=student, attempt_id=card.attempt_id, option_index=index, now=NOW
        )
    except quiz.AlreadyAnswered as error:
        second_error = error
    assert second_error is not None
    assert first.points == 1
    assert await points.balance(session, student.id) == 1


async def test_question_language_switch_keeps_levels_separate(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    await make_question(session, key="py-1", difficulty=1)
    await make_question(session, key="cs-1", difficulty=1, language=Language.CSHARP)
    await session.commit()
    student.active_language = Language.CSHARP
    await session.commit()

    row = await levels.get(session, student.id, Language.CSHARP)
    assert row is None
    card = await quiz.next_card(session, student, NOW)
    assert card is None


async def test_random_option_order_saved_in_attempt(session) -> None:
    teacher = await _teacher(session)
    student = await _student(session, teacher)
    await make_question(session, key="q-1", difficulty=1, options=4)
    await session.commit()
    card = await quiz.next_card(session, student, NOW)
    attempt = await attempts.get(session, card.attempt_id)
    assert attempt is not None
    assert sorted(attempt.option_order) == sorted(set(attempt.option_order))
    assert len(attempt.option_order) == 4
