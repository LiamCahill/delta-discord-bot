## ADDED Requirements

### Requirement: Player registration
The system SHALL allow any Discord user to register their account to a D&D character name using `/inspiration register <character_name>`. Registration SHALL upsert — re-registering with a new name updates the existing record. The system SHALL respond ephemerally confirming the registration. The system SHALL require registration before any other inspiration commands work for that user.

#### Scenario: New player registers
- **WHEN** a user runs `/inspiration register Thalindra`
- **THEN** the bot creates a player record linking their Discord ID to "Thalindra" and replies ephemerally with a confirmation message

#### Scenario: Player updates character name
- **WHEN** a registered user runs `/inspiration register Thalindra Moonwhisper`
- **THEN** the bot updates the character name for their existing record and replies ephemerally confirming the change

#### Scenario: Unregistered user attempts another inspiration command
- **WHEN** an unregistered user runs any inspiration command other than `/inspiration register`
- **THEN** the bot replies ephemerally with an error instructing them to register first

---

### Requirement: Award inspiration
The system SHALL allow any registered player to award inspiration to any registered player (including themselves) via `/inspiration give <player> <reason> [session]`. The `reason` field SHALL be required. The `session` field (integer session number) SHALL be optional. The system SHALL post a public embed in the channel confirming the award.

#### Scenario: Successful inspiration award
- **WHEN** a registered player runs `/inspiration give @Aria "called out the merchant's lie without rolling" session:4`
- **THEN** the bot logs an `earned` inspiration event and posts a public embed showing the character name, reason, session number, and awarder

#### Scenario: Awarding to a player who already has inspiration
- **WHEN** the target player already has unspent inspiration
- **THEN** the bot warns the awarder in the public embed but still logs the event

#### Scenario: Awarding to an unregistered player
- **WHEN** the `<player>` mention resolves to a Discord user who has no player record
- **THEN** the bot replies ephemerally with an error stating the target user is not registered

#### Scenario: Awarder is not registered
- **WHEN** an unregistered user runs `/inspiration give`
- **THEN** the bot replies ephemerally instructing them to register first

---

### Requirement: Spend inspiration
The system SHALL allow a registered player to spend their own inspiration via `/inspiration spend [reason]`. The `reason` field SHALL be optional. The system SHALL post a public embed confirming the spend. The system SHALL reject the command ephemerally if the calling user has no current inspiration.

#### Scenario: Successful inspiration spend
- **WHEN** a registered player with inspiration runs `/inspiration spend "rerolled the persuasion check"`
- **THEN** the bot logs a `spent` inspiration event and posts a public embed showing the character name and optional reason

#### Scenario: Spend with no inspiration
- **WHEN** a registered player with no current inspiration runs `/inspiration spend`
- **THEN** the bot replies ephemerally with an error stating they have no inspiration to spend

---

### Requirement: View inspiration status
The system SHALL allow any server member to view the current inspiration status of all registered players via `/inspiration status`. The response SHALL be a public embed listing each character name, their Discord mention, and whether they currently hold inspiration (✅ / ⬜). Current inspiration status SHALL be derived from the event log (the most recent event per player determines their state).

#### Scenario: Status with registered players
- **WHEN** any user runs `/inspiration status`
- **THEN** the bot replies publicly with an embed listing all registered players and their current inspiration state

#### Scenario: Status with no registered players
- **WHEN** no players are registered
- **THEN** the bot replies publicly with a friendly message prompting users to register

---

### Requirement: View inspiration history
The system SHALL allow any server member to view the full inspiration event log via `/inspiration history [player]`. If `player` is specified, only that player's events are shown. If omitted, the calling user's own history is shown. Results SHALL be sorted newest-first and paginated at 10 events per page. The response SHALL be ephemeral. Each event row SHALL include: timestamp, event type (earned/spent), reason, and session number if set.

#### Scenario: View own history
- **WHEN** a registered user runs `/inspiration history` with no arguments
- **THEN** the bot replies ephemerally with a paginated embed of the calling user's inspiration events, newest first

#### Scenario: View another player's history
- **WHEN** a user runs `/inspiration history @OtherPlayer`
- **THEN** the bot replies ephemerally with that player's full event log

#### Scenario: History pagination
- **WHEN** a player has more than 10 inspiration events
- **THEN** the embed shows 10 events and includes Previous/Next navigation buttons to page through the full log

#### Scenario: No history found
- **WHEN** the specified player has no inspiration events
- **THEN** the bot replies ephemerally with a message stating no events were found
