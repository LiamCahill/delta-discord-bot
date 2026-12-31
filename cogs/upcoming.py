"""Everyone's most anticipated games, announced on release day."""
import logging
from datetime import date, datetime, time

import aiohttp
import dateparser
import discord
from discord import app_commands
from discord.ext import tasks

import db.database as database
from cogs import gamenight
from cogs.gamenight import PINGS, TIMEZONE

log = logging.getLogger("bot.upcoming")

MAX_UPCOMING = 3
ANNOUNCE_AT = time(9, 0)
RELEASED_SHOWN = 25


def read_release(text: str | None, today: date) -> tuple[str | None, str | None, str | None]:
    """(exact date, window, problem). Anything without both a day and a month is kept as
    a window such as 'Q3 2027', because it can't be announced."""
    text = (text or "").strip()
    if not text or text.lower() in ("tbd", "tba"):
        return None, None, None
    parsed = dateparser.parse(text, languages=["en"], settings={
        "DATE_ORDER": "MDY",
        "PREFER_DATES_FROM": "future",
        "REQUIRE_PARTS": ["day", "month"],
        "RELATIVE_BASE": datetime.combine(today, time()),
    })
    if parsed is None:
        return None, text, None
    if parsed.date() < today:
        return None, None, f"{_date(parsed.date())} has already passed."
    return parsed.date().isoformat(), None, None


def _date(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def _release(game: dict) -> str:
    """'May 14, 2027 (in 4 months)', 'Q3 2027' or 'no date yet'."""
    if not game["release_date"]:
        return game["release_window"] or "no date yet"
    day = date.fromisoformat(game["release_date"])
    moment = datetime.combine(day, ANNOUNCE_AT, tzinfo=TIMEZONE)
    return f"{_date(day)} (<t:{int(moment.timestamp())}:R>)"


def _no_announcement_note(game: dict) -> str:
    if game["release_date"]:
        return ""
    return "\nI can't announce it without an exact day. Set one with `/upcoming date` when it's known."


# ── Release-day announcements ─────────────────────────────────────────────────

async def announce_releases(bot: discord.Client, now: datetime) -> None:
    """Announce everything that's out. If the bot was down on the day, it catches up."""
    today = now.date().isoformat()
    due = [
        g for g in await database.list_anticipated()
        if g["release_date"] and (
            g["release_date"] < today or (g["release_date"] == today and now.time() >= ANNOUNCE_AT)
        )
    ]
    if not due:
        return
    channel = await gamenight._get_channel(bot)
    if channel is None:
        log.warning("Can't announce releases: no channel set (use /gamenight channel)")
        return
    for game in due:
        # Same rule as game night posts: retry only if Discord definitely didn't take the message.
        if not await database.mark_released(game["id"]):
            continue
        day = date.fromisoformat(game["release_date"])
        embed = discord.Embed(
            title=f"🚀 {game['name']} is out" + (" today!" if day == now.date() else "!"),
            description=(
                f"Released {_date(day)}.\n"
                "That frees up a spot on your list. Fill it with `/upcoming add`."
            ),
            colour=discord.Colour.green(),
        )
        try:
            await channel.send(
                content=gamenight._mentions(game["wanted_by"]), embed=embed, allowed_mentions=PINGS
            )
        except (discord.HTTPException, aiohttp.ClientConnectorError):
            await database.mark_released(game["id"], False)
            raise
        log.info("Announced the release of %s", game["name"])


# ── Commands ──────────────────────────────────────────────────────────────────

def _choices(games: list[dict], current: str) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=g["name"], value=g["name"])
        for g in games if current.lower() in g["name"].lower()
    ][:25]


async def _others_autocomplete(interaction: discord.Interaction, current: str):
    """Games other people are waiting for, so adding the same one is a click."""
    user = str(interaction.user.id)
    return _choices([g for g in await database.list_anticipated() if user not in g["wanted_by"]], current)


async def _mine_autocomplete(interaction: discord.Interaction, current: str):
    user = str(interaction.user.id)
    return _choices([g for g in await database.list_anticipated() if user in g["wanted_by"]], current)


async def _any_autocomplete(_interaction: discord.Interaction, current: str):
    games = await database.list_anticipated() + (await database.list_anticipated(released=True))[::-1]
    return _choices(games, current)


class Upcoming(app_commands.Group):
    def __init__(self):
        super().__init__(name="upcoming", description="Everyone's most anticipated games")

    @app_commands.command(name="add", description=f"Add a game you're looking forward to (up to {MAX_UPCOMING})")
    @app_commands.describe(
        name="Name of the game",
        date="Release date, e.g. May 14 2027. Something like Q3 2027 works too, or leave it blank.",
    )
    @app_commands.autocomplete(name=_others_autocomplete)
    async def add(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 1, 80],
        date: app_commands.Range[str, 1, 40] | None = None,
    ):
        name = name.strip()
        release_date, window, problem = read_release(date, gamenight._now().date())
        known = await database.get_anticipated(name)
        if not name:
            problem = "The game needs a name."
        elif known and known["released"]:
            problem = f"**{known['name']}** is already out. If it was delayed, set a new day with `/upcoming date`."
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return

        user = str(interaction.user.id)
        result = await database.add_anticipated(name, user, release_date, window, MAX_UPCOMING)
        if result == "already":
            await interaction.response.send_message(f"**{known['name']}** is already on your list.", ephemeral=True)
            return
        if result == "full":
            mine = [g["name"] for g in await database.list_anticipated() if user in g["wanted_by"]]
            await interaction.response.send_message(
                f"Your list is full: {', '.join(f'**{n}**' for n in mine)}. "
                "Take one off with `/upcoming remove`, or wait for one to come out.",
                ephemeral=True,
            )
            return

        note = ""
        if known and (release_date or window) and (known["release_date"], known["release_window"]) != (release_date, window):
            if known["release_date"]:
                note = "\nSomeone already set that date. If it's wrong, change it with `/upcoming date`."
            else:
                await database.set_release(name, release_date, window)
        game = await database.get_anticipated(name)
        await interaction.response.send_message(
            f"⭐ <@{user}> is looking forward to **{game['name']}**: {_release(game)}."
            + note + _no_announcement_note(game)
        )

    @app_commands.command(name="date", description="Set or change a game's release date, for everyone waiting for it")
    @app_commands.describe(name="Name of the game", date="e.g. May 14 2027, Q3 2027 or TBD")
    @app_commands.autocomplete(name=_any_autocomplete)
    async def date(self, interaction: discord.Interaction, name: str, date: app_commands.Range[str, 1, 40]):
        name = name.strip()
        release_date, window, problem = read_release(date, gamenight._now().date())
        old = await database.get_anticipated(name)
        if old is None:
            problem = f"**{name}** isn't on anyone's list."
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        await database.set_release(name, release_date, window)
        game = await database.get_anticipated(name)
        await interaction.response.send_message(
            f"📅 **{game['name']}**: {_release(game)}." + _no_announcement_note(game)
        )

    @app_commands.command(name="remove", description="Take a game off your list")
    @app_commands.autocomplete(name=_mine_autocomplete)
    async def remove(self, interaction: discord.Interaction, name: str):
        name = name.strip()
        if await database.remove_anticipated(name, str(interaction.user.id)):
            await interaction.response.send_message(f"🗑️ <@{interaction.user.id}> took **{name}** off their list.")
        else:
            await interaction.response.send_message(f"**{name}** isn't on your upcoming list.", ephemeral=True)

    @app_commands.command(name="list", description="See everyone's most anticipated games, soonest first")
    @app_commands.describe(member="Only show this person's list")
    async def list(self, interaction: discord.Interaction, member: discord.User | None = None):
        people: dict[str, list[str]] = {}
        for game in await database.list_anticipated():
            for user in game["wanted_by"]:
                if member is None or user == str(member.id):
                    people.setdefault(user, []).append(f"• **{game['name']}**: {_release(game)}")
        if not people:
            await interaction.response.send_message("Nothing here yet. Add a game with `/upcoming add`.")
            return
        embed = discord.Embed(
            title="⭐ Most anticipated games",
            description="\n\n".join(f"<@{user}>\n" + "\n".join(lines) for user, lines in people.items())[:4096],
            colour=discord.Colour.blurple(),
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="released", description="See the games from our lists that have come out")
    async def released(self, interaction: discord.Interaction):
        games = (await database.list_anticipated(released=True))[::-1]  # newest first
        if not games:
            await interaction.response.send_message("None of our anticipated games have come out yet.")
            return
        embed = discord.Embed(
            title="🚀 Released",
            description="\n".join(
                f"• **{g['name']}**: {_release(g)} · {gamenight._mentions(g['wanted_by'])}"
                for g in games[:RELEASED_SHOWN]
            )[:4096],
            colour=discord.Colour.green(),
        )
        if len(games) > RELEASED_SHOWN:
            embed.set_footer(text=f"The latest {RELEASED_SHOWN} of {len(games)}")
        await interaction.response.send_message(embed=embed)


async def setup(bot: discord.Client) -> None:
    bot.tree.add_command(Upcoming())

    @tasks.loop(minutes=1)
    async def scheduler():
        try:
            await announce_releases(bot, gamenight._now())
        except Exception:  # an escaped error would stop the loop for good
            log.exception("Release announcement failed")

    @scheduler.before_loop
    async def wait_until_ready():
        await bot.wait_until_ready()

    bot.release_scheduler = scheduler  # keep a reference so it isn't garbage-collected
    scheduler.start()
