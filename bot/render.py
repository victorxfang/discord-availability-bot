"""Pure rendering of the board and announcements. No Discord imports."""
from datetime import date, time

from bot.logic import (
    Announce, DayState, MoveUp, Refill, Short, is_open, ordered_slots, slot_dt,
)

GREEN = 0x2ECC71
BLURPLE = 0x5865F2


def _ts(state: DayState, slot: time) -> str:
    return f"<t:{int(slot_dt(state, slot).timestamp())}:t>"


def _date_header(day: date) -> str:
    return f"{day.strftime('%a, %b')} {day.day}"


def _label(slot: time) -> str:
    hour = slot.hour % 12 or 12
    return f"{hour}:{slot.minute:02d} {'AM' if slot.hour < 12 else 'PM'} ET"


def _mentions(users: list[int], sep: str) -> str:
    return sep.join(f"<@{u}>" for u in users)


def _marker(state: DayState, slot: time, now, count: int) -> str:
    """Line prefix, first match wins: announced ⭐, started 🔒, full ✅, else none."""
    if state.announced == slot:
        return "⭐ "
    if not is_open(state, slot, now):
        return "🔒 "
    if count >= state.size:
        return "✅ "
    return ""


def board_embed_data(state: DayState, now) -> dict:
    lines = [_date_header(state.day)]
    for slot in ordered_slots(state):
        users = state.signups.get(slot, [])
        filled = min(len(users), state.size)
        bar = "▰" * filled + "▱" * (state.size - filled)
        line = f"{_marker(state, slot, now, len(users))}{_ts(state, slot)}  {bar}  {len(users)}/{state.size}"
        if users:
            line += "  " + _mentions(users[:state.size], ", ")
        backups = users[state.size:]
        if backups:
            line += f" · {'Backups' if len(backups) > 1 else 'Backup'}: {_mentions(backups, ', ')}"
        lines.append(line)
    if state.out:
        lines.append(f"Can't today: {_mentions(state.out, ', ')}")
    return {
        "title": "🎮 Can we play today?",
        "description": "\n".join(lines),
        "color": GREEN if state.announced is not None else BLURPLE,
    }


def button_specs(state: DayState, now) -> list[tuple[str, str, str, bool]]:
    specs = []
    for slot in ordered_slots(state):
        full = len(state.signups.get(slot, [])) >= state.size
        specs.append((
            f"avail:slot:{slot.strftime('%H%M')}",
            _label(slot),
            "green" if full else "grey",
            not is_open(state, slot, now),
        ))
    specs.append(("avail:any", "Any time", "blurple", False))
    specs.append(("avail:out", "Can't today", "red", False))
    return specs


def action_text(state: DayState, action: Announce | MoveUp | Refill) -> str:
    t = _ts(state, action.slot)
    if isinstance(action, Refill):
        return f"{_mentions(action.users, ' ')} you're in — we play at {t}."
    text = f"🎮 We can play at {t}! {_mentions(action.users, ' ')}"
    if isinstance(action, MoveUp):
        text = "⏫ Moved up — " + text
    return text


def announcement_status(state: DayState, action: Short | Refill) -> str:
    if isinstance(action, Short):
        if action.dropped:
            return f"⚠️ {_mentions(action.dropped, ' ')} dropped — need {action.missing} more."
        return f"⚠️ Need {action.missing} more."
    return f"✅ Full again — we play at {_ts(state, action.slot)}."
