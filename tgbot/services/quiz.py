from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import (
    AttemptKind,
    Language,
    PointReason,
    ReviewStatus,
)
from tgbot.db.models import Attempt, PlacementRun, Question, User
from tgbot.repositories import attempts, levels, points, questions, reviews, streaks
from tgbot.rules import selection
from tgbot.rules.day import day_start_utc, moscow_day
from tgbot.rules.levels import difficulty_for_level, level_title, next_level
from tgbot.rules.limits import MAX_DAILY, MAX_REVIEW, next_free_slot
from tgbot.rules.placement import PLACEMENT_QUESTIONS, adjust_difficulty
from tgbot.rules.points import points_for_difficulty
from tgbot.rules.review import advance_review, review_due_at
from tgbot.rules.streak import StreakState, advance_streak
from tgbot.rules.text import shuffled_order
from tgbot.services.placement import finish_run


class QuizError(Exception):
    """Р‘Р°Р·РѕРІР°СЏ РѕС€РёР±РєР° РѕСЃРЅРѕРІРЅРѕРіРѕ С†РёРєР»Р°."""


class AttemptNotFound(QuizError):
    pass


class AlreadyAnswered(QuizError):
    """Р’С‚РѕСЂРѕРµ РЅР°Р¶Р°С‚РёРµ РЅР° С‚Сѓ Р¶Рµ РєРЅРѕРїРєСѓ: РїРµСЂРІС‹Р№ РѕС‚РІРµС‚ СѓР¶Рµ СѓС‡С‚С‘РЅ."""


class QuestionUnavailable(QuizError):
    pass


@dataclass(slots=True)
class QuestionCard:
    attempt_id: int
    question_id: int
    kind: AttemptKind
    language: Language
    topic: str
    difficulty: int
    text: str
    code: str | None
    options: list[str]


@dataclass(slots=True)
class AnswerOutcome:
    is_correct: bool
    correct_index: int
    explanation: str
    topic: str
    points: int = 0
    streak_bonus: int = 0
    streak_days: int = 0
    level_delta: int = 0
    new_level: int | None = None
    is_placement: bool = False
    placement_finished: bool = False
    placement_level: int | None = None

    @property
    def new_title(self) -> str | None:
        if self.level_delta == 0 or self.new_level is None:
            return None
        return level_title(self.new_level)


async def card_for_attempt(session: AsyncSession, attempt: Attempt) -> QuestionCard:
    found = await questions.get_with_options(session, attempt.question_id)
    if found is None:
        raise QuestionUnavailable
    question, opts = found
    by_id = {option.id: option for option in opts}
    texts = [by_id[oid].text for oid in attempt.option_order if oid in by_id]
    if not texts:
        raise QuestionUnavailable
    return QuestionCard(
        attempt_id=attempt.id,
        question_id=question.id,
        kind=attempt.kind,
        language=question.language,
        topic=question.topic,
        difficulty=question.difficulty,
        text=question.text,
        code=question.code,
        options=texts,
    )


async def _issue(
    session: AsyncSession,
    *,
    user: User,
    question: Question,
    kind: AttemptKind,
    day: date,
    slot: int,
    placement_run_id: int | None = None,
) -> Attempt:
    opts = await questions.options(session, question.id)
    order = shuffled_order([option.id for option in opts])
    return await attempts.create(
        session,
        user_id=user.id,
        question_id=question.id,
        kind=kind,
        local_day=day,
        slot=slot,
        option_order=order,
        placement_run_id=placement_run_id,
    )


async def _pick_new_question(
    session: AsyncSession,
    *,
    user_id: int,
    language: Language,
    ability: selection.Ability,
) -> Question | None:
    """Сложности идут в порядке вероятности: сильному чаще достаётся сложнее."""
    for difficulty in selection.shuffled_difficulties(ability):
        found = await questions.pick_unseen(
            session, user_id=user_id, language=language, difficulty=difficulty
        )
        if found is not None:
            return found
    for difficulty in selection.shuffled_difficulties(ability):
        found = await questions.pick_solved_long_ago(
            session, user_id=user_id, language=language, difficulty=difficulty
        )
        if found is not None:
            return found
    return None


async def next_card(session: AsyncSession, user: User, now: datetime) -> QuestionCard | None:
    """РЎР»РµРґСѓСЋС‰РёР№ РІРѕРїСЂРѕСЃ РїРѕ РїРѕСЂСЏРґРєСѓ: СЃС‚Р°СЂС‹Рµ РїРѕРІС‚РѕСЂРµРЅРёСЏ, РЅРѕРІС‹Рµ, РѕС€РёР±РєРё СЃРµСЃСЃРёРё."""
    open_attempt = await attempts.get_open(session, user.id)
    if open_attempt is not None:
        return await card_for_attempt(session, open_attempt)

    if user.active_language is None:
        return None
    language = user.active_language
    level_row = await levels.get(session, user.id, language)
    if level_row is None or level_row.level is None:
        return None

    day = moscow_day(now)
    review_slots = await attempts.used_slots(
        session, user_id=user.id, day=day, kind=AttemptKind.REVIEW
    )
    daily_slots = await attempts.used_slots(
        session, user_id=user.id, day=day, kind=AttemptKind.DAILY
    )

    # 1. РџРѕРІС‚РѕСЂРµРЅРёСЏ СЌС‚Р°РїРѕРІ 1вЂ“4, СЃСЂРѕРє РєРѕС‚РѕСЂС‹С… РЅР°СЃС‚СѓРїРёР»: СЃРЅР°С‡Р°Р»Р° СЃР°РјС‹Рµ СЃС‚Р°СЂС‹Рµ.
    for item in await reviews.due(session, user_id=user.id, now=now, min_stage=1):
        question = await questions.get(session, item.question_id)
        if question is None or not question.is_active:
            await reviews.save(
                session,
                user_id=user.id,
                question_id=item.question_id,
                stage=item.stage,
                due_at=item.due_at,
                is_done=True,
            )
            continue
        slot = next_free_slot(review_slots, MAX_REVIEW)
        if slot is None:
            break
        attempt = await _issue(
            session,
            user=user,
            question=question,
            kind=AttemptKind.REVIEW,
            day=day,
            slot=slot,
        )
        await session.commit()
        return await card_for_attempt(session, attempt)

    # 2. Новые вопросы, пока не исчерпан дневной лимит.
    slot = next_free_slot(daily_slots, MAX_DAILY)
    if slot is not None:
        correct, total = await attempts.recent_accuracy(
            session, user_id=user.id, language=language
        )
        ability = selection.Ability(
            level=level_row.level, correct=correct, total=total
        )
        question = await _pick_new_question(
            session,
            user_id=user.id,
            language=language,
            ability=ability,
        )
        if question is not None:
            attempt = await _issue(
                session,
                user=user,
                question=question,
                kind=AttemptKind.DAILY,
                day=day,
                slot=slot,
            )
            await session.commit()
            return await card_for_attempt(session, attempt)

    # 3. РћС€РёР±РєРё С‚РµРєСѓС‰РµР№ СЃРµСЃСЃРёРё (СЌС‚Р°Рї 0), РµСЃР»Рё РѕСЃС‚Р°Р»РёСЃСЊ СЃР»РѕС‚С‹ РїРѕРІС‚РѕСЂРµРЅРёР№.
    slot = next_free_slot(review_slots, MAX_REVIEW)
    if slot is not None:
        for item in await reviews.due(
            session, user_id=user.id, now=now, min_stage=0, max_stage=0
        ):
            question = await questions.get(session, item.question_id)
            if question is None or not question.is_active:
                await reviews.save(
                    session,
                    user_id=user.id,
                    question_id=item.question_id,
                    stage=item.stage,
                    due_at=item.due_at,
                    is_done=True,
                )
                continue
            attempt = await _issue(
                session,
                user=user,
                question=question,
                kind=AttemptKind.REVIEW,
                day=day,
                slot=slot,
            )
            await session.commit()
            return await card_for_attempt(session, attempt)

    # Р›РёРјРёС‚ РїРѕРІС‚РѕСЂРµРЅРёР№ РёСЃС‡РµСЂРїР°РЅ: РѕСЃС‚Р°С‚РѕРє РїРµСЂРµРЅРѕСЃРёС‚СЃСЏ РЅР° СЃР»РµРґСѓСЋС‰РёР№ РґРµРЅСЊ.
    await reviews.postpone(
        session,
        user_id=user.id,
        now=now,
        new_due_at=day_start_utc(day + timedelta(days=1)),
    )
    await session.commit()
    return None


async def answer(
    session: AsyncSession,
    *,
    user: User,
    attempt_id: int,
    option_index: int,
    now: datetime,
) -> AnswerOutcome:
    """РћС‚РІРµС‚ РЅР° РІРѕРїСЂРѕСЃ РїРѕ СЃС†РµРЅР°СЂРёСЋ 1 РёР· SPEC."""
    attempt = await attempts.get(session, attempt_id)
    if attempt is None or attempt.user_id != user.id:
        raise AttemptNotFound
    if attempt.answered_at is not None:
        raise AlreadyAnswered

    found = await questions.get_with_options(session, attempt.question_id)
    if found is None:
        raise QuestionUnavailable
    question, opts = found
    by_id = {option.id: option for option in opts}
    order = [oid for oid in attempt.option_order if oid in by_id]
    if not 0 <= option_index < len(order):
        raise AttemptNotFound

    chosen_id = order[option_index]
    chosen = by_id[chosen_id]
    is_correct = chosen.is_correct
    correct_index = next(
        (index for index, oid in enumerate(order) if by_id[oid].is_correct), 0
    )

    rows = await attempts.mark_answered(
        session,
        attempt_id=attempt.id,
        user_id=user.id,
        option_id=chosen_id,
        is_correct=is_correct,
        now=now,
    )
    if rows == 0:
        await session.rollback()
        raise AlreadyAnswered

    outcome = AnswerOutcome(
        is_correct=is_correct,
        correct_index=correct_index,
        explanation=question.explanation,
        topic=question.topic,
    )
    day = moscow_day(now)
    is_placement = attempt.kind is AttemptKind.PLACEMENT

    if is_placement:
        await _finish_placement_step(session, user=user, attempt=attempt, now=now, outcome=outcome)
        await session.commit()
        return outcome

    # Балл за верный ответ: цена зависит от сложности вопроса. Ключ не даёт
    # начислить дважды за один вопрос, даже если он попался повторно.
    if attempt.kind is AttemptKind.DAILY and is_correct:
        amount = points_for_difficulty(question.difficulty)
        awarded = await points.add(
            session,
            user_id=user.id,
            amount=amount,
            reason=PointReason.ANSWER,
            idempotency_key=f"answer:{user.id}:{question.id}",
            attempt_id=attempt.id,
        )
        if awarded:
            outcome.points = amount

    # РџРѕРІС‚РѕСЂРµРЅРёСЏ: РЅРµРІРµСЂРЅС‹Р№ РѕС‚РІРµС‚ вЂ” СЌС‚Р°Рї 0, РІРµСЂРЅС‹Р№ вЂ” СЃР»РµРґСѓСЋС‰РёР№ СЌС‚Р°Рї.
    item = await reviews.get(session, user.id, question.id)
    stage = item.stage if item is not None else 0
    if item is not None and item.status is ReviewStatus.DONE:
        stage = 0
    step = advance_review(stage, is_correct)
    due_at = review_due_at(step.stage, day, now)
    await reviews.save(
        session,
        user_id=user.id,
        question_id=question.id,
        stage=step.stage,
        due_at=due_at,
        is_done=step.is_done,
    )

    # РЎС‚СЂРёРє Рё Р±РѕРЅСѓСЃ Р·Р° СЂСѓР±РµР¶.
    streak_row = await streaks.get_or_create_locked(session, user.id)
    state = StreakState(
        current_days=streak_row.current_days,
        max_days=streak_row.max_days,
        last_active_day=streak_row.last_active_day,
        series_started_on=streak_row.series_started_on,
    )
    change = advance_streak(state, day)
    if change.is_new_day:
        streak_row.current_days = change.state.current_days
        streak_row.max_days = change.state.max_days
        streak_row.last_active_day = change.state.last_active_day
        streak_row.series_started_on = change.state.series_started_on
        outcome.streak_days = change.state.current_days
        if change.bonus is not None:
            awarded = await points.add(
                session,
                user_id=user.id,
                amount=change.bonus,
                reason=PointReason.STREAK_BONUS,
                idempotency_key=(
                    f"streak:{user.id}:{change.state.series_started_on}:"
                    f"{change.state.current_days}"
                ),
            )
            if awarded:
                outcome.streak_bonus = change.bonus
    else:
        outcome.streak_days = state.current_days

    if attempt.kind is AttemptKind.DAILY:
        await _recalc_level(session, user=user, language=question.language, now=now, outcome=outcome)

    await session.commit()
    return outcome


async def _recalc_level(
    session: AsyncSession,
    *,
    user: User,
    language: Language,
    now: datetime,
    outcome: AnswerOutcome,
) -> None:
    row = await levels.get(session, user.id, language)
    if row is None or row.level is None:
        return
    correct, total = await attempts.level_window(
        session,
        user_id=user.id,
        difficulty=difficulty_for_level(row.level),
        since=row.level_changed_at,
    )
    new_level = next_level(row.level, correct, total)
    if new_level != row.level:
        outcome.level_delta = 1 if new_level > row.level else -1
        outcome.new_level = new_level
        await levels.set_level(session, row, new_level, now)


async def _finish_placement_step(
    session: AsyncSession,
    *,
    user: User,
    attempt: Attempt,
    now: datetime,
    outcome: AnswerOutcome,
) -> None:
    outcome.is_placement = True
    run = await session.get(PlacementRun, attempt.placement_run_id)
    if run is None:
        return
    answered = await attempts.placement_answered_count(session, run.id)
    if answered >= PLACEMENT_QUESTIONS:
        result_level = await finish_run(session, user=user, run=run, now=now)
        outcome.placement_finished = True
        outcome.placement_level = result_level
    else:
        run.current_difficulty = adjust_difficulty(run.current_difficulty, outcome.is_correct)
        await session.flush()

