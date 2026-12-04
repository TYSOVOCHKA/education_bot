from datetime import UTC, date, datetime, timedelta

import pytest

from tgbot.rules.day import day_start_utc
from tgbot.rules.review import advance_review, review_due_at

DAY = date(2026, 12, 4)
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def test_correct_answer_moves_to_next_stage() -> None:
    for stage in range(4):
        step = advance_review(stage, True)
        assert step.stage == stage + 1
        assert not step.is_done


def test_correct_answer_on_last_stage_finishes_review() -> None:
    step = advance_review(4, True)
    assert step.is_done


def test_wrong_answer_returns_to_session_stage() -> None:
    for stage in range(5):
        step = advance_review(stage, False)
        assert step.stage == 0
        assert not step.is_done


def test_session_stage_is_due_immediately() -> None:
    assert review_due_at(0, DAY, NOW) == NOW


@pytest.mark.parametrize(("stage", "days"), [(1, 1), (2, 3), (3, 7), (4, 16)])
def test_due_at_next_day_start_msk(stage: int, days: int) -> None:
    assert review_due_at(stage, DAY, NOW) == day_start_utc(DAY + timedelta(days=days))


def test_unknown_stage_rejected() -> None:
    with pytest.raises(ValueError):
        review_due_at(5, DAY, NOW)
