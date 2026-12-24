# M23. What changed since you were here

REQUIREMENTS U8, U16, U17. A person who comes back to a page is told what changed since they last read it, and one who
watches it change knows where.

- An open page marks what a new version changed and keeps the reader's place (U16). A page opened again marks nothing:
  a reader back after three versions sees the last, and finds what is new by reading it all. Most versions land while
  nobody watches, so this is the more common case.
- Louvre keeps the newest version each signed-in person has opened, and overwrites it as the page loads. Read before
  that, it lets the page offer the comparison in a line: how many versions since, each one's note (U17), and one act
  that marks the changes and goes to the first. It offers and does not start there: a person may have come to read.
- "Since you were here" is also the answer to two versions seconds apart, whose first marks go before they are read
  (README, "What still hurts"): while the page is open, it compares with the version the reader last commented on,
  replied to, or closed the changes at, else the one they opened.
- When a version lands and what changed is out of view, the page says how much is above and how much below, and a step
  goes to each. The page itself does not move.

Accept: a reader opens a page three versions after they last read it, at a laptop's and a phone's size, and one act
marks the changes and brings the first into view, without reloading or choosing versions. With two versions five seconds
apart, the changes of both are marked. A change out of view is announced with its direction, and the page moves 0 pixels
until the reader asks.

Status: built 2026-12-24, for the operator to accept. Measured with a real agent publishing over MCP, in Chromium at
1440 by 900 and 390 by 844:

- Back after three versions, the page says so as it opens (0.20 s and 0.27 s), each version's note with it, marks
  nothing, and does not move. One press marks all three changes and has the first in view after 0.37 s and 0.34 s, in
  the same page.
- Of two versions 4.9 seconds apart, both versions' changes are marked, four in all, and which way they are is said
  within 0.41 s of each. The page moves by half a pixel at most, which is rounding: it scrolls by whole pixels.
- On the phone, read from its top, the page still moved 39 px before the versions came, as the line that says what the
  agent is doing wrapped. That line is M24's.

What Louvre keeps for it is what the inbox already kept: per person and page, the newest version read. Not checked: a
real phone, a screen reader, a browser other than Chromium.
