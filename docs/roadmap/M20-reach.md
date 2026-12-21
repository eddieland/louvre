# M20. Reaching people away from Louvre

REQUIREMENTS U11 (its gap), U7, C1, L7, D009, D010. On a deployment, a reply to a person's comment, or a decision
that asks them, finds them where they are, so the loop does not wait on someone opening Louvre.

- A person says where to reach them, on a page of their own beside Tokens: an email address, confirmed by a link
  Louvre sends to it, and nothing until it is confirmed. Other channels wait on someone asking for one.
- What is sent is what their inbox would show them (U11), quoting the words, with a link that opens the page where the
  inbox would. One message per artifact until they open it; their own words and their own agents' are never sent to
  them.
- Sent from the write that causes it, after its commit, since Louvre runs stateless and keeps no worker (D010). A send
  that fails never fails the write, and is logged.
- A message is text: the quote, the title, the link, and where to turn it off. Never the artifact's HTML, and nothing
  that acts (D009, L7).
- The deployment names the sender in its environment (docs/DEPLOY.md), by SMTP from the stdlib first; without one
  nothing is sent, and the page says so. A personal instance sends nothing: its owner has M15.
- C1 holds: this reaches people, never readers of the feed.

Accept: on a deployment, the operator comments on an artifact; an agent replies, and a second person's reply lands
before the first opens Louvre: one email, quoting the agent's words, whose link opens the thread. A decision that asks
them reaches them the same way.

Status: proposed 2026-11-07, reworded 2026-12-21, for the operator to order or strike; not started. After M6: it is for
more than one person.
