"""У каждой кнопки должен быть обработчик.

Иначе aiogram пишет в лог «Update is not handled», а для пользователя кнопка
просто ничего не делает — так и случилось с самооценкой перед тестом уровня
(`assess:0`): клавиатура была, обработчика не было.
"""

from __future__ import annotations

from pathlib import Path

from tgbot.keyboards.inline import (
    assessment_keyboard,
    finish_keyboard,
    language_keyboard,
    next_question_keyboard,
    options_keyboard,
    report_keyboard,
    services_keyboard,
    skip_note_keyboard,
)

HANDLERS_DIR = Path(__file__).resolve().parent.parent / "tgbot" / "handlers"
HANDLER_LINES = [
    line
    for path in HANDLERS_DIR.rglob("*.py")
    for line in path.read_text(encoding="utf-8").splitlines()
    if "callback_query" in line
]


def keyboard_callbacks() -> list[str]:
    keyboards = [
        assessment_keyboard(),
        finish_keyboard(),
        language_keyboard(),
        next_question_keyboard(),
        options_keyboard(attempt_id=1, count=3),
        report_keyboard(1),
        services_keyboard([(1, "Услуга", 10)]),
        skip_note_keyboard(),
    ]
    return [
        str(button.callback_data)
        for keyboard in keyboards
        for row in keyboard.inline_keyboard
        for button in row
        if button.callback_data
    ]


def is_handled(callback_data: str) -> bool:
    prefix = callback_data.split(":", 1)[0]
    return any(
        callback_data in line or f"{prefix}:" in line for line in HANDLER_LINES
    )


def test_every_inline_button_has_handler() -> None:
    missing = [data for data in keyboard_callbacks() if not is_handled(data)]
    assert not missing, f"нет обработчика для кнопок: {missing}"


def test_assessment_buttons_are_wired() -> None:
    assert is_handled("assess:0")
    assert is_handled("assess:3")
