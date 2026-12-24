"""Receipts: a person's comment shows whether an agent saw it, worked on it, and is done with it."""

from typing import Final

import pytest
from canopy_artifacts.contract.text import Anchor

from louvre.core import accounts, receipts, watch
from louvre.core.db import Connection
from louvre.core.presence import QUIET_AFTER, Activity, Presence
from louvre.core.store import Store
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

    Presence(sam).say(artifact, Activity.REVISING)
    assert steps(conn, artifact, thread) == (False, False, False)

    Presence(sam).say(artifact, None)
    receipts.saw(sam, [thread])
    Presence(sam).say(artifact, Activity.REVISING)
    assert steps(conn, artifact, thread) == (True, True, False)

    # Not heard from for a while, it may have died: a page watching hears that the receipt no longer says so.
    token = watch.token(ana(conn), artifact)
    conn.execute("UPDATE presence SET seen_at = seen_at - %s", (QUIET_AFTER,))
    assert steps(conn, artifact, thread) == (True, False, False)
    assert set(watch.changed(token, watch.token(ana(conn), artifact))) == {watch.Part.THREADS, watch.Part.PRESENCE}

    # It left with nothing published: it is no longer worked on.
    Presence(sam).say(artifact, Activity.REVISING)
    assert steps(conn, artifact, thread) == (True, True, False)
    Presence(sam).say(artifact, None)
    assert steps(conn, artifact, thread) == (True, False, False)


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
