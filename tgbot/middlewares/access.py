from __future__ import annotations

import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tgbot.db.enums import UserStatus
from tgbot.repositories import users as users_repo
from tgbot.texts import ACCESS_CLOSED, access_denied

log = logging.getLogger(__name__)


class AccessMiddleware(BaseMiddleware):
    """Загружает пользователя и проверяет доступ.

    Без действующего приглашения доступен единственный ответ: «Бот доступен по приглашению».
    """

    def __init__(
        self, session_factory: async_sessionmaker[AsyncSession], owner_id: int
    ) -> None:
        self.session_factory = session_factory
        self.owner_id = owner_id

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None:
            return await handler(event, data)

        async with self.session_factory() as session:
            user = await users_repo.get_by_telegram_id(session, tg_user.id)
            if user is None and tg_user.id == self.owner_id:
                user = await users_repo.ensure_owner(session, self.owner_id)
                await session.commit()
        data["db_user"] = user

        if user is None:
            if _is_start(event):
                # /start с валидным кодом ещё может закончиться регистрацией.
                return await handler(event, data)
            # В логах остаётся ID: `docker compose logs bot | grep отказ`.
            log.info("отказ в доступе: telegram_id=%s (OWNER_ID=%s)", tg_user.id, self.owner_id)
            await _refuse(event, data, access_denied(tg_user.id))
            return None
        if user.status is UserStatus.BLOCKED:
            await _refuse(event, data, ACCESS_CLOSED)
            return None
        return await handler(event, data)


def _is_start(event: Update) -> bool:
    message = event.message
    return bool(message and message.text and message.text.startswith("/start"))


async def _refuse(event: Update, data: dict[str, Any], text: str) -> None:
    bot = data.get("bot")
    callback = event.callback_query
    if callback is not None:
        with contextlib.suppress(Exception):
            await callback.answer(text, show_alert=True)
        return
    if bot is not None and event.message is not None:
        with contextlib.suppress(Exception):
            await bot.send_message(event.message.chat.id, text)
