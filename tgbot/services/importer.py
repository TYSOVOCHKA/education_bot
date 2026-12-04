from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from tgbot.db.enums import Language
from tgbot.repositories import questions as questions_repo
from tgbot.repositories.questions import QuestionInput
from tgbot.rules.text import MAX_OPTIONS, MIN_OPTIONS, render_question

TELEGRAM_MESSAGE_LIMIT = 4096
MAX_OPTIONS_IN_BANK = MAX_OPTIONS


@dataclass(slots=True)
class ImportResult:
    created: int = 0
    updated: int = 0
    errors: list[str] = field(default_factory=list)

    @property
    def total(self) -> int:
        return self.created + self.updated


def _validate(raw: dict[str, Any], language: Language) -> list[str]:
    problems: list[str] = []
    key = raw.get("external_key")
    if not isinstance(key, str) or not key.strip():
        problems.append("пустой external_key")
    if raw.get("language") not in (None, language.value):
        problems.append("язык вопроса не совпадает с файлом")
    difficulty = raw.get("difficulty")
    if not isinstance(difficulty, int) or not 1 <= difficulty <= 10:
        problems.append("сложность должна быть целым числом от 1 до 10")
    for field_name in ("topic", "text", "explanation"):
        value = raw.get(field_name)
        if not isinstance(value, str) or not value.strip():
            problems.append(f"пустое поле {field_name}")
    code = raw.get("code")
    if code is not None and not isinstance(code, str):
        problems.append("code должен быть строкой или null")

    options = raw.get("options")
    if not isinstance(options, list) or not MIN_OPTIONS <= len(options) <= MAX_OPTIONS_IN_BANK:
        problems.append(f"вариантов должно быть от {MIN_OPTIONS} до {MAX_OPTIONS_IN_BANK}")
        return problems
    correct = 0
    for option in options:
        if not isinstance(option, dict):
            problems.append("вариант должен быть объектом")
            continue
        if not isinstance(option.get("text"), str) or not option["text"].strip():
            problems.append("пустой текст варианта")
        if not isinstance(option.get("is_correct"), bool):
            problems.append("is_correct должен быть true или false")
        elif option["is_correct"]:
            correct += 1
    if correct != 1:
        problems.append("верный вариант должен быть ровно один")
    return problems


def _rendered_length(raw: dict[str, Any], language: Language) -> int:
    options = [str(option.get("text", "")) for option in raw.get("options", [])]
    return len(
        render_question(
            text=str(raw.get("text", "")),
            code=raw.get("code"),
            language=language.value,
            options=options,
        )
    )


async def import_payload(
    session: AsyncSession, payload: dict[str, Any], *, source: str = "<inline>"
) -> ImportResult:
    result = ImportResult()
    language_value = payload.get("language")
    try:
        language = Language(language_value)
    except ValueError:
        result.errors.append(f"{source}: неизвестный язык {language_value!r}")
        return result

    raw_questions = payload.get("questions")
    if not isinstance(raw_questions, list):
        result.errors.append(f"{source}: нет списка questions")
        return result

    seen: set[str] = set()
    for index, raw in enumerate(raw_questions, start=1):
        if not isinstance(raw, dict):
            result.errors.append(f"{source} #{index}: вопрос должен быть объектом")
            continue
        key = str(raw.get("external_key") or f"#{index}")
        problems = _validate(raw, language)
        if key in seen:
            problems.append("повтор external_key внутри файла")
        if _rendered_length(raw, language) > TELEGRAM_MESSAGE_LIMIT:
            problems.append("вопрос не помещается в сообщение Telegram")
        if problems:
            result.errors.append(f"{source} {key}: " + "; ".join(problems))
            continue
        seen.add(key)

        data = QuestionInput(
            external_key=str(raw["external_key"]).strip(),
            language=language,
            difficulty=int(raw["difficulty"]),
            topic=str(raw["topic"]).strip(),
            text=str(raw["text"]).strip(),
            code=(str(raw["code"]) if raw.get("code") else None),
            explanation=str(raw["explanation"]).strip(),
            options=[
                {"text": str(option["text"]).strip(), "is_correct": bool(option["is_correct"])}
                for option in raw["options"]
            ],
        )
        existed = await questions_repo.by_external_key(session, data.external_key)
        try:
            await questions_repo.upsert(session, data)
        except ValueError as error:
            await session.rollback()
            result.errors.append(f"{source} {key}: {error}")
            continue
        if existed is None:
            result.created += 1
        else:
            result.updated += 1

    await session.commit()
    return result


async def import_file(session: AsyncSession, path: Path) -> ImportResult:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return await import_payload(session, payload, source=path.name)


async def import_directory(session: AsyncSession, directory: Path) -> ImportResult:
    total = ImportResult()
    for path in sorted(directory.glob("*.json")):
        part = await import_file(session, path)
        total.created += part.created
        total.updated += part.updated
        total.errors.extend(part.errors)
    return total
