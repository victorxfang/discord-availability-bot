from datetime import time

import pytest

from bot.helpers import STYLE_NAMES, parse_custom_id, parse_window


def test_parse_window_default():
    w = parse_window("18:00", "01:00")
    assert len(w) == 15 and w[0] == time(18, 0) and w[-1] == time(1, 0)


def test_parse_window_after_midnight():
    assert parse_window("23:00", "00:30") == [time(23, 0), time(23, 30), time(0, 0), time(0, 30)]


def test_parse_window_rounds_end_down():
    assert parse_window("19:00", "20:15")[-1] == time(20, 0)


@pytest.mark.parametrize("a,b", [("20:00", "20:00"), ("03:00", "05:00"), ("21:00", "19:00"), ("04:00", "03:59"), ("bad", "20:00")])
def test_parse_window_rejects(a, b):
    with pytest.raises(ValueError):
        parse_window(a, b)


def test_parse_custom_id_from_and_out():
    assert parse_custom_id("avail:from") == ("from", None)
    assert parse_custom_id("avail:out") == ("out", None)
    with pytest.raises(ValueError):
        parse_custom_id("avail:slot:2000")


@pytest.mark.parametrize("bad", ["avail:slot:2560", "avail:any", "foo", "avail:x"])
def test_parse_custom_id_invalid(bad):
    with pytest.raises(ValueError):
        parse_custom_id(bad)


def test_style_names():
    assert STYLE_NAMES == {
        "green": "success", "grey": "secondary", "blurple": "primary", "red": "danger",
    }
