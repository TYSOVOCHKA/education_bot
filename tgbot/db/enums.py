from __future__ import annotations

from enum import StrEnum


class UserRole(StrEnum):
    OWNER = "owner"
    TEACHER = "teacher"
    STUDENT = "student"


class UserStatus(StrEnum):
    ACTIVE = "active"
    BLOCKED = "blocked"


class Language(StrEnum):
    PYTHON = "python"
    CSHARP = "csharp"


class AttemptKind(StrEnum):
    DAILY = "daily"
    REVIEW = "review"
    PLACEMENT = "placement"


class PlacementStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    FINISHED = "finished"


class ReviewStatus(StrEnum):
    ACTIVE = "active"
    DONE = "done"


class PointReason(StrEnum):
    ANSWER = "answer"
    STREAK_BONUS = "streak_bonus"
    ORDER_SPEND = "order_spend"
    ORDER_REFUND = "order_refund"
    MANUAL = "manual"


class OrderStatus(StrEnum):
    NEW = "new"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"


class ReportStatus(StrEnum):
    OPEN = "open"
    FIXED = "fixed"
    REJECTED = "rejected"
