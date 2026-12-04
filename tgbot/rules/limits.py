from __future__ import annotations

from collections.abc import Collection

MAX_DAILY = 5
MAX_REVIEW = 5
MAX_PLACEMENT = 15

SLOT_LIMITS = {
    "daily": MAX_DAILY,
    "review": MAX_REVIEW,
    "placement": MAX_PLACEMENT,
}


def next_free_slot(used: Collection[int], limit: int) -> int | None:
    """Младший свободный слот дня или None, если лимит исчерпан."""
    taken = set(used)
    for slot in range(1, limit + 1):
        if slot not in taken:
            return slot
    return None
