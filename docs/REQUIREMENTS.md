# Louvre requirements

What Louvre must do, written down 2026-10-23 from what canopy needs of it, and where Louvre stands on each. canopy's
design is the source: [DESIGN §38](https://github.com/eddieland/canopy/blob/main/docs/design/ARTIFACTS.md), its
requirement R26, and the contract both stores serve, the
[local store's README](https://github.com/eddieland/canopy/blob/main/packages/canopy-artifacts/README.md). Where this
file and that contract disagree, the contract wins until the operator settles it here.

Status words: **Built** (in code with tests), **Planned** (in a roadmap milestone, not built), **Gap** (nothing planned
yet).

## The experience

### U1. The UI and the interaction matter most

Built (M2), awaiting the operator's word. The operator's priority (2026-10-23): reading an artifact and commenting on it
should feel right before anything else is built, so the UI is built first, over mock data, and the store comes under it.
Comments are margin threads, as in a shared document: select words, and a thread opens in the margin beside its passage;
threads stack along the page and follow it as it scrolls. The look, picked from mock-ups in M1, is Annotated
(`ui/DESIGN.md`).

### U2. Dark first

Built. The operator works in dark mode (2026-10-23): every Louvre page is designed dark first, with light as
the second theme, both from the same tokens. An artifact keeps its author's look: Louvre does not restyle it, and the
viewer's color scheme reaches its frame, so an artifact that supports both follows the reader.

### U3. Rich artifacts render as their authors made them

Built. The operator expects agents to publish designed pages (2026-10-23), such as a polished HTML report: its
own styles, fonts, inline SVG, images, charts, and scripts for interaction. Louvre renders it whole, scripts running,
inside the sandbox L7 requires, and its threads anchor on its visible words as any artifact's do. The demo publishes
one such report. It loads nothing from the network (Open).

### U4. Every page works on every screen

Built. The operator's priority (2026-10-23): Louvre works well from a small phone to a wide desktop, by
touch and by pointer. Every page is checked at each size in the screen matrix, dark first, for sideways scrolling and
errors, and its screenshots are checked in as the record of how it looks there (`docs/screenshots/`).

### U5. Boards: several artifacts on one canvas to pan and zoom

Built (M3), awaiting the operator's word. An agent publishes a board with `board_publish`, a tool of Louvre's (D011):
rows of artifacts it published, each at a size and under a label, which Louvre lays out a row at a time, and publishes
it again by its id. The demo's three, Louvre's design study and canopy's two, are written down in code and find their
frames' artifacts by their origin. The operator's
example (2026-10-23): a design study, three directions each at a phone's and a laptop's
size, is the kind of thing Louvre should serve. An agent composes a board from artifacts it published, each a frame at
a size and place on one canvas, and the reader pans and zooms across it, by touch and by pointer, opens a frame to read
it whole, and comments on a frame's passages as on any artifact's. A board's frames run sandboxed, each on its own
(L7). An open board follows its frames' artifacts (U23), and says which have a version the reader has not seen.

### U6. Louvre's style, for agents that want it

Built (`louvre-1`). The operator wants agents to reuse Louvre's styles and practices in what they publish, when they
choose to (2026-10-23). Louvre is the source of it: a versioned stylesheet, dark and light from the same tokens, with
its components (a report's header, figures, callouts, tables) and the rules for using them. Agents get it over the MCP
server they already reach Louvre by, so nothing is installed and it never lags Louvre; a skill only says when to use it
(`skills/louvre-artifacts`). An artifact that opts in names a version, `louvre-1` until Louvre's 1.0 (D008), and from
1.0 a later style never restyles a published page. The `style_get` tool hands over the stylesheet, its guide (the page's
shape, its components, color, charts, tables, phones, and writing for comments), and a starter page for the kind of
artifact asked for, a report, a decision, or a plan, which the artifact inlines; the same files are MCP resources a
person attaches, and the `style` prompt asks for a page of a kind in it. The `style_chart` tool draws a line, bar, or
dot chart in it from data, and the `style_check` tool checks a page against the guide before it is published: errors for
what would not work in Louvre, warnings for the rest. A Markdown artifact is shown in it already.

### U7. Decisions: people answer what agents ask, and agents read the answers back

Built (M7), awaiting the operator's word. The operator's call (2026-10-24): a comment is the wrong shape for a choice,
so an agent that needs one (which direction, which fix first, whether to ship) asks it as a decision on an artifact,
with two or more options, each of which may point at a passage, or a place on a map (U10), and names the people whose
answers it wants. A signed-in person answers on the artifact's page by choosing, with a note, and may change their
answer while it is open; how others chose shows only once they have answered, so it does not sway them. An agent never
answers. Whoever asked reads the answers back over MCP, whole or as a feed in the comment feed's shape, and closes the
decision, naming the option decided on. Each person sees what waits on them: in the header, the catalogue, and a page of
decisions.

### U8. Comparing versions

Built (M8), awaiting the operator's word. The operator's ask (2026-10-24): an agent revises a page to answer its
comments, so a reader's first question of a new version is what changed. A reader picks two versions of an artifact
and sees what changed in its visible words, word by word, so markup and reflowed whitespace never show as a change,
marked inside the artifact's own frame so it keeps its author's look; what was removed is noted in the margin where it
was. For each thread on the earlier version's text it says what became of its passage (unchanged, changed beside it,
or gone), whether it is resolved, and its replies since. A comparison is a link, `?changes=N`, so an agent can point a
person at what it changed. Not over MCP: the contract's tools are canopy's (L1), and an agent knows what it changed.

A page opened again offers it (M23, 2026-12-24): a signed-in reader who had read an earlier version is told how many
came since and each one's note (U17), and one act marks the changes since and goes to the first (ui/DESIGN.md, "Since
you were here"). It rests on what the inbox keeps already (U11), one number for each person and artifact, the newest
version they read, overwritten as the page loads and told to that person alone.

### U9. Maps, drawn with what Louvre serves

Built (M10, M11). The operator works in a geospatial field (2026-10-24), so
agents will publish maps. An artifact draws one from a map kit Louvre serves at a version, `louvre-map-1`: MapLibre GL
JS and a basemap of Natural Earth's down to a city, and OpenStreetMap's streets from OpenFreeMap, which Louvre passes
on, below it, drawn in the page's colors, so its policy stays closed to the network but for the kit (L7). The
guide, the `map` starter, and `style_check` hold a map to the house style, and the demo publishes one. An agent
may also publish the data alone, as GeoJSON, with Louvre's `map_publish` (D011), which Louvre draws in its style, as
it shows Markdown: the map, and under it each feature's label and properties, the words a thread is on; a tap on a
feature shows them too. The demo publishes one, street poles in Lisbon.

### U10. Comments and decisions on places

Built (M12, M13), awaiting the operator's word. A thread is anchored on a map's feature, a point, or an area, as on a
passage's words. L2 holds on a map: a feature's id and a place's coordinates are its words, and a pixel is a position.
A feature found nowhere in a new version reads `passage_gone` and never moves to its neighbour; a point stays where it
is on the earth. Two versions of a map compare as any artifact's do (U8), and the features the later one added,
removed, or moved are lit on the map and noted in the margin; a decision's option may point at a place (U7), lit on
the map while it is hovered; and on a phone a person may comment where they stand, the reading's accuracy kept with
the point.

### U11. A person hears what waits on them

Half built: the inbox, inside Louvre, at the operator's word (2026-10-24), outside the milestones. A person learns
what changed on the artifacts they take part in without opening each one: those they commented on, and those their
agents published. Their inbox lists each such artifact with a reply, a resolving, or a version they have not read,
the newest first, quoting the passage and the words; the header counts them on every page. Opening one opens its
newest thread, marks the threads that were new, and marks the artifact read, through what the page was shown, so a
reply that lands meanwhile stays new. Their own words and their own agents' are never news to them; a version is,
whoever published it.

Gap: reaching a person away from Louvre, so a reply to their comment, or a decision that asks them, finds them where
they are. C1 binds Louvre's readers of the feed, not people.

### U12. Search across artifacts

Built (2026-10-28), outside the milestones, awaiting the operator's word. A reader finds an artifact, a passage, or a
comment by its words, across every namespace they read. The catalogue searches (`?q=`): an artifact is found when each
word is in its title, its latest version's words, or a comment on it, each at the start of a word in any case, and its
entry quotes the passages and comments the words are in, marked. Not over MCP: the contract's `artifact_list` is
canopy's (L1), and no agent has asked for one of Louvre's.

### U13. A deployment says what is its own

Built, at the operator's word (2026-10-28), outside the milestones. Louvre is self-hosted, so an organization that runs
it says on its pages what is its own: a banner over every page (whose deployment it is, what may be posted to it), a
footer (where to ask for help, its policies), a note where people sign in (who may, and how to ask), one where they
mint tokens (its conventions for agents), and a name for its tabs. Each is set in the deployment's environment
(docs/DEPLOY.md), in Markdown of which Louvre keeps paragraphs, emphasis, code, and links, and draws as text, never as
HTML, so the owner's words cannot run as markup beside a person's session (L7). An artifact's page is untouched.

### U14. A reader sees which agents are at work on an artifact, live

Built (2026-10-30), at the operator's word, outside the milestones; awaiting their pass on the running page. A person
reading an artifact sees each agent at work on it now, marked as an agent and named with the person it works for, and
what it is doing: reading, revising the page, or replying in a thread, which the thread says too. An agent is present
from its own calls, so one written against canopy's contract alone shows where it works: a call that names the artifact,
or a thread or a decision on it, keeps it present for two minutes. One that says more calls `presence_set`, a tool of
Louvre's (D011), for as long as it names, up to fifteen minutes; the call that does what it said, publishing the version
or the reply, ends it, as does saying it is done. Nothing is shown past its expiry, so a page never says an agent is
working after it stopped: a stale "working" is worse than none. An agent that said it is at work and has made no call on
the artifact for ninety seconds is shown with the time it was last seen there, not as working, and one whose wait
ends because its client left is shown waiting no longer, unless it left at a minute, as clients do that cut a call and
make it again, which have fifteen seconds to. The page reads presence as it changes (U23), and every ten seconds while
it is shown, for an expiry, which nothing writes, and for what came through another instance (D010); a presence is the
moment's, in no feed and no inbox. People's own presence, who else is reading, is not built: nobody has asked for it.

### U15. An agent reviewing with a person waits for them in one call

Built (2026-12-18), at the operator's word, outside the milestones: the review loop in a personal instance, one person
and their agent, should be tight before Louvre is offered to anyone (issue #103, after
[lavish-axi](https://github.com/kunchenguid/lavish-axi)'s long poll). An agent that has published, or answered, waits
for the person's next word with `feedback_wait`, a tool of Louvre's (D011), rather than paging the feeds: one call that
returns as soon as a person comments, replies, resolves or reopens a thread, or answers a decision on the artifact,
with those changes as `comment_feed` and `decision_feed` give them and the cursors to pass again, or with nothing at its
timeout, at most five minutes, after which it waits again. Its own changes, and other agents', never end it. While it
waits, the page shows it present (U14), waiting for comments, so the person knows their next one reaches it. A person's
write ends the wait at once (U23); the wait also reads the feeds once a second, for a write that came through another
instance (D010). It is the agent's call to Louvre, so C1 holds. Each read opens a connection of its own and lets it go,
and between them the wait holds neither a connection nor a thread, so many agents may wait at once; one whose client has
gone stops, and reads nothing in its name.

Most comments come after the agent's session is gone, so a new one holds no cursor (M15). `feedback_pending`, a tool of
Louvre's, lists what waits from what Louvre already keeps: each thread whose newest word is a person's that no agent has
read (U18), or that was read and left, and each open decision with answers no agent has read, the newest first, on the
artifacts of an origin or the whole namespace, with the feeds' cursors to pass to `feedback_wait` after. `louvre
pending` says the same in a few lines, and nothing when nothing waits, for whatever an agent runs as a session starts.
Reading them is seeing them.

A comment never waits on an agent that is no longer there (M21, 2026-12-24). An agent given a thread, by whichever call
reads it, holds it for two minutes. Until then `feedback_pending` gives it to no other, unless a person writes more in
it, and says who holds it and until when; after, while it is open and unanswered, it gives it to the next session that
asks, alone, with who read it before and what was published since. Two sessions of one agent cannot be told apart
(D010), so what only reads or waits, which the next session does too, keeps nothing. What an agent does keeps it: saying
with `presence_set` that it revises or replies, for as long as it names, and publishing or commenting on the artifact,
for two minutes more; never past fifteen minutes from when it was given. Saying it is done lets go. An agent silent for
longer may be alive, and then two have the comment, which is better than none. A thread read before holds were kept is
given to nobody until a person writes in it again, so an upgrade brings no flood. `feedback_wait` and the feeds still
give every reader everything (L3).

### U16. The open page follows the agent's new versions

Built (2026-12-18), at the operator's word, outside the milestones (issue #104, after
[lavish-axi](https://github.com/kunchenguid/lavish-axi)'s live reload). A person reading an artifact while its agent
revises it sees each new version as it lands, without reloading: the page hears of it at once (U23), and reads the
artifact again on a clock besides, sooner while an agent says it is revising (U14). It moves a reader of the latest to
the new version with what changed since the one they last acted on marked (U8), what they were reading still under
their eyes, how much changed above and below it said, with a step to each (M23), and the thread they have open still
open beside the changes. A reader writing a comment is told, and the changes are marked once they have sent it; one
reading an older version they chose stays, and is told (ui/DESIGN.md, "Following").

### U17. Each version says what its agent changed

Built (2026-12-18), at the operator's word, outside the milestones (issue #108, after
[lavish-axi](https://github.com/kunchenguid/lavish-axi)'s revisions legend). U8 marks what a new version changed, but
not why. The note an agent gives `presence_set` as it revises (U14) is kept on the version it then publishes, and the
page shows it beside a comparison and on the version's pill: the round's summary, in the agent's words. canopy's
contract is unchanged: `artifact_publish` takes no note, and a version published without one shows none.

### U18. A person's comment shows what became of it

Built (2026-12-18), at the operator's word, outside the milestones (issue #105, after
[lavish-axi](https://github.com/kunchenguid/lavish-axi)'s delivery receipts). While a thread's newest comment is a
person's, it shows three steps, each lit when an agent reached it: **Seen**, once an agent's `thread_list`,
`comment_feed`, or `feedback_wait` read it; **Working**, once a version was published after it, or an agent is at work
on it; **Done**, once an agent resolved the thread. An agent is at work on a thread it says it is replying in, or
revising for, and, when it says only that it is revising (U14), on each it was given in the fifteen minutes before and
nobody has answered; not once it has gone quiet. An agent's reply ends the receipt, as the reply says the rest. Every
step is what Louvre observes, and nothing is asked of the agent. Only when an agent last read the thread, and which
agents were given it, until when (U15), are kept; the rest is read from the thread, the versions, and presence, and a
receipt is in no feed (D011). Two sessions of one agent cannot be told apart (D010): what either was given in the last
fifteen minutes is shown as worked on when either says it is revising, and one saying it is done lets go of it for both.
The thread says who is at work on it, and the note the agent gave, and its passage is marked on the page (M22).
Once every agent that read the comment has had its time and left it unanswered (U15), no step would move: the thread
says instead who read it last, and when, the version since that may answer it, and that the next agent to ask what waits
is given it (M21).

### U19. An artifact's own controls answer from the page

Built (2026-12-18), at the operator's word, outside the milestones (issue #107, after
[lavish-axi](https://github.com/kunchenguid/lavish-axi)'s feedback controls). A page whose controls collect an answer,
such as options with buttons or a checklist, sends it with `louvre.answer(question, answer)`, which the bridge offers
it. The answer becomes the reader's draft comment, on the question's words where the page has them, which they send or
discard: the page's scripts are untrusted (L7), so nothing they send is posted, or reaches anyone, without the reader's
own act. The house style's guide says how a page uses it; a choice several people make, counted, is still a decision
(U7).

### U20. Comments on a figure, an image, a chart, a table cell, or a control

Built (2026-12-18), at the operator's word, outside the milestones (issue #106, after
[lavish-axi](https://github.com/kunchenguid/lavish-axi)'s element notes). A click on such an element of an HTML artifact
selects the words it is quoted by: a cell's own, with the text either side, which tells two like cells apart; a
figure's caption; or an SVG's text. The thread is on those words, as every anchor is (L2), so it carries over to a new
version by them, and canopy's readers read it unchanged. An element with no words on the page, such as an image without
a caption, takes a thread on the whole page that names it by its label; its alt text is not in the page's text, which
both sides read alike (D008), so it cannot be quoted. The house style's guide asks for a caption on every figure.
A control, such as a button of a design, does what its page made it do when pressed, and is then offered for a comment
in the same way, by its words, or by its label once they are gone.

### U21. A page that breaks as it runs tells its agent

Built (2026-12-21), M18 (issue #120). `style_check` reads a page before it is published (U6) and cannot run it, so a
chart that throws showed only as a blank in the reader's browser. A line Louvre puts before the page's own scripts
keeps what they throw, and the loads the page's policy refuses (L7), and the bridge passes them to Louvre's page, which
records each on the version once, with its message and where, at most twenty a version, for a signed-in reader. It is
the page's word about itself, as its own scripts could say it, and taken for no more (D008). An agent reads them with
`page_errors`, a tool of Louvre's (D011), `artifact_read` unchanged, and `feedback_wait` returns with one as it does
with a comment; the page says over its margin what the page threw, and whether its agent has read it.

### U22. A person edits the page itself, and its agent gets the changes as one patch

Built (2026-12-23), at the operator's word, outside the milestones. A comment is a slow way to say what an edit shows.
A person changes an open page in place: its words, an element's style, whether it shows, and its order among its
siblings. What they keep they send together, with a note, as one patch.

A patch is sent as a comment is: it opens a thread on the whole artifact whose comment says the changes in words, so its
receipt (U18), the inbox, a reply, and resolving it are a thread's, and canopy's readers read it unchanged. It goes when
that comment is deleted. `feedback_wait` and `feedback_pending` (U15) return it with the comment, and `edits_read`, a
tool of Louvre's (D011), reads it again, a long one a part at a time. A page that never heard whether its
patch arrived sends it again under the same key, and it is kept once.

Each change names its element by words first, as an anchor does (L2), and Louvre finds it in the source of the version
edited, HTML or Markdown, and gives its lines, or says it is not sure: the page's scripts may have changed what the
person saw, and a wrong place is worse than none. The changes to words come as a unified diff of that version's content
too, where the words are in the source in one piece, so the agent applies them and does the rest by hand. A map takes no
edits. What a patch quotes is the page's, whose scripts are untrusted (L7): it is held to a bound and handed on as data,
and nothing is sent without the person's own act.

The person sees each change as they make it, undoes it, and keeps it through a reload, on a laptop, on a phone, and by
the keyboard alone (ui/DESIGN.md, "Editing"). A version that comes while they have changes not sent does not move them
or lose any: they take the changes to it, each found again by its element's words, or are told which are not there. Once
sent, the page says who has them, and the agent's version takes their place, its changes marked (U16).

### U23. What one side of a review does reaches the other at once

Built (2026-12-23), at the operator's word, outside the milestones: a review is a conversation, and a second's wait at
every turn is felt. A person's comment, reply, or answer ends an agent's `feedback_wait` (U15) as soon as it is
committed, not at the wait's next read. An agent's version, reply, presence, or decision reaches the open page as soon:
while its tab is shown the page asks `GET /api/artifacts/{id}/watch`, which answers once one of them has changed since
the token it names, held to what the reader may read at every look. An open board asks once for all its frames, at
`GET /api/boards/{id}/watch`, answered in the same way. A committed write wakes whoever waits for it in the
same process (`louvre.core.wake`), after which they read as ever; the reads on a clock stay, for what came through
another instance.
Nothing is held while waiting (D013), and a server told to stop answers its waits and stops, rather than wait them out.
As many pages may wait at once as the server's cap, and none on Vercel, where a wait would hold a function open. In
one browser three pages wait at most, or at a plain HTTP address the one with the focus, so its few connections to a
server are never all held. The rest read on the clock alone. Changes that keep coming at once are read less often, each
after a pause of a second at most: an agent at work makes them steadily, and its version must not wait behind them.

## The contract

### L1. Serve the artifacts contract's eight tools over MCP's streamable HTTP

Built. `artifact_publish`, `artifact_read`, `artifact_list`, `thread_list`, `comment_feed`,
`comment_reply`, `comment_create`, and `thread_resolve`, with the inputs, results, and refusal codes the contract
names, so a skill written against canopy's local store works against Louvre unchanged. Louvre adds its own tools
beside them (D011), including `style_get` and `style_check` (U6), the decisions' five (U7), `presence_set` (U14),
`feedback_wait` and `feedback_pending` (U15), `page_errors` (U21), `edits_read` (U22), and the archive tools
for artifacts, boards and selections (L5). No tool changes the sharing rules.

### L2. Versions keep their threads, and anchors are words, never positions

Built. A revision is a new version of the same artifact. A thread is anchored by a `TextQuoteSelector` over a
version's visible text; on a new version it is found again by its words, and words found nowhere read `passage_gone`
and never move to other words. HTML anchors are taken inside the sandboxed frame and checked against that text.

### L3. Comment and decision feeds a reader can trust

For each of `comment_feed` and `decision_feed`, save the final `end.through` only after reading a complete page
and pass that opaque integer back as `since` with the same identity and origin filter.
Only visible events advance the cursor, and restores deliver unseen events once in restore order, keeping each
event's original `seq` even when it is lower than one already read.

A wait on one artifact leaves the others' feedback for the feeds. Louvre keeps a cursor through the thirtieth
day after it last returned that cursor, including on an empty poll. After expiry Louvre reads that feed again
from zero and sets `cursor_expired: true` on the end line. A wait names the inputs it restarted in `expired_cursors`
(`since` or `decisions_since`). Earlier events can repeat. Continue with the returned cursors as usual, even
after an empty page.

### L4. Who wrote each comment

Built. Each comment's author is an id Louvre authenticated, stable for the life of the account. A comment
written with a token is `kind: agent`, on behalf of the person who minted it; only one written through the web by a
signed-in person is `kind: person`. Louvre states the fact; whether a comment carries authority is its reader's call.

### L8. Files beside a version

Built (M9), awaiting the operator's word. A version carries files beside its content, images, data, and fonts,
published with it, immutable as it is, and served beside it under the artifact policy (L7), so a page loads what it
needs without the network. One `content` string per version is canopy's contract, so for now the files come through a
tool of Louvre's beside it, `files_publish` (D011), and canopy's contract is unchanged. A page and its files are
served under a key only its readers learn (D012).

## Tokens and scope

### L5. Tokens bound to an account and one namespace

Built. A person mints a token bound to their account and one namespace, with scopes `read`, `publish`, and
`comment`. A token reads, publishes, and comments only within its namespace, and is refused `out_of_scope` outside
it and `read_only` for a write its scopes lack. This bounds what an agent steered by what it read can leak or deface.
Only the token that first published an artifact or board may archive or restore it, with `publish`, or list it in
the archive, with `read`. Publishing again, using the same name or having another token of the same person confers
no such right. Where Louvre did not record that token, only the owner can do it.

## The web

### L6. People sign in, read, and comment

Built. A signed-in person reads an artifact's versions and comments on its passages (`via: web`), edits and
deletes their comments, and resolves threads. People alone change sharing. An owner can archive and restore
artifacts and boards together and undo either action at once. Archived items leave ordinary reads, lists and
search. A board keeps its layout, and its pages stay available unless archived separately. Archived shows the
owner who put each item away and when. Its link offers the owner Restore and says as much as a missing link to
anyone else. Restore keeps the id, versions, files, comments, decisions and board frames. An administrator can
inspect all references with `louvre archive-report` and preview a cleanup with `louvre purge`. Both are read only.

### L7. An artifact's HTML is untrusted content

Built. It renders only on an origin of its own, in a sandboxed frame without same-origin access, never on the
origin that holds a person's session. A comment's text is text. The origin is opaque: the frame has no
`allow-same-origin`, and the page is served with a `sandbox` policy, so it is sandboxed even opened alone. Louvre adds
one script to it, the bridge, which can do nothing the artifact's own scripts cannot.

## Constraints

### C1. Louvre never calls its readers

Built (nothing calls out). canopy pulls the feed on its own schedule and runs no listener for an outside system.
Louvre may offer webhooks to others later; canopy does not use them.

## Open

To settle before the milestone that needs it:

- Where Louvre runs, with a managed Postgres (D007): it runs on Vercel, with a Marketplace Postgres (docs/DEPLOY.md);
  whether production stays there is open (M6).
- Whether canopy's contract takes the decisions' tools, so its local store serves them too, and whether canopy's loop
  reads `decision_feed` beside `comment_feed` (U7).
- Whether people ask decisions on the web as agents do, and whether a decision may span a board's frames, each an
  option (U5, U7).
- Whether canopy's contract takes boards, which Louvre's `board_publish` publishes for now, beside the artifacts, or a
  board is an artifact of its own content type; and whether a comment may be pinned to a point on the canvas rather
  than to a frame's words (U5, M3).
- Whether an artifact may load from the network (a CDN's script, a web font, a remote image), or must carry everything
  inline or in files published with it. For now it may not: its policy allows data: URLs, its own version's files
  (L8), and what Louvre serves every page, the house style's fonts and the map kit (D008, settled by the operator on
  2026-10-24).
- Whether canopy's `artifact_publish` takes a version's files, as Louvre's `files_publish` does for now (L8, D011).
- Whether canopy's contract takes GeoJSON, which Louvre's `map_publish` publishes for now, and a place's anchor beside
  a thread's quote, or a place is carried as a quote alone (U9, U10).
- Which formats larger geodata takes beside GeoJSON, such as FlatGeobuf or PMTiles; and whether Louvre caches the
  street tiles it passes on from OpenFreeMap, or hosts its own, if OpenFreeMap proves too slow or goes away (U9).
- From canopy's open list: whether Louvre's design system is public on npm or internal; what Louvre keeps of an
  artifact whose ticket canopy forgets; and whether Louvre is the name.

Settled for the MVP (2026-10-23), for the operator to confirm:

- Sign-in is GitHub's, for the logins on an allowlist the deployment names (M5).
- Every signed-in person reads every namespace; a token reaches its one namespace (M5).
- An artifact opts into Louvre's style by inlining what `style_get` returns, so its policy stays closed but for the
  style's fonts, which Louvre serves to it (U6).
