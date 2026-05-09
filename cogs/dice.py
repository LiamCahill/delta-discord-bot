import random
import re
from dataclasses import dataclass

import discord
from discord import app_commands

# XdY, dY, XdYkh/klN, XdY+/-N  (modifiers and keep come after the die spec)
_NOTATION_RE = re.compile(
    r"^(?P<count>\d+)?d(?P<sides>\d+)"
    r"(?:k(?P<keep_mode>[hl])(?P<keep_n>\d+))?"
    r"(?P<modifier>[+-]\d+)?$",
    re.IGNORECASE,
)

HINT = "Valid examples: `d20`, `2d6`, `2d6+3`, `4d6kh3`, `4d6kl3`"


@dataclass
class RollResult:
    notation: str
    sides: int
    all_dice: list[int]
    kept_dice: list[int]
    dropped_dice: list[int]
    modifier: int
    total: int

    @property
    def is_single_d20(self) -> bool:
        return self.sides == 20 and len(self.all_dice) == 1


def parse_and_roll(notation: str) -> RollResult:
    m = _NOTATION_RE.match(notation.strip())
    if not m:
        raise ValueError(f"Unrecognised dice notation: `{notation}`\n{HINT}")

    count = int(m.group("count") or 1)
    sides = int(m.group("sides"))
    keep_mode = (m.group("keep_mode") or "").lower()
    keep_n = int(m.group("keep_n")) if m.group("keep_n") else None
    modifier = int(m.group("modifier") or 0)

    if count < 1 or count > 100:
        raise ValueError(f"Dice count must be between 1 and 100.\n{HINT}")
    if sides < 2 or sides > 1000:
        raise ValueError(f"Die sides must be between 2 and 1000.\n{HINT}")

    rolls = [random.randint(1, sides) for _ in range(count)]

    dropped: list[int] = []
    kept = rolls[:]
    if keep_n is not None:
        if keep_n < 1 or keep_n >= count:
            raise ValueError(f"Keep count must be between 1 and {count - 1}.\n{HINT}")
        sorted_rolls = sorted(rolls)
        if keep_mode == "h":
            threshold = sorted_rolls[count - keep_n]
            kept, dropped = [], []
            for r in rolls:
                if r >= threshold and len(kept) < keep_n:
                    kept.append(r)
                else:
                    dropped.append(r)
        else:
            threshold = sorted_rolls[keep_n - 1]
            kept, dropped = [], []
            for r in rolls:
                if r <= threshold and len(kept) < keep_n:
                    kept.append(r)
                else:
                    dropped.append(r)

    total = sum(kept) + modifier
    return RollResult(
        notation=notation,
        sides=sides,
        all_dice=rolls,
        kept_dice=kept,
        dropped_dice=dropped,
        modifier=modifier,
        total=total,
    )


def build_embed(result: RollResult) -> discord.Embed:
    title = f"🎲 Roll: {result.notation}"
    colour = discord.Colour.green()

    if result.is_single_d20:
        if result.all_dice[0] == 20:
            title = "🎲 Roll: d20  ⚔️ CRITICAL HIT!"
            colour = discord.Colour.gold()
        elif result.all_dice[0] == 1:
            title = "🎲 Roll: d20  💀 FUMBLE!"
            colour = discord.Colour.red()

    embed = discord.Embed(title=title, colour=colour)

    if result.dropped_dice:
        kept_str = ", ".join(str(d) for d in result.kept_dice)
        dropped_str = ", ".join(f"~~{d}~~" for d in result.dropped_dice)
        dice_str = f"[{kept_str}] (dropped: {dropped_str})"
    else:
        dice_str = "[" + ", ".join(str(d) for d in result.kept_dice) + "]"

    if result.modifier != 0:
        sign = "+" if result.modifier > 0 else ""
        embed.description = f"Dice: {dice_str}  →  {sum(result.kept_dice)} {sign}{result.modifier} = **{result.total}**"
    else:
        embed.description = f"Dice: {dice_str}  →  **{result.total}**"

    return embed


async def setup(bot: discord.Client) -> None:
    @bot.tree.command(name="roll", description="Roll dice using standard notation (e.g. 2d6+3, 4d6kh3)")
    @app_commands.describe(notation="Dice notation: d20, 2d6, 2d6+3, 4d6kh3, 4d6kl3")
    async def roll(interaction: discord.Interaction, notation: str):
        try:
            result = parse_and_roll(notation)
        except ValueError as e:
            await interaction.response.send_message(str(e), ephemeral=True)
            return
        await interaction.response.send_message(embed=build_embed(result))
