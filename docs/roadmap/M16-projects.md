# M16. Artifacts by project

REQUIREMENTS L3, L5, U12, U15. A person with several projects finds one project's artifacts together, and an agent
waits on its project's, not on one artifact at a time.

- In a personal instance every agent publishes to one namespace (`louvre up --namespace`), so the catalogue is every
  project's pages, newest first. The contract already carries what is needed: `origin`, pairs the publisher sets,
  which the catalogue filters by (`?origin=`) and `feedback_wait` and `artifact_list` take (L3).
- Louvre's instructions to agents (M15) ask for one pair on every artifact one makes, `repo`, the repository's
  `owner/name` (or the directory's name outside git), beside whatever else the publisher keeps; canopy's workers keep
  theirs.
- The catalogue offers the values of the origins its artifacts carry as filters, the most used first, so one tap shows
  a project's artifacts, and the inbox and search take the same filter. Louvre still interprets no key: it lists the
  pairs it holds.
- An agent waits on its project's artifacts with `feedback_wait` by `origin`, which it takes already.

Accept: the operator's agents publish in two repositories; the catalogue shows each repository as a filter, and one
tap lists only its artifacts; an agent waiting on one repository's origin returns on a comment there, not on the
other's.

Status: proposed 2026-12-21, for the operator to order or strike; not started. Issues: [#118](https://github.com/eddieland/louvre/issues/118).
