from __future__ import annotations

from aiogram import Router

from tgbot.handlers.admin import catalog, invites, orders, panel, questions, teachers


def build_router() -> Router:
    root = Router(name="admin")
    root.include_router(panel.router)
    root.include_router(orders.router)
    root.include_router(invites.router)
    root.include_router(catalog.router)
    root.include_router(questions.router)
    root.include_router(teachers.router)
    return root


__all__ = ["build_router"]
