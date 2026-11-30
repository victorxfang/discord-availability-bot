"""Retry of lost sends through the real AvailBot + scheduler tick, with a fake channel (no network)."""
import asyncio
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

import discord

from bot.app import AvailBot
from bot.logic import DayState
from bot.scheduler import run_tick
from bot.store import Settings, Store

TZ = ZoneInfo("America/Toronto")
DAY = date(2026, 11, 30)
NOW = datetime(2026, 11, 30, 13, 0, tzinfo=TZ)
T2000 = time(20, 0)


class _Resp:
    status = 500
    reason = "boom"


class FakeMessage:
    def __init__(self, channel, id):
        self.channel, self.id = channel, id

    async def edit(self, **kw):
        if getattr(self.channel, "fail_edit", False):
            raise discord.HTTPException(_Resp(), "boom")
        self.channel.edits.append((self.id, kw))

    async def delete(self):
        self.channel.deleted.append(self.id)


class FakeChannel:
    def __init__(self):
        self.sent, self.edits, self.deleted = [], [], []
        self.fail = False
        self._next = 1000

    async def send(self, content=None, **kw):
        if self.fail:
            raise discord.HTTPException(_Resp(), "boom")
        self._next += 1
        self.sent.append((content, kw))
        return FakeMessage(self, self._next)

    def get_partial_message(self, id):
        return FakeMessage(self, id)


def pinged(kw) -> list[int]:
    am = kw["allowed_mentions"]
    assert am.everyone is False and am.roles is False
    return sorted(o.id for o in am.users)


def run(tmp_path, state: DayState, steps):
    """Build the bot against a temp db, then run each step(bot, channel) in one event loop."""
    async def main():
        store = Store(str(tmp_path / "a.db"))
        store.save_settings(Settings(channel_id=1, post_time=time(12, 0)))
        store.save_day(state)
        bot = AvailBot(store, TZ)
        channel = FakeChannel()

        async def get_channel_obj(channel_id):
            return channel if channel_id == 1 else None

        bot.get_channel_obj = get_channel_obj
        bot.now = lambda: NOW
        try:
            for step in steps:
                await step(bot, channel)
        finally:
            store.close()

    asyncio.run(main())


def base_state(**kw) -> DayState:
    return DayState(
        day=DAY, slots=[time(19, 30), T2000, time(21, 0)], size=5, tz=TZ,
        board_message_id=500, channel_id=1, **kw,
    )


def test_failed_announcement_is_retried_once(tmp_path):
    state = base_state(signups={T2000: [1, 2, 3, 4, 5]})

    async def failing_tick(bot, ch):
        ch.fail = True
        await run_tick(bot)
        ch.fail = False
        st = bot.store.load_day(DAY, TZ)
        assert st.announced == T2000 and st.roster == [1, 2, 3, 4, 5]
        assert st.announce_message_id is None and st.announce_slot is None
        assert ch.sent == []

    async def retry_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1
        content, kw = ch.sent[0]
        assert content.startswith("🎮 We can play at")
        assert pinged(kw) == [1, 2, 3, 4, 5]
        st = bot.store.load_day(DAY, TZ)
        assert st.announce_message_id == 1001 and st.announce_slot == T2000

    async def quiet_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1

    run(tmp_path, state, [failing_tick, retry_tick, quiet_tick])


def test_failed_refill_is_retried_once(tmp_path):
    # announced and delivered; user 2 has dropped and backup 6 moves in
    state = base_state(
        signups={T2000: [1, 3, 4, 5, 6]}, announced=T2000, roster=[1, 2, 3, 4, 5],
        announce_message_id=900, announce_slot=T2000,
    )

    async def failing_tick(bot, ch):
        ch.fail = True
        await run_tick(bot)
        ch.fail = False
        st = bot.store.load_day(DAY, TZ)
        assert st.roster == [1, 3, 4, 5, 6] and st.pending_refill == [6]
        assert ch.sent == []

    async def retry_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1
        content, kw = ch.sent[0]
        assert content.startswith("<@6> you're in")
        assert pinged(kw) == [6]
        assert bot.store.load_day(DAY, TZ).pending_refill == []

    async def quiet_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1

    run(tmp_path, state, [failing_tick, retry_tick, quiet_tick])


def test_failed_move_up_is_retried_and_old_announcement_edited(tmp_path):
    state = base_state(
        signups={T2000: [1, 2, 3, 4, 7], time(21, 0): [1, 2, 3, 4, 5]},
        announced=time(21, 0), roster=[1, 2, 3, 4, 5],
        announce_message_id=900, announce_slot=time(21, 0),
    )

    async def failing_tick(bot, ch):
        ch.fail = True
        await run_tick(bot)
        ch.fail = False
        st = bot.store.load_day(DAY, TZ)
        assert st.announced == T2000 and st.announce_slot == time(21, 0)
        assert st.announce_message_id == 900
        assert not any(mid == 900 for mid, _ in ch.edits)

    async def retry_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1
        content, kw = ch.sent[0]
        assert content.startswith("⏫ Moved up")
        assert pinged(kw) == [1, 2, 3, 4, 7]
        old_edits = [kw for mid, kw in ch.edits if mid == 900]
        assert old_edits and old_edits[-1]["allowed_mentions"].users is False
        st = bot.store.load_day(DAY, TZ)
        assert st.announce_message_id == 1001 and st.announce_slot == T2000

    async def quiet_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1

    run(tmp_path, state, [failing_tick, retry_tick, quiet_tick])


def test_refill_while_announcement_unsent_pings_each_user_once(tmp_path):
    # the announcement never went out; meanwhile 2 dropped and 6 moved in
    state = base_state(
        signups={T2000: [1, 3, 4, 5, 6]}, announced=T2000, roster=[1, 2, 3, 4, 5],
    )

    async def tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1
        content, kw = ch.sent[0]
        assert content.startswith("🎮 We can play at")
        assert pinged(kw) == [1, 3, 4, 5, 6]
        assert bot.store.load_day(DAY, TZ).pending_refill == []

    async def quiet_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.sent) == 1

    run(tmp_path, state, [tick, quiet_tick])


# ---- daily post: old boards are cleaned up ---------------------------------
def old_day(day, board_id, channel_id=1):
    return DayState(day=day, slots=[T2000], size=5, tz=TZ,
                    board_message_id=board_id, channel_id=channel_id)


def test_post_daily_deletes_last_two_days_and_todays_old_board(tmp_path):
    today = base_state()  # board 500 already posted today (post-now again)

    async def step(bot, ch):
        bot.store.save_day(old_day(date(2026, 11, 29), 429))
        bot.store.save_day(old_day(date(2026, 11, 28), 428))
        bot.store.save_day(old_day(date(2026, 11, 27), 427))
        state = bot.store.load_day(DAY, TZ)
        await bot.post_daily(state, NOW)
        assert sorted(ch.deleted) == [428, 429, 500]
        assert len(ch.sent) == 1 and ch.sent[0][1]["silent"] is True
        assert ch.sent[0][1]["allowed_mentions"].users is False
        st = bot.store.load_day(DAY, TZ)
        assert st.board_message_id == 1001 and st.channel_id == 1
        assert bot.store.load_day(date(2026, 11, 29), TZ).board_message_id is None
        # a second post does not try to delete the old days again
        await bot.post_daily(st, NOW)
        assert sorted(ch.deleted) == [428, 429, 500, 1001]

    run(tmp_path, today, [step])


def test_tick_daily_post_cleans_up_after_offline_day(tmp_path):
    # the bot was offline on the 29th; the 28th's board is still up
    async def step(bot, ch):
        bot.store.save_day(old_day(date(2026, 11, 29), None))
        await run_tick(bot)
        assert ch.deleted == [428]
        assert len(ch.sent) == 1
        assert bot.store.load_day(DAY, TZ).board_message_id == 1001

    run(tmp_path, old_day(date(2026, 11, 28), 428), [step])


def test_closed_board_reply(tmp_path):
    async def step(bot, ch):
        st = bot.store.load_day(DAY, TZ)
        assert bot._closed_text(st, NOW) == (
            "This board has closed — use the latest board in the channel."
        )
        tomorrow_noon = int(datetime(2026, 12, 1, 12, 0, tzinfo=TZ).timestamp())
        assert bot._closed_text(None, NOW) == (
            f"This board has closed — a new one posts at <t:{tomorrow_noon}:t>."
        )

    run(tmp_path, base_state(), [step])


def test_old_day_is_upgraded_once_to_free_from(tmp_path):
    from bot.logic import is_grid

    state = base_state(signups={time(21, 0): [1], T2000: [2]})

    async def upgrade_tick(bot, ch):
        await run_tick(bot)
        st = bot.store.load_day(DAY, TZ)
        assert is_grid(st.slots) and len(st.slots) == 15
        assert 2 in st.signups[T2000] and 2 in st.signups[time(21, 0)]
        assert 1 not in st.signups[T2000] and 1 in st.signups[time(21, 0)]
        assert len(ch.edits) == 1

    async def quiet_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.edits) == 1

    run(tmp_path, state, [upgrade_tick, quiet_tick])


def test_failed_upgrade_edit_is_retried_next_tick(tmp_path):
    state = base_state(signups={T2000: [2]})

    async def failing_tick(bot, ch):
        ch.fail_edit = True
        await run_tick(bot)
        ch.fail_edit = False
        assert ch.edits == []

    async def retry_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.edits) == 1

    async def quiet_tick(bot, ch):
        await run_tick(bot)
        assert len(ch.edits) == 1

    run(tmp_path, state, [failing_tick, retry_tick, quiet_tick])
