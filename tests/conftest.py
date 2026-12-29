"""Shared fixtures, for every test module.

The store's tests run against a real Postgres, named by `LOUVRE_TEST_DATABASE_URL` (a database the tests may create
others beside, such as `postgresql://louvre@127.0.0.1:5432/postgres`). Each pytest worker gets a database of its own,
migrated once, and every test starts from empty tables. Without the variable, those tests are skipped, except in CI,
where they fail: CI must never pass by skipping them.
"""

import dataclasses
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Final

import psycopg
import pytest
import uvicorn
from click.testing import CliRunner
from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import Browser, Page, sync_playwright
from psycopg import conninfo, sql

from louvre.core import accounts, db
from louvre.core.accounts import Account, upsert_account
from louvre.core.store import Store
from louvre.personal.home import Home
from louvre.web import serving
from louvre.web.app import create
from louvre.web.settings import Settings
from louvre.web.site import Site

#: The variable that names the Postgres the tests use.
TEST_DATABASE: Final = "LOUVRE_TEST_DATABASE_URL"
#: Where Louvre's pages are, in the tests' stores and apps.
BASE_URL: Final = "https://louvre.test"
#: How long the live app may take to start or stop, in seconds.
LIVE_DEADLINE: Final = 15.0
#: The header every write to the web app carries.
WRITES: Final = {"X-Louvre": "1"}
#: What an organization's owner might say on its deployment's pages (louvre.web.site), as the screens show it.
OWNED: Final = Site(
    name="Acme Louvre",
    banner=(
        "Acme's Louvre, for work inside Acme. Read the [publishing policy](https://wiki.acme.test/louvre) before you"
        " post customer data."
    ),
    footer=(
        "Run by Platform Engineering. Help: **#louvre** on Slack, or [louvre@acme.test](mailto:louvre@acme.test).\n"
        "[Acceptable use](https://wiki.acme.test/aup) · [Privacy](https://wiki.acme.test/privacy)"
    ),
    sign_in="Sign in with the GitHub account in Acme's organization. Not on the list? Ask in **#louvre**.",
    tokens=(
        "Name a token's namespace for your team and its tool, such as `payments/canopy`. See"
        " [Agents at Acme](https://wiki.acme.test/agents)."
    ),
)
#: Every table the store writes, emptied before each test.
TABLES: Final = (
    "feed_positions",
    "holds",
    "page_errors",
    "patches",
    "presence",
    "reads",
    "files",
    "board_records",
    "blobs",
    "decision_events",
    "answers",
    "decisions",
    "changes",
    "comments",
    "threads",
    "versions",
    "artifacts",
    "authors",
    "tokens",
    "pairings",
    "sessions",
    "accounts",
)


@pytest.fixture
def runner() -> CliRunner:
    """A runner for louvre's commands, in this process, with stdout and stderr kept apart."""
    return CliRunner()


@pytest.fixture
def personal_home(tmp_path: Path) -> Home:
    """A personal instance's directory, not yet made, under the test's own."""
    return Home(tmp_path / "louvre")


@pytest.fixture(scope="session")
def database_url(request: pytest.FixtureRequest) -> Iterator[str]:
    """A migrated database of this worker's own, made fresh for the session and dropped after it."""
    admin = os.environ.get(TEST_DATABASE)
    if not admin:
        if os.environ.get("CI"):
            pytest.fail(f"{TEST_DATABASE} is not set in CI: the store's tests would not run")
        pytest.skip(f"set {TEST_DATABASE} to run the tests that need Postgres")
    worker = getattr(request.config, "workerinput", {}).get("workerid", "main")
    name = f"louvre_test_{worker}"
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    url = conninfo.make_conninfo(admin, dbname=name)
    with db.connect(url) as conn:
        db.migrate(conn)
    yield url
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def conn(database_url: str) -> Iterator[db.Connection]:
    """A connection to the test database, its tables emptied first."""
    with db.connect(database_url) as connection:
        empty(connection)
        yield connection


def empty(connection: db.Connection) -> None:
    """Empty every table the store writes."""
    connection.execute(
        sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(sql.SQL(", ").join(sql.Identifier(t) for t in TABLES)),
    )


def person(conn: db.Connection, login: str, name: str | None = None) -> Account:
    """Record a person who signed in with the dev sign-in, as `dev:LOGIN`.

    Returns:
        Their account.
    """
    return upsert_account(conn, Account(f"dev:{login}", login, name or login.title()))


#: Makes a store as an agent with a token of `scopes` in `namespace`, minted by Sam.
type MakeAgent = Callable[..., Store]


@pytest.fixture
def agent(conn: db.Connection) -> MakeAgent:
    """Make a store as an agent of Sam's, called `name`, with a token of `scopes` in `namespace`."""

    def make(
        namespace: str = "canopy/sam",
        scopes: tuple[str, ...] = ("read", "publish", "comment"),
        name: str = "canopy worker",
    ) -> Store:
        sam = person(conn, "sam", "Sam Okafor")
        _, secret = accounts.mint(conn, sam, name, namespace, set(scopes))
        scope = accounts.token_scope(conn, secret)
        assert scope is not None
        return Store(conn, scope, base_url=BASE_URL)

    return make


#: Makes a client of the web app, configured by `Settings` with the fields given changed.
type MakeWeb = Callable[..., TestClient]


@pytest.fixture
def web(database_url: str, conn: db.Connection) -> Iterator[MakeWeb]:
    """Make clients of the web app on the test database, with sign-in by name on, and the demo off unless asked."""
    with ExitStack() as stack:

        def make(**changes: object) -> TestClient:
            settings = dataclasses.replace(web_settings(database_url), **changes)  # type: ignore[arg-type]
            return stack.enter_context(TestClient(create(settings), base_url=BASE_URL))

        yield make


def web_settings(database_url: str | None) -> Settings:
    """Configure the web app for a test: on `database_url`, with GitHub and sign-in by name on, and the demo off.

    Returns:
        The settings.
    """
    return Settings(
        database_url=database_url,
        base_url=BASE_URL,
        github_client_id="client-id",
        github_client_secret="client-secret",  # noqa: S106  (a test's)
        allowed_logins=frozenset({"ana"}),
        dev_sign_in=True,
        demo=False,
        secure_cookies=False,
        # No street tiles: a test reaches no other site, and a map's streets are drawn empty.
        streets="",
    )


@contextmanager
def lock_held(database_url: str, key: int) -> Iterator[None]:
    """Hold the advisory lock `key` from a connection of another process's, as a slow writer elsewhere would."""
    with db.connect(database_url) as other, other.transaction():
        other.execute("SELECT pg_advisory_xact_lock(%s)", (key,))
        yield


def sign_in(client: TestClient, login: str, name: str | None = None) -> None:
    """Sign in as `login` by name, as the web UI does."""
    response = client.post("/auth/dev", json={"login": login, "name": name}, headers=WRITES)
    assert response.status_code == 204, response.text


def scrolled(page: Page) -> None:
    """Wait until the page has come to rest where it is scrolling to, and been painted there.

    The browser gives a press that comes sooner, as no person's does, to the page and not to the frame under it.
    """
    page.evaluate(
        """() => new Promise((done) => {
            let [at, still] = [scrollY, 0]
            const look = () => {
                still = scrollY === at ? still + 1 : 0
                at = scrollY
                if (still > 2) done()
                else requestAnimationFrame(look)
            }
            requestAnimationFrame(look)
        })""",
    )


@pytest.fixture(scope="module")
def live_app(database_url: str) -> Iterator[str]:
    """The web app on an emptied test database, with the demo and sign-in by name, served on a free port."""
    with db.connect(database_url) as connection:
        empty(connection)
    with served(dataclasses.replace(web_settings(database_url), demo=True, base_url="")) as url:
        yield url


@pytest.fixture(scope="module")
def owned_app(live_app: str, database_url: str) -> Iterator[str]:
    """The live app's deployment as an organization's, its owner's words on its pages, on the same database."""
    del live_app  # Started first, so the database is emptied and the demo seeded before this app opens it.
    settings = dataclasses.replace(web_settings(database_url), demo=True, base_url="", site=OWNED)
    with served(settings) as url:
        yield url


@contextmanager
def served(settings: Settings) -> Iterator[str]:
    """Serve the web app, configured by `settings`, on a free port, for as long as the block lasts.

    Yields:
        Its URL.
    """
    with running(create(settings)) as url:
        yield url


@contextmanager
def running(app: FastAPI) -> Iterator[str]:
    """Serve `app`, the web app, on a free port, for as long as the block lasts.

    Yields:
        Its URL.
    """
    server = serving.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + LIVE_DEADLINE
    while not server.started:
        assert time.monotonic() < deadline, "the web app did not start"
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(LIVE_DEADLINE)


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    """Chromium, driven by Playwright."""
    with sync_playwright() as playwright:
        # A Chromium of the machine's, where Playwright's own download is not to be had.
        executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None
        launched = playwright.chromium.launch(executable_path=executable)
        yield launched
        launched.close()
