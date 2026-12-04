from __future__ import annotations

from aiogram import Router

from tgbot.handlers import admin, menu, orders, profile, quiz, start


def build_router() -> Router:
    """Порядок важен: диалоги с текстом раньше общих кнопок, заглушка последней."""
    root = Router(name="root")
    root.include_router(start.router)
    root.include_router(quiz.router)
    root.include_router(orders.router)
    root.include_router(profile.router)
    root.include_router(admin.build_router())
    root.include_router(menu.router)
    root.include_router(fallback_router())
    return root


def fallback_router() -> Router:
    from tgbot.handlers import fallback

    return fallback.router
