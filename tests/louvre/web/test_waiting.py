"""An agent's wait and an open page's watch, over HTTP: a write ends each at once, and nothing is held meanwhile."""

import dataclasses
import itertools
import json
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from typing import Any, Final
from unittest import mock

import httpx2
import psycopg
import pytest
from fastapi import FastAPI
from pydantic import TypeAdapter

from louvre.core import accounts, archive, edit_sources, page_errors, patches, receipts, wait
from louvre.core.boards import Boards, Framed
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.edit_sources import Found
from louvre.core.edits import Op, Ops
from louvre.core.page_source import Budget
from louvre.core.pending import pending
from louvre.core.presence import WAIT_GRACE, Presence, noted
from louvre.core.store import Store
from louvre.web import api
from louvre.web.app import create
from tests.conftest import WRITES, MakeAgent, MakeWeb, person, running, sign_in, web_settings

#: How long anything here may take to happen, in seconds: far less than a wait lasts, or looks again by itself.
DEADLINE: Final = 5.0
#: How long the waits last, in seconds.
LASTING: Final = 60
#: A person's change to the page waited on, as the web reads it.
HIDES: Final = TypeAdapter[Sequence[Op]](Ops).validate_python(
    [
        {
            "op": "hide",
            "target": {
                "tag": "h1",
                "index": 0,
                "id": "",
                "classes": [],
                "label": None,
                "quote": {"exact": "R", "prefix": "", "suffix": ""},
            },
        },
    ],
)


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


def feedback_wait(
    client: httpx2.Client,
    secret: str,
    artifact: str,
    timeout: float = LASTING,
) -> dict[str, object]:
    """Wait for feedback on `artifact`, as an agent does, its runtime giving up on the call after `timeout`.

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
        timeout=timeout,
    ).json()
    return json.loads(said["result"]["content"][0]["text"])


def listed(found: object) -> list[dict[str, Any]]:
    """What an answer lists.

    Returns:
        It.
    """
    assert isinstance(found, list)
    return found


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


def test_edits_sent_from_the_page_end_the_wait_at_once_and_come_with_it(
    app: FastAPI,
    secret: str,
    artifact: str,
) -> None:
    quote = {"exact": "R", "prefix": "", "suffix": ""}
    target = {"tag": "h1", "index": 0, "id": "", "classes": [], "label": None, "quote": quote}
    given = {"version": 1, "note": "Not needed.", "ops": [{"op": "hide", "target": target}]}
    with looking_again_after(timedelta(seconds=LASTING)), running(app) as url, httpx2.Client(base_url=url) as ana:
        ana.post("/auth/dev", json={"login": "ana"}, headers=WRITES)
        with waiting(app, url, secret, artifact) as answer:
            assert ana.post(f"/api/artifacts/{artifact}/edits", json=given, headers=WRITES).status_code == 201
            found = answer.result(DEADLINE)

    # The patch and its comment commit as one, so the look the write brings on finds both.
    comments, edits = found["comments"], found["edits"]
    assert isinstance(comments, list)
    assert isinstance(edits, list)
    assert [e["thread_id"] for e in edits] == [c["thread_id"] for c in comments]
    assert [e["note"] for e in edits] == ["Not needed."]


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
            feedback_wait(client, secret, artifact, timeout=0.5)
        until(lambda: listening(app) == 0, "the wait goes on with nobody to hear it")
        thread = str(ana.comment(artifact, None, "Ship it?")["thread_id"])

    assert receipts.of(ana, artifact)[thread]["seen_at"] is None


@contextmanager
def finding_places() -> Iterator[tuple[threading.Event, threading.Event]]:
    """Have a look that finds a patch's places take as long as the test needs.

    Yields:
        What is set once a look has come to it, and what lets it go on.
    """
    begun, go_on = threading.Event(), threading.Event()

    def slowly(content_type: str, content: str, ops: Sequence[Op], budget: Budget | None = None) -> Found:
        begun.set()
        assert go_on.wait(DEADLINE)
        return edit_sources.found(content_type, content, ops, budget)

    with mock.patch.object(patches, "found", autospec=True, side_effect=slowly):
        try:
            yield begun, go_on
        finally:
            go_on.set()


def test_an_agent_whose_client_leaves_its_wait_is_no_longer_shown_waiting(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Presence(Store(conn, accounts.person_scope(person(conn, "ana"))))

    with running(app) as url, httpx2.Client(base_url=url) as client:
        with pytest.raises(httpx2.ReadTimeout):
            feedback_wait(client, secret, artifact, timeout=0.5)

        until(lambda: ana.present(artifact) == [], "an agent that has gone is still shown waiting")


def test_an_agent_whose_client_cuts_its_wait_and_waits_again_is_shown_waiting_still(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Presence(Store(conn, accounts.person_scope(person(conn, "ana"))))
    left, waits_again = threading.Event(), threading.Event()
    leave = wait.Wait.leave

    def leaving(waiting: wait.Wait, store: Store, *, lasting: timedelta) -> None:
        assert waits_again.wait(DEADLINE), "the agent never waited again"
        leave(waiting, store, lasting=lasting)
        left.set()

    with (
        mock.patch.object(wait.Wait, "leave", autospec=True, side_effect=leaving),
        running(app) as url,
        httpx2.Client(base_url=url) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        with pytest.raises(httpx2.ReadTimeout):
            feedback_wait(client, secret, artifact, timeout=0.5)
        [first] = ana.present(artifact)
        again = pool.submit(feedback_wait, client, secret, artifact, timeout=4)
        until(lambda: ana.present(artifact)[0]["expires_at"] != first["expires_at"], "the agent never waited again")
        waits_again.set()

        assert left.wait(DEADLINE), "the wait that was left was never cleared up"
        assert [p["activity"] for p in ana.present(artifact)] == ["waiting"]
        with suppress(httpx2.ReadTimeout):
            again.result()


def test_a_call_while_an_agent_waits_does_not_keep_it_waiting_once_its_client_has_gone(
    app: FastAPI,
    agent: MakeAgent,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Presence(Store(conn, accounts.person_scope(person(conn, "ana"))))

    with running(app) as url, httpx2.Client(base_url=url) as client, ThreadPoolExecutor(1) as pool:
        waits = pool.submit(feedback_wait, client, secret, artifact, timeout=1.5)
        until(lambda: ana.present(artifact) != [], "the agent never waited")
        reading = agent()
        reading.read(artifact)
        noted(reading)
        with pytest.raises(httpx2.ReadTimeout):
            waits.result()

        until(lambda: ana.present(artifact) == [], "an agent that has gone is still shown waiting")


def test_of_two_sessions_waiting_the_one_that_stays_is_shown_waiting(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Presence(Store(conn, accounts.person_scope(person(conn, "ana"))))
    left = threading.Event()
    leave = wait.Wait.leave

    def leaving(waiting: wait.Wait, store: Store, *, lasting: timedelta) -> None:
        leave(waiting, store, lasting=lasting)
        left.set()

    with (
        mock.patch.object(wait.Wait, "leave", autospec=True, side_effect=leaving),
        running(app) as url,
        waiting(app, url, secret, artifact),
        httpx2.Client(base_url=url) as client,
    ):
        with pytest.raises(httpx2.ReadTimeout):
            feedback_wait(client, secret, artifact, timeout=0.5)

        assert left.wait(DEADLINE), "the wait that was left was never cleared up"
        until(lambda: ana.present(artifact) != [], "the agent that waits still is not shown")
        # Which ends the wait, and with it the test.
        Store(conn, accounts.person_scope(person(conn, "ana"))).comment(artifact, None, "Ship it?")


def test_a_wait_the_database_is_too_busy_for_stops_showing_the_agent_waiting(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Presence(Store(conn, accounts.person_scope(person(conn, "ana"))))
    look = wait.Wait.look
    looks = itertools.count()

    def busy(waiting: wait.Wait, store: Store, *, last: bool = False) -> dict[str, object] | None:
        if next(looks):
            raise psycopg.errors.LockNotAvailable
        return look(waiting, store, last=last)

    with (
        mock.patch.object(wait.Wait, "look", autospec=True, side_effect=busy),
        running(app) as url,
        httpx2.Client(base_url=url) as client,
        # An error of the protocol's, not a result.
        pytest.raises(KeyError, match="result"),
    ):
        feedback_wait(client, secret, artifact, timeout=DEADLINE)

    assert ana.present(artifact) == []


def test_an_agent_whose_client_cuts_calls_at_a_minute_has_a_few_seconds_to_wait_again(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Presence(Store(conn, accounts.person_scope(person(conn, "ana"))))

    def left() -> bool:
        """Whether the agent is shown waiting for `WAIT_GRACE` more, and not until its wait would have ended."""
        [shown] = ana.present(artifact)
        ends = datetime.fromisoformat(str(shown["expires_at"])) - datetime.now(UTC)
        return timedelta(0) < ends <= WAIT_GRACE

    with (
        mock.patch.object(wait, "CUT_AT", timedelta(seconds=0.5)),
        running(app) as url,
        httpx2.Client(base_url=url) as client,
    ):
        with pytest.raises(httpx2.ReadTimeout):
            feedback_wait(client, secret, artifact, timeout=0.5)

        until(left, "an agent likely to wait again is not shown waiting for a few seconds")


def test_edits_whose_agent_leaves_as_their_places_are_found_are_still_to_read(
    app: FastAPI,
    agent: MakeAgent,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Store(conn, accounts.person_scope(person(conn, "ana")))
    thread = patches.send(ana, artifact, 1, "Not needed.", HIDES)
    page_errors.record(ana, artifact, 1, page_errors.Kind.ERROR, "draw is not defined")

    with finding_places() as (begun, go_on), running(app) as url:
        with httpx2.Client(base_url=url) as client, pytest.raises(httpx2.ReadTimeout):
            feedback_wait(client, secret, artifact, timeout=0.5)
        assert begun.is_set()
        until(
            lambda: all(x.gone for x in app.state.database.wake._listeners),  # noqa: SLF001  (as `listening`)
            "the server has not heard its client leave",
        )
        go_on.set()
        until(lambda: listening(app) == 0, "the wait goes on with nobody to hear it")

    assert receipts.of(ana, artifact)[thread]["seen_at"] is None
    assert page_errors.of(ana, artifact)["errors"][0]["told_at"] is None  # type: ignore[not-subscriptable]
    unread = pending(agent())
    assert [e["thread_id"] for e in listed(unread["edits"])] == [thread]


def test_what_a_person_says_as_a_wait_s_answer_is_made_is_still_to_read(
    app: FastAPI,
    agent: MakeAgent,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Store(conn, accounts.person_scope(person(conn, "ana")))
    asked = Decisions(agent()).ask(artifact, "Ship it?", [Option("Ship"), Option("Wait")])["decision_id"]
    thread = patches.send(ana, artifact, 1, "Not needed.", HIDES)
    Decisions(ana).answer(str(asked), ["o1"])

    with (
        finding_places() as (begun, go_on),
        running(app) as url,
        httpx2.Client(base_url=url) as client,
        ThreadPoolExecutor(1) as pool,
    ):
        answer = pool.submit(feedback_wait, client, secret, artifact)
        assert begun.wait(DEADLINE)
        ana.reply(thread, "Nor the next.")
        Decisions(ana).answer(str(asked), ["o2"])
        go_on.set()
        given = answer.result(DEADLINE)

    assert (len(listed(given["comments"])), len(listed(given["edits"]))) == (1, 1)
    unread = pending(agent())
    # With what it answers to, as no agent has written since.
    [[*_, newest]] = [[c["body"] for c in t["comments"]] for t in listed(unread["threads"])]
    assert newest == "Nor the next."
    assert [[a["choices"] for a in d["answers"]] for d in listed(unread["decisions"])] == [[["Wait"]]]


def test_only_so_many_answers_find_places_at_a_time(
    app: FastAPI,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    patches.send(Store(conn, accounts.person_scope(person(conn, "ana"))), artifact, 1, "Not needed.", HIDES)

    with running(app) as url, httpx2.Client(base_url=url) as client:
        for _ in range(patches.MOST_FINDING):
            assert app.state.database.finding.acquire(blocking=False)
        without = feedback_wait(client, secret, artifact)
        app.state.database.finding.release()
        given = feedback_wait(client, secret, artifact)

    assert [[op["source"] for op in e["ops"]] for e in listed(without["edits"])] == [[None]]
    assert [[op["source"]["text"] for op in e["ops"]] for e in listed(given["edits"])] == [["# R"]]


def test_a_wait_s_answer_leaves_nothing_it_holds_to_read(
    app: FastAPI,
    agent: MakeAgent,
    conn: Connection,
    secret: str,
    artifact: str,
) -> None:
    ana = Store(conn, accounts.person_scope(person(conn, "ana")))
    asked = Decisions(agent()).ask(artifact, "Ship it?", [Option("Ship"), Option("Wait")])["decision_id"]
    thread = str(ana.comment(artifact, None, "Ship it?")["thread_id"])
    ana.reply(thread, "Or wait?")
    Decisions(ana).answer(str(asked), ["o1"])

    with running(app) as url, httpx2.Client(base_url=url) as client:
        feedback_wait(client, secret, artifact)

    assert receipts.of(ana, artifact)[thread]["seen_at"] is not None
    unread = pending(agent())
    assert (unread["threads"], unread["decisions"]) == ([], [])


@contextmanager
def signed_in(url: str) -> Iterator[httpx2.Client]:
    """Sign in as Ana.

    Yields:
        Her browser.
    """
    with httpx2.Client(base_url=url, headers=WRITES, timeout=LASTING) as ana:
        assert ana.post("/auth/dev", json={"login": "ana"}).status_code == 204
        yield ana


@contextmanager
def watching(
    app: FastAPI,
    client: httpx2.Client,
    watched: str,
    what: str = "artifacts",
) -> Iterator[Future[httpx2.Response]]:
    """Have `client`'s page watch an artifact, or a board, from now, holding nothing, while the block runs.

    Yields:
        What the watch will answer.
    """
    since = client.get(f"/api/{what}/{watched}").json()["watch"]
    before = listening(app)
    with ThreadPoolExecutor(1) as pool:
        answer = pool.submit(client.get, f"/api/{what}/{watched}/watch", params={"since": since})
        until(lambda: listening(app) == before + 1, "nobody watches")
        yield answer


def test_a_new_version_ends_a_pages_watch_at_once(
    app: FastAPI,
    agent: MakeAgent,
    artifact: str,
) -> None:
    with running(app) as url, signed_in(url) as ana, watching(app, ana, artifact) as answer:
        sam = agent()
        published = Store(sam.connection, sam.scope, wake=app.state.database.wake)
        published.publish(title="R", content_type="text/markdown", content="# R2", artifact_id=artifact)
        found = answer.result(DEADLINE).json()
        latest = ana.get(f"/api/artifacts/{artifact}").json()

    assert (found["changed"], found["held"]) == (["artifact", "threads"], True)
    # The token to watch from next is the artifact's own, as it is now.
    assert found["token"] == latest["watch"]


def test_a_watch_answers_at_once_what_changed_before_it_and_with_nothing_at_its_time(
    app: FastAPI,
    artifact: str,
) -> None:
    with running(app) as url, signed_in(url) as ana:
        since = ana.get(f"/api/artifacts/{artifact}").json()["watch"]
        ana.post(f"/api/artifacts/{artifact}/threads", json={"body": "Ship it?"})
        changed = ana.get(f"/api/artifacts/{artifact}/watch", params={"since": since}).json()
        with mock.patch.object(api, "MOST_WATCH", 0):
            nothing = ana.get(f"/api/artifacts/{artifact}/watch", params={"since": changed["token"]}).json()

    assert changed["changed"] == ["threads"]
    assert nothing == {"token": changed["token"], "changed": [], "held": True}


def test_a_watch_is_refused_as_the_artifact_is(web: MakeWeb, artifact: str) -> None:
    ana, nobody, reader = web(), web(), web(demo=True)
    sign_in(ana, "ana")

    for client, artifact_id, status in ((ana, "a_missing", 404), (nobody, artifact, 401), (reader, artifact, 403)):
        shown = client.get(f"/api/artifacts/{artifact_id}")
        watched = client.get(f"/api/artifacts/{artifact_id}/watch", params={"since": "x"})

        assert watched.status_code == status
        assert (watched.status_code, watched.json()) == (shown.status_code, shown.json())


def test_a_reader_signed_out_as_they_watch_hears_nothing_more(app: FastAPI, conn: Connection, artifact: str) -> None:
    with running(app) as url, signed_in(url) as ana, watching(app, ana, artifact) as answer:
        conn.execute("DELETE FROM sessions")
        app.state.database.wake.notify({artifact})

        assert answer.result(DEADLINE).status_code == 401


def test_a_page_past_the_cap_is_answered_at_once_and_one_that_closes_leaves_its_place(
    database_url: str,
    conn: Connection,
    artifact: str,
) -> None:
    del conn
    app = create(dataclasses.replace(web_settings(database_url), watches=1))

    def watch_now(client: httpx2.Client, timeout: float) -> dict[str, object]:
        since = client.get(f"/api/artifacts/{artifact}").json()["watch"]
        return client.get(f"/api/artifacts/{artifact}/watch", params={"since": since}, timeout=timeout).json()

    with running(app) as url, signed_in(url) as ana:
        with signed_in(url) as other, watching(app, other, artifact) as answer:
            assert watch_now(ana, DEADLINE)["held"] is False
            app.state.database.wake.notify(())
            assert not answer.done()
            ana.post(f"/api/artifacts/{artifact}/threads", json={"body": "Ship it?"})
            assert answer.result(DEADLINE).json()["held"] is True
        with pytest.raises(httpx2.ReadTimeout):
            watch_now(ana, 0.3)
        until(lambda: listening(app) == 0, "the watch goes on with nobody to hear it")
        with watching(app, ana, artifact) as answer:
            assert not answer.done()
            app.state.database.wake.close()
            assert answer.result(DEADLINE).json()["held"] is False


def test_a_server_that_lets_no_page_wait_gives_none_a_token(web: MakeWeb, artifact: str) -> None:
    ana = web(watches=0)
    sign_in(ana, "ana")

    assert ana.get(f"/api/artifacts/{artifact}").json()["watch"] is None


def test_a_board_s_watch_ends_with_a_version_or_a_thread_on_a_frame_and_as_it_is_published_again(
    app: FastAPI,
    agent: MakeAgent,
    artifact: str,
) -> None:
    sam = agent()
    acting = Store(sam.connection, sam.scope, wake=app.state.database.wake)
    other = str(acting.publish(title="Other", content_type="text/markdown", content="# O")["artifact_id"])
    boards = Boards(acting)
    board = str(boards.publish(title="Two ways", rows=[[Framed(artifact, "Phone, 390", 390, 844)]])["board_id"])

    def version() -> object:
        return acting.publish(title="R", content_type="text/markdown", content="# R2", artifact_id=artifact)

    def thread() -> object:
        return acting.comment(artifact, None, "Shorter?")

    def again() -> object:
        # Not a frame it had is on it any more.
        rows = [[Framed(other, "Phone, 390", 390, 844)]]
        return boards.publish(title="Two ways", rows=rows, board_id=board)

    with running(app) as url, signed_in(url) as ana:
        for happens in (version, thread, again):
            with watching(app, ana, board, "boards") as answer:
                happens()
                found = answer.result(DEADLINE).json()
                assert (found["changed"], found["held"]) == (["board"], True)
                assert found["token"] == ana.get(f"/api/boards/{board}").json()["watch"]

        with watching(app, ana, board, "boards") as answer:
            archive.Selection(board_ids=[board]).change(acting, archived=True)
            assert answer.result(DEADLINE).status_code == 404


def test_a_board_s_watch_is_refused_as_the_board_is_and_has_no_token_where_no_page_waits(
    web: MakeWeb,
    agent: MakeAgent,
    artifact: str,
) -> None:
    board = Boards(agent()).publish(title="One way", rows=[[Framed(artifact, "Phone, 390", 390, 844)]])["board_id"]
    ana, reader, still = web(), web(demo=True), web(watches=0)
    sign_in(ana, "ana")
    sign_in(still, "ana")

    assert still.get(f"/api/boards/{board}").json()["watch"] is None
    for client, board_id, status in ((ana, "b_missing", 404), (reader, board, 403)):
        shown = client.get(f"/api/boards/{board_id}")
        watched = client.get(f"/api/boards/{board_id}/watch", params={"since": "x"})

        assert watched.status_code == status
        assert (watched.status_code, watched.json()) == (shown.status_code, shown.json())
