"""Pure rules engine for the availability bot. No Discord, no I/O."""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MOVE_UP_CUTOFF = timedelta(minutes=60)
NEXT_DAY_BEFORE = time(4, 0)


@dataclass
class DayState:
    day: date
    slots: list[time]
    size: int
    tz: ZoneInfo
    signups: dict[time, list[int]] = field(default_factory=dict)
    out: list[int] = field(default_factory=list)
    announced: time | None = None
    roster: list[int] = field(default_factory=list)
    board_message_id: int | None = None
    announce_message_id: int | None = None
    channel_id: int | None = None


@dataclass
class Announce:
    slot: time
    users: list[int]


@dataclass
class MoveUp:
    slot: time
    users: list[int]


@dataclass
class Refill:
    slot: time
    users: list[int]


@dataclass
class Short:
    slot: time
    missing: int
    dropped: list[int]


@dataclass
class Restored:
    slot: time


Action = Announce | MoveUp | Refill | Short | Restored


def slot_dt(state: DayState, slot: time) -> datetime:
    day = state.day + timedelta(days=1) if slot < NEXT_DAY_BEFORE else state.day
    return datetime.combine(day, slot, tzinfo=state.tz)


def ordered_slots(state: DayState) -> list[time]:
    """Slots in bot-day order: after-midnight slots (before 04:00) come last."""
    return sorted(state.slots, key=lambda s: slot_dt(state, s))


def is_open(state: DayState, slot: time, now: datetime) -> bool:
    return now < slot_dt(state, slot)


def _label(state: DayState, slot: time) -> str:
    return f"<t:{int(slot_dt(state, slot).timestamp())}:t>"


def _users(state: DayState, slot: time) -> list[int]:
    return state.signups.setdefault(slot, [])


def toggle(state: DayState, user: int, slot: time, now: datetime) -> str:
    label = _label(state, slot)
    if not is_open(state, slot, now):
        return f"{label} has already started."
    users = _users(state, slot)
    if user in users:
        users.remove(user)
        return f"You dropped {label}."
    users.append(user)
    if user in state.out:
        state.out.remove(user)
    return f"You're in for {label} · tap again to drop."


def set_any(state: DayState, user: int, now: datetime) -> str:
    open_slots = [s for s in state.slots if is_open(state, s, now)]
    if not open_slots:
        return "No slots left today."
    if all(user in _users(state, s) for s in open_slots):
        for s in open_slots:
            _users(state, s).remove(user)
        return "You dropped all open times."
    for s in open_slots:
        users = _users(state, s)
        if user not in users:
            users.append(user)
    if user in state.out:
        state.out.remove(user)
    return "You're in for any time · tap again to drop."


def set_out(state: DayState, user: int, now: datetime) -> str:
    """Mark the user out and drop them from slots that haven't started (started games keep them)."""
    if user in state.out:
        state.out.remove(user)
        return "You're no longer marked out today."
    for slot in state.slots:
        if not is_open(state, slot, now):
            continue
        users = _users(state, slot)
        if user in users:
            users.remove(user)
    state.out.append(user)
    return "Marked as can't make it today · tap again to undo."


def decide(state: DayState, now: datetime) -> list[Action]:
    size = state.size

    if state.announced is None:
        for slot in ordered_slots(state):
            users = state.signups.get(slot, [])
            if is_open(state, slot, now) and len(users) >= size:
                state.announced = slot
                state.roster = users[:size]
                return [Announce(slot, list(state.roster))]
        return []

    announced = state.announced
    if now >= slot_dt(state, announced):
        return []  # the game has started: the roster is frozen, no move-up, refill or short

    if now <= slot_dt(state, announced) - MOVE_UP_CUTOFF:
        for slot in ordered_slots(state):
            if slot_dt(state, slot) >= slot_dt(state, announced):
                break
            users = state.signups.get(slot, [])
            if is_open(state, slot, now) and len(users) >= size:
                state.announced = slot
                state.roster = users[:size]
                return [MoveUp(slot, list(state.roster))]

    new = state.signups.get(announced, [])[:size]
    added = [u for u in new if u not in state.roster]
    dropped = [u for u in state.roster if u not in new]
    was_short = len(state.roster) < size
    actions: list[Action] = []
    if added:
        actions.append(Refill(announced, added))
    if len(new) < size:
        if added or dropped:
            actions.append(Short(announced, size - len(new), dropped))
    elif was_short and not added:
        actions.append(Restored(announced))
    state.roster = new
    return actions
