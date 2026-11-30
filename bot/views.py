"""Persistent board buttons. Every button is a DynamicItem so any slot id routes after restart."""
import re
from datetime import datetime

import discord

from bot.helpers import STYLE_NAMES, parse_custom_id
from bot.logic import DayState, set_any, set_out, toggle
from bot.render import button_specs


def _style(name: str) -> discord.ButtonStyle:
    return getattr(discord.ButtonStyle, STYLE_NAMES[name])


class AvailButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"avail:(?:slot:(?P<hhmm>\d{4})|any|out)",
):
    def __init__(self, custom_id: str, label: str, style: str, disabled: bool = False):
        super().__init__(
            discord.ui.Button(
                custom_id=custom_id, label=label, style=_style(style), disabled=disabled
            )
        )

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ):
        # Label/style don't matter for routing; the callback only needs the custom_id.
        return cls(item.custom_id, item.label or "", "grey", item.disabled)

    async def callback(self, interaction: discord.Interaction) -> None:
        bot = interaction.client
        try:
            kind, slot = parse_custom_id(self.item.custom_id)
        except ValueError:
            await interaction.response.send_message("Unknown button.", ephemeral=True)
            return
        user = interaction.user.id

        def mutate(state: DayState, now: datetime) -> str:
            if kind == "slot":
                if slot not in state.slots:
                    return "That time isn't on today's board."
                return toggle(state, user, slot, now)
            if kind == "any":
                return set_any(state, user, now)
            return set_out(state, user, now)

        await bot.apply(interaction, mutate)


def build_board_view(state: DayState, now: datetime) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for custom_id, label, style, disabled in button_specs(state, now):
        view.add_item(AvailButton(custom_id, label, style, disabled))
    return view
