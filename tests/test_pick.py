"""The weighted pick and its announcement."""
import random
from collections import Counter

import pytest

from cogs.gamenight import pick_game, post_pick
from conftest import eastern

MONDAY = eastern(4, 0, 0).date()


def test_odds_follow_the_weights():
    random.seed(1)
    games = [{"name": "A", "weight": 6}, {"name": "B", "weight": 3}, {"name": "C", "weight": 1}]
    counts = Counter(pick_game(games)["name"] for _ in range(20_000))
    assert counts["A"] / 20_000 == pytest.approx(0.6, abs=0.02)
    assert counts["B"] / 20_000 == pytest.approx(0.3, abs=0.02)
    assert counts["C"] / 20_000 == pytest.approx(0.1, abs=0.02)


def test_benched_games_are_never_picked():
    games = [{"name": "Benched", "weight": 0}, {"name": "Active", "weight": 1}]
    assert {pick_game(games)["name"] for _ in range(1_000)} == {"Active"}


@pytest.mark.parametrize("games", [[], [{"name": "Benched", "weight": 0}]])
def test_nothing_to_pick(games):
    assert pick_game(games) is None


async def test_announcement_pings_only_people_who_are_in(db, channel):
    await db.set_game("Rust", 1)
    for user, answer in (("11", "in"), ("22", "out")):
        await db.add_roster_member(user)
        await db.set_rsvp("2027-01-04", user, answer)
    await post_pick(channel, MONDAY)
    assert channel.sent[0].content == "<@11>"
    assert "Rust" in channel.sent[0].embed.title


async def test_empty_list_explains_itself(db, channel):
    await post_pick(channel, MONDAY)
    assert "/game set" in channel.sent[0].content
