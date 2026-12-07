from __future__ import annotations

from tgbot.db.enums import Language, OrderStatus, UserRole
from tgbot.db.models import Order, User
from tgbot.rules.text import LETTERS, escape, points_word
from tgbot.services.profile import ProfileView
from tgbot.services.quiz import AnswerOutcome, QuestionCard

ACCESS_DENIED = "Бот доступен по приглашению"
ACCESS_CLOSED = "Доступ к боту закрыт."


def access_denied(telegram_id: int) -> str:
    """Отказ с Telegram ID человека.

    Без ID владелец не понимает, почему `.env` «правильный», а доступ всё равно
    закрыт: в базе может лежать старый ID. Теперь ответ сам показывает, с какого
    аккаунта пришло сообщение, — остаётся сравнить с `OWNER_ID`.
    """
    return f"{ACCESS_DENIED}.\n\nВаш Telegram ID: <code>{telegram_id}</code>"

LANGUAGE_NAMES = {Language.PYTHON: "Python", Language.CSHARP: "C#"}

ORDER_STATUS_NAMES = {
    OrderStatus.NEW: "новая",
    OrderStatus.IN_PROGRESS: "в работе",
    OrderStatus.DONE: "выполнена",
    OrderStatus.CANCELLED: "отменена",
}

ROLE_NAMES = {
    UserRole.OWNER: "владелец",
    UserRole.TEACHER: "преподаватель",
    UserRole.STUDENT: "ученик",
}


def help_text(role: UserRole) -> str:
    if role is UserRole.STUDENT:
        return (
            "Кнопка «Учить» выдаёт следующий вопрос: сначала повторения, потом новые.\n"
            "За верный ответ на новый вопрос дают балл, за серию дней — бонусы.\n"
            "Ошибки возвращаются в повторение через 1, 3, 7 и 16 дней.\n"
            "Баллы тратятся на услуги преподавателя в разделе «Услуги».\n\n"
            "Пропустил день — серия начинается заново."
        )
    return (
        "«Админка» — ученики, заявки, приглашения, услуги.\n"
        "Владелец видит всех, преподаватель — только своих учеников.\n"
        "Права проверяются при каждом действии: старые кнопки не работают "
        "после перевода ученика к другому преподавателю."
    )


def greeting(user: User) -> str:
    name = escape(user.label) if user.label else "друг"
    if user.role is UserRole.STUDENT:
        return f"Привет, {name}!\n\nЗдесь ежедневные вопросы по {LANGUAGE_NAMES.get(user.active_language, 'программированию')} и баллы за них."
    return f"Привет, {name}!\n\nПанель управления — кнопка «Админка»."


def language_prompt() -> str:
    return "Выбери язык, который учишь. Уровень по каждому языку считается отдельно."


def placement_intro(language: Language, retake_in: int | None = None) -> str:
    text = (
        f"Сначала тест уровня по {LANGUAGE_NAMES[language]}: 15 вопросов.\n"
        "Тест не влияет на баллы и не тратит дневной лимит, его можно прервать и продолжить.\n\n"
        "Оцени себя, с этого начнётся сложность."
    )
    if retake_in:
        text += f"\n\nПересдать можно через {retake_in} дн."
    return text


def placement_header(number: int, total: int) -> str:
    return f"Тест уровня · вопрос {number} из {total}"


def question_header(card: QuestionCard) -> str:
    return card.topic


def answer_text(outcome: AnswerOutcome) -> str:
    if outcome.is_correct:
        head = "✅ Верно."
    else:
        head = (
            "❌ Неверно. Правильный ответ — "
            f"<b>{LETTERS[outcome.correct_index]}</b>."
        )
    parts = [head, f"<i>{escape(outcome.topic)}</i>", escape(outcome.explanation)]
    if outcome.points:
        parts.append(f"+{outcome.points} {points_word(outcome.points)} на счёт.")
    if outcome.streak_bonus:
        parts.append(
            f"+{outcome.streak_bonus} баллов за серию {outcome.streak_days} дней."
        )
    if outcome.level_delta > 0 and outcome.new_title:
        parts.append(f"Уровень вырос: {escape(outcome.new_title)}.")
    elif outcome.level_delta < 0 and outcome.new_title:
        parts.append(f"Уровень снизился: {escape(outcome.new_title)}. Это нормально, вопросы стали сложнее.")
    return "\n\n".join(parts)


def placement_result(level: int, title: str) -> str:
    return (
        f"Тест закончен. Твой уровень: <b>{escape(title)}</b>.\n"
        "Уровень показывается словами и меняется по последним ответам."
    )


def profile_text(profile: ProfileView, user: User, *, show_language: bool = True) -> str:
    lines = [f"<b>{escape(user.label or 'Ученик')}</b>"]
    if user.role is not UserRole.STUDENT:
        lines.append(f"Роль: {ROLE_NAMES[user.role]}")
    if profile.is_new or profile.title is None:
        lines.append("Уровень: тест ещё не пройден")
    else:
        lines.append(f"Уровень: {escape(profile.title)}")
    if show_language and profile.language is not None:
        lines.append(f"Язык: {LANGUAGE_NAMES[profile.language]}")
    lines.append(f"Решено вопросов: {profile.solved}")
    lines.append(f"Верных ответов: {profile.correct}")
    lines.append(f"Серия: {profile.current_streak} дн. (рекорд {profile.max_streak})")
    lines.append(f"Баллы: {profile.balance}")
    if profile.active_reviews:
        lines.append(f"Повторений в работе: {profile.active_reviews}")
    if profile.weak_topics:
        weak = ", ".join(
            f"{escape(topic)} ({wrong} из {total} ошибок)"
            for topic, wrong, total in profile.weak_topics
        )
        lines.append(f"Слабые темы: {weak}")
    if profile.orders:
        lines.append("")
        lines.append("Последние заявки:")
        for order in profile.orders:
            lines.append(
                f"• {escape(order.service_title)} — {ORDER_STATUS_NAMES[order.status]}"
            )
    return "\n".join(lines)


def student_card_text(student: User, profile: ProfileView) -> str:
    text = profile_text(profile, student)
    return f"{text}\n\nTelegram ID: {student.telegram_id}\nВнутренний ID: {student.id}"


def order_line(order: Order) -> str:
    note = f"\n   пожелание: {escape(order.student_note)}" if order.student_note else ""
    return (
        f"№{order.id} · {escape(order.service_title)} · {order.price} баллов · "
        f"{ORDER_STATUS_NAMES[order.status]}{note}"
    )


def services_text(services: list[tuple[int, str, int]], balance: int) -> str:
    if not services:
        return "Преподаватель пока не добавил услуг."
    lines = ["Услуги преподавателя:", ""]
    for _sid, title, price in services:
        lines.append(f"• {escape(title)} — {price} баллов")
    lines.append("")
    lines.append(f"У тебя {balance} баллов.")
    return "\n".join(lines)


def order_created(order: Order, balance_left: int) -> str:
    return (
        f"Заявка №{order.id} создана: {escape(order.service_title)}.\n"
        f"Списано {order.price} баллов, осталось {balance_left}.\n"
        "Преподаватель получил уведомление."
    )


def order_status_changed(order: Order) -> str:
    text = f"Заявка №{order.id} ({escape(order.service_title)}): {ORDER_STATUS_NAMES[order.status]}."
    if order.teacher_comment:
        text += f"\nКомментарий: {escape(order.teacher_comment)}"
    return text
