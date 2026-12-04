from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import AttemptKind, Language, PlacementStatus
from tgbot.db.models import Attempt, PlacementRun, User
from tgbot.repositories import attempts, levels, questions
from tgbot.rules.day import moscow_day
from tgbot.rules.placement import PLACEMENT_QUESTIONS, final_level, start_difficulty
from tgbot.rules.text import shuffled_order

RETAKE_INTERVAL = timedelta(days=30)


class PlacementError(Exception):
    pass


class RetakeTooEarly(PlacementError):
    def __init__(self, days_left: int) -> None:
        self.days_left = days_left
        super().__init__(f"пересдача доступна через {days_left} дн.")


@dataclass(slots=True)
class PlacementCard:
    attempt_id: int
    question_id: int
    language: Language
    difficulty: int
    text: str
    code: str | None
    options: list[str]
    number: int


async def current_run(session: AsyncSession, user_id: int) -> PlacementRun | None:
    return await session.scalar(
        select(PlacementRun).where(
            PlacementRun.user_id == user_id,
            PlacementRun.status == PlacementStatus.IN_PROGRESS,
        )
    )


async def retake_available_at(
    session: AsyncSession, user_id: int, language: Language
) -> datetime | None:
    row = await levels.get(session, user_id, language)
    if row is None or row.last_placement_at is None:
        return None
    return row.last_placement_at + RETAKE_INTERVAL


async def start(
    session: AsyncSession,
    *,
    user: User,
    language: Language,
    assessment_index: int,
    now: datetime,
) -> PlacementRun:
    """Начинает тест или возвращает незаконченный: прогресс живёт в базе."""
    run = await current_run(session, user.id)
    if run is not None:
        if run.language is not language:
            raise PlacementError("уже идёт тест по другому языку")
        return run

    available_at = await retake_available_at(session, user.id, language)
    if available_at is not None and now < available_at:
        days_left = max(1, (available_at - now).days)
        raise RetakeTooEarly(days_left)

    run = PlacementRun(
        user_id=user.id,
        language=language,
        self_assessment=start_difficulty(assessment_index),
        current_difficulty=start_difficulty(assessment_index),
        status=PlacementStatus.IN_PROGRESS,
    )
    session.add(run)
    await session.flush()
    await session.commit()
    return run


async def _pick_attempt(
    session: AsyncSession, *, run: PlacementRun, used: list[int], now: datetime
) -> Attempt | None:
    # Ближайшие сложности, затем остальные: тест не должен обрываться на 4 вопросах,
    # если в банке мало вопросов рядом с текущей сложностью.
    candidates = sorted(
        range(1, 11), key=lambda difficulty: (abs(difficulty - run.current_difficulty), difficulty)
    )
    for difficulty in candidates:
        question = await questions.pick_for_placement(
            session, language=run.language, difficulty=difficulty, exclude_ids=used
        )
        if question is None:
            continue
        order = shuffled_order(
            [option.id for option in await questions.options(session, question.id)]
        )
        return await attempts.create(
            session,
            user_id=run.user_id,
            question_id=question.id,
            kind=AttemptKind.PLACEMENT,
            local_day=moscow_day(now),
            slot=len(used) + 1,
            option_order=order,
            placement_run_id=run.id,
        )
    return None


async def next_card(
    session: AsyncSession, *, user: User, run: PlacementRun, now: datetime
) -> PlacementCard | None:
    open_attempt = await attempts.get_open(session, user.id)
    if open_attempt is not None and open_attempt.placement_run_id == run.id:
        attempt = open_attempt
    else:
        used = await attempts.placement_used_questions(session, run.id)
        attempt = await _pick_attempt(session, run=run, used=used, now=now)
        if attempt is None:
            await finish_run(session, user=user, run=run, now=now)
            return None
        await session.commit()

    found = await questions.get_with_options(session, attempt.question_id)
    if found is None:
        return None
    question, opts = found
    by_id = {option.id: option for option in opts}
    texts = [by_id[oid].text for oid in attempt.option_order if oid in by_id]
    number = len(await attempts.placement_used_questions(session, run.id))
    return PlacementCard(
        attempt_id=attempt.id,
        question_id=question.id,
        language=question.language,
        difficulty=question.difficulty,
        text=question.text,
        code=question.code,
        options=texts,
        number=max(1, min(PLACEMENT_QUESTIONS, number)),
    )


async def finish_run(
    session: AsyncSession, *, user: User, run: PlacementRun, now: datetime
) -> int:
    """Завершает тест: итоговый уровень считается по статистике ответов."""
    stats = await attempts.placement_stats(session, run.id)
    result_level = final_level(stats)
    run.status = PlacementStatus.FINISHED
    run.result_level = result_level
    run.finished_at = now
    level_row = await levels.get_or_create(session, user.id, run.language)
    await levels.set_level(session, level_row, result_level, now, is_placement=True)
    await session.flush()
    await session.commit()
    return result_level
