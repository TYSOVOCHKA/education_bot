from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from tgbot.db.enums import UserRole

BTN_LEARN = "Учить"
BTN_PROFILE = "Мой профиль"
BTN_SERVICES = "Услуги"
BTN_ADMIN = "Админка"
BTN_HELP = "Помощь"
BTN_CHANGE_LANGUAGE = "Сменить язык"


def main_menu(role: UserRole) -> ReplyKeyboardMarkup:
    if role is UserRole.STUDENT:
        rows = [
            [KeyboardButton(text=BTN_LEARN)],
            [KeyboardButton(text=BTN_PROFILE), KeyboardButton(text=BTN_SERVICES)],
            [KeyboardButton(text=BTN_CHANGE_LANGUAGE), KeyboardButton(text=BTN_HELP)],
        ]
    else:
        rows = [
            [KeyboardButton(text=BTN_ADMIN)],
            [KeyboardButton(text=BTN_PROFILE), KeyboardButton(text=BTN_HELP)],
        ]
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True)
