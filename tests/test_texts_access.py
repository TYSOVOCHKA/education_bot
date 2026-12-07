"""Отказ в доступе должен показывать Telegram ID — иначе причину не найти."""

from __future__ import annotations

from tgbot.texts import ACCESS_DENIED, access_denied


def test_access_denied_starts_with_known_text() -> None:
    text = access_denied(796144046)
    assert text.startswith(ACCESS_DENIED)


def test_access_denied_contains_telegram_id() -> None:
    assert "796144046" in access_denied(796144046)
    assert "123456789" in access_denied(123456789)
