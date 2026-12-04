from __future__ import annotations

LEVEL_TITLES: tuple[str, ...] = (
    "Только начинаю",
    "Новичок",
    "Знаком с основами",
    "Уверенный новичок",
    "Ученик",
    "Практик",
    "Уверенный практик",
    "Продвинутый",
    "Разработчик",
    "Сильный разработчик",
    "Самостоятельный профи",
)

MIN_LEVEL = 0
MAX_LEVEL = 10
# Сколько последних ответов текущей сложности смотрим при пересчёте уровня.
LEVEL_WINDOW = 20
LEVEL_UP_RATE = 0.8
LEVEL_DOWN_RATE = 0.4


def level_title(level: int) -> str:
    if not MIN_LEVEL <= level <= MAX_LEVEL:
        raise ValueError(f"уровень вне диапазона: {level}")
    return LEVEL_TITLES[level]


def difficulty_for_level(level: int) -> int:
    """Сложность вопросов для уровня. Ученик уровня 0 получает сложность 1."""
    return max(level, 1)


def next_level(level: int, correct: int, total: int) -> int:
    """Новый уровень по последним ответам. Пока ответов меньше 20 — без изменений."""
    if correct < 0 or correct > total:
        raise ValueError("верных ответов не может быть больше общего числа")
    if total < LEVEL_WINDOW:
        return level
    rate = correct / total
    if rate >= LEVEL_UP_RATE:
        return min(MAX_LEVEL, level + 1)
    if rate <= LEVEL_DOWN_RATE:
        return max(MIN_LEVEL, level - 1)
    return level
