# Deploying Louvre

Louvre is one Python web app (`vercel_app.py` imports `louvre.web.app`) and one Postgres database. It runs on your own
machine for you alone, on Vercel as the preview does, or anywhere that runs `louvre serve` behind HTTPS. It makes its
tables itself, on the first request after a deploy.

Restoring a database backup preserves the ETag key, so existing tags stay valid and nothing needs rotating.

## On your own machine

A personal instance is Louvre for one person, on their own machine, for their own agents: no hosting, no sign-in, and
no database to run. On Linux or macOS, with [uv](https://docs.astral.sh/uv/getting-started/installation/) installed:

```sh
curl -LsSf https://raw.githubusercontent.com/eddieland/louvre/main/install.sh | sh
```

The script installs `louvre` with uv from the latest release on PyPI, where it is
[`eddieland-louvre`](https://pypi.org/project/eddieland-louvre/), as a tool of yours alone, and runs `louvre up`. uv is
its one prerequisite: without it the script stops and says so, and installs nothing. Nothing needs root. The same by
hand is `uv tool install eddieland-louvre`, then `louvre up`. `louvre up` then:

1. **Downloads Postgres**, one pinned build for the machine (15 MB on Linux, 60 MB on macOS), from Maven Central,
   checked against a hash in Louvre's source, into Louvre's own directory. It listens on a socket only you can reach,
   never on a port, and touches no Postgres the machine already has.
2. **Starts Louvre as a service of yours**, at <http://127.0.0.1:8437>: a launchd agent on macOS and a systemd user
   service on Linux, started at login and restarted if it fails. Where neither is to be had (a container, WSL without
   systemd) it is a background process, which `louvre up` starts again after a restart.
3. **Connects your agents**, each with a token of its own: OpenCode through `~/.config/opencode/opencode.json`, in
   OpenCode 2's shape unless the file holds 1's; GitHub Copilot through `~/.copilot/mcp-config.json` for its CLI and
   VS Code's user `mcp.json`; and Claude Code through `claude mcp add`, for every project. Each gets the
   [louvre-artifacts](../skills/README.md) skill, and a check as a session starts that runs `louvre pending`, so the
   agent is told what people said that waits for one: a plugin in OpenCode 2's `plugins` directory, a
   `sessionStart` hook in `~/.copilot/hooks`, which Copilot's CLI and VS Code both read, with Louvre's instructions in
   `~/.copilot/instructions`, and a `SessionStart` hook in `~/.claude/settings.json`. A configuration with comments is
   left as it is, and you are shown what to add.

Restart the agent, and ask it to publish a page to Louvre.

| Command | Does |
|---|---|
| `louvre up` | Sets all of that up; again, it upgrades the daemon to the `louvre` installed and connects agents installed since |
| `louvre status` | Says whether Louvre answers, where, and which agents reach it |
| `louvre open` | Opens it in the browser |
| `louvre down` | Stops it, and keeps it from starting at login; the data stays |
| `louvre pair` | Prints a link that pairs one browser, on a phone, say, at an address `--listen` named |
| `louvre pending` | Says what people commented or answered that waits for an agent, and what another session has now; nothing when nothing waits |

`louvre up` takes `--port`, `--namespace` (where your agents publish; your login unless given), `--demo` (the demo's
artifacts, to have something to look at), `--no-agents`, `--listen` (below), and `--database-url`, for a Postgres of
your own in place of the one Louvre runs. Arguments to the script go to it: `... | sh -s -- --port 9000`. What you
choose is kept for the next `louvre up`. To upgrade, run the script again. `LOUVRE_VERSION` picks a release by its tag,
or `main` to build from source, which needs git and Node 22.12 or later. Where the Node on PATH is older or missing
and you have [nvm](https://github.com/nvm-sh/nvm), the script takes the newest Node nvm has, or installs Node 22 with
it, for the build alone: your shells keep the Node they had.

Everything of the instance's is in one directory, `~/.local/share/louvre` (`LOUVRE_HOME` names another): its
configuration, its Postgres and database, its logs, and the tokens it minted. To remove it all:

```sh
louvre down && uv tool uninstall louvre && rm -rf ~/.local/share/louvre
```

Every request to a personal instance at 127.0.0.1 is its owner's, with no sign-in, so it serves there alone unless told
otherwise, and refuses any request that names it by another name: another machine cannot reach it, nor can a page on
another site. Anyone else with an account on the machine can, so it is for a machine that is yours. An instance for
more than one person is a deployment, as below.

To read and comment on a phone, or publish from another machine of yours, name one more address for it to answer at,
such as the machine's Tailscale address: `louvre up --listen 100.64.0.7`. There nothing is its owner's until it shows
so. A browser pairs once: `louvre pair` prints a link, and a QR code of it, that works once within ten minutes, and the
browser that opens it is yours until `louvre pair --revoke` signs every paired browser out. An agent on another
machine uses a token, as with a deployment: mint one on the Tokens page, and point it at that address's `/mcp`.
Requests that name the instance by anything but 127.0.0.1, localhost, or an address given are refused, there as here;
`--listen` refuses `0.0.0.0`, every address at once, and this machine's own. An address that is not up when Louvre
starts, as a tailnet's may not be at boot, is skipped and said in its log, and 127.0.0.1 answers still; run `louvre up`
once it is up. `louvre up --local-only` goes back to 127.0.0.1 alone.

## On Vercel

1. **A database.** Use Postgres 14 or later for feed cursors. In the project's Storage tab, connect a Postgres
   store from the Marketplace (Neon, say). It sets `POSTGRES_URL` on the project. Louvre reads `DATABASE_URL`
   first if both are set.

2. **A GitHub OAuth app** for signing in: GitHub, Settings, Developer settings, OAuth Apps, New. Its homepage is the
   deployment's URL, and its callback URL is that URL with `/auth/github/callback`. Copy its client id, and generate a
   client secret.

3. **The project's environment variables**, then redeploy:

   | Variable | Value |
   |---|---|
   | `LOUVRE_BASE_URL` | The deployment's URL, such as `https://louvre.example.com`, with no trailing slash |
   | `LOUVRE_GITHUB_CLIENT_ID` | The OAuth app's client id |
   | `LOUVRE_GITHUB_CLIENT_SECRET` | Its client secret (mark it sensitive) |
   | `LOUVRE_ALLOWED_LOGINS` | The GitHub logins who may sign in, comma-separated; `*` lets anyone in |
   | `LOUVRE_DEMO` | `1` to publish the demo's artifacts at `/demo`, which anyone may read without signing in |
   | `LOUVRE_STREETS` | Optional: the TileJSON of the street tiles maps draw, OpenFreeMap's unless set; empty for none |
   | `LOUVRE_SOURCE_LINK` | Optional: `0` to drop the link to Louvre's source on GitHub from the foot of its pages |
   | `LOUVRE_ABOUT_PAGE` | Optional: `0` to turn off Louvre's About page, and drop its link from the foot of its pages |
   | `LOUVRE_NAME`, `LOUVRE_BANNER`, ... | Optional: your organization's words on Louvre's pages (below) |

| `LOUVRE_OWNER` | Never on a deployment: the one person a personal instance is for, set by its daemon (above) |

4. Open the deployment, sign in with GitHub, and mint a token for an agent on the Tokens page.

A preview with no database still serves its pages, and says what is missing. `LOUVRE_DEV_SIGN_IN=1` lets anyone sign
in as anyone by typing a name: it is for a local run and the tests, never a deployment people use.

## Your organization's words

A deployment can say what is its own on Louvre's pages: whose it is, what may be posted to it, where to ask for help,
and its conventions for agents. Each variable is optional, and each is shown only when set.

| Variable | Shown |
|---|---|
| `LOUVRE_NAME` | In every page's title, in place of Louvre, such as `Inbox · Acme Louvre`: to tell deployments apart in tabs |
| `LOUVRE_BANNER` | A line over every page, an artifact's and a board's too, such as whose deployment it is |
| `LOUVRE_FOOTER` | At the foot of the catalogue, the demo, the inbox, decisions, tokens, and signing in |
| `LOUVRE_SIGN_IN_NOTE` | Wherever a person is asked to sign in, above the ways to: who may, and how to ask for access |
| `LOUVRE_TOKENS_NOTE` | On the Tokens page, under what a token is: how to name a namespace, which agents to give one |

All but the name are Markdown, of which Louvre keeps paragraphs (a blank line between them), line breaks (a new line),
`**bold**`, `_italics_`, `` `code` ``, and links to `https://`, `http://`, `mailto:`, or a path of Louvre's own such as
`/demo`. Anything else, HTML included, is shown as the text it is: what you write is never run as markup on the pages
that hold people's sessions. A link to another site opens in a tab of its own. For example:

```sh
LOUVRE_NAME="Acme Louvre"
LOUVRE_BANNER="For work inside Acme. Read the [publishing policy](https://wiki.acme.example/louvre) first."
LOUVRE_FOOTER="Run by Platform. Help: **#louvre**, or [louvre@acme.example](mailto:louvre@acme.example)."
LOUVRE_SIGN_IN_NOTE="Sign in with the GitHub account in Acme's organization. Not on the list? Ask in **#louvre**."
LOUVRE_TOKENS_NOTE="Name a namespace for your team and its tool, such as \`payments/canopy\`."
```

Inside its frame an artifact is its author's page alone: none of this is added to it (REQUIREMENTS L7).

## Anywhere else

```sh
export DATABASE_URL=postgresql://user:password@host:5432/louvre
uv run louvre migrate                       # optional: the app migrates on its first request anyway
uv run louvre serve --host 0.0.0.0 --port 8000
```

Put it behind HTTPS, and set `LOUVRE_SECURE_COOKIES=1` so the session cookie is sent over HTTPS only (Vercel's own
deployments set it by themselves). The other variables are as on Vercel.

Where Louvre runs as a server, an open page holds one quiet request, for up to 25 seconds at a time, to hear of a change
at once (REQUIREMENTS U23), so let a proxy in front wait at least 30 seconds for an answer. One that gives up sooner
costs only the speed: the page then reads on a clock, as it does on Vercel.

## On Kubernetes

The `Dockerfile` builds Louvre's image, which the Image workflow pushes to `ghcr.io/eddieland/louvre`, and the Helm
chart in [charts/louvre](../charts/louvre/README.md) runs it: its `config` values set the variables above, with a
bundled PostgreSQL for a local cluster (`make kind-up`) or a managed one in production.

## Upgrading and going back

Before changing versions, stop the old servers and take a database backup. Retire any scheduled purge jobs.
Start the new server normally. It applies the migrations on first use, including on a personal instance.
Previously archived pages stay archived. Old pages and boards with no recorded publishing token remain under
their owner's control. A later publication cannot claim them.

For a temporary rollback, stop all new servers before starting 0.2.0 on the same database. Leave the schema
in place. The old application sees active boards through an updatable view. Its inbox can still record a read.
The database accepts the old writer's `read_at` column but discards the timestamp before storing a row.
An administrator who grants table privileges individually should check access to the new view `boards` and the
underlying table `board_records`. Upgrade again to restore an archived board. A compatibility trigger records
the owner for an old server's artifact archive or restore and prevents an earlier Undo from reversing it.

**Treat a rollback as recovery in isolation.** The old executable still has permanent purge, can serve archived
files by key and cannot maintain reply guarantees or new feedback positions. Keep it away from
clients and scheduled jobs. Do not pass new cursors to it. To return fully to the earlier schema and behavior,
restore the pre-upgrade backup into a separate database, verify the files and account for later writes first.

## Inspecting the archive

Both commands need only read access to the database named by `DATABASE_URL`. They print private titles, account ids,
board and artifact ids, and file hashes across namespaces. Keep the output with the administrator. Neither command
runs migrations, so first let the upgraded server open the database as usual.

```sh
uv run louvre archive-report
```

The report lists each archived board with its frames, and each archived artifact with its versions, file paths,
distinct blobs, decisions and answers, threads and comments. Each entry includes the namespace, owner, who archived it
and when in UTC. Every board that names an archived artifact counts, even an archived board or one with no visible
frames. A frame whose target is missing is reported separately. A free-text link or a bookmark outside Louvre cannot
be counted.

The file totals count bytes once per hash across every version and namespace. The report shows when a blob's last
active reference went away. A shared blob still has active paths. A blob with no paths has no recorded time.

## Previewing a cleanup

```sh
uv run louvre purge                         # preview items archived over 30 days ago
uv run louvre purge --older-than 90         # a longer review period
```

**Preview only.** The former `--yes` option is gone. There is no way to apply the preview. Retire any scheduled
invocation of the old executable before upgrading. The old release can still delete data if run against this store.

The preview considers only boards and artifacts archived before the UTC cutoff it prints. Restoring and archiving
again resets the clock. It sets aside artifacts with open threads or decisions and those named by any board, even a
board in this very preview. Removing a board would leave its artifacts alone. The estimate adds up the candidates'
frame layouts as JSON text, the UTF-8 sources of all their versions, and each file blob named **only** by those
artifacts, once. It lists shared bytes separately with the ids that use them. Unreferenced blobs have no known age
and stay out of the estimate. Use `archive-report` to inspect them.

These are logical bytes. They exclude reviews, derived text, indexes, compression and database overhead. PostgreSQL
may keep freed space for reuse. See [the safeguards a real purge would need](roadmap/M25-archive-restore.md#removing-for-good-a-proposal).

Both commands read at most 500 boards, artifacts or blob hashes per transaction. Each read-only transaction releases
its snapshot and table read locks before the next batch, so writes and vacuum can proceed. A statement has five
seconds to finish and one second to wait for a lock. A concurrent change may appear in only part of the report.
Repeat on a quiet instance if you need the figures to agree.

## Connecting an agent

Use the token that first published the item. With `publish`, call `artifact_archive` or `artifact_restore`
with `artifact_id`, or `board_archive` or `board_restore` with `board_id`. With `read`, call `artifact_archived` or
`board_archived`, optionally filtered by `origin`. `artifact_list` still lists only active artifacts.
For older items with no recorded token, ask the owner to use the catalogue.

An archive entry gives `id`, `namespace`, `title`, `origin`, `archived_at` in UTC and `archived_by` with `id`,
`display_name`, `kind` and `on_behalf_of`. An artifact adds `latest_version`, a board its count of `frames`.
An archive from before authors were recorded shows the owner's current name. The web uses the same entry fields.

`archive_selection` and `restore_selection` take `artifact_ids`, `board_ids` or both. If any item is unavailable
or outside the token's authority, nothing changes. Send the entire receipt to the opposite tool for Undo.
[The web API](roadmap/M25-archive-restore.md) uses the same selections and receipts.

A token is bound to the person who minted it and one namespace, with scopes `read`, `publish`, and `comment`. The
Tokens page shows it once, with the commands to give an agent; for Claude Code:

```sh
claude mcp add --transport http louvre https://louvre.example.com/mcp --header "Authorization: Bearer lvt_..."
```

The server speaks MCP's streamable HTTP at `/mcp`, one JSON-RPC message a request, answered as JSON. Its tools are
canopy's artifacts contract's eight, so canopy's `canopy-artifacts` skill works against it unchanged, and
`style_get`, Louvre's house style for HTML an agent wants to look like Louvre's own pages, with a starter page for a
report, a decision, or a plan; `style_chart`, which draws a chart in it from data; and `style_check`, which checks a
page against the style's guide before it is published; and `files_publish`, which publishes a page with its images
and data beside it. The style is also resources, its stylesheet, its guide, and
each starter page (`louvre://style/louvre-1/...`, which Claude Code attaches with `@`), and a prompt, `style`, that
asks for a page of a kind in it (`/mcp__louvre__style` in Claude Code).

Give the agent the [louvre-artifacts](../skills/README.md) skill too: it says when to publish a page, in what form,
and how to build one in the house style. Where the agent runs a command as a session starts, have it run
`louvre pending --hook plain` with `LOUVRE_URL` and `LOUVRE_TOKEN` set to the deployment and its token: it prints what
people said that waits for an agent, and nothing when nothing waits.

## Locally, for development

```sh
docker run -d --name louvre-db -e POSTGRES_PASSWORD=louvre -p 5432:5432 postgres:17
export DATABASE_URL=postgresql://postgres:louvre@127.0.0.1:5432/postgres
make ui-build
LOUVRE_DEMO=1 LOUVRE_DEV_SIGN_IN=1 uv run louvre serve
```

The tests that need Postgres read `LOUVRE_TEST_DATABASE_URL` (a database they may create others beside, as the one
above), and are skipped without it, except in CI.
