"""Shared fixtures. Tests use a temporary database and fake Discord objects: nothing goes online."""
import os

# Set before bot.py is imported. load_dotenv() doesn't override these, so the real token is never used.
os.environ["DISCORD_BOT_TOKEN"] = "test-token"
os.environ["DISCORD_GUILD_ID"] = "1"
os.environ["DATABASE_PATH"] = "/nonexistent/tests-must-use-the-db-fixture.db"

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

import db.database as database
from cogs import gamenight


class FakeChannel:
    """Records what would have been sent. Set `error` to make sending fail."""
    id = 5
    mention = "<#5>"

    def __init__(self):
        self.sent = []
        self.edited = {}  # message id -> latest embed
        self.error = None

    async def send(self, content=None, **kwargs):
        if self.error:
            raise self.error
        message_id = len(self.sent) + 1
        message = SimpleNamespace(id=message_id, jump_url=f"https://discord.test/{message_id}", content=content, **kwargs)
        self.sent.append(message)
        return message

    def get_partial_message(self, message_id):
        async def edit(embed):
            self.edited[message_id] = embed
        return SimpleNamespace(edit=edit)


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "bot.db"


@pytest.fixture
async def db(db_path):
    database.init(str(db_path))
    await database.apply_schema()
    return database


@pytest.fixture
def channel():
    return FakeChannel()


@pytest.fixture
async def client(db, channel):
    """A stand-in bot whose game night channel is already configured."""
    await db.set_setting(gamenight.CHANNEL_KEY, str(channel.id))
    return SimpleNamespace(get_channel=lambda _id: channel)


def make_interaction(user_id=11, client=None):
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id),
        client=client,
        response=SimpleNamespace(
            send_message=AsyncMock(), edit_message=AsyncMock(), defer=AsyncMock(), send_modal=AsyncMock()
        ),
        followup=SimpleNamespace(send=AsyncMock()),
    )


@pytest.fixture
def interaction():
    return make_interaction()


async def click(button, interaction):
    """Rebuild a button from its custom id, as discord.py does after a restart, then press it."""
    match = type(button).__discord_ui_compiled_template__.fullmatch(button.item.custom_id)
    assert match, "custom id doesn't match the template, so clicks would be ignored"
    rebuilt = await type(button).from_custom_id(interaction, button.item, match)
    await rebuilt.callback(interaction)


@pytest.fixture
def set_now(monkeypatch):
    """Freeze the bot's clock: set_now(eastern(4, 9, 15))."""
    return lambda moment: monkeypatch.setattr(gamenight, "_now", lambda: moment)


def eastern(day, hour, minute, month=1):
    """A moment in 2027, Eastern time. January 4 and 11 are Mondays."""
    return datetime(2027, month, day, hour, minute, tzinfo=gamenight.TIMEZONE)
