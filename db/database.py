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
        await _allow_nudges(db)
        await db.executescript(sql)
        await db.commit()


async def _allow_nudges(db) -> None:
    """Databases from before the nudge reject that kind of post. SQLite can't edit a CHECK, so rebuild."""
    row = await (await db.execute("SELECT sql FROM sqlite_master WHERE name = 'game_night_post'")).fetchone()
    if row is None or "'nudge'" in row["sql"]:
        return
    await db.executescript(
        """
        BEGIN;
        CREATE TABLE game_night_post_new (
            game_date TEXT NOT NULL,
            kind      TEXT NOT NULL CHECK (kind IN ('checkin', 'nudge', 'pick', 'reminder')),
            PRIMARY KEY (game_date, kind)
        );
        INSERT INTO game_night_post_new SELECT game_date, kind FROM game_night_post;
        DROP TABLE game_night_post;
        ALTER TABLE game_night_post_new RENAME TO game_night_post;
        COMMIT;
        """
    )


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


# ---------------------------------------------------------------------------
# Game night helpers
# ---------------------------------------------------------------------------

async def _write(sql: str, params: tuple = ()) -> int:
    """Run one write statement and return the number of rows it changed."""
    async with get_db() as db:
        cursor = await db.execute(sql, params)
        await db.commit()
        return cursor.rowcount


async def get_setting(key: str) -> str | None:
    async with get_db() as db:
        row = await (await db.execute(
            "SELECT value FROM setting WHERE key = ?", (key,)
        )).fetchone()
        return row["value"] if row else None


async def set_setting(key: str, value: str) -> None:
    await _write(
        """
        INSERT INTO setting (key, value) VALUES (?, ?)
        ON CONFLICT (key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


async def add_roster_member(discord_user_id: str) -> bool:
    return await _write(
        "INSERT OR IGNORE INTO roster_member (discord_user_id) VALUES (?)", (discord_user_id,)
    ) > 0


async def remove_roster_member(discord_user_id: str) -> bool:
    return await _write(
        "DELETE FROM roster_member WHERE discord_user_id = ?", (discord_user_id,)
    ) > 0


async def get_roster() -> list[str]:
    async with get_db() as db:
        rows = await (await db.execute(
            "SELECT discord_user_id FROM roster_member ORDER BY rowid"
        )).fetchall()
        return [r["discord_user_id"] for r in rows]


async def set_game(name: str, weight: int) -> None:
    await _write(
        """
        INSERT INTO game (name, weight) VALUES (?, ?)
        ON CONFLICT (name) DO UPDATE SET weight = excluded.weight
        """,
        (name, weight),
    )


async def remove_game(name: str) -> bool:
    return await _write("DELETE FROM game WHERE name = ?", (name,)) > 0


async def list_games() -> list[dict]:
    async with get_db() as db:
        rows = await (await db.execute(
            "SELECT name, weight FROM game ORDER BY weight DESC, name"
        )).fetchall()
        return [dict(r) for r in rows]


async def claim_post(game_date: str, kind: str) -> bool:
    """Reserve a scheduled post. False means it was already claimed."""
    return await _write(
        "INSERT OR IGNORE INTO game_night_post (game_date, kind) VALUES (?, ?)", (game_date, kind)
    ) > 0


async def release_post(game_date: str, kind: str) -> None:
    await _write(
        "DELETE FROM game_night_post WHERE game_date = ? AND kind = ?", (game_date, kind)
    )


async def set_rsvp(game_date: str, discord_user_id: str, answer: str) -> None:
    await _write(
        """
        INSERT INTO rsvp (game_date, discord_user_id, answer) VALUES (?, ?, ?)
        ON CONFLICT (game_date, discord_user_id) DO UPDATE SET answer = excluded.answer
        """,
        (game_date, discord_user_id, answer),
    )


async def get_rsvps(game_date: str) -> dict[str, str]:
    async with get_db() as db:
        rows = await (await db.execute(
            "SELECT discord_user_id, answer FROM rsvp WHERE game_date = ? ORDER BY rowid",
            (game_date,),
        )).fetchall()
        return {r["discord_user_id"]: r["answer"] for r in rows}


async def get_game_night(game_date: str) -> dict:
    """This week's details; empty if nothing has been recorded yet."""
    async with get_db() as db:
        row = await (await db.execute(
            "SELECT * FROM game_night WHERE game_date = ?", (game_date,)
        )).fetchone()
        return dict(row) if row else {}


async def update_game_night(game_date: str, **fields) -> None:
    columns = ", ".join(fields)
    updates = ", ".join(f"{k} = excluded.{k}" for k in fields)
    await _write(
        f"""
        INSERT INTO game_night (game_date, {columns}) VALUES (?{", ?" * len(fields)})
        ON CONFLICT (game_date) DO UPDATE SET {updates}
        """,
        (game_date, *fields.values()),
    )


async def skip_night(game_date: str) -> bool:
    return await _write("INSERT OR IGNORE INTO skipped_night (game_date) VALUES (?)", (game_date,)) > 0


async def unskip_night(game_date: str) -> bool:
    return await _write("DELETE FROM skipped_night WHERE game_date = ?", (game_date,)) > 0


async def get_skipped() -> list[str]:
    async with get_db() as db:
        rows = await (await db.execute("SELECT game_date FROM skipped_night ORDER BY game_date")).fetchall()
        return [r["game_date"] for r in rows]


async def list_past_nights(before: str, limit: int = 10) -> list[dict]:
    """Newest first. Leaves out skipped weeks and weeks where nothing happened."""
    async with get_db() as db:
        rows = await (await db.execute(
            """
            SELECT game_date, game_name FROM game_night AS night
            WHERE game_date < ?
              AND game_date NOT IN (SELECT game_date FROM skipped_night)
              AND (game_name IS NOT NULL OR EXISTS (
                  SELECT 1 FROM rsvp WHERE rsvp.game_date = night.game_date AND answer = 'in'
              ))
            ORDER BY game_date DESC LIMIT ?
            """,
            (before, limit),
        )).fetchall()
        return [dict(r) for r in rows]


async def add_time_request(game_date: str, start_time: str, requested_by: str) -> dict:
    """Record a request. The requester counts as the first yes vote."""
    async with get_db() as db:
        cursor = await db.execute(
            "INSERT INTO time_request (game_date, start_time, requested_by) VALUES (?, ?, ?)",
            (game_date, start_time, requested_by),
        )
        await db.execute(
            "INSERT INTO time_vote (request_id, discord_user_id, vote) VALUES (?, ?, 'yes')",
            (cursor.lastrowid, requested_by),
        )
        await db.commit()
        request_id = cursor.lastrowid
    return await get_time_request(request_id)


async def get_time_request(request_id: int) -> dict | None:
    async with get_db() as db:
        row = await (await db.execute(
            "SELECT * FROM time_request WHERE id = ?", (request_id,)
        )).fetchone()
        return dict(row) if row else None


async def accept_time_request(request_id: int) -> bool:
    """False if it was already accepted, so two quick votes can't apply it twice."""
    return await _write(
        "UPDATE time_request SET accepted = 1 WHERE id = ? AND accepted = 0", (request_id,)
    ) > 0


async def set_time_vote(request_id: int, discord_user_id: str, vote: str) -> None:
    await _write(
        """
        INSERT INTO time_vote (request_id, discord_user_id, vote) VALUES (?, ?, ?)
        ON CONFLICT (request_id, discord_user_id) DO UPDATE SET vote = excluded.vote
        """,
        (request_id, discord_user_id, vote),
    )


async def get_time_votes(request_id: int) -> dict[str, str]:
    async with get_db() as db:
        rows = await (await db.execute(
            "SELECT discord_user_id, vote FROM time_vote WHERE request_id = ? ORDER BY rowid",
            (request_id,),
        )).fetchall()
        return {r["discord_user_id"]: r["vote"] for r in rows}


# ---------------------------------------------------------------------------
# Most anticipated games helpers
# ---------------------------------------------------------------------------

async def list_anticipated(released: bool = False) -> list[dict]:
    """Every upcoming (or released) game with the people who listed it, soonest first."""
    async with get_db() as db:
        rows = await (await db.execute(
            """
            SELECT g.*, b.discord_user_id
            FROM anticipated_game g JOIN anticipated_by b ON b.game_id = g.id
            WHERE g.released = ?
            ORDER BY g.release_date IS NULL, g.release_date, g.name, b.rowid
            """,
            (int(released),),
        )).fetchall()
    games: dict[int, dict] = {}
    for row in rows:
        game = games.setdefault(row["id"], {**dict(row), "wanted_by": []})
        game["wanted_by"].append(row["discord_user_id"])
    return list(games.values())


async def get_anticipated(name: str) -> dict | None:
    async with get_db() as db:
        row = await (await db.execute(
            "SELECT * FROM anticipated_game WHERE name = ?", (name,)
        )).fetchone()
        return dict(row) if row else None


async def add_anticipated(
    name: str, discord_user_id: str, release_date: str | None, release_window: str | None, limit: int
) -> str:
    """Put a game on someone's list: 'added', 'already' or 'full'. Released games don't count
    towards the limit. If the game is already known, its release date is left alone."""
    async with get_db() as db:
        await db.execute("BEGIN IMMEDIATE")  # so two quick adds can't both take the last slot
        rows = await (await db.execute(
            """
            SELECT g.name = ? COLLATE NOCASE AS same
            FROM anticipated_game g JOIN anticipated_by b ON b.game_id = g.id
            WHERE b.discord_user_id = ? AND NOT g.released
            """,
            (name, discord_user_id),
        )).fetchall()
        if any(r["same"] for r in rows):
            return "already"
        if len(rows) >= limit:
            return "full"
        await db.execute(
            """
            INSERT INTO anticipated_game (name, release_date, release_window) VALUES (?, ?, ?)
            ON CONFLICT (name) DO NOTHING
            """,
            (name, release_date, release_window),
        )
        await db.execute(
            """
            INSERT INTO anticipated_by (game_id, discord_user_id)
            SELECT id, ? FROM anticipated_game WHERE name = ?
            """,
            (discord_user_id, name),
        )
        await db.commit()
        return "added"


async def remove_anticipated(name: str, discord_user_id: str) -> bool:
    """Take an upcoming game off someone's list, and forget it once nobody wants it."""
    async with get_db() as db:
        cursor = await db.execute(
            """
            DELETE FROM anticipated_by WHERE discord_user_id = ? AND game_id IN
                (SELECT id FROM anticipated_game WHERE name = ? AND NOT released)
            """,
            (discord_user_id, name),
        )
        await db.execute(
            "DELETE FROM anticipated_game WHERE id NOT IN (SELECT game_id FROM anticipated_by)"
        )
        await db.commit()
        return cursor.rowcount > 0


async def set_release(name: str, release_date: str | None, release_window: str | None) -> None:
    """Change when a game comes out. A released game goes back to upcoming."""
    await _write(
        "UPDATE anticipated_game SET release_date = ?, release_window = ?, released = 0 WHERE name = ?",
        (release_date, release_window, name),
    )


async def mark_released(game_id: int, released: bool = True) -> bool:
    """False if it already had that status, so a release is announced only once."""
    return await _write(
        "UPDATE anticipated_game SET released = ? WHERE id = ? AND released != ?",
        (int(released), game_id, int(released)),
    ) > 0
