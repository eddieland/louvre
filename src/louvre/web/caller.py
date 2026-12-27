"""Who a request is from, and the store it reaches: the dependencies every route of the API and the content shares.

A signed-in person is named by the session cookie and reads every namespace; on a personal instance every request to
this machine's own address is its owner's, and on another address it names (`listen`) only a browser it paired.
Without either, a request reads the demo's
namespace when the demo is on, and nothing otherwise. The database is opened once a request, and migrated, with the
demo seeded, the first time this process opens it.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Final

from fastapi import Depends, HTTPException, Request

from louvre.core import accounts, db, demo
from louvre.core.accounts import Account
from louvre.core.patches import MOST_FINDING
from louvre.core.store import Store
from louvre.core.wake import Wake
from louvre.web.settings import Settings

#: The cookie a session's secret is kept in.
SESSION_COOKIE: Final = "louvre_session"
#: The names this machine's own address goes by: a personal instance's owner's, with no sign-in.
LOCAL_HOSTS: Final = frozenset({"127.0.0.1", "localhost", "::1"})
#: What a request that needs the database is told when none is named.
NOT_CONFIGURED: Final = "No database is configured: set DATABASE_URL (docs/DEPLOY.md)."


class Database:
    """The app's database: where it is, whether this process has migrated it yet, and what its writes wake."""

    def __init__(self, settings: Settings) -> None:
        """Serve the database `settings` names, with the demo when they turn it on."""
        self.settings = settings
        #: What each write through this app tells, for the requests waiting for one.
        self.wake = Wake()
        #: Held by each answer to an agent that finds the places of a person's edits, so that few do at a time.
        self.finding = threading.BoundedSemaphore(MOST_FINDING)
        # How many open pages wait to hear of one now, counted in the event loop alone.
        self._pages = 0
        #: Shared by this deployment's workers, loaded once along with the migrations.
        self.tag_key: bytes | None = None
        self._ready = False
        self._lock = threading.Lock()

    @property
    def configured(self) -> bool:
        """Whether a database is named at all."""
        return self.settings.database_url is not None

    @contextmanager
    def opened(self) -> Iterator[db.Connection]:
        """Open a connection, migrating the database first if this process has not.

        Yields:
            The connection, closed when the block ends.

        Raises:
            HTTPException: 503, `not_configured`, when no database is named.
        """
        url = self.settings.database_url
        if url is None:
            raise HTTPException(status_code=503, detail={"code": "not_configured", "message": NOT_CONFIGURED})
        with db.connect(url) as conn:
            self._prepare(conn)
            yield conn

    @contextmanager
    def page_waiting(self) -> Iterator[bool]:
        """Count an open page that would wait to hear of a write (louvre.web.api.watch), while the block lasts.

        Yields:
            Whether it may: false once as many wait as the settings allow.
        """
        held = self._pages < self.settings.watches
        self._pages += held
        try:
            yield held
        finally:
            self._pages -= held

    def _prepare(self, conn: db.Connection) -> None:
        with self._lock:
            if self._ready:
                return
            db.migrate(conn)
            key = conn.execute("SELECT secret FROM content_tags").fetchone()
            assert key is not None  # noqa: S101  (the migration inserts the one key)
            self.tag_key = bytes(key["secret"])
            if self.settings.demo:
                demo.seed(conn, base_url=self.settings.base_url)
            if self.settings.owner is not None:
                accounts.upsert_account(conn, self.settings.owner)
            self._ready = True


def database(request: Request) -> Database:
    """Find the app's database.

    Returns:
        It.
    """
    found = request.app.state.database
    assert isinstance(found, Database)  # noqa: S101  (create() sets it)
    return found


def connection(found: Annotated[Database, Depends(database)]) -> Iterator[db.Connection]:
    """Open the request's connection.

    Yields:
        The connection.
    """
    with found.opened() as conn:
        yield conn


#: The request's connection, as a route takes it.
type Conn = Annotated[db.Connection, Depends(connection)]


def at_home(request: Request, settings: Settings) -> bool:
    """Say whether a request came to this machine's own address, where a personal instance is its owner's.

    By its Host, and when the instance answers at other addresses too, by the address it came to: a request to the
    tailnet's address that names 127.0.0.1 as its Host is no more its owner's for that.

    Returns:
        True for a request to 127.0.0.1, `::1`, or localhost, by name and by address.
    """
    if request.url.hostname not in LOCAL_HOSTS:
        return False
    server = request.scope.get("server")
    return not settings.listen or (isinstance(server, tuple) and bool(server) and server[0] in LOCAL_HOSTS)


def viewer(request: Request, conn: Conn, found: Annotated[Database, Depends(database)]) -> Account | None:
    """Find who is signed in: a personal instance's owner, at home or in a browser paired, or whom the cookie names.

    Returns:
        Their account, or None for nobody.
    """
    owner = found.settings.owner
    if owner is not None and at_home(request, found.settings):
        return owner
    secret = request.cookies.get(SESSION_COOKIE)
    account = None if not secret else accounts.session_account(conn, secret)
    # On a personal instance only its owner is ever signed in: a session of anyone else's is none.
    return account if owner is None or account == owner else None


#: Who is signed in, if anyone.
type Viewer = Annotated[Account | None, Depends(viewer)]


def signed_in(account: Viewer) -> Account:
    """Require a signed-in person.

    Returns:
        Their account.

    Raises:
        HTTPException: 401, `unauthenticated`, for nobody.
    """
    if account is None:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "Sign in first."})
    return account


#: The signed-in person, required.
type Person = Annotated[Account, Depends(signed_in)]


def reader(request: Request, conn: Conn, account: Viewer, found: Annotated[Database, Depends(database)]) -> Store:
    """Make the store the request reaches: as its person, or as an anonymous reader of the demo.

    Returns:
        The store.

    Raises:
        HTTPException: 401, `unauthenticated`, for nobody when the demo is off.
    """
    settings = found.settings
    base_url = settings.base_url or str(request.base_url).rstrip("/")
    if account is not None:
        return Store(conn, accounts.person_scope(account), base_url=base_url, wake=found.wake)
    if settings.demo:
        return Store(conn, accounts.reader_scope({demo.NAMESPACE}), base_url=base_url, wake=found.wake)
    raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "Sign in to read artifacts."})


#: The request's store.
type Reader = Annotated[Store, Depends(reader)]
