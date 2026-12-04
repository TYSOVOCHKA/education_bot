from datetime import date, timedelta

import pytest

from tgbot.rules.streak import StreakState, advance_streak, streak_bonus

DAY = date(2026, 12, 1)


def run_days(days: int) -> StreakState:
    state = StreakState()
    for offset in range(days):
        state = advance_streak(state, DAY + timedelta(days=offset)).state
    return state


def test_first_answer_starts_series() -> None:
    change = advance_streak(StreakState(), DAY)
    assert change.is_new_day
    assert change.bonus is None
    assert change.state.current_days == 1
    assert change.state.max_days == 1
    assert change.state.series_started_on == DAY


def test_second_answer_same_day_changes_nothing() -> None:
    first = advance_streak(StreakState(), DAY)
    second = advance_streak(first.state, DAY)
    assert not second.is_new_day
    assert second.bonus is None
    assert second.state == first.state


def test_gap_starts_new_series() -> None:
    state = run_days(4)
    change = advance_streak(state, DAY + timedelta(days=10))
    assert change.state.current_days == 1
    assert change.state.series_started_on == DAY + timedelta(days=10)
    assert change.state.max_days == 4


@pytest.mark.parametrize(
    ("days", "expected"),
    [(3, 2), (7, 5), (14, 10), (30, 25), (60, 25), (90, 25), (31, None), (29, None)],
)
def test_bonus_at_milestones(days: int, expected: int | None) -> None:
    state = run_days(days - 1)
    change = advance_streak(state, DAY + timedelta(days=days - 1))
    assert change.state.current_days == days
    assert change.bonus == expected
    assert streak_bonus(days) == expected


def test_bonus_paid_once_per_series() -> None:
    state = StreakState()
    bonuses = []
    for offset in range(3):
        change = advance_streak(state, DAY + timedelta(days=offset))
        state = change.state
        bonuses.append(change.bonus)
    assert bonuses == [None, None, 2]
    # Ответ в тот же день бонус не повторяет.
    assert advance_streak(state, DAY + timedelta(days=2)).bonus is None


def test_max_days_keeps_best_series() -> None:
    state = run_days(7)
    state = advance_streak(state, DAY + timedelta(days=20)).state
    assert state.current_days == 1
    assert state.max_days == 7
