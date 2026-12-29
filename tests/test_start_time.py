"""Start-time requests, voting, and the reminder that follows the start time."""
from datetime import time

import pytest

from cogs.gamenight import (
    GameNight, TimeRequestModal, change_start, parse_time, post_checkin, post_pick, run_due_posts,
)
from conftest import click, eastern, make_interaction

MONDAY = eastern(4, 0, 0).date()


@pytest.mark.parametrize("text, expected", [
    ("9", time(21)), ("9:15", time(21, 15)), ("9:15pm", time(21, 15)), ("9:15 PM", time(21, 15)),
    ("9 p.m.", time(21)), ("9pm EST", time(21)), ("21:15", time(21, 15)), ("12", time(12)),
    ("12pm", time(12)), ("12am", time(0)), ("10am", time(10)),
    ("later", None), ("", None), ("25", None), ("9:75", None), ("13pm", None), ("0am", None),
])
def test_parse_time(text, expected):
    assert parse_time(text) == expected


@pytest.fixture
async def monday(client, channel, db, set_now):
    """10 AM on Monday: four people pinged; 11, 22 and 33 are in, 44 hasn't answered."""
    set_now(eastern(4, 10, 0))
    for user in ("11", "22", "33", "44"):
        await db.add_roster_member(user)
    for user in ("11", "22", "33"):
        await db.set_rsvp("2027-01-04", user, "in")
    await post_checkin(channel, MONDAY)
    return client


async def request(client, text, user_id=11):
    modal = TimeRequestModal(MONDAY)
    modal.start._value = text
    interaction = make_interaction(user_id, client)
    await modal.on_submit(interaction)
    return interaction.followup.send.call_args.args[0]


async def start_time(db):
    return (await db.get_game_night("2027-01-04")).get("start_time")


# ── Requesting ────────────────────────────────────────────────────────────────

async def test_request_button_opens_the_form(monday, channel):
    interaction = make_interaction(11, monday)
    await click(channel.sent[0].view.children[2], interaction)
    assert isinstance(interaction.response.send_modal.call_args.args[0], TimeRequestModal)


async def test_only_participants_can_request(monday, channel):
    interaction = make_interaction(99, monday)
    await click(channel.sent[0].view.children[2], interaction)
    interaction.response.send_modal.assert_not_called()


async def test_request_asks_the_others_and_changes_nothing_yet(monday, channel, db):
    await request(monday, "9:15")
    assert channel.sent[-1].content == "<@22> <@33> <@44>"
    assert channel.sent[-1].embed.fields[0].name == "👍 Works (1 of 2 needed)"
    assert await start_time(db) is None


@pytest.mark.parametrize("text, reason", [
    ("soon", "couldn't read"), ("9:59am", "already passed"), ("8:30pm", "already starts"),
])
async def test_unusable_times_are_explained(monday, channel, text, reason):
    assert reason in await request(monday, text)
    assert len(channel.sent) == 1  # only the check-in


# ── Voting ────────────────────────────────────────────────────────────────────

async def test_accepted_by_a_majority(monday, channel, db):
    await request(monday, "9:15")
    voter = make_interaction(22, monday)
    await click(channel.sent[-1].view.children[0], voter)

    assert await start_time(db) == "21:15"
    assert voter.response.edit_message.call_args.kwargs["view"] is None  # vote closed
    assert channel.sent[-1].content == "Game night moved to **9:15 PM ET** <@11> <@22> <@33> <@44>"
    expected = f"<t:{int(eastern(4, 21, 15).timestamp())}:t>"
    assert expected in channel.edited[1].description  # the original check-in shows the new time


async def test_bigger_groups_need_a_real_majority(monday, channel, db):
    await db.set_rsvp("2027-01-04", "44", "in")  # four in, so three votes
    await request(monday, "9:15")
    yes = channel.sent[-1].view.children[0]
    await click(yes, make_interaction(22, monday))
    assert await start_time(db) is None
    await click(yes, make_interaction(33, monday))
    assert await start_time(db) == "21:15"


async def test_objections_hold_it_back_until_someone_changes_their_vote(monday, channel, db):
    await request(monday, "9:15")
    yes, no = channel.sent[-1].view.children
    await click(no, make_interaction(22, monday))
    await click(no, make_interaction(33, monday))
    await click(yes, make_interaction(44, monday))  # 2 to 2
    assert await start_time(db) is None
    await click(yes, make_interaction(33, monday))  # 3 to 1
    assert await start_time(db) == "21:15"


async def test_outsiders_cannot_vote(monday, channel, db):
    await request(monday, "9:15")
    await click(channel.sent[-1].view.children[0], make_interaction(99, monday))
    assert await start_time(db) is None


async def test_accepted_request_is_applied_only_once(monday, channel):
    await request(monday, "9:15")
    yes = channel.sent[-1].view.children[0]
    await click(yes, make_interaction(22, monday))
    posts = len(channel.sent)
    await click(yes, make_interaction(33, monday))
    assert len(channel.sent) == posts


async def test_vote_closes_once_the_requested_time_passes(monday, channel, db, set_now):
    await request(monday, "9:15")
    set_now(eastern(4, 21, 15))
    await click(channel.sent[-1].view.children[0], make_interaction(22, monday))
    assert await start_time(db) is None


async def test_someone_on_their_own_needs_no_vote(client, channel, db, set_now):
    set_now(eastern(4, 10, 0))
    await db.add_roster_member("11")
    await request(client, "9:15")
    assert await start_time(db) == "21:15"


async def test_people_who_are_out_cannot_block_a_request(monday, channel, db):
    for user in ("22", "33", "44"):
        await db.set_rsvp("2027-01-04", user, "out")
    await request(monday, "9:15")  # 11 is the only one coming
    assert await start_time(db) == "21:15"


async def test_someone_who_is_out_still_needs_agreement(monday, channel, db):
    for user in ("11", "22", "33"):
        await db.set_rsvp("2027-01-04", user, "out")
    await request(monday, "9:15")  # 44 might come, so they get a say
    assert await start_time(db) is None
    await click(channel.sent[-1].view.children[0], make_interaction(44, monday))
    assert await start_time(db) == "21:15"


async def test_failed_request_tells_the_person(client):
    interaction = make_interaction(11, client)
    await TimeRequestModal(MONDAY).on_error(interaction, RuntimeError("no access"))
    assert "went wrong" in interaction.followup.send.call_args.args[0]


async def test_admin_command_skips_the_vote(monday, db):
    group = GameNight(monday)
    await group.get_command("start-time").callback(group, make_interaction(11, monday), "9pm")
    assert await start_time(db) == "21:00"


# ── Reminder ──────────────────────────────────────────────────────────────────

async def reminders_on(client, channel, day=4):
    """Run a whole evening minute by minute; return the times a reminder went out."""
    times = []
    for minute in range(18 * 60, 24 * 60):
        before = len(channel.sent)
        await run_due_posts(client, eastern(day, minute // 60, minute % 60))
        times += [f"{minute // 60}:{minute % 60:02}"] * (len(channel.sent) - before)
    return times


async def test_default_reminder_is_at_815(monday, channel):
    assert await reminders_on(monday, channel) == ["20:15"]


@pytest.mark.parametrize("new, expected", [(time(21, 15), "21:00"), (time(19, 0), "18:45")])
async def test_reminder_follows_a_new_start_time(monday, channel, new, expected):
    await change_start(channel, MONDAY, new)
    assert await reminders_on(monday, channel) == [expected]
    assert "(moved from 8:30 PM)" in channel.sent[-1].content


async def test_new_time_applies_to_one_week_only(monday, channel):
    await change_start(channel, MONDAY, time(21, 15))
    assert await reminders_on(monday, channel, day=11) == ["20:15"]


async def test_reminds_again_if_moved_after_the_reminder(monday, channel):
    await run_due_posts(monday, eastern(4, 20, 15))
    await change_start(channel, MONDAY, time(21, 30))
    await run_due_posts(monday, eastern(4, 20, 16))
    before = len(channel.sent)
    await run_due_posts(monday, eastern(4, 21, 15))
    assert len(channel.sent) == before + 1


async def test_reminder_uses_the_latest_answers_and_the_picked_game(monday, channel, db):
    await db.set_game("Rust", 1)
    await post_pick(channel, MONDAY)
    await db.set_rsvp("2027-01-04", "22", "out")  # changed their mind after the pick
    await run_due_posts(monday, eastern(4, 20, 15))
    reminder = channel.sent[-1]
    assert reminder.content == "Game night starts at **8:30 PM ET** <@11> <@33> <@44>"
    assert reminder.embed.title == "⏰ Rust starts soon"
    assert "https://discord.test/1" in reminder.embed.description


async def test_no_reminder_when_everyone_is_out(monday, channel, db):
    for user in ("11", "22", "33", "44"):
        await db.set_rsvp("2027-01-04", user, "out")
    assert await reminders_on(monday, channel) == []


async def test_status_and_checkin_commands(monday, channel):
    group = GameNight(monday)
    status = make_interaction(11, monday)
    await group.get_command("status").callback(group, status)
    shown = status.response.send_message.call_args.kwargs["embed"].fields[-1].value
    assert shown == "Starts at 8:30 PM ET, reminder at 8:15 PM ET"
    await group.get_command("checkin").callback(group, make_interaction(11, monday))
    assert len(channel.sent) == 2
