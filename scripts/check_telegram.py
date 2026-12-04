"""Проверка связи с Telegram и подбор рабочей схемы прокси.

Запуск: uv run python scripts/check_telegram.py

Скрипт ничего не меняет: только getMe и отчёт. Если прокси в .env записан как
`127.0.0.1:1443`, проверяются варианты http:// и socks5:// — видно, какой
протокол действительно туннелирует.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramNetworkError, TelegramUnauthorizedError

from tgbot.config import load_config


async def probe(token: str, proxy: str | None) -> tuple[bool, str]:
    session = AiohttpSession(proxy=proxy)
    bot = Bot(token=token, session=session)
    try:
        me = await bot.get_me(request_timeout=15)
        return True, f"@{me.username}"
    except TelegramUnauthorizedError:
        return False, "Telegram отклонил токен (сеть при этом работает)"
    except TelegramNetworkError as error:
        return False, f"нет соединения: {error}"
    except Exception as error:  # прокси ответил не по протоколу
        return False, f"{type(error).__name__}: {error}"
    finally:
        await bot.session.close()


def variants(configured: str | None) -> list[str | None]:
    if not configured:
        return [None]
    host = configured.split("://", 1)[1] if "://" in configured else configured
    result: list[str | None] = [configured]
    for scheme in ("http", "socks5"):
        candidate = f"{scheme}://{host}"
        if candidate not in result:
            result.append(candidate)
    return result


async def main() -> int:
    config = load_config()
    configured = config.tg_bot.proxy_url
    print(f"PROXY_URL в .env: {configured or 'не задан'}")
    print()

    for proxy in variants(configured):
        name = proxy or "без прокси"
        print(f"Проверяю {name} ...")
        ok, detail = await probe(config.tg_bot.token, proxy)
        print(f"  {'ок' if ok else 'нет'}: {detail}")
        if ok:
            print()
            print(f"Рабочий вариант: PROXY_URL={proxy or ''}")
            return 0

    print()
    print("Ни один вариант не прошёл. Что проверить:")
    print("  1. Включён ли VPN/прокси-клиент и тот ли это порт.")
    print("  2. Доступен ли api.telegram.org через него (curl, браузер).")
    print("  3. Правильная ли схема: http:// или socks5://.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
