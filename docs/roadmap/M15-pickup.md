# M15. Feedback picked up in the next session

REQUIREMENTS U15, U18, L3, C1. A comment a person leaves while no agent waits is found by the next agent session on
that work, without the person pasting it back.

- `feedback_wait` serves an agent that is still there (U15). Most comments are not written then: the person reads
  tonight what the agent published this afternoon, and its session is gone. A new session holds no cursor, so today it
  reads every feed from the start, or the person tells it where to look.
- Louvre already knows what no agent has read: a thread whose newest word is a person's, newer than its `seen_at`
  (U18). A tool of Louvre's (D011), `feedback_pending`, lists those threads and the open decisions with answers no
  agent has read, on the artifacts of an origin (M16) or the whole namespace, the newest first, with the cursors to
  pass to `feedback_wait` after. Reading them is seeing them, as any read is (U18).
- `louvre pending` says the same on the command line, for the person, and for a hook: `louvre up` offers Claude Code a
  `SessionStart` hook that tells a session starting in a project what waits on its artifacts, in a line, and nothing
  when nothing does. OpenCode gets the same where it takes a hook.
- The skill says to look before starting work on an artifact it published before.
- C1 holds: the agent asks; Louvre never calls it.

Accept: the operator comments on two artifacts while no agent runs; a new Claude Code session in the project says, on
its own, that two comments wait, reads them, and the receipts read Seen.

Status: proposed 2026-12-21, for the operator to order or strike; not started.
