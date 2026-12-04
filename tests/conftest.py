from __future__ import annotations

import asyncio

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from tgbot.config import DbConfig
from tgbot.db.models import Base

TEST_DB = "edu_bot_test"


async def _ensure_database(config: DbConfig) -> None:
    connection = await asyncpg.connect(
        host=config.db_host,
        port=config.db_port,
        user=config.db_user,
        password=config.db_password.get_secret_value(),
        database="postgres",
    )
    try:
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB
        )
        if not exists:
            await connection.execute(f'CREATE DATABASE "{TEST_DB}"')
    finally:
        await connection.close()


def _test_url(config: DbConfig) -> URL:
    return URL.create(
        drivername="postgresql+asyncpg",
        username=config.db_user,
        password=config.db_password.get_secret_value(),
        host=config.db_host,
        port=config.db_port,
        database=TEST_DB,
    )


@pytest.fixture(scope="session")
def db_config() -> DbConfig:
    config = DbConfig()  # type: ignore[call-arg]
    try:
        asyncio.run(_ensure_database(config))
    except Exception as error:  # pragma: no cover - тесты без базы
        pytest.skip(f"Postgres недоступен: {error}")
    return config


@pytest_asyncio.fixture
async def engine(db_config: DbConfig):
    engine = create_async_engine(_test_url(db_config))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session(engine):
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with factory() as session:
        yield session
