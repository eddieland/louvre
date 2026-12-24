"""Receipts: a person's comment shows whether an agent saw it, worked on it, and is done with it."""

from typing import Final

import pytest
from canopy_artifacts.contract.text import Anchor

from louvre.core import accounts, receipts, watch
from louvre.core.db import Connection
from louvre.core.pending import pending
from louvre.core.presence import QUIET_AFTER, Activity, Presence
from louvre.core.store import Store, iso
from tests.conftest import BASE_URL, MakeAgent, person

#: A page with a passage to comment on.
PAGE: Final = "<h1>Checkout</h1><p>Batch the tax quote.</p>"
#: The passage.
PASSAGE: Final = Anchor.of("Batch the tax quote.")


def ana(conn: Connection) -> Store:
    """The store as Ana, signed in on the web.

    Returns:
        It.
    """
    return Store(conn, accounts.person_scope(person(conn, "ana", "Ana Lima")), base_url=BASE_URL)


@pytest.fixture
def sam(agent: MakeAgent) -> Store:
    """Sam's agent."""
    return agent()


@pytest.fixture
def artifact(sam: Store) -> str:
    """The page, published by Sam's agent."""
    return str(sam.publish(title="Checkout", content_type="text/html", content=PAGE)["artifact_id"])


def steps(conn: Connection, artifact: str, thread: str) -> tuple[bool, bool, bool] | None:
    """Which steps of a thread's receipt are reached, as Ana reads it.

    Returns:
        Seen, working, and done; None for a thread with no receipt.
    """
    receipt = receipts.of(ana(conn), artifact).get(thread)
    if receipt is None:
        return None
    return (receipt["seen_at"] is not None, receipt["working_at"] is not None, receipt["done_at"] is not None)


def test_a_comment_nobody_read_has_reached_no_step(conn: Connection, artifact: str) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])

    assert steps(conn, artifact, thread) == (False, False, False)


def test_an_agent_reading_the_thread_has_seen_it(conn: Connection, sam: Store, artifact: str) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])

    receipts.saw(sam, [thread])

    assert steps(conn, artifact, thread) == (True, False, False)
    # A person's reading is no agent's.
    other = str(ana(conn).comment(artifact, None, "And the rest?")["thread_id"])
    receipts.saw(ana(conn), [other])
    assert steps(conn, artifact, other) == (False, False, False)


def test_a_version_published_after_it_is_work_on_it(conn: Connection, sam: Store, artifact: str) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])

    sam.publish(title="Checkout", content_type="text/html", content=PAGE + "<p>Measured.</p>", artifact_id=artifact)

    # Working implies seen, though no read was noted.
    assert steps(conn, artifact, thread) == (True, True, False)


def test_an_agent_replying_now_is_working_on_it(conn: Connection, sam: Store, artifact: str) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])

    Presence(sam).say(artifact, Activity.REPLYING, thread_id=thread)

    assert steps(conn, artifact, thread) == (True, True, False)


def test_an_agent_that_read_it_and_says_it_is_revising_is_working_on_it(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])

    # Of a comment it has not read, it says nothing.
    Presence(sam).say(artifact, Activity.REVISING)
    assert steps(conn, artifact, thread) == (False, False, False)

    receipts.saw(sam, [thread])
    Presence(sam).say(artifact, Activity.REVISING)
    assert steps(conn, artifact, thread) == (True, True, False)

    # More is said, which it has not read; then it has, and says it is at that too.
    ana(conn).reply(thread, "Against what?")
    assert steps(conn, artifact, thread) == (False, False, False)
    receipts.saw(sam, [thread])
    assert steps(conn, artifact, thread) == (True, False, False)
    Presence(sam).say(artifact, Activity.REVISING)
    assert steps(conn, artifact, thread) == (True, True, False)

    # It left with nothing published: nobody is working on it.
    Presence(sam).say(artifact, None)
    assert steps(conn, artifact, thread) == (True, False, False)


def test_a_comment_only_another_agent_read_is_not_worked_on(
    conn: Connection,
    sam: Store,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])
    receipts.saw(sam, [thread])
    ana(conn).reply(thread, "No, delete it instead.")
    receipts.saw(agent(name="reviewer"), [thread])

    Presence(sam).say(artifact, Activity.REVISING)

    assert steps(conn, artifact, thread) == (True, False, False)


def test_work_said_again_for_a_later_comment_began_no_sooner_than_it_was_read(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    Presence(sam).say(artifact, Activity.REVISING)
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])
    receipts.saw(sam, [thread])
    seen = receipts.of(ana(conn), artifact)[thread]["seen_at"]

    Presence(sam).say(artifact, Activity.REVISING)

    receipt = receipts.of(ana(conn), artifact)[thread]
    assert (receipt["seen_at"], receipt["working_at"]) == (seen, seen)


def test_a_thread_an_agent_is_at_work_on_is_not_left_though_its_hold_ended(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])
    receipts.saw(sam, [thread])
    Presence(sam).say(artifact, Activity.REVISING)
    conn.execute("UPDATE holds SET until = now()")
    assert receipts.of(ana(conn), artifact)[thread]["left"] is None

    # Not heard from for a while, it may be gone, and the next agent to ask is given it.
    conn.execute("UPDATE presence SET seen_at = seen_at - %s", (QUIET_AFTER,))
    assert receipts.of(ana(conn), artifact)[thread]["left"] is not None


def test_an_agent_gone_quiet_is_not_working_on_it(conn: Connection, sam: Store, artifact: str) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])
    receipts.saw(sam, [thread])
    Presence(sam).say(artifact, Activity.REPLYING, thread_id=thread)
    assert steps(conn, artifact, thread) == (True, True, False)

    # Not heard from for a while, it may have died: a page watching hears that the receipt no longer says so.
    token = watch.token(ana(conn), artifact)
    conn.execute("UPDATE presence SET seen_at = seen_at - %s", (QUIET_AFTER,))

    assert steps(conn, artifact, thread) == (True, False, False)
    assert set(watch.changed(token, watch.token(ana(conn), artifact))) == {watch.Part.THREADS, watch.Part.PRESENCE}


def test_a_thread_read_and_left_says_who_read_it_last_and_what_came_since(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    def left(thread: str) -> object:
        return receipts.of(ana(conn), artifact)[thread]["left"]

    thread, unread = (str(ana(conn).comment(artifact, None, words)["thread_id"]) for words in ("Fast?", "Cheap?"))
    receipts.saw(sam, [thread])
    assert left(thread) is None

    # Its time over: a page watching hears of it.
    token = watch.token(ana(conn), artifact)
    conn.execute("UPDATE holds SET until = now()")
    given = conn.execute("SELECT given_at FROM holds").fetchone()
    assert given is not None
    read_at = iso(given["given_at"])
    assert left(thread) == {"name": "canopy worker", "read_at": read_at, "version": None}
    assert left(unread) is None
    assert watch.changed(token, watch.token(ana(conn), artifact)) == [watch.Part.THREADS]

    sam.publish(title="Checkout", content_type="text/html", content=PAGE + "<p>Measured.</p>", artifact_id=artifact)
    assert left(thread) == {"name": "canopy worker", "read_at": read_at, "version": 2}

    # Given to the next, it is no longer left, and a page watching hears of that too.
    token = watch.token(ana(conn), artifact)
    pending(sam)
    assert left(thread) is None
    assert watch.changed(token, watch.token(ana(conn), artifact)) == [watch.Part.THREADS]


@pytest.mark.parametrize("by", ["a person writing", "resolving"])
def test_a_thread_left_no_longer_waits_for_an_agent_once_more_is_said_or_it_is_resolved(
    conn: Connection,
    sam: Store,
    artifact: str,
    by: str,
) -> None:
    thread = str(ana(conn).comment(artifact, None, "Fast?")["thread_id"])
    receipts.saw(sam, [thread])
    conn.execute("UPDATE holds SET until = now()")

    if by == "resolving":
        ana(conn).resolve(thread, resolved=True)
    else:
        ana(conn).reply(thread, "And cheap?")

    assert receipts.of(ana(conn), artifact)[thread]["left"] is None


@pytest.mark.parametrize("before", ["nothing", "an answer"])
def test_a_thread_left_says_so_no_more_once_what_was_asked_is_deleted(
    conn: Connection,
    sam: Store,
    artifact: str,
    before: str,
) -> None:
    asked = ana(conn).comment(artifact, None, "Fast?")
    thread, newest = str(asked["thread_id"]), str(asked["comment_id"])
    if before == "an answer":
        sam.reply(thread, "Yes: 40 ms.")
        newest = str(ana(conn).reply(thread, "Against what?")["comment_id"])
    receipts.saw(sam, [thread])
    conn.execute("UPDATE holds SET until = now()")
    assert receipts.of(ana(conn), artifact)[thread]["left"] is not None

    ana(conn).delete(newest)

    # Nothing waits, so the next agent to ask is given nothing, and the page may not say it is.
    assert pending(sam)["threads"] == []
    assert receipts.of(ana(conn), artifact).get(thread, {}).get("left") is None


def test_an_agent_resolving_it_is_done(conn: Connection, sam: Store, artifact: str) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])

    sam.resolve(thread, resolved=True)

    assert steps(conn, artifact, thread) == (True, True, True)


def test_an_agents_reply_ends_the_receipt_and_a_new_comment_starts_one(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])
    receipts.saw(sam, [thread])
    sam.reply(thread, "Yes: 40 ms.")

    assert steps(conn, artifact, thread) is None

    ana(conn).reply(thread, "Against what?")
    # What the agent saw before this comment is not this comment seen.
    assert steps(conn, artifact, thread) == (False, False, False)
