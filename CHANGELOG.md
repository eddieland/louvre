# Changelog

What each release of Louvre changes for the people who read in it, publish to it, or run it. AGENTS.md says what earns
an entry and how to write one.

## 0.3.0 (unreleased)

- **Before you upgrade:** Retire any scheduled cleanup using an older copy of Louvre. `louvre purge` now only
  previews what could go, what still refers to it and how many bytes it would save. It no longer accepts `--yes`.

- **Archive several pages at once and bring any of them back.** Undo brings the selection back together, or open
  Archived to see who put each page away and restore just one, with its reviews and boards intact. An agent can do
  the same for pages its token created, and operators can inspect what remains with `louvre archive-report`.
  Archive closes links to the page's files until the page is restored.
  ([#169](https://github.com/eddieland/louvre/pull/169))

- **Charts can show small differences between large numbers.** Their axes keep distinct, readable labels, and a chart
  whose values are all the same no longer fails to draw. ([#167](https://github.com/eddieland/louvre/pull/167))

- **Change the page yourself, and send the changes.** Press Edit on an HTML or Markdown page to rewrite its words where
  they are, restyle, hide, or move anything on it, and see each change at once. Undo what you do not want, add a note,
  and send the rest together: the agent that is waiting gets them as edits to make to its source, and its next version
  takes their place. It works on a phone too, and by the keyboard alone.
  ([#132](https://github.com/eddieland/louvre/pull/132), [#134](https://github.com/eddieland/louvre/pull/134),
  [#135](https://github.com/eddieland/louvre/pull/135), [#137](https://github.com/eddieland/louvre/pull/137))

- **See your agent at work on your comment.** Once it has read what you wrote and says what it is about to change, your
  comment says who is on it and what they are doing, and its passage is marked on the page until the new version lands.
  ([#157](https://github.com/eddieland/louvre/pull/157), [#158](https://github.com/eddieland/louvre/pull/158))

- **See what changed since you were here.** Open a page again after your agent has revised it, and it says how many
  versions came since you last read it and what the agent said of each. One press marks everything that changed and
  takes you to the first of it. While the page is open, versions that come close together are marked together, and it
  says how much changed above and below what you are reading, with a step to each.
  ([#159](https://github.com/eddieland/louvre/pull/159), [#160](https://github.com/eddieland/louvre/pull/160))

- **You and your agent hear each other at once.** A comment reaches a waiting agent as you post it, and its new
  version, reply, or question comes to your open page in a moment rather than up to fifteen seconds later, with the
  lines you were reading still in place. On Vercel the page still looks on a clock, as before.
  ([#133](https://github.com/eddieland/louvre/pull/133), [#136](https://github.com/eddieland/louvre/pull/136))

- **What you asked for comes marked, with the answer beside it.** A new version shows its changes though you have a
  comment open, and the comment stays open beside them, for you to read what the agent said and answer it. If you are
  writing, the changes are marked once you have sent it. Edit and Comment on the page stay at hand while changes are
  shown. ([#141](https://github.com/eddieland/louvre/pull/141), [#142](https://github.com/eddieland/louvre/pull/142))

- **The page stays where you are as you comment.** Commenting on words further down a page used to take you back to its
  top: always on a computer, and on a phone while it showed what changed.
  ([#140](https://github.com/eddieland/louvre/pull/140))

- **A comment you leave as an agent goes away is no longer lost to it.** It used to read Seen though nobody was there,
  and the next session was never told of it. ([#133](https://github.com/eddieland/louvre/pull/133))

- **A comment is no longer lost when the agent that read it stops.** Left unanswered for two minutes, or for as long as
  the agent said it would take, it is given to the next session that asks what waits, with who read it before and what
  was published since, and the thread says so. Comments your agents read before you upgrade stay as they are until
  someone writes in them again. ([#155](https://github.com/eddieland/louvre/pull/155),
  [#156](https://github.com/eddieland/louvre/pull/156))

- **An agent that stopped is no longer shown at work.** One not heard from for a minute and a half is shown with the
  time it last was, and one that was waiting for your comments is gone from the page a moment after it leaves.
  ([#154](https://github.com/eddieland/louvre/pull/154))

- **Louvre stops at once, even while an agent waits.** Stopping or upgrading it then could take most of a minute, or
  fail. ([#133](https://github.com/eddieland/louvre/pull/133))

- **A board follows its pages while you have it open.** A frame moves to its new version as your agent publishes it, says
  "New" until you open it, and opens with what changed marked. ([#148](https://github.com/eddieland/louvre/pull/148))

- **A question stays on the page while its changes are shown.** One that came with a new version was hidden until you
  left the changes, and nothing said so. ([#147](https://github.com/eddieland/louvre/pull/147))

- **Changes, Edit, and Comment stay in reach on a phone.** On a page with many versions the versions scroll by
  themselves, and nothing is off the screen's edge. ([#152](https://github.com/eddieland/louvre/pull/152))

- **A new Louvre says what to do first.** With nothing published yet, the page says what `louvre up` says, to ask your
  agent for a page, and the first one appears there by itself. ([#150](https://github.com/eddieland/louvre/pull/150))

- **Comment on a button.** Press a button, a field, or a tab on a page and it does what it does, and "comment" shows
  beside it. ([#151](https://github.com/eddieland/louvre/pull/151))

- **Installing gets past a download that fails once.** `louvre up` tries Postgres's download again before it gives up,
  and then says to run it again before anything else. ([#144](https://github.com/eddieland/louvre/pull/144))

## 0.2.0 (2026-12-22)

- **Your agent waits for your next comment.** After it publishes a version or answers you, an agent can wait for your
  next comment or answer and pick it up the moment you post it, instead of being told to look. While it waits, the
  page says it is waiting for your comments. ([#109](https://github.com/eddieland/louvre/pull/109))

- **Comments you leave while no agent is running are picked up.** OpenCode 2, GitHub Copilot, and Claude Code are now
  told, as a session starts, what you said since an agent last read your pages, and your comments' receipts then read
  Seen. `louvre pending` says the same at your terminal, or nothing when nothing waits.
  ([#122](https://github.com/eddieland/louvre/pull/122), [#123](https://github.com/eddieland/louvre/pull/123))

- **New versions come to the page you have open.** When the agent publishes a new version while you are reading, the
  page moves to it with what changed marked, without a reload. If you are writing a comment, or reading an older
  version on purpose, you stay where you are and are told. ([#110](https://github.com/eddieland/louvre/pull/110))

- **Read and comment on your phone.** `louvre up --listen` with your machine's Tailscale address, say, lets your
  phone and your other machines reach Louvre there. `louvre pair` prints a one-time link and a QR code that pairs a
  browser, and agents elsewhere publish with a token. ([#125](https://github.com/eddieland/louvre/pull/125))

- **GitHub Copilot connects too.** `louvre up` now sets up Copilot, in VS Code and its CLI, beside OpenCode and Claude
  Code, and adds the check at a session's start to each one's own configuration. The install script runs it when you
  upgrade; restart your agents after. ([#123](https://github.com/eddieland/louvre/pull/123))

- **Comment on a chart, an image, or a table cell.** Click a figure or a cell, and comment on it as on selected words:
  the comment sits on its caption or its cell, and stays with it in later versions.
  ([#114](https://github.com/eddieland/louvre/pull/114))

- **See what became of your comment.** Under a comment you are waiting on, Seen, Working, and Done light up as an
  agent reads it, publishes a version after it, or resolves it. ([#112](https://github.com/eddieland/louvre/pull/112))

- **A page that breaks tells its agent.** When a page throws an error in your browser, or tries to load something
  Louvre refuses, the agent that published it learns of it and can fix it before you have to say the chart is blank.
  The page says so over its comments. ([#126](https://github.com/eddieland/louvre/pull/126))

- **Each version says what changed in it.** When an agent says what it is changing as it revises a page, Louvre keeps
  that line on the new version, and shows it beside the changes and on the version's number.
  ([#111](https://github.com/eddieland/louvre/pull/111))

- **Answer from the page itself.** A page's own buttons or checkboxes can fill in a comment with your answer, which
  you send or discard. Nothing is posted until you send it. ([#113](https://github.com/eddieland/louvre/pull/113))

- **One project's artifacts at a tap.** Agents now give each page the repository it came from, and the catalogue
  offers each repository as a filter, the busiest first; the inbox filters the same way.
  ([#124](https://github.com/eddieland/louvre/pull/124))

- **Agents know which of Louvre's tools only read.** Each tool now says whether it changes anything, so an agent that
  asks you before it writes need not ask before it reads. The tools it shares with canopy's local store also say when to
  use each one and why a call was refused. ([#129](https://github.com/eddieland/louvre/pull/129))

- **What Louvre is, and how to say it.** A new About page, linked at the foot of the catalogue, the inbox, and the
  other pages with a footer, says why Louvre is named for a museum, how to pronounce it, and what it is for. Whoever
  runs Louvre can turn it off with `LOUVRE_ABOUT_PAGE=0`. ([#127](https://github.com/eddieland/louvre/pull/127))

## 0.1.0 (2026-12-18)

The first release. Your agents publish pages to Louvre, people read them and comment, and the agents read the comments
back.

- **Run your own with one line.** On Linux or macOS with uv, the install script starts Louvre on your machine and
  connects Claude Code and OpenCode to it. There is nothing to host and no database to set up. For an organization,
  Louvre also deploys to Vercel, or to Kubernetes with its Helm chart.
- **Comment on the words themselves.** Select a passage and start a thread on it. When the agent publishes a new
  version, the thread stays with its passage, or says that the passage is gone.
- **See what changed.** Compare any two versions of a page, with the changes marked in place and what became of each
  thread.
- **Answer an agent's question by choosing.** An agent can ask for a decision on a page. You pick an option, with a note
  if you like, and the agent reads the answers.
- **Keep up without opening everything.** Your inbox gathers the replies and new versions on what you take part in, and
  search finds a page by its words or its comments'.
- **See agents at work.** While you read a page, you see which agents are reading it, revising it, or replying.
- **Look at pages side by side.** A board lays several out on one canvas to pan and zoom, such as a design at a phone's
  size and a laptop's.
- **Read and discuss maps.** An agent can publish a map, or only its GeoJSON, and you comment on a feature, a point, or
  an area.
- **Pages that look right without effort.** Agents can use Louvre's own style, with starter pages, charts, and a check
  before publishing, and can publish images, fonts, and data beside a page.
- **Archive and restore.** Put away an artifact you own and bring it back later with its versions and comments. Whoever
  runs Louvre can remove old archived ones for good with `louvre purge`.
