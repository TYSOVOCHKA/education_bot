from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from redis.asyncio import Redis

from tgbot.config import Config, load_config
from tgbot.db.engine import create_engine, create_session_factory
from tgbot.handlers import build_router
from tgbot.handlers.errors import on_error
from tgbot.middlewares.access import AccessMiddleware
from tgbot.middlewares.db import DbSessionMiddleware
from tgbot.middlewares.throttling import ThrottlingMiddleware
from tgbot.repositories import questions as questions_repo
from tgbot.scheduler import reminder_loop
from tgbot.services import registration
from tgbot.services.importer import import_directory

log = logging.getLogger(__name__)

QUESTIONS_DIR = Path(__file__).resolve().parent / "data" / "questions"


async def ensure_questions(session) -> None:
    """Пустая база после первого запуска: загружает банк из образа.

    Импорт идёт по external_key, поэтому повторный запуск ничего не дублирует.
    """
    if await questions_repo.count_active(session) > 0:
        return
    result = await import_directory(session, QUESTIONS_DIR)
    log.info(
        "банк вопросов загружен: создано %s, обновлено %s, ошибок %s",
        result.created,
        result.updated,
        len(result.errors),
    )
    for error in result.errors[:5]:
        log.warning("импорт вопросов: %s", error)


def build_bot(config: Config) -> Bot:
    session = AiohttpSession(proxy=config.tg_bot.proxy_url or None)
    return Bot(
        token=config.tg_bot.token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def build_dispatcher(config: Config, session_factory, redis: Redis) -> Dispatcher:
    dp = Dispatcher(storage=MemoryStorage())
    # Порядок из SPEC: антиспам, доступ, сессия базы.
    dp.update.outer_middleware(ThrottlingMiddleware(redis))
    dp.update.outer_middleware(
        AccessMiddleware(session_factory, config.tg_bot.owner_id)
    )
    dp.update.outer_middleware(DbSessionMiddleware(session_factory))
    dp.include_router(build_router())
    dp.errors.register(on_error)
    return dp


async def check_telegram(bot: Bot, proxy: str | None) -> None:
    """Ранняя проверка связи: без неё падение настройки выглядит как трейсбек."""
    try:
        me = await bot.get_me(request_timeout=15)
    except TelegramUnauthorizedError:
        log.error("Telegram не принял BOT_TOKEN. Проверь токен в .env")
        raise SystemExit(3) from None
    except Exception as error:  # сеть, прокси, TLS
        log.error(
            "Не удалось подключиться к Telegram: %s: %s\n"
            "Прокси из .env: %s\n"
            "Проверь VPN и PROXY_URL (http:// или socks5://). Диагностика: "
            "uv run python scripts/check_telegram.py",
            type(error).__name__,
            error,
            proxy or "не задан",
        )
        raise SystemExit(2) from None
    log.info("подключение к Telegram: @%s", me.username)


async def run() -> None:
    config = load_config()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    engine = create_engine(config.db)
    session_factory = create_session_factory(engine)
    redis = Redis.from_url(config.redis.url(), decode_responses=True)
    try:
        await redis.ping()
        log.info("Redis отвечает")
    except Exception as error:
        log.warning("Redis недоступен, антиспам отключён: %s", error)

    async with session_factory() as session:
        owner = await registration.bootstrap_owner(session, config.tg_bot.owner_id)
        log.info("владелец в базе: %s", owner.telegram_id)

    async with session_factory() as session:
        await ensure_questions(session)

    bot = build_bot(config)
    dp = build_dispatcher(config, session_factory, redis)
    reminders = asyncio.create_task(reminder_loop(bot, session_factory))

    try:
        await check_telegram(bot, config.tg_bot.proxy_url)
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        reminders.cancel()
        with suppress(asyncio.CancelledError):
            await reminders
        await bot.session.close()
        await redis.aclose()
        await engine.dispose()


def main() -> None:
    asyncio.run(run())


if __name__ == "__main__":
    main()
