"""An agent's wait over HTTP: a write ends it at once, and nothing is held, or read for nobody, while it waits."""

import json
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from typing import Final
from unittest import mock

import httpx2
import pytest
from fastapi import FastAPI

from louvre.core import accounts, receipts, wait
from louvre.core.db import Connection
from louvre.core.presence import Presence
from louvre.core.store import Store
from louvre.web.app import create
from tests.conftest import MakeAgent, person, running, web_settings

#: How long anything here may take to happen, in seconds: far less than a wait lasts, or looks again by itself.
DEADLINE: Final = 5.0
#: How long the waits last, in seconds.
LASTING: Final = 60


@pytest.fixture
def app(database_url: str, conn: Connection) -> FastAPI:
    """The web app, on the test's emptied database."""
    del conn
    return create(web_settings(database_url))


@pytest.fixture
def secret(conn: Connection) -> str:
    """A token of Sam's agent's."""
    _, secret = accounts.mint(conn, person(conn, "sam"), "canopy worker", "canopy/sam", {"read", "comment"})
    return secret


@pytest.fixture
def artifact(agent: MakeAgent) -> str:
    """The page waited on, published by Sam's agent."""
    return str(agent().publish(title="R", content_type="text/markdown", content="# R")["artifact_id"])


@contextmanager
def looking_again_after(pause: timedelta) -> Iterator[None]:
    """Have a wait look again by itself only after `pause`."""
    with mock.patch.object(wait, "POLL_EVERY", pause):
        yield


def until(holds: Callable[[], bool], what: str) -> None:
    """Wait until something holds, failing the test when it does not in time."""
    deadline = time.monotonic() + DEADLINE
    while not holds():
        assert time.monotonic() < deadline, what
        time.sleep(0.01)


def listening(app: FastAPI) -> int:
    """Count the requests waiting for a write.

    Returns:
        How many.
    """
    return len(app.state.database.wake._listeners)  # noqa: SLF001  (nothing but a test counts them)


def feedback_wait(client: httpx2.Client, secret: str, artifact: str) -> dict[str, object]:
    """Wait for feedback on `artifact`, as an agent does.

    Returns:
        What the tool answered.
    """
    said = client.post(
        "/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "feedback_wait", "arguments": {"artifact_id": artifact, "seconds": LASTING}},
        },
        headers={"Authorization": f"Bearer {secret}", "Accept": "application/json, text/event-stream"},
        timeout=LASTING,
    ).json()
    return json.loads(said["result"]["content"][0]["text"])


@contextmanager
def waiting(app: FastAPI, url: str, secret: str, artifact: str) -> Iterator[Future[dict[str, object]]]:
    """Have an agent wait on `artifact`, holding nothing, while the block runs.

    Yields:
        What the wait will answer.
    """
    with httpx2.Client(base_url=url) as client, ThreadPoolExecutor(1) as pool:
        answer = pool.submit(feedback_wait, client, secret, artifact)
        until(lambda: listening(app) == 1, "nobody waits")
        yield answer


def test_a_comment_on_the_web_ends_the_wait_at_once(app: FastAPI, secret: str, artifact: str) -> None:
    with looking_again_after(timedelta(seconds=LASTING)), running(app) as url, httpx2.Client(base_url=url) as ana:
        ana.post("/auth/dev", json={"login": "ana"}, headers={"X-Louvre": "1"})
        with waiting(app, url, secret, artifact) as answer:
            ana.post(f"/api/artifacts/{artifact}/threads", json={"body": "Ship it?"}, headers={"X-Louvre": "1"})
            found = answer.result(DEADLINE)

    comments = found["comments"]
    assert isinstance(comments, list)
    assert [c["body"] for c in comments] == ["Ship it?"]


def test_a_comment_through_another_instance_ends_it_at_its_next_look(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    with (
        looking_again_after(timedelta(milliseconds=50)),
        running(app) as url,
        waiting(app, url, secret, artifact) as answer,
    ):
        # A store of its own, which wakes nobody in the app's process.
        Store(conn, accounts.person_scope(person(conn, "ana"))).comment(artifact, None, "Ship it?")
        assert answer.result(DEADLINE)["timed_out"] is False


def test_a_wait_holds_no_connection(app: FastAPI, conn: Connection, secret: str, artifact: str) -> None:
    ana = Store(conn, accounts.person_scope(person(conn, "ana")))

    def others() -> int:
        row = conn.execute(
            "SELECT count(*) AS n FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()"
            " AND backend_type = 'client backend'",
        ).fetchone()
        assert row is not None
        return int(str(row["n"]))

    with (
        looking_again_after(timedelta(seconds=LASTING)),
        running(app) as url,
        waiting(app, url, secret, artifact) as answer,
    ):
        # It has looked, as its agent shows waiting: what it held to look, it lets go.
        until(lambda: bool(Presence(ana).present(artifact)), "the wait has not looked")
        until(lambda: others() == 0, "the wait holds a connection")
        assert not answer.done()
        app.state.database.wake.close()


def test_the_server_stops_without_waiting_its_waits_out(app: FastAPI, secret: str, artifact: str) -> None:
    with looking_again_after(timedelta(seconds=LASTING)), ThreadPoolExecutor(1) as pool, httpx2.Client() as client:
        with running(app) as url:
            client.base_url = url
            answer = pool.submit(feedback_wait, client, secret, artifact)
            until(lambda: listening(app) == 1, "nobody waits")
        assert answer.result(DEADLINE)["timed_out"] is True


def test_a_comment_after_the_agent_has_gone_is_not_read_for_it(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Store(conn, accounts.person_scope(person(conn, "ana")), wake=app.state.database.wake)
    with looking_again_after(timedelta(milliseconds=50)), running(app) as url:
        with httpx2.Client(base_url=url) as client, pytest.raises(httpx2.ReadTimeout):
            # The agent's runtime gives up on the call, and closes its connection.
            client.post(
                "/mcp",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "feedback_wait", "arguments": {"artifact_id": artifact, "seconds": LASTING}},
                },
                headers={"Authorization": f"Bearer {secret}", "Accept": "application/json, text/event-stream"},
                timeout=0.5,
            )
        until(lambda: listening(app) == 0, "the wait goes on with nobody to hear it")
        thread = str(ana.comment(artifact, None, "Ship it?")["thread_id"])

    assert receipts.of(ana, artifact)[thread]["seen_at"] is None
