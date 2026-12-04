from __future__ import annotations

import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update
from redis.asyncio import Redis

log = logging.getLogger(__name__)

TOO_FAST = "Слишком часто"


class ThrottlingMiddleware(BaseMiddleware):
    """Антиспам на Redis. Выполняется раньше проверки доступа.

    Не больше одного нажатия за 0.5 секунды и 20 обновлений в минуту.
    При недоступном Redis пропускает запросы: бот важнее счётчиков.
    """

    def __init__(
        self, redis: Redis, *, minute_limit: int = 20, interval_ms: int = 500
    ) -> None:
        self.redis = redis
        self.minute_limit = minute_limit
        self.interval_ms = interval_ms

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: Update,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if user is None:
            return await handler(event, data)
        try:
            allowed = await self._allowed(user.id)
        except Exception as error:  # Redis недоступен
            log.warning("антиспам недоступен: %s", error)
            return await handler(event, data)
        if allowed:
            return await handler(event, data)
        if event.callback_query is not None:
            with contextlib.suppress(Exception):
                await event.callback_query.answer(TOO_FAST)
        return None

    async def _allowed(self, user_id: int) -> bool:
        throttle_key = f"spam:{user_id}:throttle"
        fresh = await self.redis.set(throttle_key, "1", px=self.interval_ms, nx=True)
        if not fresh:
            return False
        minute_key = f"spam:{user_id}:minute"
        count = await self.redis.incr(minute_key)
        if count == 1:
            await self.redis.expire(minute_key, 60)
        return count <= self.minute_limit
