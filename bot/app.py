"""The bot: store, timezone, a lock around every state change, and message plumbing."""
import asyncio
import logging
import os
from datetime import datetime, timedelta
from typing import Callable
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands

from bot.clock import day_for, next_post_at
from bot.logic import (
    Announce, DayState, MoveUp, Refill, Short, announcement_pending, decide,
    pending_sends,
)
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

    async def post_daily(self, state: DayState, now: datetime) -> None:
        """Replace old boards with a fresh one for `state` and save it.

        Deletes the boards of the two previous days (covers a day the bot was offline), each
        in its own channel, and any earlier board for this same day. Raises
        discord.HTTPException if the new board can't be posted.
        """
        for back in (1, 2):
            old = self.store.load_day(state.day - timedelta(days=back), self.tz)
            if old is not None and old.board_message_id is not None:
                await self.delete_message(old.channel_id, old.board_message_id)
                old.board_message_id = None
                self.store.save_day(old)
        await self.delete_message(state.channel_id, state.board_message_id)
        state.board_message_id = None
        await self.post_board(state, now)
        self.store.save_day(state)

    async def edit_board(self, state: DayState, now: datetime) -> bool:
        """Edit the board message; True when the edit went through."""
        if state.board_message_id is None:
            return False
        try:
            channel = await self.get_channel_obj(state.channel_id)
            if channel is None:
                return False
            await channel.get_partial_message(state.board_message_id).edit(
                embed=discord.Embed.from_dict(board_embed_data(state, now)),
                view=self.board_view(state, now),
                allowed_mentions=NO_MENTIONS,
            )
        except discord.HTTPException:
            log.exception("Failed to edit board message")
            return False
        return True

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

    async def _deliver_announcement(self, state: DayState, action: Announce | MoveUp) -> None:
        """Send the announcement; only a delivered send updates (and saves) what was announced."""
        old_id = state.announce_message_id
        new_id = await self._send(state, action_text(state, action), action.users)
        if new_id is None:
            return  # still pending: the scheduler tick re-sends it
        if isinstance(action, MoveUp) and old_id is not None:
            await self._edit_announcement(state, MOVED_UP_TEXT)
        state.announce_message_id = new_id
        state.announce_slot = action.slot
        state.pending_refill = []  # the new message pinged the whole roster
        self.store.save_day(state)

    async def _deliver_refill(self, state: DayState, action: Refill) -> bool:
        """Send a refill ping; its users stay in pending_refill until the send succeeds."""
        state.pending_refill += [u for u in action.users if u not in state.pending_refill]
        self.store.save_day(state)
        if await self._send(state, action_text(state, action), action.users) is None:
            return False
        state.pending_refill = [u for u in state.pending_refill if u not in action.users]
        self.store.save_day(state)
        return True

    async def carry_out(self, state: DayState, actions: list) -> None:
        for action in actions:
            if isinstance(action, (Announce, MoveUp)):
                await self._deliver_announcement(state, action)
            elif announcement_pending(state):
                # The announcement itself hasn't gone out: its retry pings the current roster,
                # so refill pings and status edits would only duplicate or mislabel it.
                continue
            elif isinstance(action, Refill):
                await self._deliver_refill(state, action)
                await self._edit_status(state, action)
            elif isinstance(action, Short):
                await self._edit_status(state, action)

    async def _edit_status(self, state: DayState, action) -> None:
        await self._edit_announcement(
            state, self._announcement_base(state) + "\n" + announcement_status(state, action)
        )

    async def send_pending(self, state: DayState, now: datetime) -> None:
        """Re-send announcements and refill pings that were decided but never delivered."""
        for action in pending_sends(state, now):
            if isinstance(action, (Announce, MoveUp)):
                await self._deliver_announcement(state, action)
            elif isinstance(action, Refill):
                await self._deliver_refill(state, action)

    # ---- state changes ----------------------------------------------------
    def _closed_text(self, state: DayState | None, now: datetime) -> str:
        if state is not None and state.board_message_id is not None:
            return "This board has closed — use the latest board in the channel."
        when = next_post_at(now, self.store.get_settings())
        return f"This board has closed — a new one posts at <t:{int(when.timestamp())}:t>."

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
                    await interaction.followup.send(self._closed_text(state, now), ephemeral=True)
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
            log.exception("Board interaction failed")
            try:
                await interaction.followup.send("Something went wrong — try again.", ephemeral=True)
            except discord.HTTPException:
                log.exception("Failed to send error reply")

    # ---- lifecycle --------------------------------------------------------
    async def setup_hook(self) -> None:
        from bot.commands import AvailGroup
        from bot.scheduler import start_scheduler
        from bot.views import FromSelect, OutButton

        self.add_dynamic_items(FromSelect, OutButton)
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
