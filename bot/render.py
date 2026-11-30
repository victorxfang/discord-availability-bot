"""Pure rendering of the board and announcements. No Discord imports."""
from datetime import date, time

from bot.logic import (
    Announce, DayState, MoveUp, Refill, Short, free_from, is_open, ordered_slots, slot_dt,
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


def _summary(state: DayState, now) -> str:
    if state.announced is not None:
        users = state.signups.get(state.announced, [])
        line = f"⭐ Game on at {_ts(state, state.announced)} — {_mentions(users[:state.size], ', ')}"
        backups = users[state.size:]
        if backups:
            line += f" · {'Backups' if len(backups) > 1 else 'Backup'}: {_mentions(backups, ', ')}"
        if len(users) < state.size:
            line += f" · need {state.size - len(users)} more"
        return line
    if not any(state.signups.get(s) for s in state.slots):
        return "Nobody's picked a time yet."
    best, best_n = None, 0
    for slot in ordered_slots(state):
        n = len(state.signups.get(slot, []))
        if is_open(state, slot, now) and n > best_n:
            best, best_n = slot, n
    if best is None:
        return "No one is free for the times left."
    return (
        f"Earliest with {state.size}: not yet — {best_n} free from {_ts(state, best)}, "
        f"need {state.size - best_n} more"
    )


def _free_from_lines(state: DayState) -> list[str]:
    lines = []
    for slot in ordered_slots(state):
        users = [u for u in state.signups.get(slot, []) if free_from(state, u) == slot]
        if users:
            lines.append(f"{_ts(state, slot)}  {_mentions(users, ', ')}")
    return lines


def board_embed_data(state: DayState, now) -> dict:
    lines = [_date_header(state.day), _summary(state, now)]
    groups = _free_from_lines(state)
    if groups:
        lines.append("Free from")
        lines.extend(groups)
    if state.out:
        lines.append(f"Can't today: {_mentions(state.out, ', ')}")
    return {
        "title": "🎮 Can we play today?",
        "description": "\n".join(lines),
        "color": GREEN if state.announced is not None else BLURPLE,
    }


def select_specs(state: DayState, now) -> list[tuple[str, str]]:
    """(value "HHMM", label) for each start that hasn't begun, in bot-day order."""
    return [
        (slot.strftime("%H%M"), _label(slot))
        for slot in ordered_slots(state)
        if is_open(state, slot, now)
    ]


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
