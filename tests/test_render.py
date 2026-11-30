from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import pytest

from bot.logic import Announce, DayState, MoveUp, Refill, Short, decide, set_from, slot_dt
from bot.render import GREEN, action_text, announcement_status, board_embed_data, select_specs

TZ = ZoneInfo("America/Toronto")
T1930, T2000, T2100 = time(19, 30), time(20, 0), time(21, 0)


def at(h, m=0):
    return datetime(2026, 11, 30, h, m, tzinfo=TZ)


@pytest.fixture
def state():
    return DayState(day=date(2026, 11, 30), slots=[T1930, T2000, T2100], size=5, tz=TZ)


@pytest.fixture
def grid_state():
    return DayState(
        day=date(2026, 11, 30),
        slots=[time(19, 0), time(19, 30), time(20, 0), time(20, 30), time(21, 0)],
        size=5,
        tz=TZ,
    )


def ts(state, slot):
    return f"<t:{int(slot_dt(state, slot).timestamp())}:t>"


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


def test_summary_nobody(grid_state):
    assert "Nobody's picked a time yet." in board_embed_data(grid_state, at(12))["description"]


def test_summary_need_more(grid_state):
    for u in (1, 2, 3):
        set_from(grid_state, u, time(20, 0), at(12))
    set_from(grid_state, 4, time(20, 30), at(12))
    d = board_embed_data(grid_state, at(12))["description"]
    assert "4 free from" in d and "need 1 more" in d


def test_summary_game_on_with_backup(grid_state):
    for u in range(1, 7):
        set_from(grid_state, u, time(20, 0), at(12))
    decide(grid_state, at(12))
    d = board_embed_data(grid_state, at(12))
    assert "⭐ Game on at" in d["description"] and "Backup: <@6>" in d["description"] and d["color"] == GREEN


def test_free_from_lines_grouped(grid_state):
    set_from(grid_state, 1, time(19, 30), at(12))
    set_from(grid_state, 2, time(20, 0), at(12))
    set_from(grid_state, 3, time(20, 0), at(12))
    d = board_embed_data(grid_state, at(12))["description"]
    assert "Free from" in d and "<@2>, <@3>" in d


def test_cant_today_line_and_no_one_free(grid_state):
    grid_state.out = [9]
    set_from(grid_state, 1, time(19, 0), at(12))
    d = board_embed_data(grid_state, at(21, 5))["description"]
    assert d.splitlines()[-1] == "Can't today: <@9>"
    assert "No one is free for the times left." in d


def test_select_specs_open_only(grid_state):
    specs = select_specs(grid_state, at(19, 10))
    assert specs[0] == ("1930", "7:30 PM ET") and ("1900", "7:00 PM ET") not in specs


def test_select_specs_none_open(grid_state):
    assert select_specs(grid_state, at(21, 5)) == []


def test_short_roster_after_announce_says_need_more(grid_state):
    for u in range(1, 6):
        set_from(grid_state, u, time(20, 0), at(12))
    decide(grid_state, at(12))
    grid_state.signups[time(20, 0)].remove(5)
    d = board_embed_data(grid_state, at(12))["description"]
    assert "⭐ Game on at" in d and "need 1 more" in d


def test_after_midnight_start_sorts_last():
    st = DayState(day=date(2026, 11, 30), slots=[time(0, 30), T2000, T2100], size=5, tz=TZ)
    set_from(st, 1, T2000, at(12))
    set_from(st, 2, time(0, 30), at(12))
    assert [v for v, _ in select_specs(st, at(12))] == ["2000", "2100", "0030"]
    lines = board_embed_data(st, at(12))["description"].splitlines()
    free = lines[lines.index("Free from") + 1:]
    assert free[0].startswith(ts(st, T2000)) and free[-1] == f"{ts(st, time(0, 30))}  <@2>"


def test_title_and_date_header(grid_state):
    data = board_embed_data(grid_state, at(12))
    assert data["title"] == "🎮 Can we play today?"
    assert data["description"].splitlines()[0] == "Mon, Nov 30"
