from datetime import UTC, date, datetime

import pytest

from tgbot.rules.day import day_start_utc, moscow_day


def test_moscow_day_after_midnight_msk() -> None:
    # 22:00 UTC 1 января — это 01:00 2 января по Москве.
    assert moscow_day(datetime(2026, 1, 1, 22, 0, tzinfo=UTC)) == date(2026, 1, 2)


def test_moscow_day_before_midnight_msk() -> None:
    assert moscow_day(datetime(2026, 1, 1, 20, 59, tzinfo=UTC)) == date(2026, 1, 1)


def test_day_start_is_previous_evening_in_utc() -> None:
    assert day_start_utc(date(2026, 12, 4)) == datetime(2026, 12, 3, 21, 0, tzinfo=UTC)


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValueError):
        moscow_day(datetime(2026, 1, 1, 12, 0))
