import io
from datetime import datetime, timezone

import discord
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

import db.database as database

_HEADER_FONT = Font(bold=True, color="FFFFFF")
_HEADER_FILL = PatternFill(fill_type="solid", fgColor="4B0082")


def _style_header_row(ws, columns: list[str]) -> None:
    for col_idx, heading in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=heading)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center")
    for col_idx in range(1, len(columns) + 1):
        ws.column_dimensions[get_column_letter(col_idx)].width = 22


def _build_workbook(
    players: list[dict],
    events: list[dict],
    sessions: list[dict],
) -> bytes:
    wb = Workbook()

    # ── Players sheet ─────────────────────────────────────────────────────────
    ws_players = wb.active or wb.create_sheet()
    ws_players.title = "Players"
    player_cols = ["Character Name", "Discord User ID", "Registered At"]
    _style_header_row(ws_players, player_cols)
    for p in players:
        ws_players.append([p["character_name"], p["discord_user_id"], p["created_at"]])

    # ── Inspiration History sheet ──────────────────────────────────────────────
    ws_events = wb.create_sheet("Inspiration History")
    event_cols = ["Character Name", "Event Type", "Reason", "Session #", "Awarded By (Discord ID)", "Timestamp"]
    _style_header_row(ws_events, event_cols)

    player_map = {p["id"]: p for p in players}
    for e in events:
        player = player_map.get(e["player_id"], {})
        ws_events.append([
            player.get("character_name", "Unknown"),
            e["event_type"].capitalize(),
            e["reason"] or "",
            e["session_number"] or "",
            e["awarded_by"] or "",
            e["timestamp"],
        ])

    # ── Sessions sheet ────────────────────────────────────────────────────────
    ws_sessions = wb.create_sheet("Sessions")
    session_cols = ["Session #", "Scheduled At", "Status", "Note", "Created By (Discord ID)", "Created At"]
    _style_header_row(ws_sessions, session_cols)
    for s in sessions:
        ws_sessions.append([
            s["session_number"] or "",
            s["scheduled_at"],
            s["status"].capitalize(),
            s["note"] or "",
            s["created_by"],
            s["created_at"],
        ])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.read()


async def setup(bot: discord.Client) -> None:
    @bot.tree.command(name="export", description="Export all bot data as an Excel spreadsheet")
    async def export(interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        async with database.get_db() as db:
            players = [dict(r) for r in await (await db.execute("SELECT * FROM player ORDER BY character_name")).fetchall()]
            events = [dict(r) for r in await (await db.execute("SELECT * FROM inspiration_event ORDER BY timestamp")).fetchall()]
            sessions = [dict(r) for r in await (await db.execute("SELECT * FROM session ORDER BY scheduled_at")).fetchall()]

        xlsx_bytes = _build_workbook(players, events, sessions)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        filename = f"delta-export-{timestamp}.xlsx"

        await interaction.followup.send(
            content="Here's your export:",
            file=discord.File(io.BytesIO(xlsx_bytes), filename=filename),
            ephemeral=True,
        )
