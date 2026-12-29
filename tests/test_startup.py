"""The real bot.py starts, registers the right commands and keeps existing data."""
import sqlite3

import bot as bot_module
from cogs.gamenight import PINGS, RsvpButton, TimeRequestButton, TimeVoteButton

# The tables as they exist on the Pi from the D&D version.
OLD_SCHEMA = """
CREATE TABLE player (
    id INTEGER PRIMARY KEY, discord_user_id TEXT UNIQUE NOT NULL,
    character_name TEXT NOT NULL, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
INSERT INTO player (discord_user_id, character_name) VALUES ('9', 'Old Hero');
"""


async def test_startup_on_an_existing_database(db_path, monkeypatch):
    with sqlite3.connect(db_path) as old:
        old.executescript(OLD_SCHEMA)
    monkeypatch.setattr(bot_module, "DB_PATH", str(db_path))

    bot = bot_module.Bot()
    await bot._async_setup_hook()  # normally done by login()
    registered = {}

    async def fake_sync(guild):
        for command in bot.tree.get_commands(guild=guild):
            registered[command.name] = {sub.name for sub in command.commands}

    monkeypatch.setattr(bot.tree, "sync", fake_sync)
    buttons = []
    monkeypatch.setattr(bot, "add_dynamic_items", lambda *items: buttons.extend(items))
    await bot.setup_hook()
    try:
        assert registered == {
            "gamenight": {"channel", "add-member", "remove-member", "status", "checkin", "pick", "start-time"},
            "game": {"set", "remove", "list"},
        }
        assert set(buttons) == {RsvpButton, TimeRequestButton, TimeVoteButton}, "buttons would ignore clicks"
        assert bot.game_night_scheduler.is_running()
        assert bot.allowed_mentions.to_dict() == {"parse": []}, "replies would ping by default"
        assert bot.allowed_mentions.merge(PINGS).to_dict()["parse"] == ["users"], "check-ins wouldn't ping"
        players = await bot_module.database.get_all_players()
        assert [p["character_name"] for p in players] == ["Old Hero"]
    finally:
        bot.game_night_scheduler.cancel()
        await bot.close()
