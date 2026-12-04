from __future__ import annotations

from collections.abc import Sequence

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from tgbot.rules.text import LETTERS

BACK = "adm:menu"


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Python", callback_data="lang:python"),
                InlineKeyboardButton(text="C#", callback_data="lang:csharp"),
            ]
        ]
    )


def options_keyboard(attempt_id: int, count: int) -> InlineKeyboardMarkup:
    row = [
        InlineKeyboardButton(
            text=LETTERS[index], callback_data=f"ans:{attempt_id}:{index}"
        )
        for index in range(count)
    ]
    return InlineKeyboardMarkup(inline_keyboard=[row])


def next_question_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Следующий вопрос", callback_data="next")]]
    )


def finish_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Закончить", callback_data="stop")]]
    )


def assessment_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=title, callback_data=f"assess:{index}")]
        for index, title in enumerate(
            (
                "Никогда не программировал",
                "Знаю основы",
                "Пишу небольшие программы",
                "Делаю свои проекты",
            )
        )
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def services_keyboard(items: Sequence[tuple[int, str, int]]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"{title} — {price} баллов", callback_data=f"svc:{sid}")]
        for sid, title, price in items
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def skip_note_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Без пожеланий", callback_data="order_note:skip")]]
    )


def report_keyboard(question_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Сообщить об ошибке", callback_data=f"report:{question_id}")]
        ]
    )
