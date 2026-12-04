from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import Language
from tgbot.db.models import Order, User
from tgbot.repositories import attempts, levels, points, reviews, streaks
from tgbot.repositories import orders as orders_repo
from tgbot.rules.levels import level_title


@dataclass(slots=True)
class ProfileView:
    language: Language | None
    title: str | None
    is_new: bool
    solved: int
    correct: int
    current_streak: int
    max_streak: int
    balance: int
    orders: list[Order]
    weak_topics: list[tuple[str, int, int]]
    active_reviews: int


async def build_profile(
    session: AsyncSession,
    user: User,
    *,
    language: Language | None = None,
) -> ProfileView:
    lang = language or user.active_language
    title: str | None = None
    is_new = True
    if lang is not None:
        row = await levels.get(session, user.id, lang)
        if row is not None and row.level is not None:
            title = level_title(row.level)
            is_new = False
    solved, correct = await attempts.stats(session, user.id)
    streak = await streaks.get(session, user.id)
    balance = await points.balance(session, user.id)
    user_orders = await orders_repo.by_student(session, user.id, limit=5)
    weak = await attempts.weak_topics(session, user.id)
    active_reviews = await reviews.active_count(session, user.id)
    return ProfileView(
        language=lang,
        title=title,
        is_new=is_new,
        solved=solved,
        correct=correct,
        current_streak=streak.current_days if streak else 0,
        max_streak=streak.max_days if streak else 0,
        balance=balance,
        orders=list(user_orders),
        weak_topics=weak,
        active_reviews=active_reviews,
    )
