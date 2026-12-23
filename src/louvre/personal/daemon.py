"""The daemon: a personal instance's Postgres and web app, run in the foreground for a service manager to keep.

It reads what `louvre up` wrote, starts the instance's Postgres unless it is configured with another, and serves the
web app on 127.0.0.1 as its owner's own, with no sign-in, and on each other address the owner named (`--listen`), where
a browser is the owner's once paired and an agent by its token (louvre.web.caller); on no address it was not given.
It stops Postgres when it is told to stop.
"""

import logging
import os
import signal
import socket
import sys
from types import FrameType

import uvicorn

from louvre.personal import postgres
from louvre.personal.home import Config, Home, PersonalError
from louvre.web import serving
from louvre.web.app import create
from louvre.web.settings import Settings

log = logging.getLogger(__name__)


def run(home: Home) -> None:
    """Run the instance at `home` until this process is told to stop.

    Raises:
        PersonalError: `louvre up` has not run here.
    """
    config = home.load()
    if config is None:
        raise PersonalError(f"no personal instance is set up in {home.root}: run `louvre up`")
    home.prepare()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # The MCP SDK says several lines a request; as with the web server's, only what goes wrong is kept.
    logging.getLogger("mcp").setLevel(logging.WARNING)
    # uvicorn stops on a signal, then raises it again for whoever started it: as an exit, so the block below ends
    # and Postgres is stopped, where the default would end the process at once.
    signal.signal(signal.SIGTERM, _exit)
    database = None if config.database_url else postgres.server(home)
    try:
        if database is not None:
            postgres.ensure(home)
            database.start()
            log.info("Postgres %s is up, on its socket in %s", postgres.VERSION, home.run)
        home.pid_file.write_text(f"{os.getpid()}\n", encoding="utf-8")
        url = config.database_url or (database.url if database is not None else "")
        # No line a request: the log is for what goes wrong, and nothing rotates it.
        server = serving.Server(uvicorn.Config(create(settings(config, url)), port=config.port, access_log=False))
        server.run(sockets=[_bound("127.0.0.1", config.port), *_away(config)])
    finally:
        home.pid_file.unlink(missing_ok=True)
        if database is not None:
            database.stop()


def settings(config: Config, database_url: str) -> Settings:
    """Configure the web app as a personal instance: on `database_url`, at its own address, its owner's alone.

    Whatever else the environment sets, such as the street tiles or the pages' words, is kept (docs/DEPLOY.md).

    Returns:
        The settings.
    """
    return Settings.from_environ(
        {
            **os.environ,
            "DATABASE_URL": database_url,
            # Away from its machine too, a link it gives is at the address a request came to, which it checks.
            "LOUVRE_BASE_URL": "" if config.listen else config.url,
            "LOUVRE_LISTEN": ",".join(config.listen),
            "LOUVRE_OWNER": config.login,
            "LOUVRE_OWNER_NAME": config.name,
            "LOUVRE_DEMO": "1" if config.demo else "",
        },
    )


def _away(config: Config) -> list[socket.socket]:
    """Listen on each other address `--listen` named that is up now.

    One that is not, such as a tailnet's while the machine starts, is skipped and said in the log, so this machine's
    own address still answers; `louvre up` starts the daemon again once it is up.

    Returns:
        The sockets.
    """
    bound: list[socket.socket] = []
    for address in config.listen:
        try:
            bound.append(_bound(address, config.port))
        except PersonalError as e:
            log.warning("%s: serving on 127.0.0.1, and the other addresses that are up", e)
    return bound


def _bound(address: str, port: int) -> socket.socket:
    """Listen on one address, as uvicorn would have.

    Returns:
        The socket.

    Raises:
        PersonalError: The address is not this machine's, or the port is taken there.
    """
    try:
        return socket.create_server(
            (address, port),
            family=socket.AF_INET6 if ":" in address else socket.AF_INET,
            reuse_port=False,
        )
    except OSError as e:
        raise PersonalError(f"louvre cannot listen on {address}:{port}: {e.strerror or e}") from None


def _exit(_signal: int, _frame: FrameType | None) -> None:
    sys.exit(0)
