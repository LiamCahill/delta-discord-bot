"""Weekly game night: Monday check-in, nudge, weighted game pick, start-time requests and a reminder."""
import logging
import random
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import aiohttp
import discord
from discord import app_commands
from discord.ext import tasks

import db.database as database

log = logging.getLogger("bot.gamenight")

# ── Schedule ──────────────────────────────────────────────────────────────────
TIMEZONE = ZoneInfo("America/New_York")
GAME_WEEKDAY = 0  # Monday
CHECKIN_AT = time(9, 15)
NUDGE_AT = time(11, 30)  # only pings people who haven't answered
PICK_AT = time(12, 0)
START_AT = time(20, 30)  # default; can be changed for a single week from Discord
REMIND_BEFORE = timedelta(minutes=15)
# If the bot was down at the scheduled minute, still post up to this much later.
LATE_GRACE = timedelta(minutes=30)
# How long after the start `/gamenight pick` still re-rolls tonight's game.
REROLL_FOR = timedelta(hours=3)

CHANNEL_KEY = "game_night_channel_id"
PINGS = discord.AllowedMentions(everyone=False, roles=False, users=True)


def _now() -> datetime:
    return datetime.now(TIMEZONE)


async def _next_slot(now: datetime, grace: timedelta = timedelta(0)) -> date:
    """The next game day, skipped or not. Today counts until the start, plus any grace."""
    game_date = now.date() + timedelta(days=(GAME_WEEKDAY - now.weekday()) % 7)
    if now >= await _start_at(game_date) + grace:
        game_date += timedelta(days=7)
    return game_date


async def _next_game_date(now: datetime, grace: timedelta = timedelta(0)) -> date:
    """The next game night that hasn't been skipped."""
    game_date = await _next_slot(now, grace)
    skipped = await database.get_skipped()
    while game_date.isoformat() in skipped:
        game_date += timedelta(days=7)
    return game_date


async def _is_skipped(game_date: date) -> bool:
    return game_date.isoformat() in await database.get_skipped()


async def _closed_reason(game_date: date) -> str | None:
    """Why people can't answer or change this game night any more, if they can't."""
    if game_date < _now().date():
        return "That game night is over."
    if await _is_skipped(game_date):
        return "That game night was called off."
    return None


def _day(game_date: date) -> str:
    return f"{game_date:%A, %B} {game_date.day}"


def _is_due(now: datetime, at: time) -> bool:
    if now.weekday() != GAME_WEEKDAY:
        return False
    start = datetime.combine(now.date(), at, tzinfo=TIMEZONE)
    return start <= now < start + LATE_GRACE


async def _start_at(game_date: date) -> datetime:
    night = await database.get_game_night(game_date.isoformat())
    start = time.fromisoformat(night["start_time"]) if night.get("start_time") else START_AT
    return datetime.combine(game_date, start, tzinfo=TIMEZONE)


def parse_time(text: str) -> time | None:
    """Read '9', '9:15', '9:15 pm' or '21:15'. Without am/pm, 1 to 11 means the evening."""
    match = re.fullmatch(
        r"(\d{1,2})(?::(\d{2}))?(am|pm|a|p)?(?:est|edt|et)?", re.sub(r"[\s.]", "", text.lower())
    )
    if not match:
        return None
    hour, minute, suffix = int(match[1]), int(match[2] or 0), match[3]
    if suffix:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if suffix[0] == "p" else 0)
    elif 1 <= hour <= 11:
        hour += 12
    return time(hour, minute) if hour < 24 and minute < 60 else None


def _shown(moment: datetime) -> str:
    """A Discord timestamp, which each person sees in their own time zone."""
    return f"<t:{int(moment.timestamp())}:t>"


def _eastern(moment: datetime) -> str:
    return f"{moment:%-I:%M %p} ET"


def pick_game(games: list[dict]) -> dict | None:
    """Weighted random choice. A weight of 0 keeps a game listed but never picked."""
    eligible = [g for g in games if g["weight"] > 0]
    if not eligible:
        return None
    return random.choices(eligible, weights=[g["weight"] for g in eligible])[0]


def _mentions(user_ids: list[str]) -> str:
    return " ".join(f"<@{uid}>" for uid in user_ids)


async def _attendance(game_date: date) -> tuple[list[str], list[str], list[str]]:
    """(in, out, no reply yet). Anyone may answer; only the roster can be 'no reply'."""
    rsvps = await database.get_rsvps(game_date.isoformat())
    roster = await database.get_roster()
    going = [u for u, a in rsvps.items() if a == "in"]
    out = [u for u, a in rsvps.items() if a == "out"]
    waiting = [u for u in roster if u not in rsvps]
    return going, out, waiting


async def _update_link(game_date: date) -> str:
    """A link back to the check-in, where people change their answer."""
    url = (await database.get_game_night(game_date.isoformat())).get("checkin_url")
    return f"\nPlans changed? [Update your answer]({url})" if url else ""


# ── Check-in message ──────────────────────────────────────────────────────────

class RsvpButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"gamenight:(?P<date>\d{4}-\d{2}-\d{2}):(?P<answer>in|out)",
):
    """The game date lives in the button id, so buttons keep working after a restart."""

    def __init__(self, game_date: date, answer: str):
        going = answer == "in"
        super().__init__(discord.ui.Button(
            label="I'm in" if going else "Can't make it",
            emoji="✅" if going else "❌",
            style=discord.ButtonStyle.success if going else discord.ButtonStyle.secondary,
            custom_id=f"gamenight:{game_date.isoformat()}:{answer}",
        ))
        self.game_date = game_date
        self.answer = answer

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ):
        return cls(date.fromisoformat(match["date"]), match["answer"])

    async def callback(self, interaction: discord.Interaction):
        if closed := await _closed_reason(self.game_date):
            await interaction.response.send_message(closed, ephemeral=True)
            return
        await database.set_rsvp(self.game_date.isoformat(), str(interaction.user.id), self.answer)
        await interaction.response.edit_message(embed=await _checkin_embed(self.game_date))


class TimeRequestButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"gamenight:(?P<date>\d{4}-\d{2}-\d{2}):time",
):
    def __init__(self, game_date: date):
        super().__init__(discord.ui.Button(
            label="Request a new time",
            emoji="⏰",
            style=discord.ButtonStyle.secondary,
            custom_id=f"gamenight:{game_date.isoformat()}:time",
        ))
        self.game_date = game_date

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ):
        return cls(date.fromisoformat(match["date"]))

    async def callback(self, interaction: discord.Interaction):
        if closed := await _closed_reason(self.game_date):
            await interaction.response.send_message(closed, ephemeral=True)
        elif str(interaction.user.id) not in await _participants(self.game_date):
            await interaction.response.send_message(NOT_TAKING_PART, ephemeral=True)
        else:
            await interaction.response.send_modal(TimeRequestModal(self.game_date))


async def _checkin_embed(game_date: date) -> discord.Embed:
    if await _is_skipped(game_date):
        return discord.Embed(
            title="🚫 Game night called off",
            description=f"There's no game night on **{_day(game_date)}**.",
            colour=discord.Colour.light_grey(),
        )
    going, out, waiting = await _attendance(game_date)
    embed = discord.Embed(
        title="🎮 Game night check-in",
        description=(
            f"Are you available for game night on **{_day(game_date)}**?\n"
            f"Start time: **{_shown(await _start_at(game_date))}**"
        ),
        colour=discord.Colour.blurple(),
    )
    embed.add_field(name=f"✅ In ({len(going)})", value=_mentions(going) or "—", inline=False)
    embed.add_field(name=f"❌ Out ({len(out)})", value=_mentions(out) or "—", inline=False)
    if waiting:
        embed.add_field(name=f"⏳ No reply yet ({len(waiting)})", value=_mentions(waiting), inline=False)
    embed.set_footer(text="Changed your mind? Just click the other button.")
    return embed


async def post_checkin(channel: discord.abc.Messageable, game_date: date) -> None:
    view = discord.ui.View(timeout=None)
    view.add_item(RsvpButton(game_date, "in"))
    view.add_item(RsvpButton(game_date, "out"))
    view.add_item(TimeRequestButton(game_date))
    message = await channel.send(
        content=_mentions(await database.get_roster()) or None,
        embed=await _checkin_embed(game_date),
        view=view,
        allowed_mentions=PINGS,
    )
    await database.update_game_night(
        game_date.isoformat(), checkin_message_id=str(message.id), checkin_url=message.jump_url
    )


async def _refresh_checkin(channel, game_date: date) -> None:
    """Redraw the check-in after something changed outside its own buttons."""
    message_id = (await database.get_game_night(game_date.isoformat())).get("checkin_message_id")
    if message_id:
        try:
            await channel.get_partial_message(int(message_id)).edit(embed=await _checkin_embed(game_date))
        except discord.HTTPException:
            log.warning("Couldn't update the check-in message; it may have been deleted")


async def post_nudge(channel: discord.abc.Messageable, game_date: date) -> None:
    """Ask the people who haven't answered yet, and nobody else."""
    _going, _out, waiting = await _attendance(game_date)
    url = (await database.get_game_night(game_date.isoformat())).get("checkin_url")
    if not waiting or not url:
        log.info("No nudge for %s: %s", game_date, "no check-in to answer" if waiting else "everyone answered")
        return
    await channel.send(
        content=f"Are you in for game night tonight? {_mentions(waiting)}",
        embed=discord.Embed(
            description=f"👋 We haven't heard from you yet. [Answer on the check-in]({url})",
            colour=discord.Colour.blurple(),
        ),
        allowed_mentions=PINGS,
    )


async def post_pick(channel: discord.abc.Messageable, game_date: date) -> None:
    game = pick_game(await database.list_games())
    if game is None:
        await channel.send(
            "🎲 I couldn't pick a game because the list is empty. "
            "Add some with `/game set`, then run `/gamenight pick`."
        )
        return
    await database.update_game_night(game_date.isoformat(), game_name=game["name"])
    going, _out, waiting = await _attendance(game_date)
    embed = discord.Embed(
        title=f"🎲 We're playing {game['name']}!",
        description=(
            f"**{_day(game_date)}** at **{_shown(await _start_at(game_date))}**"
            + await _update_link(game_date)
        ),
        colour=discord.Colour.gold(),
    )
    embed.add_field(name=f"✅ In ({len(going)})", value=_mentions(going) or "—", inline=False)
    if waiting:
        embed.add_field(name=f"⏳ No reply yet ({len(waiting)})", value=_mentions(waiting), inline=False)
    await channel.send(content=_mentions(going) or None, embed=embed, allowed_mentions=PINGS)


async def post_reminder(channel: discord.abc.Messageable, game_date: date) -> None:
    going, _out, waiting = await _attendance(game_date)
    if not going and not waiting:
        log.info("No reminder for %s: nobody to remind", game_date)
        return
    start = await _start_at(game_date)
    game = (await database.get_game_night(game_date.isoformat())).get("game_name")
    moved = f" (moved from {START_AT:%-I:%M %p})" if start.time() != START_AT else ""
    embed = discord.Embed(
        title=f"⏰ {game or 'Game night'} starts soon",
        description=f"Starting <t:{int(start.timestamp())}:R>" + await _update_link(game_date),
        colour=discord.Colour.orange(),
    )
    embed.add_field(name=f"✅ In ({len(going)})", value=_mentions(going) or "—", inline=False)
    if waiting:
        embed.add_field(name=f"⏳ No reply yet ({len(waiting)})", value=_mentions(waiting), inline=False)
    # The time is in the message text so it shows in phone notifications.
    await channel.send(
        content=f"Game night starts at **{_eastern(start)}**{moved} {_mentions(going + waiting)}",
        embed=embed,
        allowed_mentions=PINGS,
    )


# ── Start-time requests ───────────────────────────────────────────────────────

NOT_TAKING_PART = "Only people in this week's game night can do that. Click **I'm in** on the check-in first."


async def _participants(game_date: date) -> set[str]:
    """Everyone who was pinged or has answered."""
    return {*await database.get_roster(), *await database.get_rsvps(game_date.isoformat())}


async def _votes_needed(request: dict) -> int:
    """More than half of those who are in, and at least two people when two might come."""
    going, _out, waiting = await _attendance(date.fromisoformat(request["game_date"]))
    # People who are out aren't asked, so a request must be able to pass without them.
    might_come = {*going, *waiting, request["requested_by"]}
    return min(max(2, len(going) // 2 + 1), len(might_come))


async def _has_passed(request: dict) -> bool:
    votes = list((await database.get_time_votes(request["id"])).values())
    yes, no = votes.count("yes"), votes.count("no")
    return yes >= await _votes_needed(request) and yes > no


def _requested_start(request: dict) -> datetime:
    return datetime.combine(
        date.fromisoformat(request["game_date"]), time.fromisoformat(request["start_time"]), tzinfo=TIMEZONE
    )


async def _read_start(text: str, game_date: date) -> tuple[time | None, str | None]:
    """(time, None) if usable, otherwise (None, what's wrong)."""
    if closed := await _closed_reason(game_date):
        return None, closed
    parsed = parse_time(text)
    if parsed is None:
        return None, f"I couldn't read `{text}` as a time. Try `9:15pm`."
    wanted = datetime.combine(game_date, parsed, tzinfo=TIMEZONE)
    if wanted <= _now():
        return None, f"{_eastern(wanted)} has already passed. Pick a time later that day."
    if wanted == await _start_at(game_date):
        return None, f"Game night already starts at {_eastern(wanted)}."
    return parsed, None


async def change_start(channel, game_date: date, start: time) -> None:
    """Move this week's start, re-arm the reminder and tell everyone who might come."""
    old = await _start_at(game_date)
    await database.update_game_night(game_date.isoformat(), start_time=start.isoformat("minutes"))
    await database.release_post(game_date.isoformat(), "reminder")

    await _refresh_checkin(channel, game_date)

    going, _out, waiting = await _attendance(game_date)
    new = await _start_at(game_date)
    embed = discord.Embed(
        title="⏰ New start time",
        description=(
            f"**{_day(game_date)}** now starts at **{_shown(new)}** (was {_shown(old)})."
            + await _update_link(game_date)
        ),
        colour=discord.Colour.green(),
    )
    await channel.send(
        content=f"Game night moved to **{_eastern(new)}** {_mentions(going + waiting)}".strip(),
        embed=embed,
        allowed_mentions=PINGS,
    )


async def _request_embed(request: dict) -> discord.Embed:
    votes = await database.get_time_votes(request["id"])
    yes = [u for u, v in votes.items() if v == "yes"]
    no = [u for u, v in votes.items() if v == "no"]
    game_date = date.fromisoformat(request["game_date"])
    accepted = bool(request["accepted"])
    embed = discord.Embed(
        title="⏰ New start time accepted" if accepted else "⏰ New start time requested",
        description=(
            f"<@{request['requested_by']}> would like to start at **{_shown(_requested_start(request))}** "
            f"on {_day(game_date)}."
        ),
        colour=discord.Colour.green() if accepted else discord.Colour.orange(),
    )
    progress = len(yes) if accepted else f"{len(yes)} of {await _votes_needed(request)} needed"
    embed.add_field(name=f"👍 Works ({progress})", value=_mentions(yes) or "—", inline=False)
    embed.add_field(name=f"👎 Doesn't work ({len(no)})", value=_mentions(no) or "—", inline=False)
    return embed


class TimeRequestModal(discord.ui.Modal, title="Request a new start time"):
    start = discord.ui.TextInput(label="Start time (Eastern)", placeholder="e.g. 9:15pm", max_length=20)

    def __init__(self, game_date: date):
        super().__init__()
        self.game_date = game_date

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        start, problem = await _read_start(self.start.value, self.game_date)
        channel = await _get_channel(interaction.client)
        if channel is None:
            problem = "The game night channel isn't set. Ask an admin to run `/gamenight channel`."
        if problem:
            await interaction.followup.send(problem, ephemeral=True)
            return

        requester = str(interaction.user.id)
        request = await database.add_time_request(
            self.game_date.isoformat(), start.isoformat("minutes"), requester
        )
        if await _has_passed(request):  # nobody else to ask
            await database.accept_time_request(request["id"])
            await change_start(channel, self.game_date, start)
            await interaction.followup.send("✅ Start time changed.", ephemeral=True)
            return

        going, _out, waiting = await _attendance(self.game_date)
        view = discord.ui.View(timeout=None)
        view.add_item(TimeVoteButton(request["id"], "yes"))
        view.add_item(TimeVoteButton(request["id"], "no"))
        await channel.send(
            content=_mentions([u for u in going + waiting if u != requester]) or None,
            embed=await _request_embed(request),
            view=view,
            allowed_mentions=PINGS,
        )
        await interaction.followup.send("✅ Request posted for the group to vote on.", ephemeral=True)

    async def on_error(self, interaction: discord.Interaction, error: Exception):
        # Without a reply, the person is left looking at "thinking..." until Discord gives up.
        log.error("Start-time request failed: %s", error, exc_info=error)
        await interaction.followup.send(
            "Something went wrong. Check that I can still post in the game night channel.", ephemeral=True
        )


class TimeVoteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"gamenight:vote:(?P<request>\d+):(?P<vote>yes|no)",
):
    def __init__(self, request_id: int, vote: str):
        yes = vote == "yes"
        super().__init__(discord.ui.Button(
            label="Works for me" if yes else "Doesn't work",
            emoji="👍" if yes else "👎",
            style=discord.ButtonStyle.success if yes else discord.ButtonStyle.secondary,
            custom_id=f"gamenight:vote:{request_id}:{vote}",
        ))
        self.request_id = request_id
        self.vote = vote

    @classmethod
    async def from_custom_id(
        cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match[str]
    ):
        return cls(int(match["request"]), match["vote"])

    async def callback(self, interaction: discord.Interaction):
        request = await database.get_time_request(self.request_id)
        if request is None or request["accepted"] or _requested_start(request) <= _now():
            await interaction.response.send_message("This vote is closed.", ephemeral=True)
            return
        game_date = date.fromisoformat(request["game_date"])
        if closed := await _closed_reason(game_date):
            await interaction.response.send_message(closed, ephemeral=True)
            return
        if str(interaction.user.id) not in await _participants(game_date):
            await interaction.response.send_message(NOT_TAKING_PART, ephemeral=True)
            return

        await database.set_time_vote(self.request_id, str(interaction.user.id), self.vote)
        if not (await _has_passed(request) and await database.accept_time_request(self.request_id)):
            await interaction.response.edit_message(embed=await _request_embed(request))
            return
        request["accepted"] = 1
        await interaction.response.edit_message(embed=await _request_embed(request), view=None)
        channel = await _get_channel(interaction.client) or interaction.channel
        await change_start(channel, game_date, time.fromisoformat(request["start_time"]))


# ── Skipping a week ───────────────────────────────────────────────────────────

async def announce_skip(channel, game_date: date, skipped: bool) -> None:
    """Pings only if the check-in already went out, since otherwise nobody has made plans."""
    await _refresh_checkin(channel, game_date)
    going, _out, waiting = await _attendance(game_date)
    checked_in = (await database.get_game_night(game_date.isoformat())).get("checkin_url")
    news = f"🚫 No game night on **{_day(game_date)}**." if skipped else f"✅ Game night on **{_day(game_date)}** is back on."
    await channel.send(
        content=f"{news} {_mentions(going + waiting) if checked_in else ''}".strip(),
        allowed_mentions=PINGS,
    )


async def _skippable() -> list[date]:
    """About three months of upcoming game nights that are still on."""
    first = await _next_slot(_now())
    skipped = await database.get_skipped()
    dates = [first + timedelta(weeks=n) for n in range(13)]
    return [d for d in dates if d.isoformat() not in skipped]


async def _unskippable() -> list[date]:
    first = await _next_slot(_now())
    return [d for d in map(date.fromisoformat, await database.get_skipped()) if d >= first]


def _find_day(text: str | None, days: list[date]) -> date | None:
    """The chosen day, or the soonest if none was given. Typed text must match a suggestion."""
    if text is None:
        return days[0] if days else None
    wanted = text.strip().lower()
    return next((d for d in days if wanted in (d.isoformat(), _day(d).lower())), None)


def _day_choices(current: str, days: list[date]) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=_day(d), value=d.isoformat())
        for d in days if current.lower() in _day(d).lower()
    ][:25]


async def _skip_autocomplete(_interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    return _day_choices(current, await _skippable())


async def _unskip_autocomplete(_interaction: discord.Interaction, current: str) -> list[app_commands.Choice[str]]:
    return _day_choices(current, await _unskippable())


# ── Scheduler ─────────────────────────────────────────────────────────────────

async def _get_channel(bot: discord.Client):
    channel_id = await database.get_setting(CHANNEL_KEY)
    if channel_id is None:
        return None
    return bot.get_channel(int(channel_id)) or await bot.fetch_channel(int(channel_id))


async def run_due_posts(bot: discord.Client, now: datetime) -> None:
    if now.weekday() != GAME_WEEKDAY or await _is_skipped(now.date()):
        return
    start = await _start_at(now.date())
    for kind, due, post in (
        ("checkin", _is_due(now, CHECKIN_AT), post_checkin),
        ("nudge", _is_due(now, NUDGE_AT) and now < start, post_nudge),
        ("pick", _is_due(now, PICK_AT), post_pick),
        ("reminder", start - REMIND_BEFORE <= now < start, post_reminder),
    ):
        if not due:
            continue
        channel = await _get_channel(bot)
        if channel is None:
            log.warning("Skipping %s: no channel set (use /gamenight channel)", kind)
            continue
        game_date = now.date()
        # Claim before sending, and only retry when Discord definitely didn't take the message.
        # After something ambiguous like a timeout, missing a post beats pinging everyone twice.
        if not await database.claim_post(game_date.isoformat(), kind):
            continue
        try:
            await post(channel, game_date)
        except (discord.HTTPException, aiohttp.ClientConnectorError):
            await database.release_post(game_date.isoformat(), kind)
            raise
        log.info("Posted %s for %s", kind, game_date)


# ── Commands ──────────────────────────────────────────────────────────────────

@app_commands.default_permissions(manage_guild=True)
class GameNight(app_commands.Group):
    """Setup and manual triggers. Visible to members with Manage Server by default."""

    def __init__(self, bot: discord.Client):
        super().__init__(name="gamenight", description="Set up and run weekly game night")
        self.bot = bot

    @app_commands.command(name="channel", description="Choose where check-ins and game picks are posted")
    async def channel(self, interaction: discord.Interaction, channel: discord.TextChannel):
        perms = channel.permissions_for(channel.guild.me)
        if not (perms.view_channel and perms.send_messages and perms.embed_links):
            await interaction.response.send_message(
                f"I need View Channel, Send Messages and Embed Links in {channel.mention} first.",
                ephemeral=True,
            )
            return
        await database.set_setting(CHANNEL_KEY, str(channel.id))
        await interaction.response.send_message(
            f"✅ Game night posts will go to {channel.mention}.", ephemeral=True
        )

    @app_commands.command(name="add-member", description="Add someone to the weekly check-in ping")
    async def add_member(self, interaction: discord.Interaction, member: discord.Member):
        if member.bot:
            await interaction.response.send_message("Bots can't join game night.", ephemeral=True)
            return
        added = await database.add_roster_member(str(member.id))
        await interaction.response.send_message(
            f"✅ {member.mention} will be pinged each week." if added
            else f"{member.mention} is already on the list.",
            ephemeral=True,
        )

    @app_commands.command(name="remove-member", description="Remove someone from the weekly check-in ping")
    async def remove_member(self, interaction: discord.Interaction, member: discord.User):
        removed = await database.remove_roster_member(str(member.id))
        await interaction.response.send_message(
            f"🗑️ {member.mention} won't be pinged any more." if removed
            else f"{member.mention} wasn't on the list.",
            ephemeral=True,
        )

    @app_commands.command(name="status", description="Show the channel, ping list and schedule")
    async def status(self, interaction: discord.Interaction):
        channel_id = await database.get_setting(CHANNEL_KEY)
        roster = await database.get_roster()
        next_date = await _next_game_date(_now())
        start = await _start_at(next_date)
        embed = discord.Embed(title="🎮 Game night setup", colour=discord.Colour.blurple())
        embed.add_field(
            name="Channel",
            value=f"<#{channel_id}>" if channel_id else "Not set. Use `/gamenight channel`.",
            inline=False,
        )
        embed.add_field(
            name=f"Pinged each week ({len(roster)})",
            value=_mentions(roster) or "Nobody yet. Use `/gamenight add-member`.",
            inline=False,
        )
        embed.add_field(
            name="Schedule",
            value=(
                f"{next_date:%A}s: check-in at {CHECKIN_AT:%-I:%M %p}, "
                f"nudge at {NUDGE_AT:%-I:%M %p}, game pick at {PICK_AT:%-I:%M %p} (Eastern)"
            ),
            inline=False,
        )
        if skipped := await _unskippable():
            embed.add_field(name="Skipped", value="\n".join(map(_day, skipped))[:1024], inline=False)
        embed.add_field(
            name=f"Next game night: {next_date:%B} {next_date.day}",
            value=f"Starts at {_eastern(start)}, reminder at {_eastern(start - REMIND_BEFORE)}",
            inline=False,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="checkin", description="Post the check-in now (this pings everyone on the list)")
    async def checkin(self, interaction: discord.Interaction):
        await self._post_now(interaction, "checkin", post_checkin)

    @app_commands.command(name="pick", description="Pick a game now, or re-roll")
    async def pick(self, interaction: discord.Interaction):
        await self._post_now(interaction, "pick", post_pick, grace=REROLL_FOR)

    @app_commands.command(name="start-time", description="Change the start time for the next game night, no vote needed")
    @app_commands.describe(time="Eastern time, e.g. 9:15pm")
    async def start_time(self, interaction: discord.Interaction, time: str):
        await interaction.response.defer(ephemeral=True)
        game_date = await _next_game_date(_now())
        start, problem = await _read_start(time, game_date)
        channel = await _get_channel(self.bot)
        if channel is None:
            problem = "Set a channel first with `/gamenight channel`."
        if problem:
            await interaction.followup.send(problem, ephemeral=True)
            return
        await change_start(channel, game_date, start)
        await interaction.followup.send(
            f"✅ Start time changed for {_day(game_date)}.", ephemeral=True
        )

    @app_commands.command(name="skip", description="Call off a game night, so nobody is pinged that week")
    @app_commands.describe(day="Leave empty for the next game night")
    @app_commands.autocomplete(day=_skip_autocomplete)
    async def skip(self, interaction: discord.Interaction, day: str | None = None):
        await interaction.response.defer(ephemeral=True)
        game_date = _find_day(day, await _skippable())
        if game_date is None:
            await interaction.followup.send(
                "That isn't an upcoming game night. Pick a day from the suggestions.", ephemeral=True
            )
            return
        await database.skip_night(game_date.isoformat())
        await self._finish_skip(interaction, game_date, True, f"✅ Skipped {_day(game_date)}.")

    @app_commands.command(name="unskip", description="Put a skipped game night back on")
    @app_commands.describe(day="Leave empty for the first skipped one")
    @app_commands.autocomplete(day=_unskip_autocomplete)
    async def unskip(self, interaction: discord.Interaction, day: str | None = None):
        await interaction.response.defer(ephemeral=True)
        game_date = _find_day(day, await _unskippable())
        if game_date is None:
            await interaction.followup.send("There's no skipped game night to put back on then.", ephemeral=True)
            return
        await database.unskip_night(game_date.isoformat())
        reply = f"✅ {_day(game_date)} is back on."
        now = _now()
        checked_in = (await database.get_game_night(game_date.isoformat())).get("checkin_url")
        if game_date == now.date() and now.time() >= CHECKIN_AT and not checked_in and not _is_due(now, CHECKIN_AT):
            reply += " The check-in time has passed, so run `/gamenight checkin` to post it."
        await self._finish_skip(interaction, game_date, False, reply)

    async def _finish_skip(
        self, interaction: discord.Interaction, game_date: date, skipped: bool, reply: str
    ) -> None:
        """Tell the channel. The change is already saved, so a failed post isn't a failed command."""
        try:
            channel = await _get_channel(self.bot)
            if channel is not None:
                await announce_skip(channel, game_date, skipped)
        except discord.HTTPException:
            log.exception("Couldn't announce the change to %s", game_date)
            reply += " I couldn't post about it in the game night channel, though."
        await interaction.followup.send(reply, ephemeral=True)

    async def _post_now(
        self, interaction: discord.Interaction, kind: str, post, grace: timedelta = timedelta(0)
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            channel = await _get_channel(self.bot)
            if channel is None:
                await interaction.followup.send("Set a channel first with `/gamenight channel`.", ephemeral=True)
                return
            now = _now()
            game_date = await _next_game_date(now, grace)
            await post(channel, game_date)
        except (discord.Forbidden, discord.NotFound):
            await interaction.followup.send(
                "I can't post in the game night channel. Check it still exists and that I have access.",
                ephemeral=True,
            )
            return
        # On game day a manual post replaces the scheduled one; on other days it doesn't.
        if game_date == now.date():
            await database.claim_post(game_date.isoformat(), kind)
        await interaction.followup.send(f"✅ Posted in {channel.mention}.", ephemeral=True)


async def _game_autocomplete(
    _interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=g["name"], value=g["name"])
        for g in await database.list_games()
        if current.lower() in g["name"].lower()
    ][:25]


class Game(app_commands.Group):
    """The game list and history. Open to everyone; changes are posted publicly."""

    def __init__(self):
        super().__init__(name="game", description="The games we pick from and have played")

    @app_commands.command(name="set", description="Add a game, or change its weight")
    @app_commands.describe(
        name="Name of the game",
        weight="Higher is more likely: 4 comes up twice as often as 2. 0 benches the game.",
    )
    @app_commands.autocomplete(name=_game_autocomplete)
    async def set(
        self,
        interaction: discord.Interaction,
        name: app_commands.Range[str, 1, 80],
        weight: app_commands.Range[int, 0, 100],
    ):
        name = name.strip()
        if not name:
            await interaction.response.send_message("The game needs a name.", ephemeral=True)
            return
        await database.set_game(name, weight)
        await interaction.response.send_message(f"🎮 **{name}** now has a weight of {weight}.")

    @app_commands.command(name="remove", description="Take a game off the list")
    @app_commands.autocomplete(name=_game_autocomplete)
    async def remove(self, interaction: discord.Interaction, name: str):
        if await database.remove_game(name.strip()):
            await interaction.response.send_message(f"🗑️ Removed **{name.strip()}**.")
        else:
            await interaction.response.send_message(f"**{name}** isn't on the list.", ephemeral=True)

    @app_commands.command(name="list", description="Show every game and its odds")
    async def list(self, interaction: discord.Interaction):
        games = await database.list_games()
        if not games:
            await interaction.response.send_message("No games yet. Add one with `/game set`.")
            return
        total = sum(g["weight"] for g in games)
        lines = [
            f"**{g['name']}** · weight {g['weight']} · "
            + (f"{g['weight'] / total:.0%}" if g["weight"] else "benched")
            for g in games
        ]
        embed = discord.Embed(
            title="🎮 Game list",
            description="\n".join(lines)[:4096],
            colour=discord.Colour.blurple(),
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="history", description="Show recent game nights and who was in")
    async def history(self, interaction: discord.Interaction):
        nights = await database.list_past_nights((await _next_slot(_now())).isoformat())
        if not nights:
            await interaction.response.send_message("No game nights yet. They show up here once they've started.")
            return
        embed = discord.Embed(title="📜 Past game nights", colour=discord.Colour.blurple())
        for night in nights:
            game_date = date.fromisoformat(night["game_date"])
            going, _out, _waiting = await _attendance(game_date)
            embed.add_field(
                name=f"{game_date:%b} {game_date.day}, {game_date.year} · {night['game_name'] or 'No game picked'}",
                value=_mentions(going) or "Nobody said they were in",
                inline=False,
            )
        await interaction.response.send_message(embed=embed)


async def setup(bot: discord.Client) -> None:
    bot.add_dynamic_items(RsvpButton, TimeRequestButton, TimeVoteButton)
    bot.tree.add_command(GameNight(bot))
    bot.tree.add_command(Game())

    @tasks.loop(minutes=1)
    async def scheduler():
        try:
            await run_due_posts(bot, _now())
        except Exception:  # an escaped error would stop the loop for good
            log.exception("Game night post failed")

    @scheduler.before_loop
    async def wait_until_ready():
        await bot.wait_until_ready()

    bot.game_night_scheduler = scheduler  # keep a reference so it isn't garbage-collected
    scheduler.start()
