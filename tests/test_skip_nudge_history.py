"""Skipping a week, nudging people who haven't answered, and the history."""
from unittest.mock import MagicMock

import discord
import pytest

from cogs.gamenight import (
    Game, GameNight, TimeRequestModal, _next_game_date, _skip_autocomplete, post_checkin, run_due_posts,
)
from conftest import click, eastern, make_interaction

MONDAY = eastern(4, 0, 0).date()


@pytest.fixture
async def roster(client, db, set_now):
    """Saturday, with two people on the ping list and one game."""
    set_now(eastern(2, 10, 0))
    await db.add_roster_member("11")
    await db.add_roster_member("22")
    await db.set_game("Rust", 1)
    return client


async def run(client, name, *args, group=GameNight):
    """Run a command and return its private reply."""
    group = group(client) if group is GameNight else group()
    interaction = make_interaction(11, client)
    await group.get_command(name).callback(group, interaction, *args)
    call = interaction.followup.send.call_args or interaction.response.send_message.call_args
    return call.args[0] if call.args else call.kwargs["embed"]


async def whole_day(client, day):
    for minute in range(24 * 60):
        await run_due_posts(client, eastern(day, minute // 60, minute % 60))


# ── Skipping ──────────────────────────────────────────────────────────────────

async def test_skipped_week_is_silent_and_the_next_one_is_normal(roster, channel):
    assert "January 4" in await run(roster, "skip")
    assert channel.sent[0].content == "🚫 No game night on **Monday, January 4**."  # nobody pinged
    await whole_day(roster, 4)
    assert len(channel.sent) == 1
    await whole_day(roster, 11)
    assert len(channel.sent) == 5


async def test_commands_move_past_a_skipped_week(roster, channel):
    await run(roster, "skip")
    assert await _next_game_date(eastern(2, 10, 0)) == eastern(11, 0, 0).date()
    shown = {f.name: f.value for f in (await run(roster, "status")).fields}
    assert shown["Skipped"] == "Monday, January 4"
    assert "Next game night: January 11" in shown
    await run(roster, "checkin")
    assert "January 11" in channel.sent[-1].embed.description


async def test_skip_a_later_week(roster, db):
    await run(roster, "skip", "2027-01-18")
    await run(roster, "skip", "monday, january 25")
    assert await db.get_skipped() == ["2027-01-18", "2027-01-25"]
    assert await _next_game_date(eastern(2, 10, 0)) == MONDAY
    offered = [c.value for c in await _skip_autocomplete(None, "january")]
    assert offered == ["2027-01-04", "2027-01-11"]


@pytest.mark.parametrize("day", ["2027-01-05", "2026-12-28", "next week", "January 1"])
async def test_only_upcoming_game_days_can_be_skipped(roster, channel, db, day):
    assert "isn't an upcoming" in await run(roster, "skip", day)
    assert await db.get_skipped() == []
    assert channel.sent == []


async def test_skipping_after_the_checkin_tells_people_and_closes_it(roster, channel, db, set_now):
    set_now(eastern(4, 10, 0))
    await run_due_posts(roster, eastern(4, 9, 15))
    await db.set_rsvp("2027-01-04", "22", "out")
    await db.set_rsvp("2027-01-04", "33", "in")
    await run(roster, "skip")
    assert channel.sent[-1].content == "🚫 No game night on **Monday, January 4**. <@33> <@11>"
    assert channel.edited[1].title == "🚫 Game night called off"

    for button in channel.sent[0].view.children:
        interaction = make_interaction(11, roster)
        await click(button, interaction)
        assert "called off" in interaction.response.send_message.call_args.args[0]
    assert "11" not in await db.get_rsvps("2027-01-04")


async def test_open_time_requests_close_when_skipped(roster, channel, db, set_now):
    set_now(eastern(4, 10, 0))
    await post_checkin(channel, MONDAY)
    modal = TimeRequestModal(MONDAY)
    modal.start._value = "9:15"
    await modal.on_submit(make_interaction(11, roster))
    vote = channel.sent[-1].view.children[0]
    await run(roster, "skip")

    await click(vote, make_interaction(22, roster))
    late = make_interaction(11, roster)
    await modal.on_submit(late)  # the form was already open
    assert "called off" in late.followup.send.call_args.args[0]
    assert (await db.get_game_night("2027-01-04"))["start_time"] is None


async def test_unskip_restores_the_week(roster, channel, set_now):
    set_now(eastern(4, 10, 0))
    await run_due_posts(roster, eastern(4, 9, 15))
    await run(roster, "skip")
    assert "back on" in await run(roster, "unskip")
    assert channel.sent[-1].content == "✅ Game night on **Monday, January 4** is back on. <@11> <@22>"
    assert channel.edited[1].title == "🎮 Game night check-in"
    before = len(channel.sent)
    await whole_day(roster, 4)
    assert len(channel.sent) == before + 3  # nudge, pick and reminder, but no second check-in


async def test_unskip_after_the_checkin_time_says_what_to_do(roster, set_now):
    await run(roster, "skip")
    set_now(eastern(4, 11, 0))
    assert "/gamenight checkin" in await run(roster, "unskip")


async def test_nothing_to_unskip(roster):
    assert "no skipped game night" in await run(roster, "unskip")


async def test_skip_counts_even_if_it_cannot_be_announced(roster, channel, db):
    channel.error = discord.Forbidden(MagicMock(status=403, reason="no"), "no")
    assert "couldn't post" in await run(roster, "skip")
    assert await db.get_skipped() == ["2027-01-04"]


# ── Nudge ─────────────────────────────────────────────────────────────────────

async def test_nudge_pings_only_people_who_have_not_answered(roster, channel, db):
    await run_due_posts(roster, eastern(4, 9, 15))
    await db.set_rsvp("2027-01-04", "11", "out")
    await run_due_posts(roster, eastern(4, 11, 29))
    assert len(channel.sent) == 1
    await run_due_posts(roster, eastern(4, 11, 30))
    nudge = channel.sent[-1]
    assert nudge.content == "Are you in for game night tonight? <@22>"
    assert nudge.allowed_mentions.users is True
    assert "https://discord.test/1" in nudge.embed.description


async def test_no_nudge_when_everyone_answered(roster, channel, db):
    await run_due_posts(roster, eastern(4, 9, 15))
    await db.set_rsvp("2027-01-04", "11", "in")
    await db.set_rsvp("2027-01-04", "22", "out")
    await run_due_posts(roster, eastern(4, 11, 30))
    assert len(channel.sent) == 1


async def test_no_nudge_without_a_checkin_to_answer(roster, channel):
    await run_due_posts(roster, eastern(4, 11, 30))
    assert channel.sent == []


# ── History ───────────────────────────────────────────────────────────────────

async def test_history_shows_games_and_who_was_in(roster, db, set_now):
    await db.update_game_night("2027-01-04", game_name="Rust")
    await db.set_rsvp("2027-01-04", "11", "in")
    await db.set_rsvp("2027-01-04", "22", "out")
    await db.set_rsvp("2027-01-11", "22", "in")          # came, but no game was picked
    await db.update_game_night("2027-01-11", checkin_url="x")
    await db.update_game_night("2027-01-18", game_name="Rust")  # skipped after the pick
    await db.skip_night("2027-01-18")
    await db.update_game_night("2027-01-25", game_name="Hades")

    set_now(eastern(25, 20, 29))
    shown = [(f.name, f.value) for f in (await run(roster, "history", group=Game)).fields]
    assert shown == [("Jan 11, 2027 · No game picked", "<@22>"), ("Jan 4, 2027 · Rust", "<@11>")]

    set_now(eastern(25, 20, 30))  # tonight's has started
    shown = [(f.name, f.value) for f in (await run(roster, "history", group=Game)).fields]
    assert shown[0] == ("Jan 25, 2027 · Hades", "Nobody said they were in")


async def test_history_is_empty_at_first(roster):
    assert "No game nights yet" in await run(roster, "history", group=Game)
