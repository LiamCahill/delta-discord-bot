import discord
from discord import app_commands

import db.database as database

EVENTS_PER_PAGE = 5


class HistoryView(discord.ui.View):
    def __init__(self, events: list[dict], character_name: str):
        super().__init__(timeout=120)
        self.events = events
        self.character_name = character_name
        self.page = 0
        self.total_pages = max(1, (len(events) + EVENTS_PER_PAGE - 1) // EVENTS_PER_PAGE)
        self._update_buttons()

    def _update_buttons(self):
        self.prev_btn.disabled = self.page == 0
        self.next_btn.disabled = self.page >= self.total_pages - 1

    def _build_embed(self) -> discord.Embed:
        start = self.page * EVENTS_PER_PAGE
        page_events = self.events[start : start + EVENTS_PER_PAGE]
        embed = discord.Embed(
            title=f"Inspiration History — {self.character_name}",
            colour=discord.Colour.gold(),
        )
        embed.set_footer(text=f"Page {self.page + 1}/{self.total_pages}")
        for ev in page_events:
            icon = "🌟" if ev["event_type"] == "earned" else "✨"
            session_tag = f" · Session {ev['session_number']}" if ev["session_number"] else ""
            reason = ev["reason"] or "—"
            embed.add_field(
                name=f"{icon} {ev['event_type'].capitalize()}{session_tag}",
                value=f"{ev['timestamp']}\n{reason}",
                inline=False,
            )
        return embed

    @discord.ui.button(label="◀ Prev", style=discord.ButtonStyle.secondary)
    async def prev_btn(self, interaction: discord.Interaction, _button: discord.ui.Button):
        self.page -= 1
        self._update_buttons()
        await interaction.response.edit_message(embed=self._build_embed(), view=self)

    @discord.ui.button(label="Next ▶", style=discord.ButtonStyle.secondary)
    async def next_btn(self, interaction: discord.Interaction, _button: discord.ui.Button):
        self.page += 1
        self._update_buttons()
        await interaction.response.edit_message(embed=self._build_embed(), view=self)


class Inspiration(app_commands.Group):
    def __init__(self):
        super().__init__(name="inspiration", description="D&D Inspiration tracker")

    @app_commands.command(name="register", description="Link your Discord account to a D&D character")
    @app_commands.describe(character_name="Your character's name")
    async def register(self, interaction: discord.Interaction, character_name: str):
        player = await database.upsert_player(str(interaction.user.id), character_name)
        await interaction.response.send_message(
            f"✅ Registered as **{player['character_name']}**.", ephemeral=True
        )

    @app_commands.command(name="give", description="Award Inspiration to a player")
    @app_commands.describe(
        player="The player to award Inspiration to",
        reason="Why they're receiving Inspiration",
        session="Optional session number",
    )
    async def give(
        self,
        interaction: discord.Interaction,
        player: discord.Member,
        reason: str,
        session: int | None = None,
    ):
        awarder = await database.get_player_by_discord_id(str(interaction.user.id))
        if not awarder:
            await interaction.response.send_message(
                "You need to register first. Use `/inspiration register`.", ephemeral=True
            )
            return

        target = await database.get_player_by_discord_id(str(player.id))
        if not target:
            await interaction.response.send_message(
                f"{player.mention} is not registered. They need to use `/inspiration register`.",
                ephemeral=True,
            )
            return

        already_has = await database.get_current_inspiration(target["id"])
        await database.log_event(
            player_id=target["id"],
            event_type="earned",
            reason=reason,
            session_number=session,
            awarded_by=str(interaction.user.id),
        )

        embed = discord.Embed(title="🌟 Inspiration Awarded", colour=discord.Colour.gold())
        embed.add_field(
            name="Recipient",
            value=f"**{target['character_name']}** ({player.mention})",
            inline=False,
        )
        embed.add_field(name="Reason", value=f'"{reason}"', inline=False)
        if session:
            embed.add_field(name="Session", value=str(session), inline=True)
        embed.add_field(name="Awarded by", value=interaction.user.mention, inline=True)
        if already_has:
            embed.set_footer(text="⚠️ This player already had Inspiration — event still logged.")

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="spend", description="Spend your Inspiration")
    @app_commands.describe(reason="Optional — what did you use it for?")
    async def spend(self, interaction: discord.Interaction, reason: str | None = None):
        player = await database.get_player_by_discord_id(str(interaction.user.id))
        if not player:
            await interaction.response.send_message(
                "You need to register first. Use `/inspiration register`.", ephemeral=True
            )
            return

        if not await database.get_current_inspiration(player["id"]):
            await interaction.response.send_message(
                "You don't have any Inspiration to spend.", ephemeral=True
            )
            return

        await database.log_event(
            player_id=player["id"],
            event_type="spent",
            reason=reason,
        )

        embed = discord.Embed(title="✨ Inspiration Spent", colour=discord.Colour.blurple())
        embed.add_field(
            name="Player",
            value=f"**{player['character_name']}** ({interaction.user.mention})",
            inline=False,
        )
        if reason:
            embed.add_field(name="Reason", value=f'"{reason}"', inline=False)

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="status", description="Show current Inspiration status for all players")
    async def status(self, interaction: discord.Interaction):
        players = await database.get_all_players()
        if not players:
            await interaction.response.send_message(
                "No players registered yet. Use `/inspiration register` to get started."
            )
            return

        embed = discord.Embed(title="✨ Inspiration Status", colour=discord.Colour.gold())
        for p in players:
            counts = await database.get_inspiration_counts(p["id"])
            has = await database.get_current_inspiration(p["id"])
            icon = "✅" if has else "⬜"
            embed.add_field(
                name=f"{icon} {p['character_name']}",
                value=(
                    f"<@{p['discord_user_id']}>\n"
                    f"🌟 Earned: {counts['earned']}  "
                    f"✨ Spent: {counts['spent']}  "
                    f"💫 Available: {counts['available']}"
                ),
                inline=False,
            )

        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="history", description="View Inspiration event history")
    @app_commands.describe(player="Leave blank to see your own history")
    async def history(self, interaction: discord.Interaction, player: discord.Member | None = None):
        target_user = player or interaction.user
        db_player = await database.get_player_by_discord_id(str(target_user.id))

        if not db_player:
            name = target_user.display_name
            await interaction.response.send_message(
                f"{name} is not registered.", ephemeral=True
            )
            return

        events = await database.get_events_for_player(db_player["id"])
        if not events:
            await interaction.response.send_message(
                f"No inspiration events found for **{db_player['character_name']}**.",
                ephemeral=True,
            )
            return

        view = HistoryView(events, db_player["character_name"])
        await interaction.response.send_message(
            embed=view._build_embed(), view=view, ephemeral=True
        )


async def setup(bot: discord.Client) -> None:
    group = Inspiration()
    bot.tree.add_command(group)
