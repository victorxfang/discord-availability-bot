from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from bot.logic import Announce, DayState, MoveUp, Refill, Short, slot_dt
from bot.render import action_text, announcement_status, board_embed_data, button_specs

TZ = ZoneInfo("America/Toronto")
T1930, T2000, T2100 = time(19, 30), time(20, 0), time(21, 0)


def at(h, m=0):
    return datetime(2026, 11, 30, h, m, tzinfo=TZ)


@pytest.fixture
def state():
    return DayState(day=date(2026, 11, 30), slots=[T1930, T2000, T2100], size=5, tz=TZ)


def ts(state, slot):
    return f"<t:{int(slot_dt(state, slot).timestamp())}:t>"


def test_board_shows_counts_names_and_locks(state):
    state.signups[T1930] = [1, 2, 3]
    state.signups[T2000] = [1, 2, 3, 4, 5]
    state.out = [9]
    data = board_embed_data(state, at(19, 45))
    d = data["description"]
    assert data["title"] == "🎮 Can we play today?"
    assert d.splitlines()[0] == "Mon, Nov 30"
    assert f"🔒 {ts(state, T1930)}  ▰▰▰▱▱  3/5  <@1>, <@2>, <@3>" in d
    assert f"✅ {ts(state, T2000)}  ▰▰▰▰▰  5/5" in d
    assert f"{ts(state, T2100)}  ▱▱▱▱▱  0/5" in d
    assert d.splitlines()[-1] == "Can't today: <@9>"
    assert data["color"] == 0x5865F2


def test_announced_marker_and_color(state):
    state.signups[T2000] = [1, 2, 3, 4, 5]
    state.announced = T2000
    data = board_embed_data(state, at(12))
    assert f"⭐ {ts(state, T2000)}" in data["description"]
    assert data["color"] == 0x2ECC71
    assert "Can't today" not in data["description"]


def test_overfull_bar_stays_size(state):
    state.signups[T2100] = [1, 2, 3, 4, 5, 6]
    d = board_embed_data(state, at(12))["description"]
    assert "▰▰▰▰▰  6/5  <@1>, <@2>, <@3>, <@4>, <@5> · Backup: <@6>" in d


def test_several_backups(state):
    state.signups[T2100] = [1, 2, 3, 4, 5, 6, 7]
    d = board_embed_data(state, at(12))["description"]
    assert "<@1>, <@2>, <@3>, <@4>, <@5> · Backups: <@6>, <@7>" in d
    state.signups[T2100] = [1, 2, 3, 4, 5]
    assert "Backup" not in board_embed_data(state, at(12))["description"]


def test_full_slot_button_green_and_started_disabled(state):
    state.signups[T2000] = [1, 2, 3, 4, 5]
    specs = button_specs(state, at(19, 45))
    assert [x[0] for x in specs] == [
        "avail:slot:1930", "avail:slot:2000", "avail:slot:2100", "avail:any", "avail:out",
    ]
    assert specs[0][1] == "7:30 PM ET" and specs[0][3] is True and specs[0][2] == "grey"
    assert specs[1] == (specs[1][0], "8:00 PM ET", "green", False)
    assert specs[2][1] == "9:00 PM ET" and specs[2][2] == "grey" and specs[2][3] is False
    assert specs[3] == ("avail:any", "Any time", "blurple", False)
    assert specs[4] == ("avail:out", "Can't today", "red", False)


def test_announce_text_mentions_exact_users(state):
    text = action_text(state, Announce(T2000, [1, 2, 3, 4, 5]))
    assert text == f"🎮 We can play at {ts(state, T2000)}! <@1> <@2> <@3> <@4> <@5>"
    assert "<@6>" not in text


def test_moveup_and_refill_text(state):
    assert action_text(state, MoveUp(T1930, [1, 2])).startswith("⏫ Moved up — 🎮 We can play at ")
    assert action_text(state, Refill(T2000, [7])) == f"<@7> you're in — we play at {ts(state, T2000)}."


def test_announcement_status(state):
    assert announcement_status(state, Short(T2000, 1, [2])) == "⚠️ <@2> dropped — need 1 more."
    assert announcement_status(state, Short(T2000, 2, [])) == "⚠️ Need 2 more."
    full = f"✅ Full again — we play at {ts(state, T2000)}."
    assert announcement_status(state, Refill(T2000, [7])) == full


def test_board_lists_after_midnight_slot_last():
    st = DayState(day=date(2026, 11, 30), slots=[time(0, 30), T2000, T2100], size=5, tz=TZ)
    lines = board_embed_data(st, at(12))["description"].splitlines()
    assert lines[1].startswith(ts(st, T2000))
    assert lines[2].startswith(ts(st, T2100))
    assert lines[3].startswith(ts(st, time(0, 30)))
    assert [x[0] for x in button_specs(st, at(12))][:3] == [
        "avail:slot:2000", "avail:slot:2100", "avail:slot:0030",
    ]
