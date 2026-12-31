CREATE TABLE IF NOT EXISTS player (
    id              INTEGER PRIMARY KEY,
    discord_user_id TEXT UNIQUE NOT NULL,
    character_name  TEXT NOT NULL,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_player_discord_user_id ON player (discord_user_id);

CREATE TABLE IF NOT EXISTS inspiration_event (
    id             INTEGER PRIMARY KEY,
    player_id      INTEGER NOT NULL REFERENCES player(id),
    event_type     TEXT NOT NULL CHECK (event_type IN ('earned', 'spent')),
    reason         TEXT,
    session_number INTEGER,
    awarded_by     TEXT,
    timestamp      DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_inspiration_event_player_id ON inspiration_event (player_id);

CREATE TABLE IF NOT EXISTS session (
    id             INTEGER PRIMARY KEY,
    session_number INTEGER,
    scheduled_at   DATETIME NOT NULL,
    note           TEXT,
    status         TEXT NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed', 'tentative')),
    created_by     TEXT NOT NULL,
    created_at     DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at     DATETIME
);

-- ---------------------------------------------------------------------------
-- Game night
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS setting (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roster_member (
    discord_user_id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS game (
    name   TEXT PRIMARY KEY COLLATE NOCASE,
    weight INTEGER NOT NULL CHECK (weight >= 0)
);

-- One row per scheduled post that has gone out, so a restart never double-posts.
CREATE TABLE IF NOT EXISTS game_night_post (
    game_date TEXT NOT NULL,
    kind      TEXT NOT NULL CHECK (kind IN ('checkin', 'nudge', 'pick', 'reminder')),
    PRIMARY KEY (game_date, kind)
);

-- Weeks that were called off.
CREATE TABLE IF NOT EXISTS skipped_night (
    game_date TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS rsvp (
    game_date       TEXT NOT NULL,
    discord_user_id TEXT NOT NULL,
    answer          TEXT NOT NULL CHECK (answer IN ('in', 'out')),
    PRIMARY KEY (game_date, discord_user_id)
);

-- What's particular to one week. NULL start_time means the default.
CREATE TABLE IF NOT EXISTS game_night (
    game_date          TEXT PRIMARY KEY,
    start_time         TEXT,
    game_name          TEXT,
    checkin_message_id TEXT,
    checkin_url        TEXT
);

CREATE TABLE IF NOT EXISTS time_request (
    id           INTEGER PRIMARY KEY,
    game_date    TEXT NOT NULL,
    start_time   TEXT NOT NULL,
    requested_by TEXT NOT NULL,
    accepted     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS time_vote (
    request_id      INTEGER NOT NULL REFERENCES time_request(id),
    discord_user_id TEXT NOT NULL,
    vote            TEXT NOT NULL CHECK (vote IN ('yes', 'no')),
    PRIMARY KEY (request_id, discord_user_id)
);

-- ---------------------------------------------------------------------------
-- Most anticipated games
-- ---------------------------------------------------------------------------

-- Shared between everyone waiting for the same game, so a delay only has to be entered once.
CREATE TABLE IF NOT EXISTS anticipated_game (
    id             INTEGER PRIMARY KEY,
    name           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    release_date   TEXT,  -- exact day, or NULL if there isn't one yet
    release_window TEXT,  -- shown while there's no exact day, e.g. 'Q3 2027'
    released       INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS anticipated_by (
    game_id         INTEGER NOT NULL REFERENCES anticipated_game(id),
    discord_user_id TEXT NOT NULL,
    PRIMARY KEY (game_id, discord_user_id)
);
