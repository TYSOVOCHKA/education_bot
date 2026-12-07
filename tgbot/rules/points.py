"""Баллы за ответ: чем сложнее вопрос, тем дороже, но не больше восьми."""

from __future__ import annotations

from tgbot.rules.placement import MAX_DIFFICULTY, MIN_DIFFICULTY

MAX_POINTS_PER_ANSWER = 8


def points_for_difficulty(difficulty: int) -> int:
    """Цена вопроса: равна сложности, но ограничена восемью баллами.

    Сложность 1 → 1 балл, 5 → 5, 8, 9 и 10 → 8. Ограничение сверху нужно,
    чтобы один дорогой вопрос не заменял половину дневной нормы.
    """
    if not MIN_DIFFICULTY <= difficulty <= MAX_DIFFICULTY:
        raise ValueError(
            f"сложность вне диапазона {MIN_DIFFICULTY}..{MAX_DIFFICULTY}: {difficulty}"
        )
    return min(difficulty, MAX_POINTS_PER_ANSWER)
