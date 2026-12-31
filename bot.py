import logging
import os
import discord
from discord import app_commands
from dotenv import load_dotenv

import db.database as database

load_dotenv()

TOKEN = os.environ["DISCORD_BOT_TOKEN"]
GUILD_ID = int(os.environ["DISCORD_GUILD_ID"])
DB_PATH = os.getenv("DATABASE_PATH", "/data/bot.db")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("bot")


class Bot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        # Ping nobody unless a message asks to, so a game named "@everyone" stays plain text.
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        database.init(DB_PATH)
        await database.apply_schema()

        guild = discord.Object(id=GUILD_ID)
        from cogs.gamenight import setup as setup_gamenight
        from cogs.upcoming import setup as setup_upcoming

        # The D&D cogs (inspiration, dice, sessions, export) are retired. Their code and
        # data are still here; import a cog's setup() and await it to bring it back.
        await setup_gamenight(self)
        await setup_upcoming(self)

        @self.tree.error
        async def on_tree_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
            log.error("Unhandled command error: %s", error, exc_info=error)
            msg = "Something went wrong. Please try again."
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)

        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        log.info("Slash commands synced to guild %s", GUILD_ID)

    async def on_ready(self):
        log.info("Logged in as %s (id=%s)", self.user, self.user.id)


bot = Bot()

if __name__ == "__main__":
    bot.run(TOKEN, log_handler=None)  # basicConfig above already handles the logs
