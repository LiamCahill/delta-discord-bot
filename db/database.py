from contextlib import asynccontextmanager

import aiosqlite
from pathlib import Path

_DB_PATH: str = ""
_SCHEMA = Path(__file__).parent / "schema.sql"


def init(db_path: str) -> None:
    global _DB_PATH
    _DB_PATH = db_path


@asynccontextmanager
async def get_db():
    async with aiosqlite.connect(_DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA foreign_keys=ON")
        yield db


async def apply_schema() -> None:
    sql = _SCHEMA.read_text()
    async with get_db() as db:
        await db.executescript(sql)
        await db.commit()


# ---------------------------------------------------------------------------
# Player helpers
# ---------------------------------------------------------------------------

async def upsert_player(discord_user_id: str, character_name: str) -> dict:
    async with get_db() as db:
        await db.execute(
            """
            INSERT INTO player (discord_user_id, character_name)
            VALUES (?, ?)
            ON CONFLICT (discord_user_id) DO UPDATE SET character_name = excluded.character_name
            """,
            (discord_user_id, character_name),
        )
        await db.commit()
        row = await (await db.execute(
            "SELECT * FROM player WHERE discord_user_id = ?", (discord_user_id,)
        )).fetchone()
        return dict(row)


async def get_player_by_discord_id(discord_user_id: str) -> dict | None:
    async with get_db() as db:
        row = await (await db.execute(
            "SELECT * FROM player WHERE discord_user_id = ?", (discord_user_id,)
        )).fetchone()
        return dict(row) if row else None


async def get_all_players() -> list[dict]:
    async with get_db() as db:
        rows = await (await db.execute("SELECT * FROM player ORDER BY character_name")).fetchall()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Inspiration event helpers
# ---------------------------------------------------------------------------

async def log_event(
    player_id: int,
    event_type: str,
    reason: str | None = None,
    session_number: int | None = None,
    awarded_by: str | None = None,
) -> dict:
    async with get_db() as db:
        cursor = await db.execute(
            """
            INSERT INTO inspiration_event (player_id, event_type, reason, session_number, awarded_by)
            VALUES (?, ?, ?, ?, ?)
            """,
            (player_id, event_type, reason, session_number, awarded_by),
        )
        await db.commit()
        row = await (await db.execute(
            "SELECT * FROM inspiration_event WHERE id = ?", (cursor.lastrowid,)
        )).fetchone()
        return dict(row)


async def get_events_for_player(player_id: int) -> list[dict]:
    async with get_db() as db:
        rows = await (await db.execute(
            "SELECT * FROM inspiration_event WHERE player_id = ? ORDER BY timestamp DESC",
            (player_id,),
        )).fetchall()
        return [dict(r) for r in rows]


async def get_inspiration_counts(player_id: int) -> dict:
    async with get_db() as db:
        row = await (await db.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE event_type = 'earned') as earned,
                COUNT(*) FILTER (WHERE event_type = 'spent')  as spent
            FROM inspiration_event
            WHERE player_id = ?
            """,
            (player_id,),
        )).fetchone()
        earned = row["earned"]
        spent = row["spent"]
        return {"earned": earned, "spent": spent, "available": earned - spent}


async def get_current_inspiration(player_id: int) -> bool:
    """True if the player's most recent event is 'earned'."""
    async with get_db() as db:
        row = await (await db.execute(
            """
            SELECT event_type FROM inspiration_event
            WHERE player_id = ?
            ORDER BY timestamp DESC
            LIMIT 1
            """,
            (player_id,),
        )).fetchone()
        if row is None:
            return False
        return row["event_type"] == "earned"


# ---------------------------------------------------------------------------
# Session helpers
# ---------------------------------------------------------------------------

async def count_upcoming_sessions() -> int:
    async with get_db() as db:
        row = await (await db.execute(
            "SELECT COUNT(*) as cnt FROM session WHERE datetime(scheduled_at) > datetime('now')"
        )).fetchone()
        return row["cnt"]


async def add_session(
    scheduled_at: str,
    created_by: str,
    session_number: int | None = None,
    note: str | None = None,
    status: str = "confirmed",
) -> dict:
    async with get_db() as db:
        cursor = await db.execute(
            """
            INSERT INTO session (session_number, scheduled_at, note, status, created_by)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_number, scheduled_at, note, status, created_by),
        )
        await db.commit()
        row = await (await db.execute(
            "SELECT * FROM session WHERE id = ?", (cursor.lastrowid,)
        )).fetchone()
        return dict(row)


async def get_session_by_id(session_id: int) -> dict | None:
    async with get_db() as db:
        row = await (await db.execute(
            "SELECT * FROM session WHERE id = ?", (session_id,)
        )).fetchone()
        return dict(row) if row else None


async def update_session(session_id: int, **fields) -> dict | None:
    if not fields:
        return await get_session_by_id(session_id)
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [session_id]
    async with get_db() as db:
        await db.execute(
            f"UPDATE session SET {set_clause}, updated_at = datetime('now') WHERE id = ?",
            values,
        )
        await db.commit()
        row = await (await db.execute(
            "SELECT * FROM session WHERE id = ?", (session_id,)
        )).fetchone()
        return dict(row) if row else None


async def delete_session(session_id: int) -> dict | None:
    existing = await get_session_by_id(session_id)
    if not existing:
        return None
    async with get_db() as db:
        await db.execute("DELETE FROM session WHERE id = ?", (session_id,))
        await db.commit()
    return existing


async def list_upcoming_sessions() -> list[dict]:
    async with get_db() as db:
        rows = await (await db.execute(
            """
            SELECT * FROM session
            WHERE datetime(scheduled_at) > datetime('now')
            ORDER BY datetime(scheduled_at) ASC
            LIMIT 5
            """
        )).fetchall()
        return [dict(r) for r in rows]


async def get_next_session() -> dict | None:
    async with get_db() as db:
        row = await (await db.execute(
            """
            SELECT * FROM session
            WHERE datetime(scheduled_at) > datetime('now')
            ORDER BY datetime(scheduled_at) ASC
            LIMIT 1
            """
        )).fetchone()
        return dict(row) if row else None
