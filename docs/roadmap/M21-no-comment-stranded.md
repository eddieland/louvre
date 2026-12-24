# M21. No comment stranded

REQUIREMENTS U14, U15, U18, U23. A comment never waits on an agent that is no longer there, and the page never says
one is.

- Seen is recorded when an agent reads a comment, and `feedback_pending` lists only what no agent has read. So a
  comment whose agent read it and then died is listed to no session after it, and its receipt says Seen for good.
  Checked 2026-12-24: a second session asking for what waits was told of nothing.
- Being given a comment, by whichever call, starts an agent's hold on it: two minutes past that agent's last call, or
  the time it named with `presence_set` if longer. An agent's reply, or the thread resolved, ends the need for one.
- `feedback_pending` lists a thread whose hold has ended too: open, its newest word a person's. It says which agent read
  it and when, and any version since, which may not answer it: an agent that read two comments may have published for
  one and died. An open decision's answers are held and listed the same way.
- Taking a comment over is one write, so two sessions that ask at once are not both given it, and the hold is then the
  second agent's. For this Louvre keeps who was given a thread last, beside when (U18).
- An agent silent past its hold may be alive, writing a long page, and then two have the comment. That is better than
  none having it, and the page shows both.
- The thread says so where the person reads it, in place of a receipt that no longer moves: that the agent that read it
  was last heard from at such a time, and that the next one to ask what waits is given it. A sentence, not an alarm.
- What the page says of an agent is held to what Louvre has heard. One that said it is at work is shown so while its
  calls come and for ninety seconds past the last; from then until its time runs out the page says when it was last
  heard from, a time that stands still, and not that it is working. That changes U14, and "no last seen" in
  ui/DESIGN.md, in the same pull request.
- An agent whose wait ends because its client closed stops being shown as waiting then, not at the wait's end, unless
  it waits again: some clients cut a call at a minute and call again, and the line must not blink for them.
- To settle first: how two sessions of one agent are told apart. They share a token, and so an author and a presence,
  and in a personal instance the next session is usually the same agent's: its own calls would keep the dead one's hold
  alive. MCP is served without sessions (D010), and the contract's tools take no new argument (D011).

Accept: with two comments read, a version published for one, and the agent then killed, the page stops saying it is at
work within two minutes and says what happens next; a new session of the same agent, started at once, is given the other
comment by `feedback_pending` within three minutes and answers it. With an agent killed while it waits, the page stops
saying so within two seconds. `feedback_pending`, asked by two sessions at once, gives a comment to one of them, and to
no other while the first is within its hold; `feedback_wait` and the feeds still give every reader everything (L3).

Status: proposed 2026-12-24; not started.
