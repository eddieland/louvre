# M25. Put away and bring back

REQUIREMENTS L1, L3, L5, L6, U4, U5. A person clears the shelf and can still follow an old link back to the same page.
At the operator's word, [#87](https://github.com/eddieland/louvre/issues/87), through restore and inspection.
This extends the owner's archive and restore (#93) and replaces the operator's purge (#94) with a preview.

- Choose one artifact or board or several in the catalogue. A search still offers selection of its pages.
  Archive from an open page or board too. Archived lists the owner's items, latest archived first, with who did
  it and when. Restore one or several. Undo immediately reverses the whole selection in either direction.
  The last item gone leaves the way back in sight.
- A saved link offers its owner Restore and keeps the version, thread, decision or board frame in the address.
  Everyone else gets the same answer as for a missing link. An archived page takes no version or comment, and
  an archived board cannot be republished. Restore keeps the id, even with a namesake present. A board keeps its
  layout and never changes the state of its pages. Only visible frames return when a board is restored.
  A board whose every page is still archived stays in its owner's catalogue alone.
- A web write needs a session and `X-Louvre: 1` (D009). Post `artifact_ids`, `board_ids` or both to `/api/archive`
  or `/api/restore`. A receipt gives both lists, `archived_at` and `restored_at` (the applicable UTC timestamp,
  the other null) and `archived_by` or `restored_by`. Send it unchanged to the opposite endpoint to undo.
  Only the signed-in identity supplies the author. For a selection from Archived, include `archived_times`,
  each id mapped to its exact `archived_at`. One stale item stops the whole change.
- Single items take POST at `/api/boards/{id}/archive` or `/api/boards/{id}/restore` and likewise under
  `/api/artifacts`. The old DELETE on one artifact still archives it. The earlier bulk endpoints under
  `/api/artifacts` keep their artifact-only receipts. Active entries include `owned`. Read `artifacts` and
  `boards` at `/api/archived`. With `?include_archived=true` on either item's GET, the owner of an archived
  item receives `archived` with that entry and `watch: null`.
- Only the original token may act for its owner. Another token with the same name or a later publication
  proves nothing. Old rows with no creator token are for the owner alone. The [agent tools](../DEPLOY.md#connecting-an-agent)
  leave canopy's eight unchanged (D010, D011).
- A reply and Archive take the same lock on the artifact. If the reply gets there first it stays on the
  thread. If Archive gets there first the writer sees the refusal and keeps the text in the tab.
  While the answer is outstanding the reply is pending. Check reply after restore sends the same key again.
  One author, thread and key have one receipt, even when the first answer arrives after the second.
- Each request for a version or file checks access before answering a matching ETag with 304. A server-only
  key binds the stored hash to the artifact, version and path so the tag cannot identify shared files or
  confirm a guess at their bytes.
- The two feeds keep a position for each distinct page a reader has passed, including the gaps owed on restore.
  A restore takes its place in commit order. Events restored together keep their order. Passing a cursor issued
  before the upgrade still starts after its old sequence number. Such a cursor cannot say what it skipped.
  A wait on one artifact used to pass feedback on others too, including on `main` at `3318ce3`. It now leaves
  those events for the next feed read. Empty polls renew a position without adding one. Keep it through day 30
  after last use. A later read restarts that feed at zero and warns that events can repeat (REQUIREMENTS L3).
  Every 30 days the store starts a new range of numbers, independent of what anyone has read. When keeping a
  cursor, prune up to 128 expired positions below that range. Never reuse a retired number.
- `louvre archive-report` reads the store in short read-only batches. Count references even on hidden
  boards and older versions. Count each blob's bytes once. [DEPLOY](../DEPLOY.md#inspecting-the-archive) says
  exactly what the figures cover. `louvre purge` previews the savings after setting aside artifacts that a
  board still names or that have an open review. Neither command can remove anything.

## Removing for good, a proposal

The former destructive command is gone. Keep both inspection commands read only. Their figures can change between
batches and confer no authority to delete. Before building any separate removal tool, settle the following.

**Authority, age and scope.** Restrict removal to an administrator with a separate database role. Give neither a web
session nor an agent the ability to remove for good. Start with 30 full days since the latest archive, measured in
UTC. Restoring and archiving again restarts the clock. Require one named instance and namespace and an explicit set of
board and artifact ids. Never infer age from a version's date or a file's age. Define retention and legal holds,
who can place or lift one and what happens when the owner leaves. Exclude holds and unresolved reviews.

**References.** A board owns its layout alone. Removing it leaves every framed artifact in place. Require a second
review after removing a board before considering any artifact it named. Check even archived boards and boards with
no visible frames. Show the owner, archive time, versions, comments, decisions, answers, affected links and shared
bytes. Specify what happens to feed cursors, receipts, patches, reads and audit history. Leave blobs of unknown age
for separate review. Never recycle ids or file keys.

**Two confirmations.** An operator first approves a dated plan. Bind it to the instance, namespace, ids, archive
instants, references and expiry. At a second prompt require the operator to type the namespace, count and plan
identifier after seeing the irreversible effects and the last tested backup. A changed or expired plan stops there.

**A crash or a race.** Keep a bounded plan in one transaction. Lock the selected rows in id order, guard board
updates against adding a frame, then check every condition again. A restore that got there first cancels the plan.
Recheck each candidate hash against every remaining file in every version and namespace, including concurrent
publishes. Keep the bytes if any path survives. Commit a receipt with the administrator, time, plan id and counts in
the same transaction. Before commit a crash leaves everything archived. After commit a retry reads the receipt and
stops. Test partial failures, lock timeouts and retries under concurrent edits and restores before enabling removal.

**Backups.** Rehearse recovery from an encrypted backup before enabling removal. Say how long the data will remain
in snapshots, replicas and logs. Keep minimal removal receipts separately through that period. Recover into
isolation, replay committed removals and verify shared bytes before serving reads. A downloaded copy or a
reader's cache is outside Louvre's reach.

**Open.** Should someone else give the second confirmation? Is 30 days enough for an organization and a personal
instance alike? Should an owner be able to retire a board's frame explicitly? How long may backups and receipts live,
and when can a blob of unknown age first be considered?

## Acceptance

Accept: a new reader puts three pages away and brings just one back. Undo works by keyboard. Two writers cannot
lose a comment, add a version after archive or undo a later archive. Half a board goes and returns in place.
The same links, versions, files, threads and decisions work again with a namesake present. Old clients see the
ordinary lists. An unrelated token and another reader learn nothing from an archived link. Inspection works with
read access alone and accounts for shared files once. Poll both feeds before, during and after archive. No hidden
event advances the cursor. A reader who missed one gets it once, even across a page break.

Built 2026-12-27 and extended 2026-12-29, for the operator to accept. Both kinds of instance use Postgres (D007).

- On PostgreSQL 17, 0.2.0 published two pages with two versions each, sharing a PNG and a CSV across six paths.
  The new server opened the database without a manual step. After restoring a page and archiving its board,
  0.2.0 opened it again. The hidden board stayed hidden. A new board, a revision, a reply and a read succeeded.
  On upgrading again, both boards, the decision, the thread, the file keys and both files survived. A second
  rollback checked that an old server's archive and restore replace the author and invalidate an earlier Undo.
  [Going back](../DEPLOY.md#upgrading-and-going-back) still requires an isolated instance.
- The mixed selection covers a board and one of its pages with the same title. Restoring just the board keeps
  its hidden frames out of sight and offers the owner a way back to Archived. Concurrent changes to one item
  invalidate the whole Undo.
- A fresh reader archived Paper boats, Winter windows and Summer hours in one go. They paused over whether Undo
  brought back all three, found Archived, restored Summer hours and opened it. Flight plan was untouched. The
  notice now offers “Undo all 3” and “Restore one”.
- The report on that instance found two archived artifacts, three versions, 115 source bytes, one comment and one
  decision. One five-byte blob had two archived paths and two active ones. No unreferenced blobs. A separate
  fixture includes two hidden frames, a file named only by an old live version, and four bytes with no path.
- On a test instance with 100,000 artifacts, 300,000 paths and 100,000 blobs the scan took 5.6 seconds before
  printing. In a second run under load the command closed its connection after 15.6 seconds and finished printing
  at 38.4 seconds. The longest transaction sampled in either run was 353 ms. Only ordinary table read locks
  (`AccessShareLock`) appeared. A concurrent update and `VACUUM` both completed.
- [Screenshots](../screenshots/README.md#two-artifacts-selected) include the selection, Undo, Archived and a saved
  link, plus [an interrupted reply](../screenshots/README.md#a-reply-kept-after-archive). Chromium, by keyboard
  at 1440 and 390 pixels, in light and dark. The historical design studies used local copies of their font
  families because Google Fonts was unavailable. A physical phone and screen reader remain unchecked.

## Known limits

- On `main` at `3318ce3` a board already keeps the numbers and positions of surviving frames after a deletion.
  A gap can give away that a tile is missing. Archiving leaves this behavior unchanged.
- As on `main`, gaps in event numbers can show that something happened somewhere. A refusal can take longer
  while a restore holds the lock. We accept both limits given the cost of hiding them.
- With ten 700-byte JPEGs, a second visit at 390 pixels in Chromium took 12 content requests including the
  redirect, as before. Response bodies fell from 51,490 bytes to 7,000. The new sandbox sent no image tags.
  Chromium fetching the same URLs again outside the sandbox sent all eleven tags and received zero body bytes.
