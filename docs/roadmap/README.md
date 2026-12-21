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
2026-12-21, from where Louvre stands then, below.

## Where Louvre stands

Written down 2026-12-21. Everything through M13 is built, and most of it waits on the operator's word, not on code.
Since 2026-12-17 the work has gone outside the milestones, at the operator's word, and two things changed its course:

- **A personal instance** (`louvre up`, 0.1.0 on PyPI): Louvre for one person and their agents, on their own machine,
  with no sign-in and nothing to host (docs/DEPLOY.md). The operator has worked in one since, and it has shown what
  the review loop needs faster than the milestones did.
- **The review loop, tightened** (U15 to U20): an agent waits for the next comment in one call, the open page follows
  its new versions, each version says what changed, a comment shows Seen, Working, and Done, a page's own controls
  answer, and a click comments on a figure or a cell. Archive, restore, and `louvre purge` landed beside them.

M6, a deployment for the organization, has not started; the preview runs the whole app on Vercel.

## Direction

Louvre serves two ways of working, on one contract: one person and their agents iterating on artifacts, in a personal
instance, and an organization's people reviewing what its agents and canopy's workers publish, on a deployment. A
personal instance is where Louvre is used every day and where its loop is proven first; a deployment is how it reaches
anyone else, and it is not offered to anyone until the loop is good. So the order is:

1. **Settle what is built** (M14): the operator's pass, by use, so nothing new rests on what was never accepted.
2. **Close the personal loop** (M15 to M18): feedback found by the next session, artifacts by project, the instance
   from a phone, and pages that say how they ran. Each is small and is felt every day, and each works for whichever
   agent the operator uses: OpenCode and GitHub Copilot first, Claude Code beside them, all over MCP.
3. **Reach the organization** (M6, then M20): deploy when a second person or canopy's live check needs it, then reach
   people away from Louvre, which only matters once there is more than one.
4. **Beside them, settle the contract with canopy** (M19), at the operator's word; most of it is canopy's.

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

## Later

Themes with a reason to build, not yet milestones; each becomes one when it is next, at the operator's word.

- **Sharing one page with someone who has no Louvre**: `louvre export` writes an artifact's version as one HTML file,
  its files inlined, with its threads as Markdown beside it. The cheapest way to show a personal instance's work.
- **Boards reviewed**: a decision whose options are a board's frames, a comment pinned to a point on the canvas, and
  people asking decisions on the web as agents do (U5, U7, Open), if the operator wants pins at all.
- **Larger maps**: geodata past M11's 2,000 features as a PMTiles file beside a version, threads on its features by id,
  and the street tiles Louvre passes on cached (U9, U10, Open).
- **Deleting what archive does not cover**: a board deleted by its owner, a revoked token's reach ended at once, and
  what Louvre keeps of an artifact whose ticket canopy forgets (L6, D012, Open). Archive and `louvre purge` did the
  rest.
- **A picture of the page for its agent**, at a phone's and a laptop's size, once M18 shows what errors alone miss.
- **Louvre 1.0**: `louvre-1` and `louvre-map-1` frozen, `v1.0.0` tagged and pinned by the image and the chart (D004,
  D008), once every milestone before it is done.

Not planned, for lack of anyone asking: people's own presence on a page (U14), webhooks for other readers (C1), a
whiteboard, and telemetry.
