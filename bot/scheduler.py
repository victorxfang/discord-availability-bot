"""Once-a-minute tick: daily post, lock refresh, a decide() safety net and retry of lost pings."""
import logging
from datetime import timedelta

import discord
from discord.ext import tasks

from bot.clock import day_for, new_day_state, post_due
from bot.logic import decide, is_open

log = logging.getLogger("bot")


def start_scheduler(bot) -> None:
    @tasks.loop(minutes=1)
    async def tick():
        try:
            await run_tick(bot)
        except Exception:
            log.exception("Scheduler tick failed")

    @tick.before_loop
    async def _wait():
        await bot.wait_until_ready()

    bot.tick = tick
    if not tick.is_running():
        tick.start()


def _open_set(state, now):
    return (state.day, frozenset(s for s in state.slots if is_open(state, s, now)))


async def run_tick(bot) -> None:
    async with bot.lock:
        now = bot.now()
        settings = bot.store.get_settings()
        today = day_for(now)
        state = bot.store.load_day(today, bot.tz)

        posted_day = today if state is not None and state.board_message_id is not None else None
        if settings.channel_id is not None and post_due(now, settings, posted_day):
            yesterday = bot.store.load_day(today - timedelta(days=1), bot.tz)
            if yesterday is not None:
                await bot.delete_message(yesterday.channel_id, yesterday.board_message_id)
            state = state or new_day_state(today, settings, bot.tz)
            try:
                await bot.post_board(state, now)
            except discord.HTTPException:
                log.exception("Daily post failed")
                return
            bot.store.save_day(state)
            bot.open_slots_seen = _open_set(state, now)
            return

        if state is None or state.board_message_id is None:
            return

        open_now = _open_set(state, now)
        if open_now != bot.open_slots_seen:
            bot.open_slots_seen = open_now
            await bot.edit_board(state, now)

        actions = decide(state, now)
        if actions:
            bot.store.save_day(state)
            await bot.edit_board(state, now)
            await bot.carry_out(state, actions)
        await bot.send_pending(state, now)
