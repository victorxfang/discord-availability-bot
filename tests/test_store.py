import sqlite3
from datetime import date, time
from zoneinfo import ZoneInfo

from bot.logic import DayState
from bot.helpers import parse_window
from bot.store import Settings, Store, default_grid

TZ = ZoneInfo("Europe/Madrid")


def test_settings_defaults(tmp_path):
    s = Store(str(tmp_path / "a.db"))
    assert s.get_settings() == Settings(
        channel_id=None,
        slots=default_grid(),
        post_time=time(12, 0),
        size=5,
    )


def test_settings_round_trip(tmp_path):
    p = str(tmp_path / "sub" / "a.db")
    s = Store(p)
    new = Settings(channel_id=123456789012345678, slots=[time(18, 0), time(22, 15)],
                   post_time=time(9, 5), size=4)
    s.save_settings(new)
    s.close()
    assert Store(p).get_settings() == new


def test_day_round_trip_preserves_order_and_announcement(tmp_path):
    p = str(tmp_path / "a.db")
    st = DayState(
        day=date(2026, 11, 30),
        slots=[time(19, 30), time(20, 0), time(21, 0)],
        size=5,
        tz=TZ,
        signups={time(19, 30): [3, 1, 2], time(20, 0): [9]},
        out=[7, 5, 6],
        announced=time(20, 0),
        roster=[3, 1, 2],
        board_message_id=111111111111111111,
        announce_message_id=222222222222222222,
        channel_id=333333333333333333,
        announce_slot=time(19, 30),
        pending_refill=[6, 8],
    )
    s = Store(p)
    s.save_day(st)
    s.save_day(st)  # idempotent
    s.close()
    assert Store(p).load_day(date(2026, 11, 30), TZ) == st


def test_load_missing_day_returns_none(tmp_path):
    assert Store(str(tmp_path / "a.db")).load_day(date(2026, 1, 1), TZ) is None


def test_new_day_fields_default_empty(tmp_path):
    p = str(tmp_path / "a.db")
    st = DayState(day=date(2026, 11, 30), slots=[time(20, 0)], size=5, tz=TZ)
    Store(p).save_day(st)
    got = Store(p).load_day(date(2026, 11, 30), TZ)
    assert got.announce_slot is None and got.pending_refill == []


def test_old_database_is_migrated(tmp_path):
    p = str(tmp_path / "old.db")
    conn = sqlite3.connect(p)
    conn.executescript("""
        CREATE TABLE settings(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE day(
            day TEXT PRIMARY KEY, slots TEXT, size INT, announced TEXT,
            roster TEXT, out TEXT, board_msg INT, announce_msg INT);
        CREATE TABLE signup(
            day TEXT, slot TEXT, user INT, seq INT, PRIMARY KEY(day, slot, user));
        INSERT INTO day VALUES('2026-11-30', '["20:00"]', 5, '20:00', '[1]', '[]', 11, 22);
    """)
    conn.commit()
    conn.close()
    s = Store(p)
    Store(p).close()  # opening twice must be harmless
    got = s.load_day(date(2026, 11, 30), TZ)
    assert got.channel_id is None
    # an announcement that was already sent is not re-sent after the upgrade
    assert got.announce_slot == time(20, 0)
    assert got.pending_refill == []
    s.save_day(got)
    assert s.load_day(date(2026, 11, 30), TZ) == got


def test_old_slots_setting_ignored(tmp_path):
    s = Store(str(tmp_path / "a.db"))
    s._conn.execute("INSERT INTO settings(k, v) VALUES ('slots', '[\"19:30\", \"20:00\", \"21:00\"]')"); s._conn.commit()
    assert s.get_settings().slots == default_grid()


def test_window_round_trip(tmp_path):
    s = Store(str(tmp_path / "a.db")); st = s.get_settings(); st.slots = parse_window("19:00", "22:00")
    s.save_settings(st)
    assert s.get_settings().slots == parse_window("19:00", "22:00")
