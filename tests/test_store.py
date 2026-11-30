from datetime import date, time
from zoneinfo import ZoneInfo

from bot.logic import DayState
from bot.store import Settings, Store

TZ = ZoneInfo("Europe/Madrid")


def test_settings_defaults(tmp_path):
    s = Store(str(tmp_path / "a.db"))
    assert s.get_settings() == Settings(
        channel_id=None,
        slots=[time(19, 30), time(20, 0), time(21, 0)],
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
    )
    s = Store(p)
    s.save_day(st)
    s.save_day(st)  # idempotent
    s.close()
    assert Store(p).load_day(date(2026, 11, 30), TZ) == st


def test_load_missing_day_returns_none(tmp_path):
    assert Store(str(tmp_path / "a.db")).load_day(date(2026, 1, 1), TZ) is None
