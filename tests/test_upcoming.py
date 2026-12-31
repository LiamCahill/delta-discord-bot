"""Most anticipated games: lists, the limit of three, and release-day announcements."""
import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock

import discord
import pytest

from cogs.upcoming import Upcoming, announce_releases, read_release
from conftest import eastern, make_interaction

TODAY = date(2027, 1, 5)


@pytest.fixture(autouse=True)
def tuesday(set_now):
    set_now(eastern(5, 10, 0))


async def run(command, *args, user=11, **kwargs):
    """Run an /upcoming command as someone and return the reply."""
    group, interaction = Upcoming(), make_interaction(user)
    await group.get_command(command).callback(group, interaction, *args, **kwargs)
    call = interaction.response.send_message.call_args
    return call.args[0] if call.args else call.kwargs["embed"].description


async def names(db, released=False):
    return [g["name"] for g in await db.list_anticipated(released)]


# ── Dates ─────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, exact", [
    ("May 14 2027", "2027-05-14"), ("May 14th, 2027", "2027-05-14"), ("5/14/2027", "2027-05-14"),
    ("2027-05-14", "2027-05-14"), ("May 14", "2027-05-14"), ("Jan 4", "2028-01-04"), ("today", "2027-01-05"),
])
def test_exact_dates(text, exact):
    assert read_release(text, TODAY) == (exact, None, None)


@pytest.mark.parametrize("text", ["Q3 2027", "May 2027", "2027", "fall 2027", "2027-05", "Mya 14"])
def test_vague_dates_are_kept_as_text_not_guessed(text):
    assert read_release(text, TODAY) == (None, text, None)


@pytest.mark.parametrize("text", [None, "", "TBD", "tba"])
def test_no_date(text):
    assert read_release(text, TODAY) == (None, None, None)


async def test_past_dates_are_refused(db):
    assert "already passed" in await run("add", "Hades", "Jan 4 2027")
    assert await names(db) == []


# ── Lists ─────────────────────────────────────────────────────────────────────

async def test_three_is_the_limit_per_person(db):
    for name in ("A", "B", "C"):
        await run("add", name)
    assert "full" in await run("add", "D")
    assert await names(db) == ["A", "B", "C"]
    await run("add", "D", user=22)  # someone else still has room
    assert await names(db) == ["A", "B", "C", "D"]


async def test_two_quick_adds_cannot_exceed_the_limit(db):
    await run("add", "A")
    await run("add", "B")
    results = await asyncio.gather(*(db.add_anticipated(n, "11", None, None, 3) for n in ("C", "D")))
    assert sorted(results) == ["added", "full"]


async def test_adding_twice(db):
    await run("add", "Persona 6")
    assert "already on your list" in await run("add", "persona 6")


async def test_list_is_per_person_and_soonest_first(db):
    await run("add", "No date")
    await run("add", "Later", "June 1 2027")
    await run("add", "Sooner", "Feb 1 2027")
    await run("add", "Theirs", "Q3 2027", user=22)
    everyone = await run("list")
    order = [everyone.index(s) for s in ("<@11>", "Sooner", "Later", "No date")]
    assert order == sorted(order)
    assert "**Theirs**: Q3 2027" in everyone
    assert "February 1, 2027" in everyone
    only_one = await run("list", SimpleNamespace(id=22))
    assert "Theirs" in only_one and "Sooner" not in only_one


async def test_shared_game_has_one_date(db):
    await run("add", "Persona 6", "May 14 2027")
    assert "already set that date" in await run("add", "persona 6", "May 20 2027", user=22)
    await run("date", "Persona 6", "June 1 2027", user=22)  # delayed
    [game] = await db.list_anticipated()
    assert game["wanted_by"] == ["11", "22"]
    assert game["release_date"] == "2027-06-01"


async def test_adding_fills_in_a_missing_date(db):
    await run("add", "Persona 6")
    await run("add", "Persona 6", "May 14 2027", user=22)
    assert (await db.get_anticipated("Persona 6"))["release_date"] == "2027-05-14"


async def test_adding_without_a_date_keeps_the_known_one(db):
    await run("add", "Persona 6", "May 14 2027")
    await run("add", "Persona 6", user=22)
    assert (await db.get_anticipated("Persona 6"))["release_date"] == "2027-05-14"


async def test_remove_only_affects_your_own_list(db):
    await run("add", "Persona 6")
    await run("add", "Persona 6", user=22)
    await run("remove", "persona 6")
    assert (await db.list_anticipated())[0]["wanted_by"] == ["22"]
    assert "isn't on your" in await run("remove", "Persona 6")
    await run("remove", "Persona 6", user=22)
    assert await db.get_anticipated("Persona 6") is None


async def test_date_for_an_unknown_game(db):
    assert "isn't on anyone's list" in await run("date", "Nope", "May 14")


# ── Release day ───────────────────────────────────────────────────────────────

async def test_announced_once_at_nine_on_the_day(client, channel, db):
    await run("add", "Rust 2", "Jan 7 2027")
    await run("add", "Rust 2", user=22)
    await announce_releases(client, eastern(6, 23, 59))
    await announce_releases(client, eastern(7, 8, 59))
    assert channel.sent == []
    for minute in range(3):
        await announce_releases(client, eastern(7, 9, minute))
    [message] = channel.sent
    assert message.content == "<@11> <@22>"
    assert message.allowed_mentions.users is True
    assert message.embed.title == "🚀 Rust 2 is out today!"


async def test_release_moves_to_the_released_list_and_frees_a_spot(client, db):
    await run("add", "A", "Jan 7 2027")
    await run("add", "B")
    await run("add", "C")
    await announce_releases(client, eastern(7, 9, 0))
    assert await names(db) == ["B", "C"]
    assert "**A**: January 7, 2027" in await run("released")
    assert "<@11>" in await run("released")
    await run("add", "D")
    assert await names(db) == ["B", "C", "D"]
    assert "already out" in await run("add", "a", user=22)
    assert "isn't on your" in await run("remove", "A")  # history stays


async def test_released_list_is_newest_first(client, db):
    await run("add", "Old", "Jan 7 2027")
    await run("add", "New", "Jan 8 2027")
    await announce_releases(client, eastern(8, 9, 0))
    shown = await run("released")
    assert shown.index("New") < shown.index("Old")


async def test_catches_up_if_the_bot_was_down(client, channel, db):
    await run("add", "A", "Jan 7 2027")
    await announce_releases(client, eastern(9, 3, 0))
    assert channel.sent[0].embed.title == "🚀 A is out!"


async def test_games_without_an_exact_date_are_never_announced(client, channel, db):
    assert "can't announce" in await run("add", "A", "Jan 2027")
    await run("add", "B")
    await announce_releases(client, eastern(30, 12, 0, month=12))
    assert channel.sent == []


async def test_a_late_delay_puts_a_game_back(client, channel, db):
    await run("add", "A", "Jan 7 2027")
    await announce_releases(client, eastern(7, 9, 0))
    await run("date", "A", "Jan 20 2027")
    assert await names(db) == ["A"]
    await announce_releases(client, eastern(20, 9, 0))
    assert len(channel.sent) == 2


async def test_waits_for_a_channel(client, channel, db):
    await run("add", "A", "Jan 7 2027")
    await db._write("DELETE FROM setting")
    await announce_releases(client, eastern(7, 9, 0))
    assert await names(db) == ["A"]


@pytest.mark.parametrize("error, posts", [
    (discord.HTTPException(MagicMock(status=500, reason="down"), "down"), 1),  # not sent: try again
    (asyncio.TimeoutError(), 0),                                              # maybe sent: don't ping twice
])
async def test_failed_announcements(client, channel, db, error, posts):
    await run("add", "A", "Jan 7 2027")
    channel.error = error
    with pytest.raises(type(error)):
        await announce_releases(client, eastern(7, 9, 0))
    channel.error = None
    await announce_releases(client, eastern(7, 9, 1))
    assert len(channel.sent) == posts
