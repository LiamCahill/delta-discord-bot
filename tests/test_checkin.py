"""The check-in message and its buttons."""
import pytest

from cogs.gamenight import post_checkin
from conftest import click, eastern

MONDAY = eastern(4, 0, 0).date()


def fields(embed):
    return {f.name: f.value for f in embed.fields}


@pytest.fixture
async def buttons(db, channel):
    await db.add_roster_member("11")
    await db.add_roster_member("22")
    await post_checkin(channel, MONDAY)
    return channel.sent[0].view.children


async def test_pings_everyone_on_the_roster(buttons, channel):
    message = channel.sent[0]
    assert message.content == "<@11> <@22>"
    assert message.allowed_mentions.users is True
    assert message.allowed_mentions.everyone is False
    assert fields(message.embed)["⏳ No reply yet (2)"] == "<@11> <@22>"


async def test_answering_and_changing_your_mind(buttons, interaction, set_now):
    set_now(eastern(4, 9, 30))
    going, not_going, _request = buttons

    await click(going, interaction)
    shown = fields(interaction.response.edit_message.call_args.kwargs["embed"])
    assert shown == {"✅ In (1)": "<@11>", "❌ Out (0)": "—", "⏳ No reply yet (1)": "<@22>"}

    await click(not_going, interaction)
    shown = fields(interaction.response.edit_message.call_args.kwargs["embed"])
    assert shown == {"✅ In (0)": "—", "❌ Out (1)": "<@11>", "⏳ No reply yet (1)": "<@22>"}


async def test_someone_off_the_roster_can_still_join(buttons, interaction, set_now, db):
    set_now(eastern(4, 9, 30))
    interaction.user.id = 99
    await click(buttons[0], interaction)
    assert await db.get_rsvps("2027-01-04") == {"99": "in"}


async def test_old_checkins_are_closed(buttons, interaction, set_now, db):
    set_now(eastern(5, 0, 0))
    await click(buttons[0], interaction)
    interaction.response.edit_message.assert_not_called()
    assert await db.get_rsvps("2027-01-04") == {}
