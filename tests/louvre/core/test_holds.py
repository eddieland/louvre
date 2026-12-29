"""Holds: a comment an agent was given is its own for a while, and then the next one's that asks."""

import contextlib
import threading
from collections.abc import Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any, Final

import pytest

from louvre.core import accounts, db, holds, presence, receipts
from louvre.core.db import Connection
from louvre.core.holds import HELD_FOR, MOST_HELD
from louvre.core.pending import MOST, pending
from louvre.core.presence import Activity, Presence
from louvre.core.store import Store
from tests.conftest import BASE_URL, MakeAgent, person

#: A page to comment on.
PAGE: Final = "<h1>Checkout</h1><p>Batch the tax quote.</p>"


def ana(conn: Connection) -> Store:
    """The store as Ana, signed in on the web.

    Returns:
        It.
    """
    return Store(conn, accounts.person_scope(person(conn, "ana", "Ana Lima")), base_url=BASE_URL)


@pytest.fixture
def sam(agent: MakeAgent) -> Store:
    """Sam's agent: each of its sessions, which look the same."""
    return agent()


@pytest.fixture
def artifact(sam: Store) -> str:
    """The page, published by Sam's agent."""
    return str(sam.publish(title="Checkout", content_type="text/html", content=PAGE)["artifact_id"])


def comment(conn: Connection, artifact: str, body: str = "Measured?") -> str:
    """Comment on the page as Ana.

    Returns:
        The thread's id.
    """
    return str(ana(conn).comment(artifact, None, body)["thread_id"])


def aged(conn: Connection, by: timedelta) -> None:
    """Have everything kept of agents, and what was written, be `by` older."""
    conn.execute("UPDATE holds SET given_at = given_at - %(by)s, until = until - %(by)s", {"by": by})
    conn.execute(
        "UPDATE presence SET since = since - %(by)s, said_at = said_at - %(by)s, seen_at = seen_at - %(by)s,"
        " expires_at = expires_at - %(by)s",
        {"by": by},
    )
    conn.execute("UPDATE threads SET seen_at = seen_at - %s", (by,))
    conn.execute("UPDATE comments SET created_at = created_at - %s", (by,))
    conn.execute("UPDATE versions SET created_at = created_at - %s", (by,))


def did(store: Store, artifact: str, completes: Activity | None = None) -> None:
    """Have the agent make a call that names the page, as one that does what `completes` says."""
    store.read(artifact)
    presence.noted(store, completes)


def given(found: Mapping[str, object], key: str = "threads") -> list[str]:
    """The threads `pending` gave, or those it said are held.

    Returns:
        Their ids.
    """
    return [str(t["thread_id"]) for t in listed(found, key)]


def listed(found: Mapping[str, object], key: str) -> list[dict[str, Any]]:
    """What `pending` gave under `key`.

    Returns:
        It.
    """
    items = found[key]
    assert isinstance(items, list)
    return items


def test_a_comment_read_and_left_is_given_to_the_next_session_once_its_hold_ends(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])

    # The next session, at once: it is told of it, and when to ask again.
    found = pending(sam)
    assert given(found) == []
    [held] = listed(found, "held")
    assert (held["thread_id"], held["by"]) == (thread, "canopy worker")
    assert 0 < held["seconds"] <= HELD_FOR.total_seconds()

    aged(conn, HELD_FOR)

    [taken] = listed(pending(sam), "threads")
    assert [c["body"] for c in taken["comments"]] == ["Measured?"]
    assert [r["name"] for r in taken["read_by"]] == ["canopy worker"]
    assert taken["versions"] == []
    # And is that one's own now.
    after = pending(sam)
    assert (given(after), given(after, "held")) == ([], [thread])


def test_a_version_since_is_named_as_it_may_not_answer_it(conn: Connection, sam: Store, artifact: str) -> None:
    answered, left = comment(conn, artifact, "Faster?"), comment(conn, artifact)
    receipts.saw(sam, [answered, left])
    sam.publish(title="Checkout", content_type="text/html", content=PAGE + "<p>Faster.</p>", artifact_id=artifact)
    sam.reply(answered, "Yes.")
    aged(conn, HELD_FOR)

    [taken] = listed(pending(sam), "threads")

    assert (taken["thread_id"], taken["versions"]) == (left, [2])


def test_all_a_person_said_since_an_agent_wrote_is_given_though_some_was_read(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    ana(conn).reply(thread, "Against what?")

    # New words wait at once, held or not.
    [found] = listed(pending(sam), "threads")

    assert [c["body"] for c in found["comments"]] == ["Measured?", "Against what?"]


@pytest.mark.parametrize("ends", ["reply", "resolve"])
def test_one_answered_or_resolved_is_given_to_nobody(conn: Connection, sam: Store, artifact: str, ends: str) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    if ends == "reply":
        sam.reply(thread, "Yes: 40 ms.")
    else:
        sam.resolve(thread, resolved=True)

    aged(conn, MOST_HELD)

    found = pending(sam)
    assert (given(found), given(found, "held")) == ([], [])


def test_reading_and_waiting_never_keep_it_as_they_may_be_the_next_sessions(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    aged(conn, HELD_FOR - timedelta(seconds=30))

    receipts.saw(sam, [thread])
    did(sam, artifact)
    Presence(sam).say(artifact, Activity.READING, lasting=MOST_HELD)
    Presence(sam).say(artifact, Activity.WAITING)
    aged(conn, timedelta(seconds=30))

    assert given(pending(sam)) == [thread]


def test_reading_it_again_once_its_hold_ended_does_not_keep_it_from_the_next(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    aged(conn, HELD_FOR)

    # A session looking around, over and over, takes nothing: only one that asks what waits does.
    for _ in range(3):
        receipts.saw(sam, [thread])
        aged(conn, timedelta(seconds=30))

    assert given(pending(sam)) == [thread]
    assert given(pending(sam), "held") == [thread]


def test_the_held_are_told_beside_the_most_it_gives(conn: Connection, sam: Store, artifact: str) -> None:
    held = comment(conn, artifact, "Held")
    receipts.saw(sam, [held])
    for n in range(MOST):
        comment(conn, artifact, f"Comment {n}")

    found = pending(sam)

    assert (len(given(found)), given(found, "held")) == (MOST, [held])
    # Past the most, how many more are held is said.
    assert found["more"] == {"threads": 0, "decisions": 0, "held": 0}
    assert pending(sam)["more"] == {"threads": 0, "decisions": 0, "held": 1}


def test_saying_it_is_at_work_keeps_it_for_as_long_as_it_names(conn: Connection, sam: Store, artifact: str) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    Presence(sam).say(artifact, Activity.REVISING, lasting=timedelta(minutes=10))

    # A reply elsewhere on the page ends no revising.
    did(sam, artifact, Activity.REPLYING)
    aged(conn, timedelta(minutes=9))
    assert given(pending(sam), "held") == [thread]

    aged(conn, timedelta(minutes=1))
    assert given(pending(sam)) == [thread]


def test_saying_so_as_it_is_given_it_keeps_it_too(conn: Connection, sam: Store, artifact: str) -> None:
    thread = comment(conn, artifact)
    # An agent may make both calls at once, and either may come first.
    Presence(sam).say(artifact, Activity.REVISING, lasting=timedelta(minutes=10))
    receipts.saw(sam, [thread])

    aged(conn, timedelta(minutes=9))
    assert given(pending(sam), "held") == [thread]


def test_what_it_did_leaves_it_a_while_for_the_rest(conn: Connection, sam: Store, artifact: str) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    Presence(sam).say(artifact, Activity.REVISING, lasting=MOST_HELD)
    aged(conn, timedelta(minutes=5))

    did(sam, artifact, Activity.REVISING)

    aged(conn, HELD_FOR - timedelta(seconds=10))
    assert given(pending(sam), "held") == [thread]
    aged(conn, timedelta(seconds=10))
    assert given(pending(sam)) == [thread]


def test_saying_it_is_done_lets_go_at_once(conn: Connection, sam: Store, artifact: str) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])

    Presence(sam).say(artifact, None)

    assert given(pending(sam)) == [thread]


def test_one_it_let_go_of_is_its_own_again_once_it_names_it(conn: Connection, sam: Store, artifact: str) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    Presence(sam).say(artifact, None)

    Presence(sam).say(artifact, Activity.REVISING)
    assert holds.unanswered(sam, artifact) == []
    Presence(sam).say(artifact, Activity.REPLYING, thread_id=thread)

    found = pending(sam)
    assert (given(found), given(found, "held")) == ([], [thread])


def test_nothing_it_does_keeps_it_past_the_most(conn: Connection, sam: Store, artifact: str) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    for _ in range(3):
        Presence(sam).say(artifact, Activity.REVISING, lasting=MOST_HELD)
        aged(conn, MOST_HELD / 3)

    assert given(pending(sam)) == [thread]


def test_two_agents_given_it_each_hold_it_and_the_longer_counts(
    conn: Connection,
    sam: Store,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = comment(conn, artifact)
    other = accounts.token_scope(
        conn,
        accounts.mint(conn, person(conn, "sam", "Sam Okafor"), "reviewer", "canopy/sam", {"read", "comment"})[1],
    )
    assert other is not None
    receipts.saw(sam, [thread])
    aged(conn, timedelta(minutes=1))
    receipts.saw(Store(conn, other, base_url=BASE_URL), [thread])

    aged(conn, timedelta(minutes=1))
    [held] = listed(pending(agent()), "held")
    assert held["by"] == "reviewer"

    aged(conn, timedelta(minutes=1))
    [taken] = listed(pending(agent()), "threads")
    assert [r["name"] for r in taken["read_by"]] == ["reviewer", "canopy worker"]


def test_words_another_agent_read_first_are_each_agents_own_to_hold(
    conn: Connection,
    sam: Store,
    agent: MakeAgent,
    artifact: str,
) -> None:
    checker = agent(name="checker")
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    receipts.saw(checker, [thread])
    aged(conn, MOST_HELD)
    ana(conn).reply(thread, "Against what?")

    receipts.saw(sam, [thread])
    receipts.saw(checker, [thread])

    assert holds.unanswered(sam, artifact) == holds.unanswered(checker, artifact) == [thread]


def test_one_read_before_holds_were_kept_waits_for_a_persons_next_word(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    threads = [comment(conn, artifact, f"Old {n}") for n in range(3)]
    receipts.saw(sam, threads)
    # As an upgrade finds them: read, and held by nobody.
    conn.execute("DELETE FROM holds")

    receipts.saw(sam, threads)
    found = pending(sam)
    assert (given(found), given(found, "held")) == ([], [])

    ana(conn).reply(threads[0], "Still?")
    assert given(pending(sam)) == [threads[0]]


def test_a_person_asking_is_shown_it_and_takes_nothing(conn: Connection, sam: Store, artifact: str) -> None:
    thread = comment(conn, artifact)
    receipts.saw(sam, [thread])
    aged(conn, HELD_FOR)

    assert given(pending(ana(conn))) == [thread]

    assert given(pending(sam)) == [thread]


@pytest.fixture
def sessions(database_url: str, sam: Store) -> Iterator[list[Store]]:
    """Four sessions of Sam's agent, each with a connection of its own, as calls to a server have."""
    with contextlib.ExitStack() as opened:
        yield [Store(opened.enter_context(db.connect(database_url)), sam.scope, base_url=BASE_URL) for _ in range(4)]


@pytest.mark.parametrize("read_before", [False, True])
def test_of_sessions_that_ask_at_once_one_is_given_it_and_the_others_are_told(
    conn: Connection,
    sam: Store,
    sessions: list[Store],
    artifact: str,
    read_before: bool,  # noqa: FBT001  (a test's parameter)
) -> None:
    threads = [comment(conn, artifact, f"Comment {n}") for n in range(5)]
    if read_before:
        receipts.saw(sam, threads)
        aged(conn, HELD_FOR)
    start = threading.Barrier(len(sessions))

    def ask(session: Store) -> dict[str, object]:
        start.wait(timeout=10)
        return pending(session)

    with ThreadPoolExecutor(len(sessions)) as pool:
        found = list(pool.map(ask, sessions))

    # Each to one session; between them, all.
    assert sorted(t for f in found for t in given(f)) == sorted(threads)
    assert all(sorted(given(f) + given(f, "held")) == sorted(threads) for f in found)


def test_archive_and_restore_leave_an_agents_hold_intact(conn: Connection, sam: Store, artifact: str) -> None:
    receipts.saw(sam, [comment(conn, artifact)])
    owner = Store(conn, accounts.person_scope(person(conn, "sam", "Sam Okafor")), base_url=BASE_URL)
    held = conn.execute("SELECT * FROM holds").fetchall()

    owner.delete_artifact(artifact)
    owner.restore_artifact(artifact)

    assert len(held) == 1
    assert conn.execute("SELECT * FROM holds").fetchall() == held
