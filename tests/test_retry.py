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
