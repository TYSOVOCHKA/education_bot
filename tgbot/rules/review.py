from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from tgbot.rules.day import day_start_utc

# Этап -> через сколько дней показать повторение.
STAGE_INTERVALS: dict[int, int] = {1: 1, 2: 3, 3: 7, 4: 16}
MAX_STAGE = 4
SESSION_STAGE = 0


@dataclass(frozen=True, slots=True)
class ReviewStep:
    stage: int
    is_done: bool


def advance_review(stage: int, is_correct: bool) -> ReviewStep:
    """Новый этап после ответа. Неверный ответ всегда откатывает на 0."""
    if not is_correct:
        return ReviewStep(stage=SESSION_STAGE, is_done=False)
    next_stage = stage + 1
    if next_stage > MAX_STAGE:
        return ReviewStep(stage=MAX_STAGE, is_done=True)
    return ReviewStep(stage=next_stage, is_done=False)


def review_due_at(stage: int, answered_day: date, now: datetime) -> datetime:
    """Когда повторение этапа `stage` станет доступным.

    Этап 0 — сразу, в конце текущей сессии. Этапы 1–4 — в начале дня по Москве
    через 1, 3, 7 и 16 дней после ответа.
    """
    if stage == SESSION_STAGE:
        return now
    interval = STAGE_INTERVALS.get(stage)
    if interval is None:
        raise ValueError(f"этап повторения вне диапазона 0..{MAX_STAGE}: {stage}")
    return day_start_utc(answered_day + timedelta(days=interval))
