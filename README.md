# louvre

[![CI](https://github.com/eddieland/louvre/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/eddieland/louvre/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/eddieland/louvre/graph/badge.svg)](https://codecov.io/gh/eddieland/louvre)
[![License](https://img.shields.io/github/license/eddieland/louvre)](https://github.com/eddieland/louvre/blob/main/LICENSE)

A hosted artifact platform for an organization: agents publish pages for people to read (a report, a design, an HTML
mock-up), people comment on their passages, and the comments are read back by the program that published them.

<p align="center">
  <img src="https://raw.githubusercontent.com/eddieland/louvre/main/docs/logo.png" width="350" alt="louvre logo"/>
</p>

Louvre's first client is [canopy](https://github.com/eddieland/canopy), whose workers publish what they made for a
ticket and whose loop brings the comments back to that ticket as review feedback (canopy's DESIGN §38, REQUIREMENTS
R26). canopy ships a local store for its operator alone, `canopy-artifacts`; Louvre is the same store for everyone the
operator shares an artifact with, serving the same MCP tools, so a skill written for one works against the other.

- **Agents** reach Louvre over MCP's streamable HTTP, with a token a person minted, bound to their account and one
  namespace. People reading an artifact see, live, which agents are at work on it and at what.
- **People** sign in on the web, read an artifact's versions, and comment on its passages, or change the page by hand
  and send its agent the changes. Their inbox gathers the replies and new versions on what they take part in, and a
  search finds any artifact by its words or its comments'. Select your pages and boards together to archive them.
  **Archived** shows who put each away and when. Restore one or several. **Undo** reverses either action.
- **Boards** put an agent's artifacts side by side on one canvas to pan and zoom, as a design study hangs its
  directions at a phone's size and a laptop's. Archiving a board leaves its pages alone. Restore an archived
  page and it returns to the same place on every board that shows it.
- **Decisions** are questions an agent asks people on an artifact, to answer by choosing; the agent reads the answers
  back over MCP, and each person sees what waits on them.
- **Readers of comments**, such as canopy's loop, pull the comment feed; Louvre never calls them.

What Louvre must do, and where it stands on each, is [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md). The order it is
built in is [docs/roadmap/](docs/roadmap/README.md). Deploying it for an organization, and connecting an agent, is
[docs/DEPLOY.md](docs/DEPLOY.md), and the skill that tells an agent how to build a page people read is in
[skills/](skills/README.md).

## Run your own

One line gives you a Louvre of your own on your machine, with nothing to host. It needs
[uv](https://docs.astral.sh/uv/getting-started/installation/), and Linux or macOS:

```sh
curl -LsSf https://raw.githubusercontent.com/eddieland/louvre/main/install.sh | sh
```

It installs `louvre` with uv, for you alone, starts it as a service at <http://127.0.0.1:8437>, and connects OpenCode,
GitHub Copilot, and Claude Code, where installed, to its MCP server, with the [louvre-artifacts](skills/README.md)
skill and a check at each session's start for comments that wait. Then restart your agent and ask it to
publish a page to Louvre.

It installs [`eddieland-louvre`](https://pypi.org/project/eddieland-louvre/) from PyPI; by hand, that is
`uv tool install eddieland-louvre`, then `louvre up`. Nothing needs root, Docker, or a database of yours: Louvre runs a
Postgres of its own, downloaded into its directory.
`louvre status`, `louvre open`, and `louvre down` look after it, and running the line again upgrades it. The whole of
it is [docs/DEPLOY.md](docs/DEPLOY.md#on-your-own-machine), and what each release changes is in
[CHANGELOG.md](CHANGELOG.md).

## Screenshots

The demo, on a laptop. Every page at every screen size, dark and light, is in the gallery,
[docs/screenshots/](docs/screenshots/README.md), which `make screenshots` keeps current.

| The demo, signed in | An artifact, a thread open |
| --- | --- |
| [![The demo, signed in](docs/screenshots/catalogue/laptop-dark.png)](docs/screenshots/README.md#the-demo-signed-in) | [![An artifact, a thread open](docs/screenshots/artifact/laptop-dark.png)](docs/screenshots/README.md#an-artifact-a-thread-open) |

| A decision waiting on the reader | The inbox |
| --- | --- |
| [![An artifact, a decision waiting on the reader](docs/screenshots/decision/laptop-dark.png)](docs/screenshots/README.md#an-artifact-a-decision-waiting-on-the-reader) | [![The inbox, with a reply and a thread resolved](docs/screenshots/inbox/laptop-dark.png)](docs/screenshots/README.md#the-inbox-with-a-reply-and-a-thread-resolved) |

## Develop

Needs Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 22.12+ for the web UI in `ui/`, and a Postgres for the
app and its tests (docs/DEPLOY.md runs one in Docker).

```sh
uv sync          # the environment, with every dev tool
make hooks       # optional: the formatters and linters on each commit
export LOUVRE_TEST_DATABASE_URL=postgresql://postgres:louvre@127.0.0.1:5432/postgres
make all         # format, lint, type check, and test
make ui-build    # the web UI, which `louvre serve` serves
DATABASE_URL=$LOUVRE_TEST_DATABASE_URL LOUVRE_DEMO=1 LOUVRE_DEV_SIGN_IN=1 uv run louvre serve
```

The last line serves the app on <http://127.0.0.1:8000> with the demo's artifacts at `/demo`, and sign-in by name.

`make` alone lists every target. [AGENTS.md](AGENTS.md) holds the rules for humans and agents alike.
