"""Проверка окружения: база, схема, Redis и банк вопросов.

Запуск: uv run python scripts/healthcheck.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import create_async_engine

from tgbot.config import load_config
from tgbot.db.models import Question, User


async def main() -> int:
    config = load_config()
    engine = create_async_engine(config.db.url())
    problems = 0
    try:
        async with engine.connect() as connection:
            print("Postgres: подключение есть")
            version = await connection.scalar(text("SELECT version_num FROM alembic_version"))
            print(f"Миграции: {version or 'не применены'}")
            users = await connection.scalar(select(func.count()).select_from(User))
            questions = await connection.scalar(
                select(func.count()).select_from(Question).where(Question.is_active.is_(True))
            )
            print(f"Пользователей: {users or 0}")
            print(f"Активных вопросов: {questions or 0}")
            if not questions:
                print("! банк вопросов пуст: запусти импорт")
                problems += 1
    except Exception as error:
        print(f"Postgres: ошибка — {error}")
        problems += 1
    finally:
        await engine.dispose()

    try:
        from redis.asyncio import Redis

        redis = Redis.from_url(config.redis.url(), decode_responses=True)
        await redis.ping()
        print("Redis: отвечает")
        await redis.aclose()
    except Exception as error:
        print(f"Redis: ошибка — {error}")
        problems += 1

    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
