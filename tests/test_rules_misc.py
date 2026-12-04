import random

from tgbot.rules.limits import next_free_slot
from tgbot.rules.text import (
    escape,
    format_option_line,
    render_question,
    shuffled_order,
)


def test_escape_html() -> None:
    assert escape("<b>x & y</b>") == "&lt;b&gt;x &amp; y&lt;/b&gt;"


def test_option_line_letter_and_escaping() -> None:
    assert format_option_line(0, "a < b") == "<b>A.</b> a &lt; b"


def test_shuffled_order_keeps_same_options() -> None:
    ids = [11, 12, 13, 14]
    order = shuffled_order(ids, random.Random(7))
    assert sorted(order) == ids
    assert order != ids


def test_render_question_structure() -> None:
    message = render_question(
        text="Что выведет <код>?",
        code="print(1 < 2)",
        language="python",
        options=["True", "False"],
        header="Сложность 2/10",
    )
    assert "&lt;код&gt;" in message
    assert '<pre><code class="language-python">print(1 &lt; 2)</code></pre>' in message
    assert "<b>A.</b> True" in message
    assert "<b>B.</b> False" in message
    assert "Сложность 2/10" in message


def test_render_question_without_code_and_header() -> None:
    message = render_question(text="Вопрос?", code=None, language="csharp", options=["Да", "Нет"])
    assert "<pre>" not in message
    assert message.startswith("Вопрос?")


def test_next_free_slot() -> None:
    assert next_free_slot([], 5) == 1
    assert next_free_slot([1, 2], 5) == 3
    assert next_free_slot([2], 5) == 1
    assert next_free_slot([1, 2, 3, 4, 5], 5) is None
