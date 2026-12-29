# Louvre roadmap

Milestones are sequential. Each has acceptance criteria that must be met before the next begins. Acceptance criteria
that involve running against real systems are the operator's job; the agent building the repo stops and asks.

Each milestone is a file in this directory, `MNN-slug.md`, its number padded to two digits so the directory lists in
order. Each ends with a `Status:` line, the only place its progress is told, and the list below repeats its first
sentence. Once its acceptance criteria are met:

```text
Status: done YYYY-MM-DD.
Learned: what surprised us or turned out different from the plan.
Next: how that changes later milestones, docs, or open questions.
```

The milestones after M0 were written down 2026-10-23 from [REQUIREMENTS](../REQUIREMENTS.md): the UI and the
interaction first, over mock data, then the store under them, at the operator's word. M8 onward were written down
2026-10-24, at the operator's word: comparing versions, files beside a version, then maps. M14 onward were written down
2026-12-21, from where Louvre stands then, below. M21 onward were written down 2026-12-24, from the five moments
below.

## Where Louvre stands

Written down 2026-12-21. Everything through M13 is built, and most of it waits on the operator's word, not on code.
Since 2026-12-17 the work has gone outside the milestones, at the operator's word, and two things changed its course:

- **A personal instance** (`louvre up`, 0.1.0 on PyPI): Louvre for one person and their agents, on their own machine,
  with no sign-in and nothing to host (docs/DEPLOY.md). The operator has worked in one since, and it has shown what
  the review loop needs faster than the milestones did.
- **The review loop, tightened** (U15 to U20): an agent waits for the next comment in one call, the open page follows
  its new versions, each version says what changed, a comment shows Seen, Working, and Done, a page's own controls
  answer, and a click comments on a figure or a cell. Archive and restore landed beside them.
  Cleanup is now preview only (M25).

M6, a deployment for the organization, has not started; the preview runs the whole app on Vercel.

## Direction

Louvre serves two ways of working, on one contract: one person and their agents iterating on artifacts, in a personal
instance, and an organization's people reviewing what its agents and canopy's workers publish, on a deployment. A
personal instance is where Louvre is used every day and where its loop is proven first; a deployment is how it reaches
anyone else, and it is not offered to anyone until the loop is good.

The operator's word, written down 2026-12-24: Louvre is mostly for one person on their own machine for now, and hard to
recommend to others until it is great. Live updating is the part they like best, and working back and forth on a page
should become quicker.

So the order is:

1. **Settle what is built** (M14): the operator's pass, by use, so nothing new rests on what was never accepted.
2. **Close the personal loop** (M15 to M18): feedback found by the next session, artifacts by project, the instance
   from a phone, and pages that say how they ran. Each is small and is felt every day, and each works for whichever
   agent the operator uses: OpenCode and GitHub Copilot first, Claude Code beside them, all over MCP.
3. **Reach the organization** (M6, then M20): deploy when a second person or canopy's live check needs it, then reach
   people away from Louvre, which only matters once there is more than one.
4. **Beside them, settle the contract with canopy** (M19), at the operator's word; most of it is canopy's.
5. **Make the page feel alive, and trustworthy** (M21 to M24), proposed 2026-12-24 and small enough to go before M6, at
   the operator's word: what a person and an agent do together on one page, below ("Five moments"). First that no
   comment is lost, then the work seen where one looks.

M6 keeps its number, though it comes after M18: it is the same milestone, waiting on a reason to run.

## Milestones

- [M0. Skeleton](M00-skeleton.md): done 2026-10-23.
- [M1. Directions](M01-directions.md): done 2026-10-23.
- [M2. Reading and commenting, over mock data](M02-experience.md): in progress: built over the store; waiting on the
  operator's word on the running page.
- [M3. Boards, over mock data](M03-boards.md): in progress: built, and published by agents with `board_publish`;
  waiting on the operator's pass on a phone and a laptop.
- [M4. The contract on Postgres, under the UI](M04-contract.md): done 2026-10-23.
- [M5. Sign-in, and MCP behind tokens](M05-signin-mcp.md): done 2026-10-28.
- [M6. Deployed for the organization](M06-deploy.md): not started. The preview runs the whole app.
- [M7. Decisions](M07-decisions.md): in progress: built; waiting on the operator's word, and on canopy's for its
  contract.
- [M8. Comparing versions](M08-compare.md): in progress: built; waiting on the operator's pass on a phone and a
  laptop.
- [M9. Files beside a version](M09-files.md): in progress: built as `files_publish`, a tool of Louvre's.
- [M10. A map kit, served by Louvre](M10-map-kit.md): built, for the operator to accept; its basemap is Natural
  Earth's.
- [M11. Geodata as an artifact](M11-geodata.md): built, for the operator to accept; published by `map_publish`.
- [M12. Comments on places](M12-places.md): built, for the operator to accept: features, points, and boxes.
- [M13. Maps reviewed](M13-maps-reviewed.md): built, for the operator to accept: on one map, not swiped.
- [M14. What is built, accepted by use](M14-accepted.md): proposed; the operator's, not started.
- [M15. Feedback picked up in the next session](M15-pickup.md): built, for the operator to accept (#116, #117).
- [M16. Artifacts by project](M16-projects.md): built, for the operator to accept (#118).
- [M17. A personal instance, away from its machine](M17-away-from-desk.md): built, for the operator to accept (#119).
- [M18. An agent learns how its page ran](M18-page-errors.md): built, for the operator to accept (#120).
- [M19. Louvre's tools, settled with canopy](M19-contract-settled.md): proposed; not started.
- [M20. Reaching people away from Louvre](M20-reach.md): proposed; not started. After M6.
- [M21. No comment stranded](M21-no-comment-stranded.md): built 2026-12-24, for the operator to accept.
- [M22. An agent's work shows at your comment](M22-work-at-the-comment.md): built 2026-12-24, for the operator to
  accept.
- [M23. What changed since you were here](M23-since-you-were-here.md): built 2026-12-24, for the operator to
  accept.
- [M24. Several agents, one calm line](M24-several-agents-calm.md): proposed 2026-12-24; not started.
- [M25. Put away and bring back](M25-archive-restore.md): built 2026-12-27, extended 2026-12-29, for the operator to accept.

## Five moments

What an excellent page is, as five moments one can see and measure. Measured 2026-12-24 on `main` as of #143, in
Chromium at 1440 by 900 and 390 by 844, with a scripted agent, and a real one over MCP where a row says so. The rows
that name M21, M22, or M23 were measured again once each was built, the same day.

| Moment | Measure | Laptop today | Phone today | Wanted |
|---|---|---|---|---|
| An agent arrives: who it is, what it is about to do | From its word to the page | 0.07 to 0.23 s | 0.07 to 0.12 s | under 0.5 s |
| | The page moves as five arrive, read from the top | 91 px | 150 px | 0 px (M24) |
| Where it works | Shown on the page | on your comment's passage | the same | on your comment's passage (M22) |
| Your comment is picked up, and answered | Seen, with a real agent | 0.3 s | 0.4 s | under 0.5 s |
| | Said there what it will do, while it revises | 0.1 s after it says so | 0.1 s | 0.5 s after it says so (M22) |
| | From the comment to the version, a real agent | 23 s | 24 s | the agent's own time |
| | Of that, the agent at work and only Seen shown | 1.5 s, until the agent says so | 1.3 s | under 0.5 s (M22) |
| | Read by an agent that then died, a real one | the next one's after 2 minutes | the same | given to the next one (M21) |
| The page changes before your eyes | From the version to its changes marked | 0.16 to 0.23 s | 0.15 to 0.21 s | under 0.5 s |
| | The reader's place moves | 0 px | 0 px | 0 px |
| | Changes since you last read, on opening | one act away, 0.37 s | the same, 0.34 s | one act away (M23) |
| An agent that stopped is not shown as working | After a crash, still "revising" | 91 s | 91 s | 120 s at most (M21) |
| | After its client closed, still "waiting" | 1.3 s | 1.3 s | 2 s (M21) |

Each holds with several agents at once, on a phone, with reduced motion, and for a screen reader, or it does not count.

They must also be worth it after the first week, when watching an agent work is no longer new. Three counts from what
Louvre stores would say so, taken over a personal instance's second week:

- Threads whose newest word is a person's, read by an agent over an hour ago and still open: near none (M21).
- Versions after the first that carry a note, so that there is a word to show: seven in ten. Fewer, and the note is
  asked for better before more is built on it (M22).
- Rounds in which a person comments again within ten minutes of a version, so that they were there to watch: a third.
  Fewer, and M23 matters more than M22.

## One round of a review, measured

Measured 2026-12-24, in a personal instance: five rounds of comment and revision on each of a report, a design with two
directions on a board, and a map, at a laptop's and a phone's size. A script played both sides, a person in Chromium
and an agent over MCP. A round is from finding the words to seeing the change. Only the waits are timed: each gesture
has a cost assumed for it (a second or so a click, two or three to select words, five when nothing on the screen says
what to do), and typing and the agent's own work are left out. So the seconds compare one build with another, and are
not how long a person takes; a second run of each came within a second a round.

`make rounds` plays them again. Every number here is by that script. A checkout from before the script takes a copy of
`scripts/rounds/`. "At first" is before #139, and "then" is after #144. "Now" is with the board that follows its pages
(#148), and with #147, #150, #151, and #152.

| Over 15 rounds | Laptop, at first | then | now | Phone, at first | then | now |
|---|---|---|---|---|---|---|
| Seconds a round | 14.5 | 7.9 | 7.0 | 13.3 | 8.4 | 7.4 |
| Clicks a round | 3.9 | 3.0 | 2.9 | 5.1 | 4.3 | 4.2 |
| Seconds waiting on Louvre, in all | 52.5 | 6.3 | 7.2 | 45.1 | 7.6 | 6.8 |
| Longest single wait, in seconds | 13.2 | 0.5 | 0.6 | 13.2 | 0.6 | 0.6 |
| Times the page jumped away | 4 | 0 | 0 | 2 | 0 | 0 |
| Times nothing said what to do | 3 | 2 | 0 | 2 | 2 | 0 |

It plays three more kinds, not in that table: a board that is open while its agents work on its pages, the first five
minutes from where `louvre up` ends, and the toolbar of a page with twelve versions. The install is not among them: the
README's line took 7 seconds for a new user of the machine, Postgres's download included.

| A round | Laptop, then | now | Phone, then | now |
|---|---|---|---|---|
| A board, open: seconds, clicks | 8.9, 2.2 | 2.5, 1.2 | 9.3, 3.2 | 2.4, 1.4 |
| Times in 5 it did not say what is new | 4 | 0 | 4 | 0 |
| The first five minutes: seconds, clicks | 6.2, 1.3 | 2.6, 1.0 | 6.5, 2.0 | 2.9, 1.3 |
| Times in 3 nothing said what to do | 2 | 0 | 2 | 0 |
| Many versions: seconds, clicks | 3.6, 1.3 | 3.6, 1.3 | 5.8, 1.7 | 3.9, 1.7 |
| Times in 3 a control was off the edge | 0 | 0 | 1 | 0 |

What still hurts, the worst first:

- **The server away for some twenty seconds** replaces an open artifact with "It did not load", and a comment being
  written on it is lost. Proposal: keep the page and what is written, as a board stays since #148, and say it beside
  them.
- **An agent waiting on a whole origin** (`feedback_wait` by `origin`) shows as waiting on none of its pages. Proposal:
  show it on every page of that origin.

## Later

Themes with a reason to build, not yet milestones; each becomes one when it is next, at the operator's word.

- **Sharing one page with someone who has no Louvre**: `louvre export` writes an artifact's version as one HTML file,
  its files inlined, with its threads as Markdown beside it. The cheapest way to show a personal instance's work.
- **Boards reviewed**: a decision whose options are a board's frames, a comment pinned to a point on the canvas, and
  people asking decisions on the web as agents do (U5, U7, Open), if the operator wants pins at all.
- **Larger maps**: geodata past M11's 2,000 features as a PMTiles file beside a version, threads on its features by id,
  and the street tiles Louvre passes on cached (U9, U10, Open).
- **Retention**: what Louvre keeps of an artifact whose ticket canopy forgets, when a revoked token's reach
  ends (L6, D012, Open), and whether to allow permanent removal under [M25's safeguards](M25-archive-restore.md).
- **A picture of the page for its agent**, at a phone's and a laptop's size, once M18 shows what errors alone miss.
- **Louvre 1.0**: `louvre-1` and `louvre-map-1` frozen, `v1.0.0` tagged and pinned by the image and the chart (D004,
  D008), once every milestone before it is done.

Not planned, for lack of anyone asking: people's own presence on a page (U14), webhooks for other readers (C1), a
whiteboard, and telemetry. People's own presence was weighed again on 2026-12-24 and stays here: with one person and
their agents there is nobody to show, and being seen to read has a cost for the one who reads, while an agent's
presence tells them whether to wait. When a second person on a deployment asks (M6), begin with a count and no names.
