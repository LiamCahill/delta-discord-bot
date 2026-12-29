"""Slash commands, called the way discord.py calls them."""
from types import SimpleNamespace

import pytest

from cogs.gamenight import CHANNEL_KEY, Game, GameNight, run_due_posts
from conftest import eastern


async def run(group, name, interaction, *args):
    command = group.get_command(name)
    await command.callback(group, interaction, *args)


def reply(interaction):
    call = interaction.response.send_message.call_args
    return call.args[0] if call.args else call.kwargs["embed"].description


def text_channel(**perms):
    allowed = {"view_channel": True, "send_messages": True, "embed_links": True} | perms
    return SimpleNamespace(
        id=77, mention="<#77>", guild=SimpleNamespace(me=None),
        permissions_for=lambda _me: SimpleNamespace(**allowed),
    )


def member(bot=False):
    return SimpleNamespace(id=33, mention="<@33>", bot=bot)


async def test_set_channel(db, interaction):
    await run(GameNight(None), "channel", interaction, text_channel())
    assert await db.get_setting(CHANNEL_KEY) == "77"


@pytest.mark.parametrize("missing", ["view_channel", "send_messages", "embed_links"])
async def test_channel_refused_without_permission(db, interaction, missing):
    await run(GameNight(None), "channel", interaction, text_channel(**{missing: False}))
    assert await db.get_setting(CHANNEL_KEY) is None


async def test_add_and_remove_member(db, interaction):
    group = GameNight(None)
    await run(group, "add-member", interaction, member())
    await run(group, "add-member", interaction, member())
    assert await db.get_roster() == ["33"]
    await run(group, "remove-member", interaction, member())
    assert await db.get_roster() == []


async def test_bots_cannot_be_added(db, interaction):
    await run(GameNight(None), "add-member", interaction, member(bot=True))
    assert await db.get_roster() == []


async def test_game_set_updates_regardless_of_case(db, interaction):
    await run(Game(), "set", interaction, "Rust", 3)
    await run(Game(), "set", interaction, " rust ", 5)
    assert await db.list_games() == [{"name": "Rust", "weight": 5}]


async def test_game_remove(db, interaction):
    await db.set_game("Rust", 1)
    await run(Game(), "remove", interaction, "rust")
    assert await db.list_games() == []
    await run(Game(), "remove", interaction, "rust")
    assert "isn't on the list" in reply(interaction)


async def test_game_list_shows_odds(db, interaction):
    for name, weight in (("Rust", 3), ("Hades", 1), ("Old", 0)):
        await db.set_game(name, weight)
    await run(Game(), "list", interaction)
    assert reply(interaction).splitlines() == [
        "**Rust** · weight 3 · 75%", "**Hades** · weight 1 · 25%", "**Old** · weight 0 · benched",
    ]


@pytest.mark.parametrize("day, scheduled_posts", [
    (4, 0),   # picked by hand on Monday morning: replaces the noon pick
    (2, 1),   # tried out on Saturday: Monday's pick still happens
])
async def test_manual_pick_and_the_schedule(client, channel, db, interaction, set_now, day, scheduled_posts):
    await db.set_game("Rust", 1)
    set_now(eastern(day, 10, 0))
    await run(GameNight(client), "pick", interaction)
    await run_due_posts(client, eastern(4, 12, 0))
    assert len(channel.sent) == 1 + scheduled_posts


async def test_after_the_start_commands_mean_next_week(client, channel, db, interaction, set_now):
    set_now(eastern(4, 23, 41))
    group = GameNight(client)
    await run(group, "status", interaction)
    assert interaction.response.send_message.call_args.kwargs["embed"].fields[-1].name == "Next game night: January 11"
    await run(group, "checkin", interaction)
    assert "Monday, January 11" in channel.sent[-1].embed.description
    await run(group, "start-time", interaction, "9pm")
    assert "January 11" in interaction.followup.send.call_args.args[0]
    assert (await db.get_game_night("2027-01-11"))["start_time"] == "21:00"
    assert "start_time" not in await db.get_game_night("2027-01-04")


@pytest.mark.parametrize("hour, minute, expected", [(20, 45, 4), (23, 29, 4), (23, 30, 11)])
async def test_pick_can_reroll_during_game_night(client, channel, db, interaction, set_now, hour, minute, expected):
    await db.set_game("Rust", 1)
    set_now(eastern(4, hour, minute))
    await run(GameNight(client), "pick", interaction)
    assert f"January {expected}**" in channel.sent[-1].embed.description
