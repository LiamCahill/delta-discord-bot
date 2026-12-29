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


@pytest.mark.parametrize("day, expected", [(4, 4), (5, 11), (10, 11)])
def test_next_game_date(day, expected):
    assert _next_game_date(eastern(day, 0, 0).date()) == eastern(expected, 0, 0).date()


async def test_full_monday_posts_each_message_once(client, channel, db):
    await db.add_roster_member("11")
    await db.set_game("Rust", 1)
    for hour in range(24):
        for minute in range(60):
            await run_due_posts(client, eastern(4, hour, minute))
    assert [m.embed.title for m in channel.sent] == ["🎮 Game night check-in", "🎲 We're playing Rust!", "⏰ Rust starts soon"]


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
