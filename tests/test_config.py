from __future__ import annotations

import pytest

from tgbot.config import TgBot


def build(**env: str) -> TgBot:
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("BOT_TOKEN", "123:abc")
        patch.setenv("OWNER_ID", "1")
        patch.delenv("PROXY_URL", raising=False)
        for key, value in env.items():
            patch.setenv(key, value)
        # _env_file=None: не подхватываем локальный .env, иначе тест зависит
        # от машины разработчика (дома в PROXY_URL прописан прокси).
        return TgBot(_env_file=None)  # type: ignore[call-arg]


def test_proxy_without_scheme_becomes_http() -> None:
    assert build(PROXY_URL="127.0.0.1:1443").proxy_url == "http://127.0.0.1:1443"


def test_proxy_with_scheme_kept() -> None:
    assert build(PROXY_URL="socks5://127.0.0.1:1080").proxy_url == "socks5://127.0.0.1:1080"


def test_empty_proxy_is_none() -> None:
    assert build(PROXY_URL="   ").proxy_url is None


def test_missing_proxy_is_none() -> None:
    assert build().proxy_url is None
