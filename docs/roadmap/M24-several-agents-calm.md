# M24. Several agents, one calm line

REQUIREMENTS U14, U4, L5. However many agents work on a page, reading it stays as quiet as with one.

- Each agent present has a line of its own at the top of the page. Five arriving while a reader is at the top push the
  words down 91 pixels on a laptop and 150 on a phone (measured 2026-12-24). They become one line of a fixed height:
  the agent and its note when there is one, how many are at work when there are more, and all of them on a tap.
- Its room is kept, so an agent arriving, changing its word, or leaving moves nothing.
- Scrolled away from it, a phone shows at most a small count in the bar already there. No words follow the reader down
  the page: what concerns them is said at their comment (M22).
- Two sessions of one agent share a token, and so one presence, and each overwrites what the other said. They are told
  apart, and shown as two.
- What the page announces to a screen reader is what changed, not the whole line again. Every scroll the page makes for
  the reader honors reduced motion; today several do not.

Accept: with five agents arriving, working, and leaving at a laptop's and a phone's size, the page moves 0 pixels at any
scroll position. Two sessions sharing a token are shown as two. A screen reader hears each arrival once. With reduced
motion set, nothing on the page scrolls smoothly or animates.

Status: proposed 2026-12-24; not started.
