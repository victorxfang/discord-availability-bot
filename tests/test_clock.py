from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from bot.clock import day_for, new_day_state, next_post_at, post_due
from bot.store import Settings

TZ = ZoneInfo("America/Toronto")


def dt(d, h, m=0):
    return datetime(2026, 11, d, h, m, tzinfo=TZ)


def test_day_for_before_4am_is_previous_day():
    assert day_for(datetime(2026, 12, 1, 2, 0, tzinfo=TZ)) == date(2026, 11, 30)
    assert day_for(datetime(2026, 12, 1, 4, 0, tzinfo=TZ)) == date(2026, 12, 1)


def test_post_due_once_per_day():
    s = Settings(post_time=time(12, 0))
    assert not post_due(dt(30, 11, 59), s, None)
    assert post_due(dt(30, 12, 0), s, None)
    assert post_due(dt(30, 15), s, date(2026, 11, 29))
    assert not post_due(dt(30, 15), s, date(2026, 11, 30))


def test_post_due_not_before_4am():
    s = Settings(post_time=time(1, 0))
    assert not post_due(datetime(2026, 12, 1, 2, 0, tzinfo=TZ), s, None)


def test_settings_change_applies_next_day():
    s = Settings(slots=[time(19, 30), time(20, 0)], size=5)
    old = new_day_state(date(2026, 11, 30), s, TZ)
    assert old.signups == {} and old.out == [] and old.roster == []
    assert old.announced is None and old.board_message_id is None
    s.slots = [time(21, 0)]
    s.size = 3
    assert old.slots == [time(19, 30), time(20, 0)] and old.size == 5
    new = new_day_state(date(2026, 12, 1), s, TZ)
    assert new.slots == [time(21, 0)] and new.size == 3


def test_next_post_at_today_or_tomorrow():
    s = Settings(post_time=time(12, 0))
    assert next_post_at(dt(30, 9), s) == dt(30, 12)
    assert next_post_at(dt(30, 12), s) == datetime(2026, 12, 1, 12, 0, tzinfo=TZ)
    assert next_post_at(dt(30, 15), s) == datetime(2026, 12, 1, 12, 0, tzinfo=TZ)


def test_next_post_at_never_before_day_start():
    s = Settings(post_time=time(1, 0))
    assert next_post_at(dt(30, 2), s) == dt(30, 4)
    assert next_post_at(dt(30, 5), s) == datetime(2026, 12, 1, 4, 0, tzinfo=TZ)
