from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import distinct, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import AttemptKind, Language
from tgbot.db.models import Attempt, Question


async def create(
    session: AsyncSession,
    *,
    user_id: int,
    question_id: int,
    kind: AttemptKind,
    local_day: date,
    slot: int,
    option_order: list[int],
    placement_run_id: int | None = None,
) -> Attempt:
    attempt = Attempt(
        user_id=user_id,
        question_id=question_id,
        kind=kind,
        local_day=local_day,
        slot=slot,
        option_order=option_order,
        placement_run_id=placement_run_id,
    )
    session.add(attempt)
    await session.flush()
    return attempt


async def get(session: AsyncSession, attempt_id: int) -> Attempt | None:
    return await session.get(Attempt, attempt_id)


async def get_open(session: AsyncSession, user_id: int) -> Attempt | None:
    return await session.scalar(
        select(Attempt).where(Attempt.user_id == user_id, Attempt.answered_at.is_(None))
    )


async def mark_answered(
    session: AsyncSession,
    *,
    attempt_id: int,
    user_id: int,
    option_id: int,
    is_correct: bool,
    now: datetime,
) -> int:
    """Вторая защита от двойного нажатия: UPDATE по ещё не отвеченной попытке."""
    result = await session.execute(
        update(Attempt)
        .where(
            Attempt.id == attempt_id,
            Attempt.user_id == user_id,
            Attempt.answered_at.is_(None),
        )
        .values(
            selected_option_id=option_id,
            is_correct=is_correct,
            answered_at=now,
        )
    )
    return int(result.rowcount or 0)


async def used_slots(
    session: AsyncSession, *, user_id: int, day: date, kind: AttemptKind
) -> list[int]:
    rows = await session.scalars(
        select(Attempt.slot).where(
            Attempt.user_id == user_id,
            Attempt.local_day == day,
            Attempt.kind == kind,
        )
    )
    return list(rows)


async def stats(session: AsyncSession, user_id: int) -> tuple[int, int]:
    """Сколько вопросов решено (разных) и сколько верных ответов."""
    daily_kinds = [AttemptKind.DAILY, AttemptKind.REVIEW]
    solved = await session.scalar(
        select(func.count(distinct(Attempt.question_id))).where(
            Attempt.user_id == user_id,
            Attempt.kind.in_(daily_kinds),
            Attempt.answered_at.is_not(None),
        )
    )
    correct = await session.scalar(
        select(func.count()).select_from(Attempt).where(
            Attempt.user_id == user_id,
            Attempt.kind.in_(daily_kinds),
            Attempt.is_correct.is_(True),
        )
    )
    return int(solved or 0), int(correct or 0)


async def weak_topics(
    session: AsyncSession, user_id: int, limit: int = 3
) -> list[tuple[str, int, int]]:
    rows = await session.execute(
        select(
            Question.topic,
            func.count().label("total"),
            func.count().filter(Attempt.is_correct.is_(True)).label("correct"),
        )
        .join(Question, Question.id == Attempt.question_id)
        .where(
            Attempt.user_id == user_id,
            Attempt.kind.in_([AttemptKind.DAILY, AttemptKind.REVIEW]),
            Attempt.is_correct.is_not(None),
        )
        .group_by(Question.topic)
        .order_by((func.count() - func.count().filter(Attempt.is_correct.is_(True))).desc())
        .limit(limit)
    )
    result: list[tuple[str, int, int]] = []
    for topic, total, correct in rows:
        wrong = int(total) - int(correct)
        if wrong > 0:
            result.append((topic, wrong, int(total)))
    return result


async def level_window(
    session: AsyncSession,
    *,
    user_id: int,
    difficulty: int,
    since: datetime | None,
) -> tuple[int, int]:
    """Последние 20 ежедневных ответов текущей сложности после смены уровня."""
    stmt = (
        select(Attempt.is_correct)
        .join(Question, Question.id == Attempt.question_id)
        .where(
            Attempt.user_id == user_id,
            Attempt.kind == AttemptKind.DAILY,
            Attempt.answered_at.is_not(None),
            Question.difficulty == difficulty,
        )
        .order_by(Attempt.answered_at.desc())
        .limit(20)
    )
    if since is not None:
        stmt = stmt.where(Attempt.answered_at > since)
    rows = list(await session.scalars(stmt))
    return sum(1 for value in rows if value), len(rows)


async def recent_accuracy(
    session: AsyncSession,
    *,
    user_id: int,
    language: Language,
    limit: int = 10,
) -> tuple[int, int]:
    """Верных/всего среди последних ежедневных ответов — для выбора сложности.

    Считаем по всем сложностям, а не только по текущей: ученик, который
    отвечает верно на простом, должен постепенно получать вопросы сложнее.
    """
    stmt = (
        select(Attempt.is_correct)
        .join(Question, Question.id == Attempt.question_id)
        .where(
            Attempt.user_id == user_id,
            Attempt.kind == AttemptKind.DAILY,
            Attempt.answered_at.is_not(None),
            Question.language == language,
        )
        .order_by(Attempt.answered_at.desc())
        .limit(limit)
    )
    rows = list(await session.scalars(stmt))
    return sum(1 for value in rows if value), len(rows)


async def placement_stats(
    session: AsyncSession, run_id: int
) -> dict[int, tuple[int, int]]:
    rows = await session.execute(
        select(
            Question.difficulty,
            func.count().label("total"),
            func.count().filter(Attempt.is_correct.is_(True)).label("correct"),
        )
        .join(Question, Question.id == Attempt.question_id)
        .where(Attempt.placement_run_id == run_id, Attempt.answered_at.is_not(None))
        .group_by(Question.difficulty)
    )
    return {int(difficulty): (int(correct), int(total)) for difficulty, total, correct in rows}


async def placement_used_questions(session: AsyncSession, run_id: int) -> list[int]:
    rows = await session.scalars(
        select(Attempt.question_id).where(Attempt.placement_run_id == run_id)
    )
    return list(rows)


async def placement_answered_count(session: AsyncSession, run_id: int) -> int:
    return int(
        await session.scalar(
            select(func.count())
            .select_from(Attempt)
            .where(
                Attempt.placement_run_id == run_id,
                Attempt.answered_at.is_not(None),
            )
        )
        or 0
    )


async def answered_between(
    session: AsyncSession, *, user_id: int, start: datetime, end: datetime
) -> bool:
    """Был ли ответ в интервале. Считаем по answered_at: день определяется моментом ответа."""
    found = await session.scalar(
        select(Attempt.id)
        .where(
            Attempt.user_id == user_id,
            Attempt.answered_at.is_not(None),
            Attempt.answered_at >= start,
            Attempt.answered_at < end,
        )
        .limit(1)
    )
    return found is not None
