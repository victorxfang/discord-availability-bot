"""Persistent board controls. Both are DynamicItems so they route after a restart."""
import re
from datetime import datetime, time

import discord

from bot.logic import DayState, set_from, set_out
from bot.render import select_specs

FROM_ID = "avail:from"
OUT_ID = "avail:out"
PLACEHOLDER = "I'm free from…"


class FromSelect(discord.ui.DynamicItem[discord.ui.Select], template=r"avail:from"):
    def __init__(self, options: list[tuple[str, str]] | None = None):
        if options:
            opts = [discord.SelectOption(label=label, value=value) for value, label in options]
            disabled = False
        else:
            opts = [discord.SelectOption(label="No times left today", value="none")]
            disabled = True
        super().__init__(
            discord.ui.Select(
                custom_id=FROM_ID, placeholder=PLACEHOLDER, options=opts, disabled=disabled
            )
        )

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Select, match: re.Match[str]
    ):
        # Options don't matter for routing; the callback reads the selected value.
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        values = self.item.values
        value = values[0] if values else "none"
        if value == "none":
            await interaction.response.send_message("No times left today.", ephemeral=True)
            return
        try:
            start = time(int(value[:2]), int(value[2:]))
        except ValueError:
            await interaction.response.send_message("Unknown time.", ephemeral=True)
            return
        user = interaction.user.id
        await interaction.client.apply(interaction, lambda st, now: set_from(st, user, start, now))


class OutButton(discord.ui.DynamicItem[discord.ui.Button], template=r"avail:out"):
    def __init__(self):
        super().__init__(
            discord.ui.Button(
                custom_id=OUT_ID, label="Can't today", style=discord.ButtonStyle.danger
            )
        )

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ):
        return cls()

    async def callback(self, interaction: discord.Interaction) -> None:
        user = interaction.user.id

        def mutate(state: DayState, now: datetime) -> str:
            return set_out(state, user, now)

        await interaction.client.apply(interaction, mutate)


def build_board_view(state: DayState, now: datetime) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    select = FromSelect(select_specs(state, now))
    select.row = 0
    view.add_item(select)
    out = OutButton()
    out.row = 1
    view.add_item(out)
    return view
