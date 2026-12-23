"""Serving the web app with uvicorn, as `louvre serve` and a personal instance's daemon do."""

import socket
import sys
from contextlib import suppress
from typing import override

import uvicorn
from fastapi import FastAPI
from uvicorn.config import STARTUP_FAILURE

from louvre.web.caller import Database


class Server(uvicorn.Server):
    """uvicorn's server, which ends the waits the web app holds as it stops, rather than stop only once they end."""

    @override
    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        app = self.config.app
        assert isinstance(app, FastAPI)  # noqa: S101  (louvre.web.app.create makes it)
        database = app.state.database
        assert isinstance(database, Database)  # noqa: S101  (create() sets it)
        database.wake.close()
        await super().shutdown(sockets)


def run(app: FastAPI, *, host: str, port: int) -> None:
    """Serve `app` until this process is told to stop, and exit with an error if it could not start."""
    server = Server(uvicorn.Config(app, host=host, port=port))
    # As uvicorn's own `run`: an interrupt is raised again once it has stopped the server.
    with suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        sys.exit(STARTUP_FAILURE)
