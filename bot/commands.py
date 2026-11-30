"""The /avail admin command group (Manage Server only)."""
import logging
from dataclasses import replace

import discord
from discord import app_commands

from bot.clock import day_for, new_day_state
from bot.helpers import parse_hhmm, parse_window

log = logging.getLogger("bot")

SAVED = "Saved — applies from the next daily post."
SAVED_NOW = "Saved — applies immediately."


class AvailGroup(app_commands.Group):
    def __init__(self, bot):
        super().__init__(
            name="avail",
            description="Availability board settings",
            default_permissions=discord.Permissions(manage_guild=True),
            guild_only=True,
        )
        self.bot = bot

    def _save(self, **changes) -> None:
        self.bot.store.save_settings(replace(self.bot.store.get_settings(), **changes))

    @app_commands.command(name="channel", description="Channel for the daily post")
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        self._save(channel_id=channel.id)
        await interaction.response.send_message(SAVED, ephemeral=True)

    @app_commands.command(name="window", description="Dropdown times, e.g. 18:00 01:00")
    async def window(self, interaction: discord.Interaction, start: str, end: str):
        try:
            slots = parse_window(start, end)
        except ValueError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return
        self._save(slots=slots)
        await interaction.response.send_message(SAVED, ephemeral=True)

    @app_commands.command(name="post-time", description="Daily post time, HH:MM")
    async def post_time(self, interaction: discord.Interaction, time: str):
        try:
            t = parse_hhmm(time)
        except ValueError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return
        self._save(post_time=t)
        await interaction.response.send_message(SAVED_NOW, ephemeral=True)

    @app_commands.command(name="size", description="Players needed per slot (2-10)")
    async def size(self, interaction: discord.Interaction, size: app_commands.Range[int, 2, 10]):
        self._save(size=size)
        await interaction.response.send_message(SAVED, ephemeral=True)

    @app_commands.command(name="post-now", description="Post today's board immediately")
    async def post_now(self, interaction: discord.Interaction):
        bot = self.bot
        settings = bot.store.get_settings()
        if settings.channel_id is None:
            await interaction.response.send_message(
                "Set a channel first with /avail channel.", ephemeral=True
            )
            return
        await interaction.response.defer(ephemeral=True)
        try:
            async with bot.lock:
                now = bot.now()
                day = day_for(now)
                state = bot.store.load_day(day, bot.tz) or new_day_state(day, settings, bot.tz)
                try:
                    await bot.post_daily(state, now)
                    reply = "Posted."
                except discord.HTTPException:
                    log.exception("post-now failed")
                    reply = "Couldn't post the board — check my permissions."
        except Exception:
            log.exception("post-now failed")
            reply = "Something went wrong — try again."
        try:
            await interaction.followup.send(reply, ephemeral=True)
        except discord.HTTPException:
            log.exception("Failed to send post-now reply")
