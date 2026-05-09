## ADDED Requirements

### Requirement: Add a session
The system SHALL allow any server member to add an upcoming D&D session via `/session add <date> <time> [note] [status]`. The system SHALL accept natural date formats (`2026-05-18`, `May 18`, `next Saturday`). Time SHALL be stored and displayed in Eastern time. The `note` and `status` fields SHALL be optional; `status` defaults to `confirmed`. The system SHALL reject new sessions when 5 upcoming sessions are already saved. On success the system SHALL post a public confirmation embed.

#### Scenario: Add a confirmed session
- **WHEN** a user runs `/session add "May 18" "7pm" note:"Continuing the tomb dungeon"`
- **THEN** the bot creates a session record, assigns it a session number, and posts a public embed with date, time, note, and status

#### Scenario: Add a tentative session
- **WHEN** a user runs `/session add "May 25" "7pm" status:tentative`
- **THEN** the bot creates the session with `status = tentative` and includes that in the public embed

#### Scenario: Reject when at capacity
- **WHEN** 5 upcoming sessions already exist and a user runs `/session add`
- **THEN** the bot replies ephemerally with an error stating the schedule is full and prompting the user to remove a session first

#### Scenario: Natural date parsing with confirmation
- **WHEN** a user provides a natural language date like `next Saturday`
- **THEN** the embed echoes back the fully parsed date and time in Eastern time so the user can verify correctness

---

### Requirement: Edit a session
The system SHALL allow any server member to edit an existing upcoming session via `/session edit <id> [date] [time] [note] [status]`. All fields other than `id` SHALL be optional — only supplied fields are updated. On success the system SHALL post a public embed summarising which fields changed and which were unchanged.

#### Scenario: Edit the date of a session
- **WHEN** a user runs `/session edit 3 date:"May 25"`
- **THEN** the bot updates only the date and posts a public embed showing `Date: May 18 → May 25` and `unchanged` for all other fields

#### Scenario: Edit multiple fields at once
- **WHEN** a user supplies two or more optional fields
- **THEN** all supplied fields are updated in a single operation and each change is shown in the embed

#### Scenario: Edit a non-existent session
- **WHEN** the provided `id` does not match any saved session
- **THEN** the bot replies ephemerally with an error stating the session was not found

---

### Requirement: Remove a session
The system SHALL allow any server member to remove a saved session via `/session remove <id>`. On success the system SHALL post a public embed confirming the deletion with the session details, so the group is aware of what was removed.

#### Scenario: Successful removal
- **WHEN** a user runs `/session remove 3`
- **THEN** the bot deletes the session and posts a public embed showing the removed session's number, date, and note

#### Scenario: Remove a non-existent session
- **WHEN** the provided `id` does not match any saved session
- **THEN** the bot replies ephemerally with an error stating no session was found with that ID

---

### Requirement: View next upcoming session
The system SHALL allow any server member to retrieve the next upcoming session by date via `/next-session`. The system SHALL respond publicly with a clean embed showing session number, date/time in Eastern time, note, status, and time remaining until the session. If no sessions are scheduled the system SHALL respond with a friendly message prompting someone to add one.

#### Scenario: Next session exists
- **WHEN** a user runs `/next-session` and at least one future session is saved
- **THEN** the bot replies publicly with an embed showing the earliest upcoming session with date, time, note, status, and a human-readable countdown (e.g. "4 days, 3 hours")

#### Scenario: No upcoming sessions
- **WHEN** no future sessions are saved
- **THEN** the bot replies publicly with a friendly message prompting the group to schedule one

---

### Requirement: List all upcoming sessions
The system SHALL allow any server member to view all saved upcoming sessions via `/sessions list`. The response SHALL be a single public embed with up to 5 rows in chronological order. Each row SHALL include: session number, date/time in Eastern time, status indicator (✅ confirmed / 🔸 tentative), and note if set. Past sessions SHALL be automatically excluded.

#### Scenario: List with multiple sessions
- **WHEN** a user runs `/sessions list` and upcoming sessions exist
- **THEN** the bot replies publicly with an embed listing each session in chronological order with number, date/time, status, and note

#### Scenario: List with no upcoming sessions
- **WHEN** no future sessions are saved
- **THEN** the bot replies publicly with a friendly message prompting the group to add a session

#### Scenario: Past sessions excluded
- **WHEN** saved sessions include dates that have already passed
- **THEN** those sessions do not appear in the list
