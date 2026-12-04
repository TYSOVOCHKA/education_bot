from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tgbot.repositories import attempts
from tgbot.repositories import users as users_repo
from tgbot.rules.day import day_start_utc, moscow_day

log = logging.getLogger(__name__)

REMINDER_HOUR_MSK = 19
REMINDER_TEXT = (
    "Ты сегодня ещё не отвечал. Один вопрос занимает минуту, "
    "а серия дней и баллы ждут."
)


def seconds_until_next_reminder(now: datetime | None = None) -> float:
    now = now or datetime.now(UTC)
    day = moscow_day(now)
    target = day_start_utc(day) + timedelta(hours=REMINDER_HOUR_MSK)
    if target <= now:
        target = day_start_utc(day + timedelta(days=1)) + timedelta(hours=REMINDER_HOUR_MSK)
    return (target - now).total_seconds()


async def send_reminders(
    bot: Bot, session_factory: async_sessionmaker[AsyncSession], now: datetime | None = None
) -> int:
    """Раз в день в 19:00 по Москве напоминает тем, кто ещё не отвечал."""
    now = now or datetime.now(UTC)
    day = moscow_day(now)
    start = day_start_utc(day)
    end = day_start_utc(day + timedelta(days=1))

    async with session_factory() as session:
        candidates = [
            (student.id, student.telegram_id)
            for student in await users_repo.list_reminder_candidates(session)
        ]

    sent = 0
    for user_id, telegram_id in candidates:
        async with session_factory() as session:
            if await attempts.answered_between(
                session, user_id=user_id, start=start, end=end
            ):
                continue
            try:
                await bot.send_message(telegram_id, REMINDER_TEXT)
                sent += 1
            except TelegramForbiddenError:
                student = await users_repo.get_by_id(session, user_id)
                if student is not None:
                    await users_repo.mark_bot_blocked(session, student, now)
                log.info("ученик %s заблокировал бота", user_id)
            except Exception as error:  # сеть, лимиты Telegram
                log.warning("напоминание %s не отправлено: %s", user_id, error)
    return sent


async def reminder_loop(bot: Bot, session_factory: async_sessionmaker[AsyncSession]) -> None:
    while True:
        delay = seconds_until_next_reminder()
        log.info("следующее напоминание через %.0f с", delay)
        await asyncio.sleep(delay)
        try:
            sent = await send_reminders(bot, session_factory)
            log.info("напоминаний отправлено: %s", sent)
        except Exception:
            log.exception("напоминания не отправились")
