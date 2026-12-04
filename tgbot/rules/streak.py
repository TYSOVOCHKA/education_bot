from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

# Бонус выдаётся на этих днях серии; дальше — каждые 30 дней.
FIXED_BONUSES: dict[int, int] = {3: 2, 7: 5, 14: 10, 30: 25}
LONG_SERIES_STEP = 30
LONG_SERIES_BONUS = 25


def streak_bonus(day_number: int) -> int | None:
    """Бонус за достигнутый день серии или None, если рубежа нет."""
    if day_number <= 0:
        return None
    if day_number in FIXED_BONUSES:
        return FIXED_BONUSES[day_number]
    if day_number % LONG_SERIES_STEP == 0:
        return LONG_SERIES_BONUS
    return None


@dataclass(frozen=True, slots=True)
class StreakState:
    current_days: int = 0
    max_days: int = 0
    last_active_day: date | None = None
    series_started_on: date | None = None


@dataclass(frozen=True, slots=True)
class StreakChange:
    state: StreakState
    bonus: int | None
    is_new_day: bool


def advance_streak(state: StreakState, day: date) -> StreakChange:
    """Стрик после ответа в день `day`.

    Второй ответ в тот же день ничего не меняет и бонус не выдаёт.
    Пропуск дня начинает новую серию с единицы.
    """
    last = state.last_active_day
    if last is not None and day <= last:
        return StreakChange(state=state, bonus=None, is_new_day=False)

    if last is None:
        current = 1
        series_started = day
    elif day == last + timedelta(days=1):
        current = state.current_days + 1
        series_started = state.series_started_on or last
    else:
        current = 1
        series_started = day

    new_state = StreakState(
        current_days=current,
        max_days=max(state.max_days, current),
        last_active_day=day,
        series_started_on=series_started,
    )
    return StreakChange(state=new_state, bonus=streak_bonus(current), is_new_day=True)
