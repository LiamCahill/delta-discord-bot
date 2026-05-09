## 1. Project Scaffolding

- [x] 1.1 Initialise project directory structure (`bot.py`, `cogs/`, `db/`)
- [x] 1.2 Create `requirements.txt` with `discord.py`, `aiosqlite`, `python-dotenv`, `dateparser`
- [x] 1.3 Create `.env.example` with `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID`, `DATABASE_PATH`
- [x] 1.4 Write `Dockerfile` (Python 3.11 slim base, copy source, install deps, run `bot.py`)
- [x] 1.5 Write `docker-compose.yml` (single service, env_file, volume mount for SQLite DB, `restart: unless-stopped`)

## 2. Database Layer

- [x] 2.1 Write `db/schema.sql` with `player` and `inspiration_event` table definitions (indexes on `discord_user_id`, `player_id`)
- [x] 2.2 Add `session` table definition to `db/schema.sql`
- [x] 2.3 Write `db/database.py` — async DB helper: `get_db()` connection factory, WAL mode init, schema-on-startup migration
- [x] 2.4 Add helper functions for player CRUD (`upsert_player`, `get_player_by_discord_id`, `get_all_players`)
- [x] 2.5 Add helper functions for inspiration events (`log_event`, `get_events_for_player`, `get_current_inspiration`)
- [x] 2.6 Add helper functions for sessions (`add_session`, `get_session_by_id`, `update_session`, `delete_session`, `list_upcoming_sessions`, `count_upcoming_sessions`)

## 3. Bot Entry Point

- [x] 3.1 Write `bot.py`: load env vars, create `discord.Client` with `Intents`, load all cogs, sync guild slash commands on `on_ready`, connect

## 4. Inspiration Tracker Cog

- [x] 4.1 Create `cogs/inspiration.py` with a `Inspiration` cog and `/inspiration` command group
- [x] 4.2 Implement `/inspiration register <character_name>` — upsert player, ephemeral confirmation
- [x] 4.3 Implement `/inspiration give <player> <reason> [session]` — validate both users registered, log event, post public embed; warn if target already has inspiration
- [x] 4.4 Implement `/inspiration spend [reason]` — validate caller registered and has inspiration, log spent event, post public embed
- [x] 4.5 Implement `/inspiration status` — query all players and current inspiration state, post public embed
- [x] 4.6 Implement `/inspiration history [player]` — query events, build paginated ephemeral embed with `discord.ui.View` Previous/Next buttons (10 events/page)

## 5. Dice Roller Cog

- [x] 5.1 Create `cogs/dice.py` with a `Dice` cog
- [x] 5.2 Write dice notation parser supporting: `XdY`, `dY` (implicit 1), `XdY+N`, `XdY-N`, `XdYkhN`, `XdYklN`
- [x] 5.3 Implement roll logic: roll all dice, apply keep-highest/lowest filtering, apply modifier, compute total
- [x] 5.4 Implement `/roll <notation>` — parse notation, roll, post public embed with individual dice and total
- [x] 5.5 Add crit (natural 20) and fumble (natural 1) callouts for single-d20 rolls
- [x] 5.6 Return ephemeral error with format hint on unrecognised or invalid notation

## 6. Session Calendar Cog

- [x] 6.1 Create `cogs/sessions.py` with a `Sessions` cog
- [x] 6.2 Implement `/session add <date> <time> [note] [status]` — parse date with `dateparser` (Eastern TZ), enforce 5-session cap, insert, post public embed
- [x] 6.3 Implement `/session edit <id> [date] [time] [note] [status]` — patch only supplied fields, post public embed showing before/after for each field
- [x] 6.4 Implement `/session remove <id>` — delete session, post public embed with removed session details
- [x] 6.5 Implement `/next-session` — query earliest future session, post public embed with countdown; friendly message if none scheduled
- [x] 6.6 Implement `/sessions list` — query all upcoming sessions in chronological order, post public embed (exclude past sessions)

## 7. Error Handling & Polish

- [x] 7.1 Add a global error handler in `bot.py` that catches unhandled command errors and replies ephemerally with a generic "something went wrong" message while logging the full traceback to stdout
- [x] 7.2 Verify all commands return ephemeral errors (never public stack traces) for user-facing failures
- [x] 7.3 Confirm all embeds match the visibility table (ephemeral vs. public) from the requirements

## 8. Verification

- [ ] 8.1 Deploy container locally and register slash commands against a test guild
- [ ] 8.2 Run through the golden path for each command: register, give, spend, status, history, roll, session add/edit/remove, next-session, sessions list
- [ ] 8.3 Verify edge cases: unregistered user, no inspiration to spend, schedule full (5 sessions), invalid dice notation, past session excluded from list

