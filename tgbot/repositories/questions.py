from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import Language, ReportStatus
from tgbot.db.models import Attempt, Question, QuestionOption, QuestionReport


@dataclass(slots=True)
class QuestionInput:
    external_key: str
    language: Language
    difficulty: int
    topic: str
    text: str
    code: str | None
    explanation: str
    options: list[dict[str, Any]] = field(default_factory=list)


async def get(session: AsyncSession, question_id: int) -> Question | None:
    return await session.get(Question, question_id)


async def options(session: AsyncSession, question_id: int) -> list[QuestionOption]:
    rows = await session.scalars(
        select(QuestionOption)
        .where(QuestionOption.question_id == question_id)
        .order_by(QuestionOption.position)
    )
    return list(rows)


async def get_with_options(
    session: AsyncSession, question_id: int
) -> tuple[Question, list[QuestionOption]] | None:
    question = await get(session, question_id)
    if question is None:
        return None
    return question, await options(session, question_id)


async def pick_for_placement(
    session: AsyncSession,
    *,
    language: Language,
    difficulty: int,
    exclude_ids: list[int],
) -> Question | None:
    """Вопрос для теста уровня: в рамках одного теста не повторяется."""
    stmt = select(Question).where(
        Question.language == language,
        Question.difficulty == difficulty,
        Question.is_active.is_(True),
    )
    if exclude_ids:
        stmt = stmt.where(Question.id.not_in(exclude_ids))
    return await session.scalar(stmt.order_by(func.random()).limit(1))


async def pick_unseen(
    session: AsyncSession, *, user_id: int, language: Language, difficulty: int
) -> Question | None:
    """Вопрос нужной сложности, который ученик ещё не решал в ежедневной работе."""
    seen = (
        select(Attempt.id)
        .where(
            Attempt.user_id == user_id,
            Attempt.question_id == Question.id,
            Attempt.kind.in_(["daily", "review"]),
        )
        .exists()
    )
    stmt = (
        select(Question)
        .where(
            Question.language == language,
            Question.difficulty == difficulty,
            Question.is_active.is_(True),
            ~seen,
        )
        .order_by(func.random())
        .limit(1)
    )
    return await session.scalar(stmt)


async def pick_solved_long_ago(
    session: AsyncSession, *, user_id: int, language: Language, difficulty: int
) -> Question | None:
    """Последний резерв: вопрос, который ученик решал давно."""
    stmt = (
        select(Question)
        .join(Attempt, Attempt.question_id == Question.id)
        .where(
            Attempt.user_id == user_id,
            Attempt.kind.in_(["daily", "review"]),
            Attempt.answered_at.is_not(None),
            Question.language == language,
            Question.difficulty == difficulty,
            Question.is_active.is_(True),
        )
        .group_by(Question.id)
        .order_by(func.max(Attempt.answered_at).asc())
        .limit(1)
    )
    return await session.scalar(stmt)


async def by_external_key(session: AsyncSession, external_key: str) -> Question | None:
    return await session.scalar(
        select(Question).where(Question.external_key == external_key)
    )


async def upsert(session: AsyncSession, data: QuestionInput) -> Question:
    """Импорт по external_key: обновляет вопрос, не теряя историю ответов."""
    question = await by_external_key(session, data.external_key)
    if question is None:
        question = Question(
            external_key=data.external_key,
            language=data.language,
            difficulty=data.difficulty,
            topic=data.topic,
            text=data.text,
            code=data.code,
            explanation=data.explanation,
            is_active=True,
        )
        session.add(question)
        await session.flush()
        existing: list[QuestionOption] = []
    else:
        question.language = data.language
        question.difficulty = data.difficulty
        question.topic = data.topic
        question.text = data.text
        question.code = data.code
        question.explanation = data.explanation
        existing = await options(session, question.id)

    new_count = len(data.options)
    for index, item in enumerate(data.options, start=1):
        if index <= len(existing):
            option = existing[index - 1]
            option.text = item["text"]
            option.is_correct = bool(item["is_correct"])
        else:
            session.add(
                QuestionOption(
                    question_id=question.id,
                    position=index,
                    text=item["text"],
                    is_correct=bool(item["is_correct"]),
                )
            )

    extra = existing[new_count:]
    for option in extra:
        used = await session.scalar(
            select(func.count())
            .select_from(Attempt)
            .where(Attempt.selected_option_id == option.id)
        )
        if used:
            raise ValueError(
                f"{data.external_key}: нельзя убрать вариант {option.position}, "
                "на него уже отвечали"
            )
        await session.delete(option)

    await session.flush()
    return question


async def set_active(session: AsyncSession, question: Question, is_active: bool) -> None:
    question.is_active = is_active
    await session.flush()


async def count_active(session: AsyncSession, language: Language | None = None) -> int:
    stmt = select(func.count()).select_from(Question).where(Question.is_active.is_(True))
    if language is not None:
        stmt = stmt.where(Question.language == language)
    return int(await session.scalar(stmt) or 0)


async def create_report(
    session: AsyncSession, *, question_id: int, reporter_id: int, text: str
) -> QuestionReport:
    report = QuestionReport(question_id=question_id, reporter_id=reporter_id, text=text)
    session.add(report)
    await session.flush()
    return report


async def list_reports(
    session: AsyncSession, status: ReportStatus | None = None, limit: int = 10
) -> list[QuestionReport]:
    stmt = select(QuestionReport).order_by(QuestionReport.created_at.desc()).limit(limit)
    if status is not None:
        stmt = stmt.where(QuestionReport.status == status)
    return list(await session.scalars(stmt))


async def set_report_status(
    session: AsyncSession, report: QuestionReport, status: ReportStatus, resolved_by: int
) -> None:
    report.status = status
    report.resolved_by = resolved_by
    await session.flush()


async def list_by_language(
    session: AsyncSession, language: Language, limit: int = 10, offset: int = 0
) -> list[Question]:
    rows = await session.scalars(
        select(Question)
        .where(Question.language == language)
        .order_by(Question.difficulty, Question.id)
        .offset(offset)
        .limit(limit)
    )
    return list(rows)


async def delete_unused(session: AsyncSession, question: Question) -> bool:
    """Удаляет вопрос, если на него ни разу не отвечали. Иначе только отключает."""
    used = await session.scalar(
        select(func.count()).select_from(Attempt).where(Attempt.question_id == question.id)
    )
    if used:
        question.is_active = False
        await session.flush()
        return False
    await session.execute(
        delete(QuestionOption).where(QuestionOption.question_id == question.id)
    )
    await session.delete(question)
    await session.flush()
    return True
