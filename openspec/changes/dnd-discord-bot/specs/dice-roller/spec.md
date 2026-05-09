## ADDED Requirements

### Requirement: Parse and roll standard dice notation
The system SHALL accept standard dice notation via `/roll <notation>` and return a public embed showing each individual die result, any modifier, and the total. The system SHALL require no registration or persistent state.

Supported notation forms:
- `d20` — single die (equivalent to `1d20`)
- `2d6` — multiple dice
- `2d6+3` — positive modifier
- `2d6-1` — negative modifier
- `4d6kh3` — keep highest N dice
- `4d6kl3` — keep lowest N dice

#### Scenario: Basic roll
- **WHEN** a user runs `/roll 2d6+3`
- **THEN** the bot replies publicly with an embed showing each die result (e.g. `[4, 5]`), the modifier, and the total (e.g. `9 + 3 = 12`)

#### Scenario: Single die shorthand
- **WHEN** a user runs `/roll d20`
- **THEN** the bot treats it as `1d20` and returns a single die result

#### Scenario: Keep-highest roll
- **WHEN** a user runs `/roll 4d6kh3`
- **THEN** the bot rolls 4d6, discards the lowest die, and returns the kept dice and their sum

#### Scenario: Keep-lowest roll
- **WHEN** a user runs `/roll 4d6kl3`
- **THEN** the bot rolls 4d6, discards the highest die, and returns the kept dice and their sum

---

### Requirement: Crit and fumble callouts
The system SHALL visually distinguish natural 20 results and natural 1 results when rolling a single d20.

#### Scenario: Natural 20 on a d20
- **WHEN** the roll is a single d20 and the result is 20
- **THEN** the embed SHALL include a critical hit callout (e.g. prominent label or emoji)

#### Scenario: Natural 1 on a d20
- **WHEN** the roll is a single d20 and the result is 1
- **THEN** the embed SHALL include a fumble callout

#### Scenario: No callout for non-d20 rolls
- **WHEN** the roll uses any die size other than d20, or uses multiple dice
- **THEN** no crit/fumble callout is shown regardless of the result

---

### Requirement: Invalid notation error handling
The system SHALL return a helpful ephemeral error message when the provided notation cannot be parsed, rather than crashing or returning a raw error.

#### Scenario: Unrecognised notation
- **WHEN** a user runs `/roll banana`
- **THEN** the bot replies ephemerally with an error message that includes a valid notation example (e.g. `2d6`, `4d6kh3`, `d20+5`)

#### Scenario: Zero or negative dice count
- **WHEN** a user runs `/roll 0d6` or a notation with an invalid die count
- **THEN** the bot replies ephemerally with a descriptive error message
