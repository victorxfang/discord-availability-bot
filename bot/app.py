"""The bot: store, timezone, a lock around every state change, and message plumbing."""
import asyncio
import logging
import os
from datetime import datetime
from typing import Callable
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands

from bot.clock import day_for
from bot.logic import Announce, DayState, MoveUp, Refill, Restored, Short, decide
from bot.render import action_text, announcement_status, board_embed_data
from bot.store import Store

log = logging.getLogger("bot")

NO_MENTIONS = discord.AllowedMentions.none()
MOVED_UP_TEXT = "⏫ Moved up — see below."


def only_users(users: list[int]) -> discord.AllowedMentions:
    """Allow pings for exactly these users and nobody else."""
    return discord.AllowedMentions(
        everyone=False, roles=False, users=[discord.Object(id=u) for u in users]
    )


class AvailBot(commands.Bot):
    def __init__(self, store: Store, tz: ZoneInfo):
        super().__init__(command_prefix=commands.when_mentioned, intents=discord.Intents.default())
        self.store = store
        self.tz = tz
        self.lock = asyncio.Lock()
        self.open_slots_seen: tuple | None = None

    def now(self) -> datetime:
        return datetime.now(self.tz)

    # ---- discord plumbing -------------------------------------------------
    def board_view(self, state: DayState, now: datetime) -> discord.ui.View:
        from bot.views import build_board_view

        return build_board_view(state, now)

    async def get_channel_obj(self, channel_id: int | None):
        if channel_id is None:
            return None
        return self.get_channel(channel_id) or await self.fetch_channel(channel_id)

    async def post_board(self, state: DayState, now: datetime) -> None:
        """Post a fresh board silently (no mentions) and record its message id on state."""
        channel_id = self.store.get_settings().channel_id
        channel = await self.get_channel_obj(channel_id)
        if channel is None:
            raise RuntimeError("No channel configured.")
        msg = await channel.send(
            embed=discord.Embed.from_dict(board_embed_data(state, now)),
            view=self.board_view(state, now),
            silent=True,
            allowed_mentions=NO_MENTIONS,
        )
        state.board_message_id = msg.id
        state.channel_id = channel_id

    async def edit_board(self, state: DayState, now: datetime) -> None:
        if state.board_message_id is None:
            return
        try:
            channel = await self.get_channel_obj(state.channel_id)
            if channel is None:
                return
            await channel.get_partial_message(state.board_message_id).edit(
                embed=discord.Embed.from_dict(board_embed_data(state, now)),
                view=self.board_view(state, now),
                allowed_mentions=NO_MENTIONS,
            )
        except discord.HTTPException:
            log.exception("Failed to edit board message")

    async def delete_message(self, channel_id: int | None, message_id: int | None) -> None:
        if message_id is None:
            return
        try:
            channel = await self.get_channel_obj(channel_id)
            if channel is not None:
                await channel.get_partial_message(message_id).delete()
        except (discord.NotFound, discord.Forbidden):
            log.warning("Could not delete message %s", message_id, exc_info=True)
        except discord.HTTPException:
            log.exception("Failed to delete message %s", message_id)

    # ---- actions -> messages ---------------------------------------------
    async def _edit_announcement(self, state: DayState, content: str) -> None:
        if state.announce_message_id is None:
            return
        try:
            channel = await self.get_channel_obj(state.channel_id)
            if channel is None:
                return
            await channel.get_partial_message(state.announce_message_id).edit(
                content=content, allowed_mentions=NO_MENTIONS
            )
        except discord.HTTPException:
            log.exception("Failed to edit announcement")

    async def _send(self, state: DayState, content: str, users: list[int]) -> int | None:
        try:
            channel = await self.get_channel_obj(state.channel_id)
            if channel is None:
                return None
            msg = await channel.send(content, allowed_mentions=only_users(users))
            return msg.id
        except discord.HTTPException:
            log.exception("Failed to send message")
            return None

    def _announcement_base(self, state: DayState) -> str:
        return action_text(state, Announce(state.announced, state.roster))

    async def carry_out(self, state: DayState, actions: list) -> None:
        for action in actions:
            if isinstance(action, (Announce, MoveUp)):
                old_id = state.announce_message_id
                new_id = await self._send(state, action_text(state, action), action.users)
                if new_id is not None:
                    if isinstance(action, MoveUp) and old_id is not None:
                        await self._edit_announcement(state, MOVED_UP_TEXT)
                    state.announce_message_id = new_id
                    self.store.save_day(state)
            elif isinstance(action, Refill):
                await self._send(state, action_text(state, action), action.users)
                await self._edit_announcement(
                    state,
                    self._announcement_base(state) + "\n" + announcement_status(state, action),
                )
            elif isinstance(action, (Short, Restored)):
                await self._edit_announcement(
                    state,
                    self._announcement_base(state) + "\n" + announcement_status(state, action),
                )

    # ---- state changes ----------------------------------------------------
    async def apply(
        self,
        interaction: discord.Interaction,
        mutate: Callable[[DayState, datetime], str | None],
    ) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            async with self.lock:
                now = self.now()
                state = self.store.load_day(day_for(now), self.tz)
                message_id = interaction.message.id if interaction.message else None
                if state is None or state.board_message_id != message_id:
                    label = self.store.get_settings().post_time.strftime("%H:%M")
                    await interaction.followup.send(
                        f"This board has closed — a new one posts at {label}.", ephemeral=True
                    )
                    return
                reply = mutate(state, now)
                actions = decide(state, now)
                self.store.save_day(state)
                try:
                    await interaction.followup.send(reply or "Done.", ephemeral=True)
                except discord.HTTPException:
                    log.exception("Failed to send ephemeral reply")
                await self.edit_board(state, now)
                await self.carry_out(state, actions)
        except Exception:
            log.exception("Button handling failed")
            try:
                await interaction.followup.send("Something went wrong — try again.", ephemeral=True)
            except discord.HTTPException:
                log.exception("Failed to send error reply")

    # ---- lifecycle --------------------------------------------------------
    async def setup_hook(self) -> None:
        from bot.commands import AvailGroup
        from bot.scheduler import start_scheduler
        from bot.views import AvailButton

        self.add_dynamic_items(AvailButton)
        self.tree.add_command(AvailGroup(self))
        start_scheduler(self)

    async def _sync_guild(self, guild: discord.abc.Snowflake) -> None:
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

    async def on_ready(self) -> None:
        log.info("Logged in as %s", self.user)
        for guild in self.guilds:
            try:
                await self._sync_guild(guild)
            except discord.HTTPException:
                log.exception("Command sync failed for guild %s", guild.id)

    async def on_guild_join(self, guild: discord.Guild) -> None:
        try:
            await self._sync_guild(guild)
        except discord.HTTPException:
            log.exception("Command sync failed for guild %s", guild.id)

    async def close(self) -> None:
        await super().close()
        self.store.close()


def make_bot() -> AvailBot:
    store = Store(os.environ.get("DB_PATH", "data/avail.db"))
    tz = ZoneInfo(os.environ.get("BOT_TZ", "America/Toronto"))
    return AvailBot(store, tz)
