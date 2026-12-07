from __future__ import annotations

import html
import random
from collections.abc import Sequence

LETTERS = ("A", "B", "C", "D")
MAX_OPTIONS = 4
MIN_OPTIONS = 2


def escape(value: str) -> str:
    """Экранирование для parse_mode=HTML: текст вопроса может содержать < и &."""
    return html.escape(value, quote=False)


def shuffled_order(option_ids: Sequence[int], rng: random.Random | None = None) -> list[int]:
    order = list(option_ids)
    (rng or random).shuffle(order)
    return order


def points_word(value: int) -> str:
    """Склонение слова «балл»: 1 балл, 3 балла, 8 баллов."""
    if value % 10 == 1 and value % 100 != 11:
        return "балл"
    if 2 <= value % 10 <= 4 and not 12 <= value % 100 <= 14:
        return "балла"
    return "баллов"


def format_option_line(index: int, text: str) -> str:
    return f"<b>{LETTERS[index]}.</b> {escape(text)}"


def render_question(
    *,
    text: str,
    code: str | None,
    language: str,
    options: Sequence[str],
    header: str | None = None,
) -> str:
    """Сообщение с вопросом: текст, код в <pre><code>, варианты в тексте."""
    parts: list[str] = []
    if header:
        parts.append(f"<i>{escape(header)}</i>")
    parts.append(escape(text))
    if code:
        parts.append(
            f'<pre><code class="language-{language}">{escape(code)}</code></pre>'
        )
    parts.append("\n".join(format_option_line(i, option) for i, option in enumerate(options)))
    return "\n\n".join(parts)
