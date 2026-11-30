"""Pure rules engine for the availability bot. No Discord, no I/O."""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

MOVE_UP_CUTOFF = timedelta(minutes=60)
RETRY_GRACE = timedelta(minutes=60)  # stop retrying lost pings this long after the game starts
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
    announce_slot: time | None = None  # slot the delivered announcement message refers to
    pending_refill: list[int] = field(default_factory=list)  # refill pings not yet delivered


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


Action = Announce | MoveUp | Refill | Short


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


def set_from(state: DayState, user: int, start: time, now: datetime) -> str:
    """Free from `start`: in every open start at or after it, out of open earlier ones."""
    open_starts = [s for s in ordered_slots(state) if is_open(state, s, now)]
    if not open_starts:
        return "No times left today."
    if start not in state.slots:
        return "That time isn't on today's board."
    stale = ""
    if not is_open(state, start, now):
        stale = f" ({_label(state, start)} had already started.)"
        start = open_starts[0]
    cutoff = slot_dt(state, start)
    for s in open_starts:
        users = _users(state, s)
        if slot_dt(state, s) >= cutoff:
            if user not in users:
                users.append(user)
        elif user in users:
            users.remove(user)
    if user in state.out:
        state.out.remove(user)
    return f"Got it — you're free from {_label(state, start)}. Pick again to change.{stale}"


def free_from(state: DayState, user: int) -> time | None:
    """Earliest start (bot-day order) the user holds, open or not."""
    for s in ordered_slots(state):
        if user in state.signups.get(s, []):
            return s
    return None


def is_grid(slots: list[time]) -> bool:
    """True when, in bot-day order, every gap between neighbours is exactly 30 minutes."""
    def minutes(t: time) -> int:
        return (24 * 60 if t < NEXT_DAY_BEFORE else 0) + t.hour * 60 + t.minute
    ms = sorted(minutes(t) for t in slots)
    return all(b - a == 30 for a, b in zip(ms, ms[1:]))


def upgrade_day(state: DayState, grid: list[time]) -> None:
    """Convert an old fixed-times day in place: each user is free from their earliest old start."""
    old_slots = ordered_slots(state)
    first_seen: dict[int, int] = {}
    earliest: dict[int, time] = {}
    for s in old_slots:
        for u in state.signups.get(s, []):
            first_seen.setdefault(u, len(first_seen))
            earliest.setdefault(u, s)
    new_slots = list(grid)
    if state.announced is not None and state.announced not in new_slots:
        new_slots.append(state.announced)
    state.slots = new_slots
    new_slots = ordered_slots(state)
    state.slots = new_slots
    old_signups = state.signups
    state.signups = {}
    for s in new_slots:
        cutoff = slot_dt(state, s)
        same = [u for u in old_signups.get(s, []) if slot_dt(state, earliest[u]) <= cutoff]
        rest = sorted(
            (u for u in earliest if slot_dt(state, earliest[u]) <= cutoff and u not in same),
            key=lambda u: (slot_dt(state, earliest[u]), first_seen[u]),
        )
        state.signups[s] = same + rest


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
    actions: list[Action] = []
    if added:
        actions.append(Refill(announced, added))
        state.pending_refill += [u for u in added if u not in state.pending_refill]
    if len(new) < size and (added or dropped):
        actions.append(Short(announced, size - len(new), dropped))
    state.roster = new
    return actions


def announcement_pending(state: DayState) -> bool:
    """True when the announcement for the current slot hasn't been delivered."""
    return state.announced is not None and (
        state.announce_message_id is None or state.announce_slot != state.announced
    )


def pending_sends(state: DayState, now: datetime) -> list[Action]:
    """Pings that were decided but never delivered (send failed or the bot crashed)."""
    if state.announced is None or now >= slot_dt(state, state.announced) + RETRY_GRACE:
        return []
    if announcement_pending(state):
        # A fresh announcement pings the whole current roster, which covers any pending refill.
        # While the roster is short it waits: "we can play" would be wrong until it refills.
        if len(state.roster) < state.size:
            return []
        cls = MoveUp if state.announce_message_id is not None else Announce
        return [cls(state.announced, list(state.roster))]
    users = [u for u in state.pending_refill if u in state.roster]
    return [Refill(state.announced, users)] if users else []
