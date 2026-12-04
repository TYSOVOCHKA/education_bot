from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy import (
    text as sa_text,  # поле Question.text перекрывает имя text внутри класса
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from tgbot.db.enums import (
    AttemptKind,
    Language,
    OrderStatus,
    PlacementStatus,
    PointReason,
    ReportStatus,
    ReviewStatus,
    UserRole,
    UserStatus,
)


class Base(DeclarativeBase):
    # datetime без настройки дал бы TIMESTAMP WITHOUT TIME ZONE, а SPEC требует timestamptz.
    type_annotation_map = {datetime: DateTime(timezone=True)}


def pg_enum(enum_cls: type[Any], name: str) -> Enum:
    """Одна фабрика enum-колонок: без values_callable в базу уходят ИМЕНА членов."""
    return Enum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e])


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    role: Mapped[UserRole] = mapped_column(pg_enum(UserRole, "user_role"), nullable=False)
    status: Mapped[UserStatus] = mapped_column(
        pg_enum(UserStatus, "user_status"), nullable=False, server_default=sa_text("'active'")
    )
    label: Mapped[str | None] = mapped_column(Text)
    teacher_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"), index=True
    )
    active_language: Mapped[Language | None] = mapped_column(pg_enum(Language, "language"))
    bot_blocked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "role <> 'student' OR teacher_id IS NOT NULL", name="ck_users_student_has_teacher"
        ),
        Index(
            "uq_users_single_owner",
            "role",
            unique=True,
            postgresql_where=sa_text("role = 'owner'"),
        ),
    )


class LanguageLevel(Base):
    __tablename__ = "language_levels"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), primary_key=True
    )
    language: Mapped[Language] = mapped_column(pg_enum(Language, "language"), primary_key=True)
    level: Mapped[int | None] = mapped_column(SmallInteger)
    level_changed_at: Mapped[datetime | None]
    last_placement_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint("level IS NULL OR level BETWEEN 0 AND 10", name="ck_levels_range"),
    )


class PlacementRun(Base):
    __tablename__ = "placement_runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    language: Mapped[Language] = mapped_column(pg_enum(Language, "language"), nullable=False)
    self_assessment: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    current_difficulty: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    status: Mapped[PlacementStatus] = mapped_column(
        pg_enum(PlacementStatus, "placement_status"),
        nullable=False,
        server_default=sa_text("'in_progress'"),
    )
    result_level: Mapped[int | None] = mapped_column(SmallInteger)
    started_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    finished_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint(
            "current_difficulty BETWEEN 1 AND 10", name="ck_placement_difficulty_range"
        ),
        CheckConstraint(
            "result_level IS NULL OR result_level BETWEEN 0 AND 10",
            name="ck_placement_result_range",
        ),
        Index(
            "uq_placement_runs_in_progress",
            "user_id",
            unique=True,
            postgresql_where=sa_text("status = 'in_progress'"),
        ),
    )


class Question(Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    external_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    language: Mapped[Language] = mapped_column(pg_enum(Language, "language"), nullable=False)
    difficulty: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    topic: Mapped[str] = mapped_column(Text, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    code: Mapped[str | None] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text("true"))
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("difficulty BETWEEN 1 AND 10", name="ck_questions_difficulty_range"),
        Index("ix_questions_language_difficulty", "language", "difficulty", "is_active"),
    )


class QuestionOption(Base):
    __tablename__ = "question_options"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("questions.id"), nullable=False
    )
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)

    __table_args__ = (
        UniqueConstraint("question_id", "position", name="uq_question_options_position"),
        Index(
            "uq_question_options_correct",
            "question_id",
            unique=True,
            postgresql_where=sa_text("is_correct"),
        ),
    )


class Attempt(Base):
    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("questions.id"), nullable=False
    )
    kind: Mapped[AttemptKind] = mapped_column(
        pg_enum(AttemptKind, "attempt_kind"), nullable=False
    )
    local_day: Mapped[date] = mapped_column(Date, nullable=False)
    slot: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    placement_run_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("placement_runs.id")
    )
    option_order: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger), nullable=False)
    selected_option_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("question_options.id")
    )
    is_correct: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    answered_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint(
            "(kind = 'placement') = (placement_run_id IS NOT NULL)",
            name="ck_attempts_placement_run",
        ),
        CheckConstraint(
            "(kind = 'placement' AND slot BETWEEN 1 AND 15)"
            " OR (kind <> 'placement' AND slot BETWEEN 1 AND 5)",
            name="ck_attempts_slot_range",
        ),
        Index(
            "uq_attempts_day_slot",
            "user_id",
            "local_day",
            "kind",
            "slot",
            unique=True,
            postgresql_where=sa_text("kind IN ('daily', 'review')"),
        ),
        Index(
            "uq_attempts_one_open",
            "user_id",
            unique=True,
            postgresql_where=sa_text("answered_at IS NULL"),
        ),
        Index(
            "uq_attempts_placement_slot",
            "placement_run_id",
            "slot",
            unique=True,
            postgresql_where=sa_text("placement_run_id IS NOT NULL"),
        ),
        Index(
            "uq_attempts_placement_question",
            "placement_run_id",
            "question_id",
            unique=True,
            postgresql_where=sa_text("placement_run_id IS NOT NULL"),
        ),
        Index("ix_attempts_user_question", "user_id", "question_id"),
        Index("ix_attempts_user_answered", "user_id", "answered_at"),
    )


class ReviewItem(Base):
    __tablename__ = "review_items"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), primary_key=True
    )
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("questions.id"), primary_key=True
    )
    stage: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    due_at: Mapped[datetime] = mapped_column(nullable=False)
    status: Mapped[ReviewStatus] = mapped_column(
        pg_enum(ReviewStatus, "review_status"),
        nullable=False,
        server_default=sa_text("'active'"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint("stage BETWEEN 0 AND 4", name="ck_review_items_stage_range"),
        Index(
            "ix_review_items_due",
            "user_id",
            "due_at",
            postgresql_where=sa_text("status = 'active'"),
        ),
    )


class Streak(Base):
    __tablename__ = "streaks"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), primary_key=True
    )
    current_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    max_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default=sa_text("0"))
    last_active_day: Mapped[date | None] = mapped_column(Date)
    series_started_on: Mapped[date | None] = mapped_column(Date)

    __table_args__ = (
        CheckConstraint("current_days >= 0 AND max_days >= 0", name="ck_streaks_nonnegative"),
    )


class Service(Base):
    __tablename__ = "services"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    teacher_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=sa_text("true"))

    __table_args__ = (
        CheckConstraint("price > 0", name="ck_services_price_positive"),
        Index("ix_services_teacher", "teacher_id", "is_active"),
    )


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    student_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    service_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("services.id"), nullable=False)
    service_title: Mapped[str] = mapped_column(Text, nullable=False)
    price: Mapped[int] = mapped_column(Integer, nullable=False)
    student_note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[OrderStatus] = mapped_column(
        pg_enum(OrderStatus, "order_status"),
        nullable=False,
        server_default=sa_text("'new'"),
    )
    teacher_comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    updated_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))

    __table_args__ = (
        CheckConstraint(
            "student_note IS NULL OR char_length(student_note) <= 500",
            name="ck_orders_note_length",
        ),
        CheckConstraint(
            "status <> 'cancelled' OR teacher_comment IS NOT NULL",
            name="ck_orders_cancel_comment",
        ),
        CheckConstraint("price > 0", name="ck_orders_price_positive"),
        Index("ix_orders_status_created", "status", "created_at"),
        Index("ix_orders_student", "student_id"),
    )


class PointTransaction(Base):
    __tablename__ = "point_transactions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[PointReason] = mapped_column(pg_enum(PointReason, "point_reason"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    attempt_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("attempts.id"))
    order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("orders.id"))
    created_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())

    __table_args__ = (
        CheckConstraint("amount <> 0", name="ck_point_tx_amount_nonzero"),
        CheckConstraint(
            "reason <> 'manual' OR comment IS NOT NULL", name="ck_point_tx_manual_comment"
        ),
        Index("ix_point_tx_user", "user_id"),
    )


class Invite(Base):
    __tablename__ = "invites"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    role: Mapped[UserRole] = mapped_column(pg_enum(UserRole, "user_role"), nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    teacher_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    created_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(nullable=False)
    used_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]

    __table_args__ = (
        CheckConstraint("role <> 'owner'", name="ck_invites_role_not_owner"),
        CheckConstraint(
            "role <> 'student' OR teacher_id IS NOT NULL", name="ck_invites_student_has_teacher"
        ),
    )


class QuestionReport(Base):
    __tablename__ = "question_reports"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("questions.id"), nullable=False
    )
    reporter_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[ReportStatus] = mapped_column(
        pg_enum(ReportStatus, "report_status"),
        nullable=False,
        server_default=sa_text("'open'"),
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())
    resolved_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))

    __table_args__ = (Index("ix_question_reports_status", "status", "created_at"),)


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    actor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str | None] = mapped_column(String(32))
    target_id: Mapped[int | None] = mapped_column(BigInteger)
    details: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(nullable=False, server_default=func.now())

    __table_args__ = (Index("ix_audit_actor_created", "actor_id", "created_at"),)
