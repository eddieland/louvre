# Louvre's web UI: design

The visual and interaction rules for Louvre's pages. Normative: where a page and this file disagree, this file wins
until it is changed in the same PR. The direction is **Annotated**, picked by the operator on 2026-10-23 from the
design study in `docs/ui-explorations/` ([the blend](../docs/ui-explorations/2026-10-23-blends/annotated.html)), which
stays as the record of how it was chosen and is served at `/directions`.

## Direction

A gallery at night. The artifact is the exhibit, hung on a warm wall in a frame of its own; Louvre's chrome is the
label beside it, quiet and small. The conversation is marginalia: notes set in the margin level with the passage they
speak to, numbered like sidenotes, with no boxes around them. Serif for what people read, a small sans for what Louvre
says about it. One accent, oxblood, marks what is live, selected, or the action to take; nothing else is colored for
decoration. The one other hue, a quiet sage, marks words that changed, and only in two places: those a version changed,
while versions are compared (Changes), and those a reader's own edits put in, in the tray they are sent from. Dark is
the theme the operator lives in (REQUIREMENTS U2); light is its equal, from the same tokens.

An artifact keeps its author's look. Louvre styles its own chrome and the margin, never what is inside the frame.

## Tokens

Every color is a token, defined for both themes under the same name. Pages use tokens and nothing else: no raw colors,
and a theme difference is a token change, never a rule written for one theme.

| Token | Dark | Light | Role |
|---|---|---|---|
| `wall` | `#13110e` | `#f3eee4` | The page canvas, and the margin. |
| `paper` | `#1c1915` | `#fffdf8` | The frame an artifact hangs in, and an open thread's ground on a phone. |
| `ink` | `#ece5d8` | `#1f1b16` | Primary text. |
| `muted` | `#a69c8c` | `#6d6458` | Labels, metadata, an agent's mark, resolved notes. |
| `faint` | `#6f675b` | `#a8a091` | Rules and decoration only: an anchor's resting underline, a composer's line. Never text. |
| `rule` | `#322c24` | `#e0d6c4` | Every hairline. |
| `accent` | `#d9776c` | `#8a2f2a` | Thread numbers, the active thread's rule, links, the primary action. |
| `accent-ink` | `#13110e` | `#fffdf8` | Text on the accent. |
| `hl` | accent at 16% | accent at 13% | An anchored passage at rest, as a low underline band. |
| `hl-strong` | accent at 30% | accent at 24% | An anchored passage hovered or active, as a full band. |
| `shadow` | black at 60% | ink at 28% | The frame's and an active thread's shadow. |
| `chg` | sage at 20% | green at 16% | Words a later version added or rewrote, at rest, while comparing versions. |
| `chg-strong` | sage at 38% | green at 30% | Those words hovered or active; and words added, where a note in the margin lists a change. |

Text reads at 4.5:1 or better (WCAG AA) on `wall` and `paper` in both themes: `ink` 14 to 17, `muted` 5.0 to 7.0,
`accent` 5.7 to 8.2. `faint` does not (2.2 to 3.4), which is why it is never text; the mock-up uses it for three small
labels, which M2 sets in `muted`.

## Type

| Role | Face | Size and leading | Notes |
|---|---|---|---|
| Artifact title in mock data, page titles | Fraunces 600 | 40/1.12, 28/1.15 on a phone | Tracking -0.01em. |
| Section heads | Fraunces 600 | 23, 21 on a phone | |
| Reading text | Source Serif 4 | 19/1.62, 17/1.58 on a phone | A measure of 60 to 75 characters; 40 to 45 on a phone. |
| Marginalia | Source Serif 4 | 15/1.45 | Names in small caps; an agent's mark in italics. |
| Louvre's labels and controls | Instrument Sans | 11 to 13 | Labels uppercase, tracked 0.1em; the wordmark tracked 0.4em. |

Numbers in tables are tabular. A number keeps its unit on its line (`1.2&nbsp;s`).

## Layout

- **Wide (above 960 px):** the frame and the margin side by side, at most 1180 px together: the frame flexes, the
  margin is 300 px, 40 px between them. The reading measure inside the frame is at most 680 px.
- **Narrow (960 px and below), a tablet in portrait too:** the margin becomes a bottom sheet that rises with the open
  thread, at most 62% of the screen, 44% while the reader edits the page. The frame stays.
- **Phone (600 px and below):** the frame goes; the page fills the screen under one hairline. The header is one line
  (wordmark, ticket) and the toolbar one row, with short labels. 20 px side padding.
- **Many versions**, at any size, scroll by themselves in the room the toolbar leaves them, the one shown in the middle,
  and fade at an end where there are more. A reader who scrolls them is left where they are. The way back to a board,
  its title cut short, and the actions stay in reach: when they leave the versions hardly any room, the actions take a
  second row.
- Nothing scrolls sideways at any size. Every page is held to the screen matrix (REQUIREMENTS U4), and its
  screenshots are checked in.

## Threads

- **Anchors.** An anchored passage shows an `hl` band; hovered or active, an `hl-strong` band. A resolved passage shows
  none until its thread is hovered, then a `rule` band. The passage's thread number follows its last word, in
  `accent`, superscript. Inside an artifact the bridge paints these with the CSS Custom Highlight API, which colors
  text and changes none of the author's markup; it draws a full band, not the low one Louvre's own pages can.
- **Placement.** A thread sits in the margin level with its passage. When two would overlap, the active thread keeps
  its place and the others move aside, up or down; they animate 200 ms, and not at all under reduced motion.
- **A note.** No box. The author's name in small caps, then the text, inline. An agent's comment adds "(Agent, for
  *person*)" in `muted` italics: it is never mistaken for a person's. The active thread gets an `accent` rule on its
  left; a hovered one too, and its passage lights.
- **Receipts.** While a thread's newest comment is a person's, a line under it in Instrument Sans at 11 and `muted`
  says what became of it: Seen, Working, Done (REQUIREMENTS U18). A step an agent reached is in `ink`, after a check in
  `accent`; one not reached stays `muted`. Each says when on hover and to a screen reader. An agent's reply ends it.
  Once every agent that read the comment has had its time and left it, a sentence takes the line's place, for then no
  step would move: "canopy worker read this at 14:31 and has not answered. The next agent to ask what waits is given
  it." With a version since: "canopy worker read this at 14:31. Version III is newer, and may answer it. While this is
  open, the next agent to ask what waits is given it." It is `muted`, as all of Louvre's voice is, and never an alarm;
  its time stands still, with the date on another day; and it gives way to the receipt once an agent has the comment.
- **At work.** A thread an agent is at work on, revising the page for it or replying in it, says so under its receipt,
  in a line in Instrument Sans at 12 and `muted`, three lines of it at most: the presence disc, still from the first,
  the agent's name in `ink`, what it is doing, and its note after a colon. Working is lit from then. The passage gets a
  2 px `accent` underline, and a still 7 px disc in `accent` in the text's own margin, level with its first line: a
  shape as well as a color, so it is not taken for a selection. The mark lies over the page and moves none of its words;
  a page with no margin there has the underline alone, and a comment on a map's place the line alone. Both go when the
  version or the reply lands, or the agent says it is done; once it goes quiet, the mark goes and the line says so. An
  agent at work on more than three threads is shown at the three a person wrote in last. Louvre says it of a comment the
  agent was given before it said it was revising, or of the thread it named, and of no other: it never guesses
  (REQUIREMENTS U18). In the thread the reader has open in the margin, the line stands below the reply, so an agent that
  comes, changes its note, or goes does not move the field; the sheet of a narrow screen grows upward, and one as tall
  as it gets is scrolled to keep the reply being written where it was.
- **Actions** are text links in Instrument Sans: Reply (the primary, in `accent`), Cancel, Resolve. The reply field is
  a single line that grows, with a `faint` underline that turns `accent` on focus. Ctrl or Cmd Enter sends.
- **Resolving** takes a thread out of the margin, with Undo in a toast for five seconds; "All" brings resolved threads
  back, in `muted`.
- **Gone passages.** A thread whose words are not in this version waits below the others, under "Not in this version",
  with its quote struck through and the version it was on. It never moves to other words.
- **Starting one.** Selecting words shows "comment" in the margin level with them (above them on a phone); it, or the
  `c` key, opens a new thread there, ready to type in, and the page stays where it is: it scrolls only by what of the
  note is off the screen.
- **On a figure or a cell.** A click on a figure, an image, a chart, or a table's cell selects its words as a reader
  selecting them would: a cell's own, a figure's caption, or an SVG's text (REQUIREMENTS U20), and shows "comment" level
  with it. One with no words on the page, such as an image without a caption, opens a thread on the whole page that
  starts by naming it from its label: On “The new drawer”:, as its "comment" does on a narrow screen ("On a control").
  It is written level with it, and goes to the top of the margin, where such threads sit, once sent.
- **On a control.** A press of a button, a field, a tab, or a link within the page does what the page made it do, and
  "comment" shows level with it, for what the reader makes of it: on its words, or, when it has none or the press
  changed them, on the whole page, named as an image is. Nothing is taken from the press, the focus included. On a
  narrow screen it goes to the foot of the screen and names the control, + comment on “Yes, send it”, as above it would
  cover the next one. A link to another page only opens it, and a control that answers (`louvre.answer`) has its draft
  already.
- **On a map.** On GeoJSON Louvre draws, a tap on a feature, or off every feature on a point, is a selection too, and
  shows "comment" level with it. A place's thread is marked on the map by a disc ringed in `accent` with its number,
  filled `accent` while hovered or active, `muted` when resolved, and its note sits level with the disc. Its quote is
  the feature's label or the point's latitude and longitude.
- **A box on a map.** The map's controls end with a box button, a dashed square; pressed, it fills `accent`, and a
  drag, a finger's too, draws a box rather than moving the map, dashed in `accent` over a faint `accent` tint, and
  shows "comment" beside it. Its thread's box is edged in `accent` (`muted` when resolved, dashed while a draft),
  tinted while hovered or active, its disc on its north-west corner. Its quote is its south-west and north-east
  corners', each as a point's. Escape, or a drag too short to be a box, draws none.
- **Where you stand.** On a map Louvre draws, read by touch, "Comment where you are" in the toolbar ("Here" on a
  phone) asks the browser where the reader is, from Louvre's own page and never the artifact's frame, and opens a
  point's thread there, the map shown at it. The reading's accuracy rings the point, a faint `accent` tint edged in
  `accent`, and its quote ends with it: "within 12 m". A reading refused, or that does not come, says so in a toast.
- **Keyboard.** `j` and `k` move between threads in page order, Escape closes one, `c` comments on a selection.

## Chrome

- The header names Louvre and where the artifact came from (its namespace and origin, such as a ticket). Versions are
  a row of small pills in roman numerals; the current one is outlined. The filter is Open (with its count) and All.
- A notice in `accent` names threads whose passages left this version, and jumps to them.
- The frame carries a label row above the artifact (its kind, its age) on wider screens only.
- The header centers the wordmark over the page's provenance on wide screens, with the person's links (the theme,
  Inbox with how many artifacts have news, Decisions with how many wait on them, both counts in `accent`, Tokens,
  signing in or out) at its right, in Instrument Sans. A phone's one line leaves Tokens out: minting one is a desk
  task. A personal instance is its owner's with no sign-in, so its header offers neither, and its sign-in page
  leads on to the page asked for.
- Threads on the whole artifact sit at the top of the margin; "Comment on the page" in the toolbar starts one.
- An older version says so under the toolbar, in `accent`, with a link to the latest: comments go on the latest only.
- From version II on, "Changes" in the toolbar compares the version shown with the one before it (Changes).
- A deployment's banner, when its owner sets one, sits above the header (The owner's words).

## The owner's words

What an organization that runs Louvre says on its pages (REQUIREMENTS U13, docs/DEPLOY.md): whose deployment it is,
where to ask for help, its conventions. They are the owner's, not Louvre's and not an artifact's, so they keep to
Louvre's quiet voice and never compete with the exhibit. Each shows only when set.

- **The banner** sits above the header on every page, an artifact's and a board's too: one line where it fits, on
  `paper` under a `rule` hairline, in Instrument Sans at 12, `ink`, centered; on a phone, left-aligned at the page's
  20 px padding, and wrapped. It is never `accent`: the accent marks what is live, and the banner is always there.
- **The footer** closes the catalogue's column, on the catalogue, the demo, the inbox, decisions, tokens, and signing
  in: a `rule` hairline, then the owner's lines in Instrument Sans at 12 and `muted`. An artifact's and a board's pages
  have none: their foot is the exhibit's.
- **Louvre's line** is Louvre's, not the owner's: the footer's last line, "About Louvre" (About), then "Louvre's
  source, on GitHub", links like the owner's, so the footer shows with no words of the owner's too. A deployment turns
  either off (docs/DEPLOY.md); with both off, the footer shows only when the owner sets one.
- **Notes** sit in the page's own prose, as its own sentences do: the note on signing in above the ways to sign in,
  wherever a person is asked to; the note on tokens under what a token is, in `muted`.
- **The name** is the tab's, after the page's (`Inbox · Acme Louvre`); the wordmark stays Louvre's.
- **Their marks.** Bold, italics, and code as the owner wrote them; links in `accent`, underlined, as Louvre's are. A
  link to another site opens in a tab of its own. Nothing else of Markdown is kept, and nothing is drawn as HTML.

## About

What Louvre is, at `/about`, for anyone, signed in or not, linked from every footer. The catalogue's column, with its
header and footer: "About Louvre" as its title; under it, how to say the name, in Instrument Sans at 13 and `muted`,
the sound itself in `ink`; then the name, what Louvre is for, and where it runs, each under a section head, in
reading text. Who does what (agents, people, boards) is a list under a hairline: each a label at its left, its line
beside it. It is Louvre's, so a deployment's owner adds nothing to it but the banner and the footer, and may turn it
off (docs/DEPLOY.md): then the footer leaves the link out, and the page says only that there is none here.

## Changes

What a revision changed, for the reader who commented on the version before it (REQUIREMENTS U8). Comparing is a
state of the artifact's page, linked by `?changes=N`, the earlier version's number: the frame, the toolbar, and the
margin are the page's own, and the artifact keeps its author's look. The reader keeps their place on the page as they
turn a comparison on or off, or pick another version to read or compare with.

- **In the frame**, the bridge paints the words the later version added or rewrote with a `chg` band, `chg-strong`
  hovered or active, as it paints a thread's passage, changing none of the author's markup. Words removed are not on
  the page to paint; their note sits level with where they were.
- **In the margin**, the threads make way, but for one that was open as a version landed ("Following"), whose passage is
  lit only as its note is hovered, so the changes to it show. A summary heads it: since which version, how many changes
  and words, and each thread on the earlier version's text by who started it and what they said, then what became of its
  passage (unchanged, changed beside it, or reworded or removed, the last two in `accent`), whether it is resolved, and
  its replies since. Activating one leaves the comparison with that thread open. Below the summary, each change is a
  note level with its passage, like a thread's: its kind as a label (Added, Removed, Rewritten), the words it removed
  struck through, and the words it added on a `chg-strong` underline, four lines of each at most.
- **On a map** Louvre draws, each feature the later version added, removed, or moved is lit on the map in the same
  sage, at full strength: a halo under it where it is now, for one added or moved; where it was, dashed and hollow, for
  one removed or moved; and a dotted line between the two for one moved. Each is a note in the margin level with it,
  its kind as a label ("Moved on the map"), the feature's label on a `chg-strong` underline, struck through when
  removed, and how far and which way it moved in `muted` (`14 m north-west`, or "Reshaped where it was"). Opening a
  note, or tapping the feature, pans and zooms the map to it, wherever the map was. Both versions are drawn on the one
  map, rather than two maps side by side or swiped across: a phone draws one map at a time.
- **The bar** under the toolbar names the earlier version as a row of roman pills, any earlier one to pick, and how
  much changed, which activates the summary: on a map, the features too (`1 feature moved, 1 added, 1 removed`). After
  it, in `ink`, what the agent said it was changing as it revised the later version, when it said something
  (REQUIREMENTS U17), and over several versions, each one's note, as "Since you were here" lists them; each version's
  pill shows its note on hover.
- **Moving.** `j` and `k` step through the summary and the changes in page order; on a narrow screen each opens in
  the sheet, and the summary opens with the comparison. The toolbar keeps Edit, "Comment on the page", and on a map
  "Comment where you are", each of which leaves the comparison, as selecting words and commenting does: what a reader
  says or changes is on the page as it is. What the toolbar says of threads (Open, All, the new, and those on passages
  since removed) waits until it is left.

## Editing

A signed-in reader changes the page itself, by hand, and sends the changes together to its agent (REQUIREMENTS U22).
"Edit" in the toolbar, or `e`, turns it on, on the latest version of an HTML or Markdown artifact: a map takes no edits,
and a comparison, which shows the version as published, without the reader's changes, is left for it. While it is on,
the toolbar holds the versions, Changes, and Edit alone. Pressed inside the page, `e` only says where Edit is, since the
page's own scripts could say it was pressed. It is refused while a comment or a reply is half written.

- **In the page**, a click or a tap selects an element, outlined in `accent`; double click, a second tap, or Enter
  edits its words where they are. The arrow keys go through the elements, Alt with them moves one, Delete hides one. The
  page's own links and controls do nothing meanwhile. With nothing selected, the frame itself is outlined while it has
  the keyboard.
- **The margin** gives its place, as it does for Changes, to what is selected with its controls, then the tray: every
  change not sent, as a comparison notes one, its element's opening words with it and "Put back", then Undo, Redo, a
  note, and Send. Beside a long page it stays in view. In the narrow layout it is the sheet, at most 44% of the screen,
  so the page keeps the rest, and what is selected is scrolled clear of it; "Review 4 changes" at the sheet's head goes
  to the tray.
- **Each change shows at once**, in the page and in the tray, and is undone with Undo, or Ctrl or Cmd Z in the page or
  out of it. Nothing leaves the reader's browser until they send it.
- **Out of it by key:** Tab goes on to the margin, and Shift+Tab, or Escape from what is selected there, back into the
  page. In the page, Escape leaves the words, then the selection, then goes to the tray, then turns edit mode off, the
  focus going back to Edit. The changes stay, on the page and in the tray, through a reload of the tab too, and Edit
  says how many wait: "Edit 3 unsent", the count in `accent`.
- **Send** sends what the tray showed as it was pressed, and nothing the page adds meanwhile: a tray that changed is
  shown again, not sent. It says so at once, and holds the tray until it is known to have arrived. One that Louvre
  refused is still there to send again. One it never answered, or failed at, may have arrived: the tray says so, and
  that it is safe to send again, for each send has a key, kept with the tray through a reload, under which it is taken
  once. What was changed meanwhile is sent apart, once the first has been sent again as it was. What was sent is the
  agent's: put back on the page, the tray says to take it back in a reply. Sent, the changes stay on the page, and a
  line says where they stand, as a comment's receipt does: Seen, Working, Done, then who has them, or that the agent
  that read them left them. Out of edit mode the line is under the toolbar, and opens the thread.
- **A version that comes** after a send takes the place of the edits, its changes marked ("Following"). With changes not
  sent, the page stays at the version they are on, and a toast and the line under the toolbar offer to take them to the
  new one, where each is found by its element's words. One that is not found stays in the tray and says so. One made
  again on the new version, or past what a patch holds, stays with the old one, and a toast says so.
- **To a screen reader**, what is selected, each change, and who has what was sent are said politely as they change. The
  tray is a list; an element is named by what it is and its own words.

An edit is the page's word until its reader sends it, as an answer is ("Answers"): drawn as text, held to a bound, and
taken only while edit mode is on. A row shows what changed and its element's opening words, and stays on the element it
was first told of. What it does not show is sent unseen, and is the page's word alone: which of the page's like elements
it is, its id and classes, those of the one it was moved before, and the words either side of a passage. An agent reads
those as it reads the page, never as the reader's. What the reader put in is sent as they see it, without the characters
that draw nothing; the page's own words have to match its source, so a row says when they hold any.

A send that was never answered may have arrived, so the next one repeats it, and the server keeps it once. When the
reader has since put back a change of it, the tray says that it goes again, before they press Send.

## Following

An agent revises a page while its reader has it open, so the page follows its latest version (REQUIREMENTS U16). While
its tab is shown it keeps one question open to the server, answered as soon as the version, the threads, the presence,
or the decisions change, and reads again only what did (REQUIREMENTS U23). Three pages of a browser do so at once, no
more, and changes in a burst are read a few times rather than one by one. The reads on a clock stay beneath it, for
what the server cannot hear of: the artifact as often as its threads, and every three seconds while an agent says it is
revising. A reader never sees which of the two brought a change, nor that a question failed.

- **A reader of the latest** is moved to the new version as it lands, its changes marked (`?changes=N`, "Changes"), and
  a toast says so: "Version III is here, its changes marked." The lines they were reading stay where they were on the
  screen, at the page's top too: the page keeps the old version's room until the new one is laid out in it, and what
  comes above it is scrolled past, but for a question whose own place is on the screen, which stays in view.
- **Since when.** The changes are those since the version the reader last commented on, replied to, or closed the
  changes at, else the one they opened; one they chose to compare with stands until then. So two versions seconds apart
  are marked together: "Version III is here, the changes since version I marked."
- **Out of view.** What changed above or below the screen as a version lands is said at its foot, with the toast and
  after it: "↑ 2 above" and "↓ 3 below", in `accent`. Each goes to the nearest that way, as "Show what changed" goes to
  the first ("Since you were here"); the page does not move until one is pressed. They count what has not been on the
  screen since the version landed, so they go as the reader comes to it, and with the comparison. A screen reader hears
  the count once, as the version lands, not as it changes. A change whose note is open stays open, with the focus, as
  another version lands, if that version still has it.
- **A reader with a thread open** is moved too, and the thread stays open beside the changes, for the agent's answer to
  be read, and answered, with what it did. It stands where it stood, until they close it.
- **A reader writing a comment** or a reply keeps their place and what they wrote, focus and all, as the new version
  comes under it, and the toast says its changes are marked once they have sent it. Then they are, or once they have
  dropped it, since the version whose changes they saw last. With changes shown already, the new ones are marked with
  them. An agent that resolves the thread meanwhile takes nothing from them.
- **A reader with edits not sent** stays at the version they are on, and is offered to take them along ("Editing").
- **A reader of an older version**, chosen by its pill, stays on it; the toast says the new one is out, and the note
  under the toolbar links to it.

## Since you were here

Most versions land while nobody watches, so a page opened again says what came since (REQUIREMENTS U8). To a signed-in
reader who had read an earlier version, the latest one says under the toolbar, at the page's width, in Instrument Sans
at 13 and `muted`: "3 versions since you were here, at version I." and "Show what changed" in `accent`. Under it, what
the agent said of each version that carries a note (REQUIREMENTS U17), the newest first, its numeral in `muted` and the
note in `ink`: three of them, and the rest behind "2 earlier notes".

- **It offers, and never starts.** They may have come to read: nothing is marked, moved, or said in a toast until they
  ask. It counts what had come as they opened the page, not what lands while they are here ("Following"). It goes once
  they have been shown those changes, whichever way they came to them, and is not there the next time they open the
  page, since opening it is reading it; so is "Mark all read" in the inbox.
- **The one act** turns the comparison on since the version they had read ("Changes") and goes to its first change: the
  note open, in the margin or in the sheet, its passage a third of the way down the screen, and the keyboard's focus on
  the note. With no text changed, it opens the summary, which says so. Under reduced motion the page goes there at once.
  A comment being written is sent or cancelled first, as a toast says.
- What a reader had read is one number for each artifact, theirs alone: no agent, owner, or other reader is told it.

## Answers

An artifact's own controls, such as an option's button or a checklist, can answer from the page with
`louvre.answer(question, answer)` (REQUIREMENTS U19). Louvre opens the answer as the reader's draft comment in the
margin, on the question's words where the page has them, else on the whole page: "Your answer, from the page" in
`muted` above the composer, which holds the question and the answer, for them to edit, send, or cancel. Nothing is
posted until they send it. A new answer replaces an unsent one; a comment the reader is writing is never replaced, and
a toast asks them to send or cancel it first. A reader who is not signed in, or reads an older version, is told so in a
toast.

## Presence

Which agents are at work on the artifact now, and at what (REQUIREMENTS U14). It is what is live on the page, so it is
in `accent`, and only as a disc: the words stay Louvre's quiet voice. It never says an agent is working once it has
stopped, so it shows nothing it cannot vouch for: no agent whose presence has expired, nor one waiting whose client has
gone, but for the few seconds one that cut its call at a minute has to make it again, and one that has made no call for
a minute and a half is quiet, below.

- **The line** sits under the toolbar, at the page's width, in Instrument Sans at 13 and `muted`: a line for each agent,
  the longest at its activity first, and any gone quiet last. A disc in `accent`, then the agent's name in small caps
  and `ink`, then "(Agent, for *person*)" in `muted` italics, as its comments are marked ("(Agent)" on a phone), then
  what it is doing: "is here", "is reading", "is revising this page for thread 2" ("for 3 threads", and "for 1 thread"
  where the margin shows it no number), or "is replying in thread 2", and its note after a colon, in `ink`. Three agents
  at most are named; the rest are counted, "And 2 more agents". With nobody, it takes no room.
- **The disc** pulses twice as an agent arrives, then holds still; under reduced motion, never.
- **Quiet.** An agent that said it is reading, revising, or replying, and has made no call on this page since for a
  minute and a half, may be writing a long page or may have died, and Louvre cannot tell which. So its disc is hollow,
  and it "was revising this page, last seen here at 14:32": a time that stands still, and the only one there is. Its
  note goes, its mark leaves the passage, and Working is lit for it no longer. Its next call makes it at work again.
- **At its thread**, what an agent is doing is said at the comment too, quiet or not ("Threads", "At work"), until it is
  said there that the comment was left ("Receipts").
- **One agent, two sessions.** They share a token and cannot be told apart (docs/DECISIONS.md, D010), so they are one
  line, which says what either said last, and one is shown at the comments the other was given.
- **Heard.** The line is a polite live region (`output`), so a screen reader hears an agent arrive, leave, or change
  what it does, and nothing on each poll that changes nothing. It names the thread, and what the thread says is no live
  region, so it is heard once.
- **Live.** The page reads presence again as it changes ("Following"), and every ten seconds besides, while it is shown,
  and not while its tab is hidden.

## Page errors

What a version's page threw, or was refused, as it ran in a reader's browser (REQUIREMENTS U21) is one line over the
margin, as the line for an older version is, in `accent`, Instrument Sans at 13: "This page hit a script error as it
ran", or "had a load refused", the first message quoted, how many more, then "Its agent has been told" once an agent
has read them, or "Its agent is told when it next looks". A polite live region (`output`), so a screen reader hears it
once. Nothing shows for a page that ran clean, or to a reader who is not signed in, whose reports are not taken.

## Pairing

A personal instance, at an address away from its machine (docs/DEPLOY.md), shows its catalogue's "Sign in to read",
saying to run `louvre pair` on that machine and open its link here. The link opens `/pair`, a notice in the sign-in
column: what pairing does and how it is undone, and one button, "Pair this browser", since a link a chat app opens to
preview it must pair nothing. Pairing goes to the catalogue; a link used or expired says so, in `accent`, under the
button.

## Catalogue

The list of artifacts is a reading column, at most 760 px: a title in Fraunces, newest first, each entry parted from
the next by a hairline. Under the title, in Instrument Sans and `muted`: the namespace, where it came from in `ink`
(its ticket), when it last changed, how many versions it has past one, and its open decisions: "Your answer is wanted"
in `accent` when one waits on the reader. The open threads' count sits at the right in `accent`; none is a muted
dash. The tokens page and signing in are the same column.

**Nothing published yet.** The empty catalogue says the one thing to do next. In a personal instance that is what
`louvre up` ends by saying, in `ink`: restart your agent, then ask it to publish a page to Louvre. In a deployment it is
to mint a token. The first page then appears by itself, within two seconds, while the catalogue is on the screen.

**Archived.** A checkbox beside each board and artifact the reader owns, including a page in a search or filtered
list. Above the entries and in reach as the list scrolls, Select all shown, Archive with the number selected, and
Archived at the right. A selection can take in both boards and pages. Archive offers Undo at once, with the focus,
until dismissed. For several, the notice says how many Undo brings back together and offers Restore one. The last
page or board gone still leaves Archived in reach. From a page's foot, "Archive this artifact", then a line asking,
with Archive and Keep it. A board asks from its toolbar. Both put focus on Keep it. Archiving a board leaves
its pages where they are.

At `/archived`, the reader's own pages and boards together, latest archived first. Each has its title as a link,
its namespace, origin and version or frame count, who archived it and when, and Restore at its right. The same
checkboxes bring back several in one go. Restore says who brought them back and when, with Undo and, for one,
a link to it. Both kinds of Undo apply to just that change, even if an agent puts the same thing away again.

A saved link shows the owner what was archived and offers Restore, or Undo just after Archive, in place. Everyone
else sees what they would for a missing link. A board leaves out archived frames and keeps the others where they
stood. The same frame returns on restore. If an archive interrupts a reply, the writer can copy the unsent words
from the notice. Restoring in the same tab puts them back in the reply field and leaves sending to the writer.

The demo, where a deployment publishes it, is its own catalogue at `/demo`, which anyone reads without signing in;
the catalogue at `/` leaves it out, and links to it, as the sign-in a reader is first asked for does.

**Filters.** Under the whole catalogue's title, the origin pairs its artifacts carry, at most eight, the most carried
first: each value in Instrument Sans at 13 in `ink`, with a `faint` underline that turns `accent` on hover or focus,
and how many artifacts carry it in `muted`, wrapping as they need. A pair is a link to the catalogue filtered by it,
so with agents giving each artifact its `repo`, one tap lists one project's. Louvre interprets no key: it offers the
pairs it holds. The inbox offers the same, from its entries, without counts, and filtered says so with "Everything
new", the way back; "Mark all read" waits for the whole inbox.

**Filtered by origin.** Where an artifact came from, in its header, links to the catalogue filtered by it
(`?origin=`, the pairs as JSON): every artifact from its ticket, in the demo's catalogue for one of the demo's. The
title says what it is filtered by ("From PAY-142"), and under it, in Instrument Sans and `muted`, the pairs and "Every
artifact", the way back. Boards are left out: they are not filtered by origin. Nothing found says so, with the way back.

**Searched.** A search field sits at the title's right, one line where it fits and under the title where it does not
(on a phone, always): Instrument Sans at 13, a `faint` underline that turns `accent` on focus, as a reply's does, and
"Search" in `muted` while empty. Enter searches; `/` anywhere on the page but a field puts the cursor in it. A search is
a link (`?q=`), kept with an origin the list is filtered by, and lists, newest first, the artifacts holding every word
at a word's start, in their title, their latest version, or a comment (REQUIREMENTS U12): the catalogue's entries,
without boards, under the line that names what the list is filtered by, `holding "cache"`, and "Every artifact". Under
each entry, as the inbox quotes its news, up to three passages of its page in `muted` and up to three comments, the
author's name in small caps and their words; each at most three lines. A word found is marked in the title and the
quotes with the `hl-strong` band, in `ink`, as a passage hovered is. An entry with a comment found opens the artifact
at its thread. Nothing found says so in a line of `muted`, under the field.

## Inbox

What is new to the signed-in person on the artifacts they take part in (REQUIREMENTS U11), at `/inbox`: the
catalogue's column and entries, newest news first, "Mark all read" at the title's right.

- **An entry** is the artifact's title, then in its meta line whether a version is new (`New to you` for one never
  opened, else the version), how many threads have news, and when the newest came. How many changes are new sits at
  the right in `accent`. Under it, its newest three changes, each on a `rule` hairline at its left: the passage in
  `muted` italics on one line, then the author's name in small caps and their words, three lines at most.
- **Opening an entry** opens the artifact at its newest news's thread. The page marks every thread with news for the
  reader "New", a label in `accent` above its first comment, for the rest of the visit; the toolbar counts them
  (`2 new`, in `accent`) and steps through them. Only an artifact the reader takes part in marks anything new.
- **The header** shows Inbox among the person's links, its count in `accent` when there is news; the catalogue says
  "New to you" in `accent` on an entry with news.
- **Empty**, it says so in a line of `muted`, and what would come there.

## Boards

A board is several artifacts on one canvas, each in a frame at a screen's size, as a design study hangs its directions
side by side (REQUIREMENTS U5). The canvas is the wall: the page's header and toolbar above it, and below them nothing
but the canvas, to the screen's edges, under one hairline.

- **A frame** shows its artifact's latest version as a screen of its size would, sandboxed like any artifact (L7), on
  `paper` with the frame's shadow. Above it, a label in Instrument Sans: the artifact's title in `ink`, the frame's
  size in `muted`, its open threads in `accent`. Labels and outlines keep one size on the screen at any zoom, and a
  label never runs past its frame's width: what does not fit ends in an ellipsis.
- **While it is open** it follows its frames, as an artifact's page follows its versions ("Following"): a frame moves to
  its artifact's new version as it is published, its open threads are counted again, and a frame its agent adds or takes
  away comes or goes, under the reader's own view. The label of a frame whose artifact has a version the reader has not
  seen says "New" in `accent`, before its title, until they open it in this tab, and it opens with what changed since
  the version they saw last marked ("Changes"). What they saw is kept for the tab. A board on the screen stays there
  while the server is away. One question to the server is open for the whole board, whatever its frames.
- **On a phone** (600 px and below on the screen's shorter side), two frames' pages are drawn at most, at any zoom:
  those nearest the middle of the screen, where the reader looks. Six pages at once are more than a phone has the
  memory for. The rest show their sheets and labels, and a frame's page fills in as the reader pans or zooms to it.
- **Moving.** Drag to pan, by pointer or by touch; pinch, the wheel, or the toolbar's zoom control (`−`, the zoom in
  percent, `+`, Fit) to zoom, about the cursor or the pinch's middle, from 5% to 100%: a frame's page at its own size,
  as a reader opens the frame to read it closer. The board opens fitted to the screen, and fits again on a resize until
  the reader moves it. Keys: `+` and `-` zoom, `0` fits, the arrows pan. The browser's own zoom is off on a board's
  page: only the canvas zooms, as a phone has not the memory to draw all its pages larger. While the zoom changes, a
  frame is its sheet and label alone, and its page is drawn again once the zoom is still: a phone cannot redraw every
  page at each step of a pinch.
- **Opening a frame.** A frame is read by opening it, never on the canvas: the canvas takes every pointer, and a
  frame's page is inert there. A tap or a click opens it on the artifact's page, at the frame's width when that is
  narrower than the page's, with its threads in the margin as on any artifact's page, and the way back to the board
  first in the toolbar. A drag that ends on a frame does not open it.
- **A board an agent publishes** (`board_publish`) is laid out by Louvre, so every one reads alike: its rows top to
  bottom, each row's frames left to right in the order given, 160 px apart, and each row 160 px under the tallest frame
  of the one before, room for a label. Its frames are numbered in that order, `f1`, `f2`, for the link that opens one.
- **The design study's board**, `/directions/board`, is the same canvas over the repository's pages alone, so every
  deployment shows it, with no database and no demo: a frame opens its direction's own page, and nothing takes a
  comment.
- **The catalogue** lists boards above artifacts, in the same entries: the title, the namespace, how many frames, and
  the open threads at the right; the demo's first, then those agents published, newest first. Only the owner sees a
  board with no visible frames listed. That board links back to Archived so its owner can bring back its pages.

## Decisions

A decision is a question an agent asked on the artifact, for people to answer by choosing (REQUIREMENTS U11). It is
the one call to action Louvre makes, so it hangs above the artifact, in the artifact's column, before the reader
starts reading; the margin stays the conversation's.

- **A decision** has no box: a hairline above it, then a label row in Instrument Sans (Decision, or "Your answer is
  wanted" in `accent` when it asks the reader; who asked, an agent marked as in a thread; when), the question in
  Fraunces at a section head's size, and its options. One that waits on the reader carries an `accent` rule on its
  left, as an active thread does.
- **Options** are rows in Source Serif: a radio, or a checkbox where several may be chosen, in `accent` once checked;
  the label in `ink`; its detail under it in `muted`. An option about a passage lights that passage in the frame while
  it is hovered or focused, with the `hl-strong` band, and "Passage" at its right scrolls the page to it. An option
  about a place on a map Louvre draws lights it the same way, as a filled `accent` disc on the map, and "Place" at its
  right pans and zooms the map to it. The note is a single line that grows, as a reply is. Answering is the filled
  button: it is what the page asks for.
- **Results** show once the reader has answered, once it is closed, or to a reader who cannot answer: never before
  they choose, so the count does not sway them. Each option's count is a number and a hairline bar, `muted`, and
  `accent` for the reader's choice and the outcome, each tagged in `accent`. Answers follow as notes do in the
  margin: the name in small caps, the choice, the note under it.
- **Open or closed up.** An open decision shows whole; a closed one shows as its question and outcome, and opens on a
  tap. A link to it (`?decision=`) opens the page scrolled to it, shown whole.
- **While changes are shown** the decisions stay where they are, as a version and the question about it often come
  together.
- **Closing** is for whoever asked, or the person their agent writes for: Close, then the option decided on and why,
  in a row of small fields.
- **The list of decisions**, `/decisions`, is the catalogue's column: waiting on the reader, then open, then decided,
  each entry its question, its artifact in `ink`, who asked, when, and who it still waits on, the reader named "you".

## Louvre's style for agents

`louvre-1` (`louvre.core.style`, REQUIREMENTS U6) is this file's tokens and type for a page inside the frame: dark
first, light when the reader's system is, every color a custom property. It is set in Louvre's own faces, which Louvre
serves to its artifacts (D008); where a page is shown elsewhere, the reader's own serif and sans stand in. Until 1.0 it
is the one version, changed in place (D008); from 1.0 a later style is a new version beside it, a page that inlined
`louvre-1` keeps it, and its fonts stay served. A page Louvre draws itself, Markdown or GeoJSON, is drawn in the current
style each time it is shown.

Its files sit in `src/louvre/core/style/louvre-1/`: the stylesheet, its guide for agents (`rules.md`), and a starter
page for each kind of artifact, which together use every component it styles. A page needs more than Louvre's chrome
does, so it adds to these tokens, in both themes, each reading at 4.5:1 or better on its background and its cards:
`good` (`#6fbf8e`, `#2f7a4d`) and `bad` (`#e0915a`, `#a5521b`) for a change that is good or bad news. The accent
still marks what matters most, and no color says anything alone.

**Charts** are Marginalia (picked by the operator on 2026-10-24 over a palette of series colors with a legend, and
over the same look without notes), drawn by `louvre.core.style.chart` and handed to agents by `style_chart`. A chart
is a figure between hairlines, not in a card: its finding as its title in Fraunces, over what it measures in
Instrument Sans and `muted`. What it is about is in `accent`; every other series is `muted`, and every axis and
gridline a `rule` hairline. Each series is labeled where it is, in Source Serif italic, so there is no legend. The
moments that matter are numbered on the chart in `accent`, as threads are, and said under it in sentences a reader can
quote in a comment. Its source closes it. The SVG is 440 units wide, its text set larger on a phone.

**Maps** are drawn by the map kit (`louvre.core.maps`, `louvre-map-1`) in the same look, in a figure like a chart's.
The basemap is quiet: water is `bg`, land a mix of `card` and `rule`, borders a hairline, and cities in Noto Sans
italic, a step lighter than `muted`, the larger ones zoomed out and more zoomed in. The page's places are over it: what
the map is about in `accent`, filled; the rest hollow in `muted`. Each is labeled in Noto Sans, toward the map's middle
first so a place at its edge is labeled inside it, and numbered in `accent` as a chart's notes are. A key under the map
(`l-key`) says what the accent marks. The controls are cards with `rule` hairlines, the attribution and scale bar in
`muted`; a phone pans with two fingers, so one scrolls the page. The box is 22rem tall, 18rem on a phone.
Past a city's scale Natural Earth fades out, its coast a kilometre out there, and OpenStreetMap's streets fade in:
water in `bg`, buildings a step darker than the ground, roads a step above `rule` widening as the map zooms in, rail
and paths dashed, street names in Noto Sans italic. A page's own `context` is drawn as the roads are. Both are always
quieter than the data, whose lines widen with them.

**GeoJSON** an agent publishes is drawn by Louvre as a page in the house style (`louvre.core.geodata`): a kicker
counting its features, the title, the lede, the map with its key, then "Each feature", a numbered list of each
feature's label in bold and its properties flowing after it, each name small and muted before its value. Those are
the page's words, which threads are on. A tap on a feature opens a card with the same, its label linking to its row;
its words are drawn by CSS so that no passage is ever found in the card.

## Not decided yet

- A comment pinned to a point on a board's canvas rather than to a frame's words (REQUIREMENTS, Open).
- A decision across a board's frames, each frame an option (REQUIREMENTS, Open).
- How two versions compare on a page, and on a phone (REQUIREMENTS U8).
- How a thread on a place shows on the map and in the margin (REQUIREMENTS U10).
