"""Цена вопроса: сложность = баллы, но не дороже восьми."""

from __future__ import annotations

import pytest

from tgbot.rules.points import MAX_POINTS_PER_ANSWER, points_for_difficulty


@pytest.mark.parametrize(
    ("difficulty", "expected"),
    [(1, 1), (2, 2), (3, 3), (5, 5), (7, 7), (8, 8), (9, 8), (10, 8)],
)
def test_points_equal_difficulty_up_to_eight(difficulty: int, expected: int) -> None:
    assert points_for_difficulty(difficulty) == expected


def test_never_above_limit() -> None:
    assert max(points_for_difficulty(d) for d in range(1, 11)) == MAX_POINTS_PER_ANSWER


def test_price_grows_with_difficulty() -> None:
    prices = [points_for_difficulty(d) for d in range(1, 11)]
    assert prices == sorted(prices)
    assert len(set(prices)) > 1


@pytest.mark.parametrize("difficulty", [0, 11, -1])
def test_out_of_range_raises(difficulty: int) -> None:
    with pytest.raises(ValueError):
        points_for_difficulty(difficulty)


@pytest.mark.parametrize(
    ("value", "word"),
    [(1, "балл"), (2, "балла"), (4, "балла"), (5, "баллов"), (8, "баллов"), (21, "балл")],
)
def test_points_word_declension(value: int, word: str) -> None:
    from tgbot.rules.text import points_word

    assert points_word(value) == word
