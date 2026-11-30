"""SQLite persistence for settings and per-day availability state."""
import json
import os
import sqlite3
from dataclasses import dataclass, field
from datetime import date, time

from bot.logic import DayState

_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS day(
    day TEXT PRIMARY KEY, slots TEXT, size INT, announced TEXT,
    roster TEXT, out TEXT, board_msg INT, announce_msg INT, channel INT,
    announce_slot TEXT, pending_refill TEXT);
CREATE TABLE IF NOT EXISTS signup(
    day TEXT, slot TEXT, user INT, seq INT, PRIMARY KEY(day, slot, user));
"""

# Columns added after the first schema; added in place to an older database file.
_ADDED_DAY_COLUMNS = [
    ("channel", "INT"),
    ("announce_slot", "TEXT"),
    ("pending_refill", "TEXT"),
]


def _t(value: time) -> str:
    return value.strftime("%H:%M")


def _p(text: str) -> time:
    return time.fromisoformat(text)


def default_grid() -> list[time]:
    """18:00 to 01:00 every 30 minutes (15 starts)."""
    return [time((m // 60) % 24, m % 60) for m in range(18 * 60, 25 * 60 + 1, 30)]


@dataclass
class Settings:
    channel_id: int | None = None
    slots: list[time] = field(default_factory=default_grid)
    post_time: time = time(12, 0)
    size: int = 5


class Store:
    def __init__(self, path: str):
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        with self._conn:
            self._conn.executescript(_SCHEMA)
        self._migrate()

    def _migrate(self) -> None:
        have = {row[1] for row in self._conn.execute("PRAGMA table_info(day)")}
        with self._conn:
            for name, kind in _ADDED_DAY_COLUMNS:
                if name in have:
                    continue
                self._conn.execute(f"ALTER TABLE day ADD COLUMN {name} {kind}")
                if name == "announce_slot":
                    # An announcement sent before this column existed matched the announced slot.
                    self._conn.execute(
                        "UPDATE day SET announce_slot = announced WHERE announce_msg IS NOT NULL"
                    )

    def close(self) -> None:
        self._conn.close()

    def get_settings(self) -> Settings:
        rows = dict(self._conn.execute("SELECT k, v FROM settings"))
        s = Settings()
        if rows.get("channel_id"):
            s.channel_id = int(rows["channel_id"])
        # The grid lives under "starts"; an old fixed-times "slots" row is ignored.
        if "starts" in rows:
            s.slots = [_p(x) for x in json.loads(rows["starts"])]
        if "post_time" in rows:
            s.post_time = _p(rows["post_time"])
        if "size" in rows:
            s.size = int(rows["size"])
        return s

    def save_settings(self, s: Settings) -> None:
        items = {
            "channel_id": "" if s.channel_id is None else str(s.channel_id),
            "starts": json.dumps([_t(x) for x in s.slots]),
            "post_time": _t(s.post_time),
            "size": str(s.size),
        }
        with self._conn:
            self._conn.executemany(
                "INSERT OR REPLACE INTO settings(k, v) VALUES (?, ?)", items.items()
            )

    def load_day(self, day: date, tz) -> DayState | None:
        key = day.isoformat()
        row = self._conn.execute(
            "SELECT slots, size, announced, roster, out, board_msg, announce_msg, channel, "
            "announce_slot, pending_refill FROM day WHERE day = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        slots, size, announced, roster, out, board, ann, channel, ann_slot, pending = row
        signups: dict[time, list[int]] = {}
        for slot, user in self._conn.execute(
            "SELECT slot, user FROM signup WHERE day = ? ORDER BY seq", (key,)
        ):
            signups.setdefault(_p(slot), []).append(user)
        return DayState(
            day=day,
            slots=[_p(x) for x in json.loads(slots)],
            size=size,
            tz=tz,
            signups=signups,
            out=json.loads(out),
            announced=_p(announced) if announced else None,
            roster=json.loads(roster),
            board_message_id=board,
            announce_message_id=ann,
            channel_id=channel,
            announce_slot=_p(ann_slot) if ann_slot else None,
            pending_refill=json.loads(pending) if pending else [],
        )

    def save_day(self, st: DayState) -> None:
        key = st.day.isoformat()
        with self._conn:
            self._conn.execute(
                "INSERT OR REPLACE INTO day(day, slots, size, announced, roster, out, "
                "board_msg, announce_msg, channel, announce_slot, pending_refill) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    key,
                    json.dumps([_t(x) for x in st.slots]),
                    st.size,
                    _t(st.announced) if st.announced else None,
                    json.dumps(st.roster),
                    json.dumps(st.out),
                    st.board_message_id,
                    st.announce_message_id,
                    st.channel_id,
                    _t(st.announce_slot) if st.announce_slot else None,
                    json.dumps(st.pending_refill),
                ),
            )
            self._conn.execute("DELETE FROM signup WHERE day = ?", (key,))
            self._conn.executemany(
                "INSERT INTO signup(day, slot, user, seq) VALUES (?,?,?,?)",
                [
                    (key, _t(slot), user, seq)
                    for seq, (slot, user) in enumerate(
                        (slot, user) for slot, users in st.signups.items() for user in users
                    )
                ],
            )
