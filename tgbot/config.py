from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class BaseEnv(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )


class TgBot(BaseEnv):
    """Настройки самого бота."""

    bot_token: SecretStr
    owner_id: int
    proxy_url: str | None = None

    @property
    def token(self) -> str:
        return self.bot_token.get_secret_value()

    @field_validator("proxy_url")
    @classmethod
    def normalize_proxy(cls, value: str | None) -> str | None:
        """`127.0.0.1:1443` тоже принимаем: без схемы aiogram падает.

        Домашний прокси обычно HTTP, поэтому схему по умолчанию ставим http.
        Для socks5 писать явно: `socks5://127.0.0.1:1080`.
        """
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if "://" not in cleaned:
            return f"http://{cleaned}"
        return cleaned


class DbConfig(BaseEnv):
    """Настройки PostgreSQL."""

    db_host: str = "127.0.0.1"
    db_port: int = 5432
    db_user: str
    db_password: SecretStr
    db_name: str

    def url(self, driver: str = "postgresql+asyncpg") -> URL:
        return URL.create(
            drivername=driver,
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )


class RedisConfig(BaseEnv):
    """Настройки Redis: там живут антиспам-счётчики."""

    redis_host: str = "127.0.0.1"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: SecretStr | None = None

    def url(self) -> str:
        auth = ""
        if self.redis_password is not None:
            auth = f":{self.redis_password.get_secret_value()}@"
        return f"redis://{auth}{self.redis_host}:{self.redis_port}/{self.redis_db}"


@dataclass(frozen=True, slots=True)
class Config:
    tg_bot: TgBot
    db: DbConfig
    redis: RedisConfig


def load_config() -> Config:
    return Config(tg_bot=TgBot(), db=DbConfig(), redis=RedisConfig())  # type: ignore[call-arg]
