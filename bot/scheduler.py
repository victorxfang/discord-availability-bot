"""Once-a-minute tick: daily post, lock refresh, a decide() safety net and retry of lost pings."""
import logging

import discord
from discord.ext import tasks

from bot.clock import day_for, new_day_state, post_due
from bot.logic import decide, is_grid, is_open, upgrade_day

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
            state = state or new_day_state(today, settings, bot.tz)
            try:
                await bot.post_daily(state, now)
            except discord.HTTPException:
                log.exception("Daily post failed")
                return
            bot.open_slots_seen = _open_set(state, now)
            return

        if state is None or state.board_message_id is None:
            return

        if not is_grid(state.slots):
            upgrade_day(state, settings.slots)
            bot.store.save_day(state)
            if await bot.edit_board(state, now):
                bot.open_slots_seen = _open_set(state, now)
            log.info("Upgraded today's board to free-from")

        open_now = _open_set(state, now)
        if open_now != bot.open_slots_seen:
            if await bot.edit_board(state, now):
                bot.open_slots_seen = open_now

        actions = decide(state, now)
        if actions:
            bot.store.save_day(state)
            await bot.edit_board(state, now)
            await bot.carry_out(state, actions)
        await bot.send_pending(state, now)
