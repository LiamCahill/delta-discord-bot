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
