from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MOSCOW = ZoneInfo("Europe/Moscow")


def moscow_day(moment: datetime) -> date:
    """День по Москве для момента времени. В базе время хранится в UTC.

    Наивное время не принимаем: непонятно, в каком поясе его читать.
    """
    if moment.tzinfo is None:
        raise ValueError("нужен datetime с часовым поясом")
    return moment.astimezone(MOSCOW).date()


def day_start_utc(day: date) -> datetime:
    """Начало дня по Москве в UTC: 00:00 MSK = 21:00 UTC предыдущего дня."""
    return datetime.combine(day, time.min, tzinfo=MOSCOW).astimezone(UTC)


def days_between(earlier: date, later: date) -> int:
    return (later - earlier).days


def add_days(day: date, days: int) -> date:
    return day + timedelta(days=days)
