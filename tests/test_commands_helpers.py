from datetime import time

import pytest

from bot.helpers import STYLE_NAMES, parse_custom_id, parse_times


def test_parse_times_valid_and_sorted():
    assert parse_times("21:00 19:30 20:00") == [time(19, 30), time(20, 0), time(21, 0)]


def test_parse_times_accepts_commas_and_single():
    assert parse_times("19:30, 20:00") == [time(19, 30), time(20, 0)]
    assert parse_times("9:05") == [time(9, 5)]


def test_parse_times_duplicate():
    with pytest.raises(ValueError, match="(?i)duplicate"):
        parse_times("19:30 19:30")


@pytest.mark.parametrize("bad", ["7pm", "25:00", "19:60", "19:30 foo", "19-30"])
def test_parse_times_bad_format(bad):
    with pytest.raises(ValueError, match="HH:MM"):
        parse_times(bad)


def test_parse_times_count_limits():
    with pytest.raises(ValueError, match="1-5"):
        parse_times("")
    with pytest.raises(ValueError, match="1-5"):
        parse_times("10:00 11:00 12:00 13:00 14:00 15:00")


def test_parse_custom_id():
    assert parse_custom_id("avail:slot:1930") == ("slot", time(19, 30))
    assert parse_custom_id("avail:slot:0000") == ("slot", time(0, 0))
    assert parse_custom_id("avail:any") == ("any", None)
    assert parse_custom_id("avail:out") == ("out", None)


@pytest.mark.parametrize("bad", ["avail:slot:2560", "avail:slot:19", "foo", "avail:x"])
def test_parse_custom_id_invalid(bad):
    with pytest.raises(ValueError):
        parse_custom_id(bad)


def test_style_names():
    assert STYLE_NAMES == {
        "green": "success", "grey": "secondary", "blurple": "primary", "red": "danger",
    }


def test_parse_times_orders_after_midnight_last():
    assert parse_times("21:00 00:30") == [time(21, 0), time(0, 30)]
    assert parse_times("03:59 04:00 23:00") == [time(4, 0), time(23, 0), time(3, 59)]
