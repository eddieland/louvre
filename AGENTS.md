# AGENTS.md

Instructions for any agent working in this repository. Humans should read it too.

Louvre is a hosted artifact platform: agents publish pages, people comment on them, agents read the comments.

## Read this first, in order

1. `README.md`: what we are building and for whom.
2. `docs/REQUIREMENTS.md`: what Louvre must do, from what canopy needs of it, and where it stands on each. canopy's
   artifacts contract, which it cites, is normative.
3. `docs/roadmap/README.md`: milestones in order, each one's status, and a file per milestone with its acceptance
   criteria. Read the file of the milestone your work belongs to.
4. `ui/DESIGN.md`: how Louvre looks and behaves. Normative; read it before changing anything visible.
5. `docs/DECISIONS.md`: the few choices every agent must know, whatever it works on. Read it whole; add to it rarely.

The web UI in `ui/` has its own rules: read `ui/AGENTS.md` before touching it. `docs/DEPLOY.md` says how Louvre is run.

## How to work

- Work on a branch and open a pull request; never push to `main`. One concern per pull request, kept small.
- Pull requests are squash-merged, so the title becomes the commit on `main`: write one a person can read, as a
  conventional commit (`feat(ui): ...`).
- Before you open one, run `make fmt`, `make lint`, and the tests your change reaches (Toolchain). Fill
  `.github/pull_request_template.md` briefly: what changed, how you checked it, and what you could not check. A reviewer
  takes it in at a glance; the detail stays in the diff.
- Open it as a draft. A fresh reviewer (an agent that did not write it) reads the diff, and its findings are settled,
  before it merges. Leave merging to Eddie (the operator) unless he says otherwise.
- Marking a pull request ready, and each push to a ready one, starts a review that spends the operator's Claude usage:
  keep it a draft while you push fixes.
- Record in the repository what a future session needs (a decision, a trap, a measurement): nothing else is kept.
- Work one milestone at a time. Do not start milestone N+1 until milestone N meets its acceptance criteria. A change
  the operator asks for directly goes ahead without one. Keep the milestone's `Status:` line current, and its line in
  `docs/roadmap/README.md` with it.
- Stdlib first. Add a third-party dependency only when the stdlib makes the code materially worse and it clearly beats
  the code we would write instead; its PR says why. A dev-only tool (a linter, a checker, a test plugin) gets a comment
  where it is configured saying what it is for.
- Most PRs add no decision entry. `docs/DECISIONS.md` holds only what every future agent must know, whatever part of
  the code it works on. The test: could an agent working on an unrelated part of louvre break it, or reopen it, without
  knowing? If not, it is not a decision entry. Why a line of code is so goes in a comment there; the story of a change
  goes in its PR. When in doubt, leave it out.
- When unsure, prefer the smaller change and leave a note in the PR. Do not invent requirements.
- A pull request's CI is the run GitHub starts for it. Never start CI by hand on a branch with an open pull request
  (`workflow_dispatch`): the manual run shares the pull request's concurrency group and cancels its run.
- Never create, move, or delete a `v*` tag by hand: the Tag workflow does (D004).

## Toolchain

`uv` for everything Python (3.12+), Node 22.12+ and pnpm for `ui/` (`corepack enable` supplies the version that
`ui/package.json` pins). `make` alone lists every target.

```sh
uv sync                                         # install, every dev tool included
make fmt                                        # every formatter and brash's codemods, ui/ included
make lint                                       # every linter and the type checker; changes nothing
uv run pytest -q tests/louvre/core/test_db.py   # one test module; -n auto for a directory
make ui-check                                   # ui/: format, lint, types, unit tests, build
make ui-build                                   # ui/dist, which `louvre serve` serves
make screenshots                                # every page at every screen size, rewriting docs/screenshots/
make snapshots                                  # record the snapshots that differ
make rounds                                     # what a round of a review costs a person, to compare two builds
make hooks                                      # optional: the formatters and linters on each commit
```

- Before pushing, always `make fmt` and `make lint`, over the whole repository, then the tests your change reaches: the
  modules under `tests/` parallel to the package you changed, `tests/louvre/test_layers.py` for a new import or module,
  and `tests/louvre/test_frozen.py` for a dataclass. A change under `ui/` also runs `make ui-check`.
- Do not run `make all` or `make check` before pushing unless the operator asks: CI runs `make check`, and is the
  backstop for the whole suite. CI skips every check on a pull request that changes only docs, so there the checks you
  run are the only ones.
- Tests that need Postgres read `LOUVRE_TEST_DATABASE_URL` (docs/DEPLOY.md runs one); without it they skip, except in
  CI, where they fail.
- A change to a page the web app serves, or a new page: `make screenshots`, which checks every page at every screen size
  in the matrix (`tests/louvre/web/test_screens.py`, REQUIREMENTS U4) and rewrites `docs/screenshots/` and its gallery.
  Commit them, and look at the diff: they are the record of how each page looks on each screen. A new page gets a scene
  in the matrix in the same PR. `make test` fails on a screenshot missing or a stale gallery.
- ruff selects every stable rule, and preview rules named one by one (D002). Opt out with a commented `ignore` entry or
  a `noqa` with a code; never narrow `select`. `zizmor` holds every workflow action to a pinned commit; a finding it
  allows is ignored inline with a reason.

## Formatting

**Maximum line length is 120 characters. For every file type, not just Python.**

- `.editorconfig` is the source of truth for whitespace. ruff and rumdl (both in `pyproject.toml`) and `ec` each hold
  their files to 120: keep the three in sync, and do not introduce any other line-length target.
- Do not reflow existing text just to fill 120 columns; wrap new or edited prose at 120. The only exceptions are lines
  that cannot be broken: long URLs, Markdown tables and code blocks, and generated files such as `uv.lock`.

## Code conventions

`make fmt` writes some of these (brash: `Final` constants, `#:` comments, wider parameters), and the lint and the tests
hold others. What you decide by hand:

- Fully typed, `pyrefly` strict clean, the tests included (D001).
- A parameter takes the most general type its body needs; a return keeps the concrete type it builds. `Iterable` for one
  pass; `Collection` for `len`, `in`, or more than one pass; `Sequence` for indexing, slicing, `reversed`, or an order
  the output keeps; `Mapping` for a dict only read. A `set` or `frozenset` tested with `in` becomes
  `collections.abc.Set`, imported as `AbstractSet`, not `Collection`: a `Collection[str]` would also take a bare `str`,
  where `in` is a substring test. A parameter stays concrete when the function mutates, stores, or returns it, or hands
  it to `json.dumps` or `isinstance`; a click command's parameters stay the tuple click passes.
- A frozen dataclass holds no mutable collection type: a field is typed `Sequence`, `Collection`, `Mapping`, or `Set` by
  what its readers need. A class that keeps state it changes is not frozen.
- Every command line is click, never argparse, and only `louvre.cli` imports click (D003). FastAPI stays in
  `louvre.web`.
- Modules are small and named for what they own. No global mutable state: pass what a function needs.
- Every module is in newspaper order, so it reads top-down from what to how: the docstring, then the public names other
  modules use, most important first, then the private helper functions, each below the first function that calls it.
  What Python needs at import time comes first regardless: constants, type aliases, and anything used as a base class,
  decorator, or default value.
- A comment that says what a name is (a constant, a type alias, a class attribute, a field, an enum member) is a Sphinx
  doc comment: lines starting `#:` directly above the name. A note on why the code is so stays a plain `#`. A class's
  docstring says what the class is; what one field holds goes on that field.
- A closed vocabulary (a status, a kind) is a `StrEnum`. New code writes and compares it through its members, not bare
  strings. A branch over one is a `match` ending in `case _: assert_never(...)`, so a new value fails the type check
  until every branch handles it.
- Log with `logging`, not `print`.

## Testing

- Patch with `unittest.mock`, as context managers, never pytest's `monkeypatch`. Import the namespace,
  `from unittest import mock`, and spell it out: `mock.patch.dict(os.environ, {...})` for environment variables (pop a
  variable inside the block to unset it), `mock.patch.object(module, "NAME", value)` for an attribute, and
  `contextlib.chdir` for the working directory.
- A mock is specced: `mock.patch.object(module, "fn", autospec=True)`, with `side_effect` or `return_value` for what it
  does, or `mock.create_autospec(...)`, so a call the real thing would refuse fails the test. Never a bare `Mock()` or
  `MagicMock()`. Patching a plain value (a limit, a constant) needs no spec.
- A patch lasts as long as its `with` block. A fixture that patches yields inside the block. A helper that sets up state
  for the code after it is a context manager, and a helper that needs a patch only while it runs opens and closes its
  own.
- What two test modules share lives in `tests/conftest.py`, never in a test module. A test module imports from no other
  test module.
- Every test directory has an `__init__.py`, `tests/` included (D005): without the root one, `tests/louvre/` is imported
  as a package named `louvre` and shadows `src/louvre`.
- A test module sits parallel to the package it tests: `tests/louvre/cli/` holds the tests of `louvre.cli`. Only tests
  of louvre as a whole sit in `tests/louvre/` itself.
- What louvre renders whole is held by a snapshot test, with syrupy's `snapshot` fixture. `make snapshots` records the
  ones that differ, and the diff is reviewed with the change.
- A warning fails the test that raised it, a ResourceWarning for a connection, file, or pipe left open included.
- A test waits on a condition, never on time: a loop with a deadline that polls for what it needs, never a fixed sleep.
  When a test is suspected of being flaky, run it many times over with `make burn-in`. A PR that fixes a flaky test says
  it passed the burn-in: one green run cannot tell a fix from a failure made rarer.
- What Playwright's `wait_for_function` is given is a function (`() => ...`), never a bare expression: the page's
  security policy refuses to evaluate one again, so the wait fails unless it holds at the first look.

## Changelog

`CHANGELOG.md` tells the people who use Louvre what a release changes for them: those who read and comment, those whose
agents publish to it, and those who run it. It is not a list of commits, and its sections become the releases' notes.

- Most PRs add no entry. The test: would someone using Louvre notice, or have to do something? A new thing to do, a fix
  to something that got in their way, and a step an upgrade needs all pass. Refactors, dependencies, CI, tests, and
  docs do not.
- Write what a person can now do, in their words, not what the code does: no module, tool, or milestone names unless a
  user types them. An entry opens with the point in bold and takes a sentence or two.
- Put what matters most first. There are no Added, Changed, or Fixed headings. An upgrade that needs a step from
  whoever runs Louvre comes first of all, opening `**Before you upgrade:**`.
- Several PRs that make one change for a user are one entry. Reword the entry that is there over adding another.
- An entry ends with links to its pull requests, as `([#97](https://github.com/eddieland/louvre/pull/97))`, by which CI
  finds an entry added to a release already out. 0.1.0 describes the whole of Louvre, so its entries have none.
- The top section is the next release, `## X.Y.Z (unreleased)`; add it with the first entry after a release. Before
  1.0, something new to do raises the minor version, and fixes alone the patch.
- To release, merge a PR that writes the date (UTC) in place of `unreleased`, then run the Tag workflow, which refuses a
  heading with no date or another version.

## Definition of done for a PR

- The checks and tests the change reaches pass (Toolchain), and CI passes.
- New behavior has a test.
- A page the change touches fits every screen in the matrix, and its screenshots are current (`make screenshots`).
- Docs updated: `README.md` if the install path or daily surface changed, `CHANGELOG.md` if a user would notice
  (Changelog), and `DECISIONS.md` only if the change passes its bar.
