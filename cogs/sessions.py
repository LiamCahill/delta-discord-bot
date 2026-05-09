from datetime import datetime, timezone

import dateparser
import discord
from discord import app_commands

import db.database as database

_DATEPARSER_SETTINGS = {
    "PREFER_DATES_FROM": "future",
    "RETURN_AS_TIMEZONE_AWARE": True,
    "TIMEZONE": "US/Eastern",
    "TO_TIMEZONE": "US/Eastern",
}
MAX_SESSIONS = 5


def _parse_datetime(date_str: str, time_str: str) -> datetime | None:
    combined = f"{date_str} {time_str}"
    return dateparser.parse(combined, settings=_DATEPARSER_SETTINGS)


def _fmt_dt(dt_str: str) -> str:
    try:
        dt = datetime.fromisoformat(dt_str)
        return dt.strftime("%A, %B %-d @ %-I:%M %p ET")
    except Exception:
        return dt_str


def _countdown(dt_str: str) -> str:
    try:
        dt = datetime.fromisoformat(dt_str).replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        delta = dt - now
        if delta.total_seconds() <= 0:
            return "now"
        days = delta.days
        hours = delta.seconds // 3600
        parts = []
        if days:
            parts.append(f"{days} day{'s' if days != 1 else ''}")
        if hours:
            parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
        return ", ".join(parts) or "less than an hour"
    except Exception:
        return "unknown"


def _status_icon(status: str) -> str:
    return "✅" if status == "confirmed" else "🔸"


def _session_embed(title: str, session: dict, colour: discord.Colour = discord.Colour.blue()) -> discord.Embed:
    embed = discord.Embed(title=title, colour=colour)
    num = f"Session {session['session_number']}" if session.get("session_number") else f"Session #{session['id']}"
    embed.add_field(name="When", value=_fmt_dt(session["scheduled_at"]), inline=False)
    embed.add_field(name="Session", value=num, inline=True)
    embed.add_field(name="Status", value=session["status"].capitalize(), inline=True)
    if session.get("note"):
        embed.add_field(name="Note", value=session["note"], inline=False)
    return embed


class Sessions(app_commands.Group):
    def __init__(self):
        super().__init__(name="session", description="D&D session calendar")

    @app_commands.command(name="add", description="Add an upcoming D&D session")
    @app_commands.describe(
        date="Date of the session (e.g. May 18, next Saturday, 2026-05-18)",
        time="Time of the session (e.g. 7pm, 19:00)",
        note="Optional description",
        status="confirmed (default) or tentative",
    )
    @app_commands.choices(status=[
        app_commands.Choice(name="confirmed", value="confirmed"),
        app_commands.Choice(name="tentative", value="tentative"),
    ])
    async def add(
        self,
        interaction: discord.Interaction,
        date: str,
        time: str,
        note: str | None = None,
        status: str = "confirmed",
    ):
        count = await database.count_upcoming_sessions()
        if count >= MAX_SESSIONS:
            await interaction.response.send_message(
                f"The schedule is full ({MAX_SESSIONS} upcoming sessions). Remove one first with `/session remove`.",
                ephemeral=True,
            )
            return

        dt = _parse_datetime(date, time)
        if not dt:
            await interaction.response.send_message(
                f"Couldn't parse `{date} {time}` as a date/time. Try `May 18 7pm` or `2026-05-18 19:00`.",
                ephemeral=True,
            )
            return

        scheduled_at = dt.isoformat()
        session = await database.add_session(
            scheduled_at=scheduled_at,
            created_by=str(interaction.user.id),
            note=note,
            status=status,
        )

        embed = _session_embed("📅 Session Added", session, discord.Colour.green())
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="edit", description="Edit an existing session")
    @app_commands.describe(
        id="Session ID (shown in /sessions list)",
        date="New date",
        time="New time",
        note="New note",
        status="New status",
    )
    @app_commands.choices(status=[
        app_commands.Choice(name="confirmed", value="confirmed"),
        app_commands.Choice(name="tentative", value="tentative"),
    ])
    async def edit(
        self,
        interaction: discord.Interaction,
        id: int,
        date: str | None = None,
        time: str | None = None,
        note: str | None = None,
        status: str | None = None,
    ):
        existing = await database.get_session_by_id(id)
        if not existing:
            await interaction.response.send_message(
                f"No session found with ID {id}.", ephemeral=True
            )
            return

        updates: dict = {}
        changes: list[str] = []

        if date or time:
            date_str = date or existing["scheduled_at"].split("T")[0]
            time_str = time or existing["scheduled_at"].split("T")[1][:5]
            dt = _parse_datetime(date_str, time_str)
            if not dt:
                await interaction.response.send_message(
                    "Couldn't parse the new date/time.", ephemeral=True
                )
                return
            old_dt = _fmt_dt(existing["scheduled_at"])
            new_dt = _fmt_dt(dt.isoformat())
            updates["scheduled_at"] = dt.isoformat()
            changes.append(f"**Date:** {old_dt} → {new_dt}")

        if note is not None:
            changes.append(f"**Note:** {existing.get('note') or '—'} → {note}")
            updates["note"] = note

        if status is not None:
            changes.append(f"**Status:** {existing['status']} → {status}")
            updates["status"] = status

        if not updates:
            await interaction.response.send_message(
                "No changes provided.", ephemeral=True
            )
            return

        updated = await database.update_session(id, **updates)
        if not updated:
            await interaction.response.send_message("Session not found after update.", ephemeral=True)
            return
        num = f"Session {updated['session_number']}" if updated.get("session_number") else f"Session #{updated['id']}"

        embed = discord.Embed(
            title=f"✏️ Session Updated — {num}",
            colour=discord.Colour.orange(),
            description="\n".join(changes),
        )
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="remove", description="Remove a session from the schedule")
    @app_commands.describe(id="Session ID (shown in /sessions list)")
    async def remove(self, interaction: discord.Interaction, id: int):
        session = await database.delete_session(id)
        if not session:
            await interaction.response.send_message(
                f"No session found with ID {id}.", ephemeral=True
            )
            return

        embed = _session_embed("🗑️ Session Removed", session, discord.Colour.red())
        await interaction.response.send_message(embed=embed)


async def setup(bot: discord.Client) -> None:
    group = Sessions()
    bot.tree.add_command(group)

    @bot.tree.command(name="next-session", description="Show the next upcoming D&D session")
    async def next_session(interaction: discord.Interaction):
        session = await database.get_next_session()
        if not session:
            await interaction.response.send_message(
                "No sessions scheduled. Add one with `/session add`!"
            )
            return

        embed = _session_embed("📅 Next Session", session)
        embed.add_field(name="Time Until", value=_countdown(session["scheduled_at"]), inline=False)
        await interaction.response.send_message(embed=embed)

    @bot.tree.command(name="sessions", description="List all upcoming D&D sessions")
    async def sessions_list(interaction: discord.Interaction):
        sessions = await database.list_upcoming_sessions()
        if not sessions:
            await interaction.response.send_message(
                "No upcoming sessions scheduled. Add one with `/session add`!"
            )
            return

        embed = discord.Embed(title="📅 Upcoming Sessions", colour=discord.Colour.blue())
        for s in sessions:
            num = f"Session {s['session_number']}" if s.get("session_number") else f"#{s['id']}"
            icon = _status_icon(s["status"])
            value = _fmt_dt(s["scheduled_at"])
            if s.get("note"):
                value += f"\n_{s['note']}_"
            embed.add_field(name=f"{icon} {num}", value=value, inline=False)

        await interaction.response.send_message(embed=embed)
