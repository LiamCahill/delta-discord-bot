## Why

The friend group already coordinates D&D sessions, tracks inspiration awards, and rolls dice — but all of this happens manually through chat, which creates friction and causes things to get lost. A dedicated Discord bot centralises these workflows where the group already communicates.

## What Changes

- Introduce a fully new Discord bot project (Python 3.11 + discord.py v2) with slash command support
- Add an Inspiration Point Tracker — award, spend, and view inspiration history per character
- Add a Dice Roller — parse standard dice notation and return formatted roll results
- Add a Session Calendar — schedule, edit, and surface upcoming D&D sessions
- Provide Docker deployment artifacts (Dockerfile, docker-compose.yml) for Raspberry Pi hosting
- Persist all state in SQLite (aiosqlite), mounted as a Docker volume

## Capabilities

### New Capabilities

- `inspiration-tracker`: Award and spend D&D Inspiration per registered character, with full immutable event history and paginated log views
- `dice-roller`: Stateless dice roller supporting standard notation (XdY, modifiers, keep-highest/lowest) with crit/fumble callouts
- `session-calendar`: Schedule up to 5 upcoming D&D sessions with date/time, notes, and status; surface the next session on demand

### Modified Capabilities

<!-- None — this is a greenfield project -->

## Impact

- **New project**: no existing code is modified
- **Dependencies**: `discord.py` v2, `aiosqlite`, `python-dotenv`, `dateparser` (natural date parsing)
- **Infrastructure**: Docker container on Raspberry Pi running OpenMediaVault; SQLite DB file on host volume
- **Discord permissions required**: Send Messages, Embed Links, Read Message History, Add Reactions, Use Slash Commands
- **Config surface**: `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID`, `DATABASE_PATH` via `.env`
