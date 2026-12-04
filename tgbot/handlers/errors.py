from __future__ import annotations

import contextlib
import logging

from aiogram.types import ErrorEvent

log = logging.getLogger(__name__)


async def on_error(event: ErrorEvent) -> bool:
    """Общий обработчик: логирует update_id и user_id, отвечает пользователю."""
    update = event.update
    user_id: int | None = None
    if update.message is not None and update.message.from_user is not None:
        user_id = update.message.from_user.id
    elif update.callback_query is not None and update.callback_query.from_user is not None:
        user_id = update.callback_query.from_user.id

    log.error(
        "ошибка обработки: update_id=%s user_id=%s",
        update.update_id,
        user_id,
        exc_info=event.exception,
    )

    callback = update.callback_query
    if callback is not None:
        with contextlib.suppress(Exception):
            await callback.answer("Что-то пошло не так. Попробуй ещё раз.", show_alert=True)
        return True
    message = update.message
    if message is not None:
        with contextlib.suppress(Exception):
            await message.answer("Что-то пошло не так. Попробуй ещё раз.")
    return True
