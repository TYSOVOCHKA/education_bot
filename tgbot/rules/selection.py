"""Подбор сложности следующего вопроса.

Раньше брали ровно сложность уровня, потом соседнюю. Теперь сложность
сэмплируется по весам вокруг уровня, а точность последних ответов сдвигает
центр и ширину распределения:

* сильный ученик (≥ 75% верных) получает вопросы выше уровня и чаще
  «чужие» сложности — чтобы не вариться в одном диапазоне;
* слабый (≤ 45% верных) смещается вниз и почти не получает сложное;
* новичок без истории держится узко вокруг своей стартовой сложности.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from tgbot.rules.placement import MAX_DIFFICULTY, MIN_DIFFICULTY
from tgbot.rules.points import points_for_difficulty

# Сколько последних ответов нужно, чтобы верить проценту верных.
MIN_SAMPLE = 5
STRONG_RATE = 0.75
WEAK_RATE = 0.45

BASE_MIX = 0.08
STRONG_MIX = 0.15
WEAK_MIX = 0.04

UP_BOOST = 1.35
UP_PENALTY = 0.35


@dataclass(frozen=True, slots=True)
class Ability:
    """Уровень ученика и статистика последних ежедневных ответов."""

    level: int
    correct: int = 0
    total: int = 0

    def __post_init__(self) -> None:
        if not 0 <= self.level <= MAX_DIFFICULTY:
            raise ValueError(f"уровень вне диапазона: {self.level}")
        if self.correct < 0 or self.total < 0 or self.correct > self.total:
            raise ValueError("некорректная статистика ответов")

    @property
    def accuracy(self) -> float | None:
        if self.total < MIN_SAMPLE:
            return None
        return self.correct / self.total


def _base_center(ability: Ability) -> float:
    return float(max(ability.level, MIN_DIFFICULTY))


def center(ability: Ability) -> float:
    """Ожидаемая сложность: уровень, сдвинутый по точности последних ответов."""
    base = _base_center(ability)
    accuracy = ability.accuracy
    if accuracy is None:
        return base
    if accuracy >= STRONG_RATE:
        return min(float(MAX_DIFFICULTY), base + 0.5)
    if accuracy <= WEAK_RATE:
        return max(float(MIN_DIFFICULTY), base - 0.5)
    return base


def sigma(ability: Ability) -> float:
    """Ширина распределения: у высоких уровней разброс больше."""
    return min(2.9, 1.1 + 0.18 * center(ability))


def mixing(ability: Ability) -> tuple[float, int, int]:
    """Вероятность и диапазон «перемешивания» — вопросов вне основной полосы."""
    level = _base_center(ability)
    accuracy = ability.accuracy
    if accuracy is None:
        return BASE_MIX, max(MIN_DIFFICULTY, int(level) - 3), min(
            MAX_DIFFICULTY, int(level) + 3
        )
    if accuracy >= STRONG_RATE:
        return STRONG_MIX, MIN_DIFFICULTY, MAX_DIFFICULTY
    if accuracy <= WEAK_RATE:
        return WEAK_MIX, max(MIN_DIFFICULTY, int(level) - 4), min(
            MAX_DIFFICULTY, int(level) + 1
        )
    return BASE_MIX, max(MIN_DIFFICULTY, int(level) - 3), min(
        MAX_DIFFICULTY, int(level) + 3
    )


def difficulty_weights(ability: Ability) -> dict[int, float]:
    """Вероятности сложностей 1..10. Сумма — 1.0."""
    middle = center(ability)
    spread = sigma(ability)
    mix_share, mix_low, mix_high = mixing(ability)
    accuracy = ability.accuracy

    weights: dict[int, float] = {}
    for difficulty in range(MIN_DIFFICULTY, MAX_DIFFICULTY + 1):
        weight = math.exp(-((difficulty - middle) ** 2) / (2 * spread**2))
        if accuracy is not None and difficulty > middle:
            if accuracy <= WEAK_RATE:
                weight *= UP_PENALTY
            elif accuracy >= STRONG_RATE:
                weight *= UP_BOOST
        weights[difficulty] = (1.0 - mix_share) * weight

    per_difficulty = mix_share / (mix_high - mix_low + 1)
    for difficulty in range(mix_low, mix_high + 1):
        weights[difficulty] += per_difficulty

    total = sum(weights.values())
    return {difficulty: weight / total for difficulty, weight in weights.items()}


def shuffled_difficulties(
    ability: Ability, rng: random.Random | None = None
) -> list[int]:
    """Все сложности в порядке приоритета: сначала вероятные, потом редкие.

    Порядок нужен, чтобы «выбрать вопрос сложности X» можно было пробовать
    по очереди: если в банке нет вопросов нужной сложности, берём следующую.
    """
    weights = difficulty_weights(ability)
    pool = list(weights)
    generator = rng or random
    order: list[int] = []
    while pool:
        total = sum(weights[difficulty] for difficulty in pool)
        target = generator.random() * total
        accumulated = 0.0
        chosen = pool[-1]
        for difficulty in pool:
            accumulated += weights[difficulty]
            if target <= accumulated:
                chosen = difficulty
                break
        pool.remove(chosen)
        order.append(chosen)
    return order


def expected_points(ability: Ability) -> float:
    """Средняя цена вопроса при текущем распределении — для тестов и профиля."""
    return sum(
        weight * points_for_difficulty(difficulty)
        for difficulty, weight in difficulty_weights(ability).items()
    )
