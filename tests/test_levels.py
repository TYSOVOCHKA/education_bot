import pytest

from tgbot.rules.levels import (
    LEVEL_TITLES,
    difficulty_for_level,
    level_title,
    next_level,
)


def test_titles_count_and_edges() -> None:
    assert len(LEVEL_TITLES) == 11
    assert level_title(0) == "Только начинаю"
    assert level_title(10) == "Самостоятельный профи"
    assert len(set(LEVEL_TITLES)) == 11


def test_title_out_of_range() -> None:
    with pytest.raises(ValueError):
        level_title(11)
    with pytest.raises(ValueError):
        level_title(-1)


def test_difficulty_for_level() -> None:
    assert difficulty_for_level(0) == 1
    assert difficulty_for_level(1) == 1
    assert difficulty_for_level(7) == 7


def test_level_not_changed_before_twenty_answers() -> None:
    assert next_level(5, 19, 19) == 5
    assert next_level(5, 0, 19) == 5


def test_level_up_on_eighty_percent() -> None:
    assert next_level(5, 16, 20) == 6


def test_level_stays_between_thresholds() -> None:
    assert next_level(5, 15, 20) == 5
    assert next_level(5, 9, 20) == 5


def test_level_down_on_forty_percent() -> None:
    assert next_level(5, 8, 20) == 4
    assert next_level(5, 0, 20) == 4


def test_level_bounds() -> None:
    assert next_level(10, 20, 20) == 10
    assert next_level(0, 0, 20) == 0


def test_impossible_correct_count() -> None:
    with pytest.raises(ValueError):
        next_level(3, 5, 4)
