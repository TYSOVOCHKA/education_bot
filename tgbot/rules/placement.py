from __future__ import annotations

# Варианты самооценки и стартовая сложность вступительного теста.
SELF_ASSESSMENT: tuple[tuple[str, int], ...] = (
    ("Никогда не программировал", 1),
    ("Знаю основы", 3),
    ("Пишу небольшие программы", 5),
    ("Делаю свои проекты", 8),
)

PLACEMENT_QUESTIONS = 15
MIN_DIFFICULTY = 1
MAX_DIFFICULTY = 10
# Итоговый уровень: сложность, где не меньше 2 верных и не меньше 60% верных.
MIN_CORRECT_FOR_LEVEL = 2
MIN_RATE_FOR_LEVEL = 0.6


def start_difficulty(self_assessment_index: int) -> int:
    if not 0 <= self_assessment_index < len(SELF_ASSESSMENT):
        raise ValueError("неизвестный вариант самооценки")
    return SELF_ASSESSMENT[self_assessment_index][1]


def adjust_difficulty(current: int, is_correct: bool) -> int:
    step = 1 if is_correct else -1
    return max(MIN_DIFFICULTY, min(MAX_DIFFICULTY, current + step))


def final_level(stats: dict[int, tuple[int, int]]) -> int:
    """Итог теста. stats: сложность -> (верных, всего).

    Берётся наибольшая сложность, где не меньше 2 верных ответов и не меньше 60%
    верных. Если такой нет — уровень 0.
    """
    best = 0
    for difficulty, (correct, total) in stats.items():
        if total <= 0:
            continue
        if correct >= MIN_CORRECT_FOR_LEVEL and correct / total >= MIN_RATE_FOR_LEVEL:
            best = max(best, difficulty)
    return best
