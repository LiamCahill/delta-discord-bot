"""When posts go out, and that they go out only once."""
import asyncio
from datetime import datetime, timezone
from unittest.mock import MagicMock

import discord
import pytest

from cogs.gamenight import CHECKIN_AT, PICK_AT, _is_due, _next_game_date, run_due_posts
from conftest import eastern


@pytest.mark.parametrize("moment, at, due", [
    (eastern(4, 9, 14), CHECKIN_AT, False),
    (eastern(4, 9, 15), CHECKIN_AT, True),
    (eastern(4, 9, 44), CHECKIN_AT, True),    # late start, inside the 30-minute grace
    (eastern(4, 9, 45), CHECKIN_AT, False),
    (eastern(4, 11, 59), PICK_AT, False),
    (eastern(4, 12, 0), PICK_AT, True),
    (eastern(4, 12, 30), PICK_AT, False),
    (eastern(3, 9, 15), CHECKIN_AT, False),   # Sunday
    (eastern(5, 9, 15), CHECKIN_AT, False),   # Tuesday
])
def test_is_due(moment, at, due):
    assert _is_due(moment, at) is due


@pytest.mark.parametrize("utc", [
    datetime(2027, 1, 4, 14, 15, tzinfo=timezone.utc),   # winter, UTC-5
    datetime(2027, 7, 5, 13, 15, tzinfo=timezone.utc),   # summer, UTC-4
])
def test_checkin_stays_at_915_eastern_across_dst(utc):
    assert _is_due(utc.astimezone(eastern(1, 0, 0).tzinfo), CHECKIN_AT)


@pytest.mark.parametrize("moment, expected", [
    (eastern(4, 0, 0), 4), (eastern(4, 20, 29), 4),
    (eastern(4, 20, 30), 11), (eastern(4, 23, 59), 11),   # tonight's has started
    (eastern(5, 0, 0), 11), (eastern(10, 23, 59), 11),
])
async def test_next_game_date(db, moment, expected):
    assert await _next_game_date(moment) == eastern(expected, 0, 0).date()


@pytest.mark.parametrize("start, moment, expected", [
    ("21:15", eastern(4, 21, 14), 4), ("21:15", eastern(4, 21, 15), 11),
    ("19:00", eastern(4, 19, 0), 11),
])
async def test_next_game_date_follows_a_changed_start(db, start, moment, expected):
    await db.update_game_night("2027-01-04", start_time=start)
    assert await _next_game_date(moment) == eastern(expected, 0, 0).date()


async def test_full_monday_posts_each_message_once(client, channel, db):
    await db.add_roster_member("11")
    await db.set_game("Rust", 1)
    for hour in range(24):
        for minute in range(60):
            await run_due_posts(client, eastern(4, hour, minute))
    checkin, nudge, pick, reminder = channel.sent
    assert checkin.embed.title == "🎮 Game night check-in"
    assert nudge.content == "Are you in for game night tonight? <@11>"
    assert pick.embed.title == "🎲 We're playing Rust!"
    assert reminder.embed.title == "⏰ Rust starts soon"


async def test_posts_again_the_following_monday(client, channel):
    await run_due_posts(client, eastern(4, 9, 15))
    await run_due_posts(client, eastern(11, 9, 15))
    assert len(channel.sent) == 2


async def test_nothing_posts_without_a_channel(client, channel, db):
    await db._write("DELETE FROM setting")
    await run_due_posts(client, eastern(4, 9, 15))
    assert channel.sent == []


async def test_retries_when_discord_rejects_the_message(client, channel):
    channel.error = discord.HTTPException(MagicMock(status=500, reason="down"), "down")
    with pytest.raises(discord.HTTPException):
        await run_due_posts(client, eastern(4, 9, 15))
    channel.error = None
    await run_due_posts(client, eastern(4, 9, 16))
    assert len(channel.sent) == 1


async def test_does_not_risk_a_double_ping_after_a_timeout(client, channel):
    channel.error = asyncio.TimeoutError()  # the message may or may not have arrived
    with pytest.raises(asyncio.TimeoutError):
        await run_due_posts(client, eastern(4, 9, 15))
    channel.error = None
    await run_due_posts(client, eastern(4, 9, 16))
    assert channel.sent == []
