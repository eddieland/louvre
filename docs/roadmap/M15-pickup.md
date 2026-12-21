# M15. Feedback picked up in the next session

REQUIREMENTS U15, U18, L3, C1. A comment a person leaves while no agent waits is found by the next agent session on
that work, whichever agent it is, without the person pasting it back.

- `feedback_wait` serves an agent that is still there (U15). Most comments are not written then: the person reads
  tonight what the agent published this afternoon, and its session is gone. A new session holds no cursor, so today it
  reads every feed from the start, or the person tells it where to look.
- Louvre already knows what no agent has read: a thread whose newest word is a person's, newer than its `seen_at`
  (U18). A tool of Louvre's (D011), `feedback_pending`, lists those threads and the open decisions with answers no
  agent has read, on the artifacts of an origin (M16) or the whole namespace, the newest first, with the cursors to
  pass to `feedback_wait` after. Reading them is seeing them, as any read is (U18).
- `louvre pending` says the same on the command line, for the person and for whatever an agent runs at its start.
  Nothing here is one agent's: the tool and the command are the whole of it, and each agent's adapter only calls one.
- `louvre up` connects each agent the operator uses, with Louvre's instructions where that agent reads them, and an
  adapter where it runs one at a session's start, saying in a line what waits on the project's artifacts and nothing
  when nothing does:
  - **OpenCode**, first: checked against OpenCode v2's configuration, and a plugin where v2 runs one at a session's
    start; otherwise its instructions say to call `feedback_pending` first.
  - **GitHub Copilot**, in VS Code and its CLI: connected over MCP as OpenCode is, which `louvre up` does not yet do,
    with Louvre's instructions where Copilot reads them, and an adapter where it runs one at a session's start;
    otherwise the instructions carry it.
  - **Claude Code**: its `SessionStart` hook, beside the skill it has today.
- Louvre's instructions to agents, the skill and what each agent is given, say to look before starting work on an
  artifact it published before.
- C1 holds: the agent asks; Louvre never calls it.

Accept: the operator comments on two artifacts while no agent runs; a new session in the project, in OpenCode and in
Copilot alike, says on its own that two comments wait, reads them, and the receipts read Seen.

Status: built 2026-12-21, for the operator to accept. `feedback_pending` and `louvre pending` (#116); each agent's
adapter (#117): OpenCode 2's plugin, Copilot's `sessionStart` hook and instructions, and Claude Code's `SessionStart`
hook. Not yet run in OpenCode 2 or Copilot themselves: their plugin and hook shapes are from their documentation.

Issues: [#116](https://github.com/eddieland/louvre/issues/116), [#117](https://github.com/eddieland/louvre/issues/117).
