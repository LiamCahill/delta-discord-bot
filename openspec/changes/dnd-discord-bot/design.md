## Context

Greenfield Discord bot for a small, private D&D friend group (~5–10 members). The group already uses Discord as their communication hub. There is no existing bot or codebase — this is a fresh project. The bot will be hosted in a Docker container on a Raspberry Pi NAS already running OpenMediaVault and Docker. Reliability expectations are informal (private group, no SLA); simplicity and maintainability matter more than scale.

## Goals / Non-Goals

**Goals:**
- Deliver three self-contained features: Inspiration Tracker, Dice Roller, Session Calendar
- Keep every command low-friction — commands should require minimal arguments and return clear, readable embeds
- Persist state durably in SQLite mounted as a Docker volume
- Deploy as a single Docker container with environment variable configuration
- Slash commands scoped to the configured guild for instant availability

**Non-Goals:**
- Global slash command registration (takes up to 1 hour to propagate)
- Initiative tracker, loot/inventory, NPC generation, voice integration, web dashboard
- Multi-guild support
- High-availability or horizontal scaling
- Stacking inspiration (binary only in v1)

## Decisions

### 1. Python 3.11 + discord.py v2

**Chosen:** `discord.py` v2 with its native slash command (`app_commands`) API.
**Rationale:** Best-maintained Python Discord library with first-class slash command support; large community and documentation. The group's informal hosting setup benefits from a single-language stack with no compiled dependencies.
**Alternative considered:** `disnake` or `nextcord` — both are forks of discord.py with app commands; discord.py v2 is the canonical upstream choice.

### 2. SQLite via aiosqlite

**Chosen:** SQLite with `aiosqlite` for async access.
**Rationale:** A single-writer, low-concurrency bot serving <10 users has no need for a database server. SQLite mounted as a Docker volume provides durable persistence with zero infrastructure overhead. `aiosqlite` keeps database I/O non-blocking so it never stalls the event loop.
**Alternative considered:** PostgreSQL — overkill; requires a second container and network configuration.

### 3. Cogs architecture

**Chosen:** Each feature lives in its own `discord.py` Cog (`cogs/inspiration.py`, `cogs/dice.py`, `cogs/sessions.py`).
**Rationale:** Cogs are discord.py's native module system. They allow each feature to be developed, tested, and reasoned about independently, while sharing a single bot instance and DB connection.

### 4. Inspiration as a binary flag derived from event log

**Chosen:** Inspiration status is computed by scanning the event log (latest event per player determines current state) rather than storing a separate boolean column.
**Rationale:** The requirements specify an immutable event log. Deriving current state from the log avoids dual-write consistency bugs and gives full auditability for free.
**Trade-off:** Slightly more expensive to query, but with <10 players and an indexed `player_id`, this is negligible.

### 5. dateparser for natural date input

**Chosen:** Use the `dateparser` library to accept natural date strings (`May 18`, `next Saturday`, `2026-05-18`) for session scheduling.
**Rationale:** Reduces friction for the most common scheduling workflow. All dates stored and displayed in Eastern time (as specified).
**Risk:** Ambiguous input can be misinterpreted. Mitigation: the bot echoes the parsed date back in the confirmation embed so users can verify before committing.

### 6. Guild-scoped slash command registration

**Chosen:** Register all slash commands scoped to `DISCORD_GUILD_ID` at startup.
**Rationale:** Guild commands propagate instantly vs. up to 1 hour for global commands. The bot is private-server-only, so there is no benefit to global registration.

### 7. Paginated history with discord.py Views

**Chosen:** Use `discord.ui.View` with Previous/Next buttons for the `/inspiration history` paginated embed.
**Rationale:** discord.py v2 provides a clean component interaction model via Views. 10 events per page with ephemeral delivery keeps history private.

## Risks / Trade-offs

- **SQLite WAL mode under concurrent reads:** Multiple users hitting commands simultaneously could see brief locking. → Enable WAL mode at DB init; aiosqlite's async model already serialises writes naturally.
- **Raspberry Pi uptime:** The bot goes offline if the Pi reboots. → Acceptable for an informal group; add `restart: unless-stopped` in docker-compose.
- **dateparser ambiguity:** "May 5" parsed relative to system locale/timezone. → Pin `PREFERRED_DAY_OF_MONTH` and timezone in dateparser settings; echo parsed result in confirmation.
- **Discord interaction timeout (3s):** Slow DB queries could cause interaction expiry. → All DB helpers are async; SQLite on local storage is fast enough for this scale.
- **No auth on `/inspiration give`:** Any registered player can award inspiration to any other (including themselves). → This is an explicit product decision per requirements ("any registered player can award"). The public embed creates social accountability.
