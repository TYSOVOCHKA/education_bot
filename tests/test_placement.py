import pytest

from tgbot.rules.placement import (
    SELF_ASSESSMENT,
    adjust_difficulty,
    final_level,
    start_difficulty,
)


def test_self_assessment_map() -> None:
    assert [start_difficulty(i) for i in range(4)] == [1, 3, 5, 8]
    assert len(SELF_ASSESSMENT) == 4


def test_unknown_assessment() -> None:
    with pytest.raises(ValueError):
        start_difficulty(4)


def test_difficulty_moves_with_answer() -> None:
    assert adjust_difficulty(5, True) == 6
    assert adjust_difficulty(5, False) == 4
    assert adjust_difficulty(10, True) == 10
    assert adjust_difficulty(1, False) == 1


def test_final_level_needs_two_correct_and_sixty_percent() -> None:
    assert final_level({1: (4, 4)}) == 1
    # На сложности 2 верен один ответ — уровень не поднимает.
    assert final_level({1: (4, 4), 2: (1, 1)}) == 1
    # 2 из 3 — это 66%, уровень 2.
    assert final_level({1: (4, 4), 2: (2, 3)}) == 2
    # 2 из 4 — 50%, не подходит.
    assert final_level({1: (4, 4), 2: (2, 4)}) == 1
    assert final_level({1: (4, 4), 2: (3, 4)}) == 2


def test_final_level_zero_without_eligible_difficulty() -> None:
    assert final_level({}) == 0
    assert final_level({1: (1, 3)}) == 0
    assert final_level({5: (0, 2)}) == 0


def test_final_level_takes_highest() -> None:
    stats = {1: (3, 3), 2: (3, 3), 3: (3, 3), 4: (2, 2), 5: (1, 2)}
    assert final_level(stats) == 4
