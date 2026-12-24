# M21. No comment stranded

REQUIREMENTS U14, U15, U18, U23, M15. A comment never waits on an agent that is no longer there, and the page never
says one is.

- Seen is recorded when an agent reads a comment, and `feedback_pending` lists only what no agent has read. So a
  comment whose agent read it and then died is listed to no session after it, and its receipt says Seen for good.
  Checked 2026-12-24: a second session asking for what waits was told of nothing.
- `feedback_pending` lists such a thread too: read, not answered, no version since, and no agent left that could be on
  it. It says which agent read it and when, so the next one knows it takes the work over. Two agents are not sent to
  one comment: a thread is not listed while the agent that read it is still present.
- The thread says so where the person reads it, in place of a receipt that no longer moves: that the agent that read it
  has left, and that the next session will be given it. A sentence, not an alarm.
- What Louvre says of an agent is held to what it has heard. An agent whose wait ends because its client closed stops
  being shown as waiting then, not at the wait's end. One that said it was at work and has made no call since is shown
  with the time of its last call, and never as working.
- Nothing new is asked of an agent: all of this is read from the calls it makes already.

Accept: with a comment read and its agent then killed, the page stops saying it is at work within two minutes and says
what happens next, and a new session is given the comment by `feedback_pending` and answers it. With an agent killed
while it waits, the page stops saying so within two seconds. Two agents on one artifact are never both given one
comment.

Status: proposed 2026-12-24; not started.
