# M24. Several agents, one calm line

REQUIREMENTS U14, U4. However many agents work on a page, reading it stays as quiet as with one.

- Up to three agents present have a line each at the top of the page, and a fourth line counts the rest. Five arriving
  while a reader is at the top push the words down 91 pixels on a laptop and 150 on a phone (measured 2026-12-24). They
  become one line of a fixed height: the agent and its note when there is one, how many are at work when there are more,
  and all of them on a tap.
- An agent arriving, changing its word, or leaving moves nothing the reader is reading. The line's room is kept, or
  found where the page already has it, such as beside the artifact's own facts: an empty line on every page nobody works
  on is a cost too, and ui/DESIGN.md says today that with nobody it takes none. To settle there first.
- Nothing follows the reader down the page: what concerns them is said at their comment (M22).
- What the page announces to a screen reader is what changed, not the whole line again: each agent's own change, naming
  its thread (M22), even while the line shows only a count. Every scroll Louvre's page makes for the reader honors
  reduced motion; today several do not.

Accept: with five agents arriving, working, and leaving at a laptop's and a phone's size, the page moves 0 pixels at any
scroll position. Two sessions of one agent are shown as one, as they cannot be told apart (D010). A screen reader hears
each arrival once. With reduced motion set, nothing Louvre draws scrolls smoothly or animates.

Status: proposed 2026-12-24; not started.
