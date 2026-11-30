from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from bot.logic import (
    Announce, DayState, MoveUp, Refill, Short,
    decide, free_from, is_grid, is_open, pending_sends, set_any, set_from, set_out, slot_dt, toggle,
    ordered_slots, upgrade_day,
)

TZ = ZoneInfo("America/Toronto")
T1930, T2000, T2030, T2100 = time(19, 30), time(20, 0), time(20, 30), time(21, 0)


def at(h, m=0):
    return datetime(2026, 11, 30, h, m, tzinfo=TZ)


@pytest.fixture
def state():
    return DayState(
        day=date(2026, 11, 30),
        slots=[T1930, T2000, T2100],
        size=5,
        tz=TZ,
    )


GRID = [time(h, m) for h in range(18, 24) for m in (0, 30)] + [time(0, 0), time(0, 30), time(1, 0)]


@pytest.fixture
def grid_state():
    return DayState(
        day=date(2026, 11, 30),
        slots=[time(19, 0), time(19, 30), time(20, 0), time(20, 30), time(21, 0)],
        size=5,
        tz=TZ,
    )


def fill(state, slot, users, now=None):
    for u in users:
        toggle(state, u, slot, now or at(12))


def test_slot_dt_after_midnight_is_next_day(state):
    assert slot_dt(state, time(0, 30)).date() == date(2026, 12, 1)
    assert slot_dt(state, T2000).date() == date(2026, 11, 30)
    assert is_open(state, T2000, at(19, 59))
    assert not is_open(state, T2000, at(20, 0))


def test_toggle_join_and_reply(state):
    reply = toggle(state, 1, T2000, at(12))
    assert "You're in for" in reply
    assert state.signups[T2000] == [1]


def test_toggle_twice_removes(state):
    toggle(state, 1, T2000, at(12))
    reply = toggle(state, 1, T2000, at(12))
    assert state.signups[T2000] == []
    assert "dropped" in reply


def test_toggle_locked_slot(state):
    reply = toggle(state, 1, T1930, at(19, 45))
    assert state.signups.get(T1930, []) == []
    assert "already started" in reply


def test_any_time_joins_open_slots_only(state):
    set_any(state, 1, at(19, 45))
    assert state.signups.get(T1930, []) == []
    assert state.signups[T2000] == [1]
    assert state.signups[T2100] == [1]
    set_any(state, 1, at(19, 45))
    assert state.signups[T2000] == []
    assert state.signups[T2100] == []


def test_cant_today_clears_and_marks_out(state):
    toggle(state, 1, T2000, at(12))
    toggle(state, 1, T2100, at(12))
    set_out(state, 1, at(12))
    assert state.signups[T2000] == []
    assert state.signups[T2100] == []
    assert state.out == [1]
    toggle(state, 1, T2000, at(12))
    assert state.out == []


def test_four_signups_no_action(state):
    fill(state, T2000, [1, 2, 3, 4])
    assert decide(state, at(12)) == []


def test_fifth_signup_announces_those_five(state):
    fill(state, T2000, [1, 2, 3, 4, 5])
    assert decide(state, at(12)) == [Announce(T2000, [1, 2, 3, 4, 5])]
    assert decide(state, at(12)) == []


def test_sixth_is_backup_no_ping(state):
    fill(state, T2000, [1, 2, 3, 4, 5])
    decide(state, at(12))
    toggle(state, 6, T2000, at(12))
    assert decide(state, at(12)) == []
    assert state.roster == [1, 2, 3, 4, 5]


def test_drop_emits_short_then_backup_refills(state):
    fill(state, T2000, [1, 2, 3, 4, 5, 6])
    decide(state, at(12))
    toggle(state, 2, T2000, at(12))
    assert decide(state, at(12)) == [Refill(T2000, [6])]
    assert state.roster == [1, 3, 4, 5, 6]


def test_drop_without_backup_short_then_refill(state):
    fill(state, T2000, [1, 2, 3, 4, 5])
    decide(state, at(12))
    toggle(state, 2, T2000, at(12))
    assert decide(state, at(12)) == [Short(T2000, 1, [2])]
    toggle(state, 7, T2000, at(12))
    assert decide(state, at(12)) == [Refill(T2000, [7])]


def test_short_is_not_repeated_without_changes(state):
    fill(state, T2000, [1, 2, 3, 4, 5])
    decide(state, at(12))
    toggle(state, 2, T2000, at(12))
    decide(state, at(12))
    assert decide(state, at(12)) == []


def test_dropper_rejoining_is_a_refill(state):
    fill(state, T2000, [1, 2, 3, 4, 5])
    decide(state, at(12))
    toggle(state, 2, T2000, at(12))
    decide(state, at(12))
    toggle(state, 2, T2000, at(12))
    assert decide(state, at(12)) == [Refill(T2000, [2])]


def test_later_slot_full_no_ping(state):
    fill(state, T2000, [1, 2, 3, 4, 5])
    decide(state, at(12))
    fill(state, T2100, [1, 2, 3, 4, 5])
    assert decide(state, at(12)) == []


def test_earlier_slot_moves_up_before_cutoff(state):
    fill(state, T2100, [1, 2, 3, 4, 5], at(14))
    assert decide(state, at(14)) == [Announce(T2100, [1, 2, 3, 4, 5])]
    fill(state, T2000, [1, 2, 3, 4, 5], at(15))
    assert decide(state, at(15)) == [MoveUp(T2000, [1, 2, 3, 4, 5])]
    assert state.announced == T2000


def test_no_move_up_after_cutoff(state):
    fill(state, T2100, [1, 2, 3, 4, 5], at(14))
    decide(state, at(14))
    fill(state, T1930, [1, 2, 3, 4, 5], at(20, 5))
    assert decide(state, at(20, 5)) == []
    assert state.announced == T2100


def test_no_move_up_inside_cutoff_window():
    state = DayState(
        day=date(2026, 11, 30), slots=[T2030, T2100], size=5, tz=TZ,
    )
    fill(state, T2100, [1, 2, 3, 4, 5], at(14))
    assert decide(state, at(14)) == [Announce(T2100, [1, 2, 3, 4, 5])]
    fill(state, T2030, [1, 2, 3, 4, 5], at(20, 10))
    assert decide(state, at(20, 10)) == []
    assert state.announced == T2100


def test_earliest_full_slot_wins_on_first_announce(state):
    fill(state, T2100, [1, 2, 3, 4, 5])
    fill(state, T1930, [1, 2, 3, 4, 5])
    assert decide(state, at(12)) == [Announce(T1930, [1, 2, 3, 4, 5])]


# ---- after-midnight slots (bot-day order) --------------------------------
T0030 = time(0, 30)


@pytest.fixture
def late_state():
    return DayState(
        day=date(2026, 11, 30), slots=[T0030, T2000, T2100], size=5, tz=TZ,
    )


def test_after_midnight_slot_does_not_win_earliest(late_state):
    fill(late_state, T2100, [1, 2, 3, 4, 5])
    fill(late_state, T0030, [1, 2, 3, 4, 5])
    assert decide(late_state, at(12)) == [Announce(T2100, [1, 2, 3, 4, 5])]


def test_move_up_works_when_after_midnight_slot_exists(late_state):
    fill(late_state, T2100, [1, 2, 3, 4, 5], at(14))
    assert decide(late_state, at(14)) == [Announce(T2100, [1, 2, 3, 4, 5])]
    fill(late_state, T2000, [1, 2, 3, 4, 5], at(15))
    assert decide(late_state, at(15)) == [MoveUp(T2000, [1, 2, 3, 4, 5])]


# ---- roster freeze once the game has started -----------------------------
def test_no_refill_or_short_after_game_starts(state):
    fill(state, T2000, [1, 2, 3, 4, 5, 6])
    decide(state, at(12))
    set_out(state, 2, at(21))
    assert decide(state, at(21)) == []
    assert state.roster == [1, 2, 3, 4, 5]
    state.signups[T2000].remove(3)
    assert decide(state, at(20, 0)) == []


def test_no_move_up_after_game_starts(state):
    fill(state, T2000, [1, 2, 3, 4, 5])
    decide(state, at(12))
    state.signups[T1930] = [1, 2, 3, 4, 5]
    assert decide(state, at(20, 30)) == []
    assert state.announced == T2000


def test_set_out_keeps_started_slots(state):
    fill(state, T1930, [1])
    fill(state, T2100, [1])
    reply = set_out(state, 1, at(20))
    assert state.signups[T1930] == [1]
    assert state.signups[T2100] == []
    assert state.out == [1]
    assert "can't make it" in reply


# ---- pending (undelivered) sends ------------------------------------------
def announced_state(state, users=(1, 2, 3, 4, 5)):
    fill(state, T2000, list(users))
    decide(state, at(12))
    return state


def test_nothing_pending_without_announcement(state):
    assert pending_sends(state, at(12)) == []


def test_unsent_announcement_is_pending(state):
    announced_state(state)
    assert pending_sends(state, at(12)) == [Announce(T2000, [1, 2, 3, 4, 5])]


def test_delivered_announcement_is_not_pending(state):
    announced_state(state)
    state.announce_message_id, state.announce_slot = 99, T2000
    assert pending_sends(state, at(12)) == []


def test_unsent_move_up_is_pending(state):
    fill(state, T2100, [1, 2, 3, 4, 5], at(14))
    decide(state, at(14))
    state.announce_message_id, state.announce_slot = 99, T2100
    fill(state, T2000, [1, 2, 3, 4, 7], at(15))
    decide(state, at(15))
    assert pending_sends(state, at(15)) == [MoveUp(T2000, [1, 2, 3, 4, 7])]


def test_refill_marks_pending_and_is_resent(state):
    announced_state(state, [1, 2, 3, 4, 5, 6])
    state.announce_message_id, state.announce_slot = 99, T2000
    toggle(state, 2, T2000, at(12))
    assert decide(state, at(12)) == [Refill(T2000, [6])]
    assert state.pending_refill == [6]
    assert pending_sends(state, at(12)) == [Refill(T2000, [6])]


def test_pending_refill_skips_users_no_longer_on_roster(state):
    announced_state(state)
    state.announce_message_id, state.announce_slot = 99, T2000
    state.pending_refill = [6, 3]
    assert pending_sends(state, at(12)) == [Refill(T2000, [3])]
    state.pending_refill = [6]
    assert pending_sends(state, at(12)) == []


def test_unsent_announcement_covers_pending_refill(state):
    announced_state(state)
    state.pending_refill = [5]
    assert pending_sends(state, at(12)) == [Announce(T2000, [1, 2, 3, 4, 5])]


def test_no_retry_long_after_game_start(state):
    announced_state(state)
    assert pending_sends(state, at(20, 59)) == [Announce(T2000, [1, 2, 3, 4, 5])]
    assert pending_sends(state, at(21, 0)) == []


def test_unsent_announcement_waits_while_roster_is_short(state):
    announced_state(state)
    toggle(state, 2, T2000, at(12))
    assert decide(state, at(12)) == [Short(T2000, 1, [2])]
    assert pending_sends(state, at(12)) == []
    toggle(state, 7, T2000, at(12))
    assert decide(state, at(12)) == [Refill(T2000, [7])]
    assert pending_sends(state, at(12)) == [Announce(T2000, [1, 3, 4, 5, 7])]


def test_refilled_roster_never_emits_restored(state):
    import bot.logic as logic
    assert not hasattr(logic, "Restored")
    fill(state, T2000, [1, 2, 3, 4, 5])
    decide(state, at(12))
    toggle(state, 2, T2000, at(12))
    toggle(state, 3, T2000, at(12))
    assert decide(state, at(12)) == [Short(T2000, 2, [2, 3])]
    toggle(state, 2, T2000, at(12))
    assert decide(state, at(12)) == [Refill(T2000, [2]), Short(T2000, 1, [])]
    toggle(state, 3, T2000, at(12))
    assert decide(state, at(12)) == [Refill(T2000, [3])]


def test_set_from_adds_all_later_starts(grid_state):
    reply = set_from(grid_state, 1, time(20, 0), at(12))
    assert [s for s in grid_state.slots if 1 in grid_state.signups.get(s, [])] == [time(20,0), time(20,30), time(21,0)]
    assert reply.startswith("Got it — you're free from")

def test_set_from_later_removes_earlier(grid_state):
    set_from(grid_state, 1, time(19, 0), at(12))
    set_from(grid_state, 1, time(20, 30), at(12))
    assert free_from(grid_state, 1) == time(20, 30)

def test_set_from_keeps_position(grid_state):
    set_from(grid_state, 1, time(20, 0), at(12)); set_from(grid_state, 2, time(20, 0), at(12))
    set_from(grid_state, 1, time(19, 30), at(12))
    assert grid_state.signups[time(20, 0)] == [1, 2]

def test_set_from_stale_pick(grid_state):
    reply = set_from(grid_state, 1, time(19, 0), at(19, 10))
    assert free_from(grid_state, 1) == time(19, 30)
    assert "had already started" in reply

def test_set_from_leaves_begun_starts(grid_state):
    set_from(grid_state, 1, time(19, 0), at(12))
    set_from(grid_state, 1, time(20, 30), at(19, 45))
    assert 1 in grid_state.signups[time(19, 0)] and 1 in grid_state.signups[time(19, 30)]
    assert 1 not in grid_state.signups[time(20, 0)]

def test_set_from_nothing_open(grid_state):
    assert set_from(grid_state, 1, time(21, 0), at(21, 5)) == "No times left today."

def test_set_from_not_on_board(grid_state):
    assert set_from(grid_state, 1, time(22, 0), at(12)) == "That time isn't on today's board."

def test_set_from_clears_out(grid_state):
    set_out(grid_state, 1, at(12)); set_from(grid_state, 1, time(20, 0), at(12))
    assert 1 not in grid_state.out

def test_earliest_with_five_announces(grid_state):
    for u, t in zip(range(1, 6), [time(19,0), time(19,30), time(20,0), time(20,0), time(20,30)]):
        set_from(grid_state, u, t, at(12))
    assert decide(grid_state, at(12)) == [Announce(time(20, 30), [1, 2, 3, 4, 5])]

def test_moving_later_is_a_drop(grid_state):
    for u in range(1, 6): set_from(grid_state, u, time(20, 0), at(12))
    decide(grid_state, at(12))
    set_from(grid_state, 3, time(20, 30), at(12))
    assert decide(grid_state, at(12)) == [Short(time(20, 0), 1, [3])]

def test_is_grid():
    assert is_grid([time(18, 0), time(18, 30), time(19, 0)])
    assert is_grid([time(23, 30), time(0, 0), time(0, 30)])
    assert not is_grid([time(19, 30), time(20, 0), time(21, 0)])
    assert is_grid([]) and is_grid([time(20, 0)])

def test_upgrade_day_free_from_earliest(state):  # old fixture: 19:30, 20:00, 21:00
    fill(state, T2000, [1]); fill(state, T2100, [1, 2])
    upgrade_day(state, GRID)
    assert free_from(state, 1) == T2000 and free_from(state, 2) == T2100
    assert 1 in state.signups[T2030]

def test_upgrade_day_keeps_roster_no_actions(state):
    fill(state, T2000, [1, 2, 3, 4, 5, 6]); decide(state, at(12))
    upgrade_day(state, GRID)
    assert state.signups[T2000][:5] == [1, 2, 3, 4, 5]
    assert decide(state, at(12)) == []

def test_upgrade_day_adds_announced_off_grid(state):
    state.announced = time(20, 15)
    upgrade_day(state, GRID)
    assert time(20, 15) in state.slots and ordered_slots(state).index(time(20, 15)) == ordered_slots(state).index(time(20, 0)) + 1
