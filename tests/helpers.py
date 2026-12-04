from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import Language, UserRole, UserStatus
from tgbot.db.models import LanguageLevel, Question, QuestionOption, Service, User
from tgbot.repositories import attempts
from tgbot.repositories import questions as questions_repo

DEFAULT_NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


async def make_user(
    session: AsyncSession,
    *,
    role: UserRole,
    telegram_id: int,
    teacher_id: int | None = None,
    label: str = "Ученик",
    language: Language | None = Language.PYTHON,
    level: int | None = None,
) -> User:
    user = User(
        telegram_id=telegram_id,
        role=role,
        status=UserStatus.ACTIVE,
        label=label,
        teacher_id=teacher_id,
        active_language=language if role is UserRole.STUDENT else None,
    )
    session.add(user)
    await session.flush()
    if role is UserRole.STUDENT and language is not None and level is not None:
        session.add(
            LanguageLevel(
                user_id=user.id,
                language=language,
                level=level,
                level_changed_at=None,
            )
        )
        await session.flush()
    return user


async def make_question(
    session: AsyncSession,
    *,
    key: str,
    difficulty: int = 1,
    language: Language = Language.PYTHON,
    options: int = 4,
    correct_position: int = 1,
) -> Question:
    question = Question(
        external_key=key,
        language=language,
        difficulty=difficulty,
        topic="Тема",
        text=f"Вопрос {key}?",
        code="print(1)",
        explanation="Потому что так работает язык.",
        is_active=True,
    )
    session.add(question)
    await session.flush()
    for position in range(1, options + 1):
        session.add(
            QuestionOption(
                question_id=question.id,
                position=position,
                text=f"Вариант {position}",
                is_correct=position == correct_position,
            )
        )
    await session.flush()
    return question


async def make_service(
    session: AsyncSession, *, teacher_id: int, price: int = 5, title: str = "Услуга"
) -> Service:
    service = Service(
        teacher_id=teacher_id,
        title=title,
        description="Описание услуги",
        price=price,
        is_active=True,
    )
    session.add(service)
    await session.flush()
    return service


async def _index_of(session: AsyncSession, attempt_id: int, *, correct: bool) -> int:
    attempt = await attempts.get(session, attempt_id)
    assert attempt is not None
    options = await questions_repo.options(session, attempt.question_id)
    by_id = {option.id: option for option in options}
    return next(
        index
        for index, option_id in enumerate(attempt.option_order)
        if by_id[option_id].is_correct is correct
    )


async def correct_index(session: AsyncSession, attempt_id: int) -> int:
    """Индекс верного варианта в том порядке, в котором его увидел ученик."""
    return await _index_of(session, attempt_id, correct=True)


async def wrong_index(session: AsyncSession, attempt_id: int) -> int:
    return await _index_of(session, attempt_id, correct=False)
