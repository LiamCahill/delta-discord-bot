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
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        database.init(DB_PATH)
        await database.apply_schema()

        guild = discord.Object(id=GUILD_ID)
        from cogs.inspiration import setup as setup_inspiration
        from cogs.dice import setup as setup_dice
        from cogs.sessions import setup as setup_sessions
        from cogs.export import setup as setup_export

        await setup_inspiration(self)
        await setup_dice(self)
        await setup_sessions(self)
        await setup_export(self)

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
    bot.run(TOKEN)
