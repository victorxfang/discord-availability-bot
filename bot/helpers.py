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
_SLOT_ID = re.compile(r"^avail:slot:(\d{2})(\d{2})$")


def parse_hhmm(text: str) -> time:
    m = _HHMM.match(text.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise ValueError(f"'{text}' isn't a valid time — use HH:MM, e.g. 19:30.")
    return time(int(m.group(1)), int(m.group(2)))


def parse_times(text: str) -> list[time]:
    parts = text.replace(",", " ").split()
    if not 1 <= len(parts) <= 5:
        raise ValueError("Give 1-5 times in HH:MM, e.g. 19:30 20:00 21:00.")
    times = [parse_hhmm(p) for p in parts]
    if len(set(times)) != len(times):
        raise ValueError("Duplicate times — each time can only appear once.")
    return sorted(times, key=lambda t: (t < NEXT_DAY_BEFORE, t))


def parse_custom_id(custom_id: str) -> tuple[str, time | None]:
    if custom_id == "avail:any":
        return ("any", None)
    if custom_id == "avail:out":
        return ("out", None)
    m = _SLOT_ID.match(custom_id)
    if m and int(m.group(1)) <= 23 and int(m.group(2)) <= 59:
        return ("slot", time(int(m.group(1)), int(m.group(2))))
    raise ValueError(f"Unknown custom_id: {custom_id}")
