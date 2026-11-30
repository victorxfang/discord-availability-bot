"""Pure helpers for the Discord layer. No Discord imports."""
import re
from datetime import time

from bot.logic import NEXT_DAY_BEFORE

STYLE_NAMES = {
    "green": "success",
    "grey": "secondary",
    "blurple": "primary",
    "red": "danger",
}

_HHMM = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_hhmm(text: str) -> time:
    m = _HHMM.match(text.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"'{text}' isn't a valid time — use HH:MM, e.g. 19:30.")
    return time(int(m.group(1)), int(m.group(2)))


def _bot_day_minutes(t: time) -> int:
    return (24 * 60 if t < NEXT_DAY_BEFORE else 0) + t.hour * 60 + t.minute


def parse_window(start: str, end: str) -> list[time]:
    """Half-hour starts from `start` up to the last step <= `end`, in bot-day order."""
    first, last = parse_hhmm(start), parse_hhmm(end)
    if first < NEXT_DAY_BEFORE:
        raise ValueError("The first start must be 04:00 or later.")
    starts = range(_bot_day_minutes(first), _bot_day_minutes(last) + 1, 30)
    if len(starts) < 2:
        raise ValueError("The end must be at least 30 minutes after the start.")
    if len(starts) > 25:
        raise ValueError("That's too long a window, at most 25 half-hour starts (12 hours).")
    return [time((m // 60) % 24, m % 60) for m in starts]


def parse_custom_id(custom_id: str) -> tuple[str, None]:
    if custom_id == "avail:from":
        return ("from", None)
    if custom_id == "avail:out":
        return ("out", None)
    raise ValueError(f"Unknown custom_id: {custom_id}")
