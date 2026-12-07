"""Подбор сложности: сильным сложнее, слабым дешевле, но без крайностей."""

from __future__ import annotations

import random

import pytest

from tgbot.rules.points import points_for_difficulty
from tgbot.rules.selection import (
    Ability,
    center,
    difficulty_weights,
    expected_points,
    shuffled_difficulties,
)


def sample_order(ability: Ability, draws: int = 500) -> list[int]:
    """Первая сложность за draws розыгрышей — как в реальном выборе вопроса."""
    rng = random.Random(42)
    return [shuffled_difficulties(ability, rng)[0] for _ in range(draws)]


def average_points(ability: Ability, draws: int = 500) -> float:
    return sum(points_for_difficulty(d) for d in sample_order(ability, draws)) / draws


def test_weights_are_probabilities() -> None:
    for ability in (Ability(0), Ability(5), Ability(10, 9, 10), Ability(5, 1, 10)):
        weights = difficulty_weights(ability)
        assert set(weights) == set(range(1, 11))
        assert sum(weights.values()) == pytest.approx(1.0)
        assert all(weight > 0 for weight in weights.values())


def test_order_contains_every_difficulty_once() -> None:
    order = shuffled_difficulties(Ability(5, 3, 10), random.Random(1))
    assert sorted(order) == list(range(1, 11))


def test_beginner_stays_near_the_start() -> None:
    order = sample_order(Ability(0))
    easy = sum(1 for difficulty in order if difficulty <= 2)
    assert easy / len(order) > 0.7


def test_weak_student_gets_cheaper_questions_than_strong() -> None:
    weak = Ability(level=5, correct=1, total=10)
    strong = Ability(level=5, correct=9, total=10)
    assert average_points(weak) < average_points(strong)


def test_weak_student_rarely_gets_harder_questions() -> None:
    weights = difficulty_weights(Ability(level=5, correct=1, total=10))
    assert weights[6] < weights[4]
    assert weights[9] < weights[1]


def test_strong_student_gets_questions_above_level() -> None:
    weights = difficulty_weights(Ability(level=3, correct=9, total=10))
    assert weights[5] > weights[2]


def test_strong_student_still_gets_other_categories() -> None:
    """Перемешивание: даже на высоком уровне иногда падает простая сложность."""
    order = sample_order(Ability(level=10, correct=10, total=10), draws=1000)
    share = sum(1 for difficulty in order if difficulty <= 3) / len(order)
    assert share > 0.02


def test_center_follows_accuracy() -> None:
    assert center(Ability(level=4, correct=10, total=10)) > 4
    assert center(Ability(level=4, correct=0, total=10)) < 4
    assert center(Ability(level=4)) == 4


def test_no_history_means_no_shift() -> None:
    assert center(Ability(level=7, correct=2, total=3)) == 7


def test_expected_points_rise_with_accuracy() -> None:
    results = [
        expected_points(Ability(level=6, correct=correct, total=10)) for correct in (0, 5, 10)
    ]
    assert results == sorted(results)


def test_level_is_bounded() -> None:
    with pytest.raises(ValueError):
        Ability(level=11)
    with pytest.raises(ValueError):
        Ability(level=5, correct=11, total=10)
