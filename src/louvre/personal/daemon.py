"""The daemon: a personal instance's Postgres and web app, run in the foreground for a service manager to keep.

It reads what `louvre up` wrote, starts the instance's Postgres unless it is configured with another, and serves the
web app on 127.0.0.1 as its owner's own: no sign-in, and no answer to any other address (louvre.web.app). It stops
Postgres when it is told to stop.
"""

import logging
import os
import signal
import sys
from types import FrameType

import uvicorn

from louvre.personal import postgres
from louvre.personal.home import Config, Home, PersonalError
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
        uvicorn.run(create(settings(config, url)), host="127.0.0.1", port=config.port, access_log=False)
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
            "LOUVRE_BASE_URL": config.url,
            "LOUVRE_OWNER": config.login,
            "LOUVRE_OWNER_NAME": config.name,
            "LOUVRE_DEMO": "1" if config.demo else "",
        },
    )


def _exit(_signal: int, _frame: FrameType | None) -> None:
    sys.exit(0)
