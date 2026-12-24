"""Presence: an agent's calls keep it present on the artifacts they name, and what it says it is doing lasts a while."""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Final

import pytest
from canopy_artifacts.contract.refusals import Code, Refused
from canopy_artifacts.contract.text import Anchor

from louvre.core import accounts, receipts
from louvre.core.db import Connection
from louvre.core.holds import MOST_HELD
from louvre.core.presence import (
    MAX_NOTE,
    MOST_FOR,
    NOTED_EVERY,
    NOTED_FOR,
    QUIET_AFTER,
    WAIT_GRACE,
    Activity,
    Presence,
    noted,
)
from louvre.core.store import Store
from tests.conftest import BASE_URL, MakeAgent, person

#: A page with a passage to comment on.
PAGE: Final = "<h1>Checkout</h1><p>Batch the tax quote.</p>"


def refused(code: Code, call: Callable[[], object]) -> None:
    """Hold `call` to refusing with `code`."""
    with pytest.raises(Refused) as caught:
        call()
    assert caught.value.code == code


def reader(conn: Connection) -> Presence:
    """Presence as Ana reads it, signed in on the web.

    Returns:
        It.
    """
    return Presence(Store(conn, accounts.person_scope(person(conn, "ana", "Ana Lima")), base_url=BASE_URL))


def call(store: Store, do: Callable[[Store], object], completes: Activity | None = None) -> None:
    """Make one call through `store`, then note it, as the MCP server does with each tool call."""
    store.named.clear()
    do(store)
    noted(store, completes)


def aged(conn: Connection, by: timedelta) -> None:
    """Move every presence back in time by `by`, as if its calls had come that much earlier."""
    conn.execute(
        "UPDATE presence SET since = since - %(by)s, said_at = said_at - %(by)s, seen_at = seen_at - %(by)s,"
        " expires_at = expires_at - %(by)s",
        {"by": by},
    )


@pytest.fixture
def artifact(agent: MakeAgent) -> str:
    """The page, published by Sam's agent straight to the store, so nobody is present on it yet."""
    store = agent()
    made = store.publish(title="Checkout", content_type="text/html", content=PAGE)
    return str(made["artifact_id"])


def test_a_call_naming_an_artifact_makes_its_agent_present_there(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    call(agent(), lambda s: s.read(artifact))

    [present] = reader(conn).present(artifact)

    assert present["author"] == {
        "id": "agent:dev:sam:canopy worker",
        "display_name": "canopy worker",
        "kind": "agent",
        "on_behalf_of": "dev:sam",
        "on_behalf_of_name": "Sam Okafor",
    }
    assert (present["activity"], present["note"], present["thread_id"]) == ("here", "", None)


def test_a_call_by_thread_names_the_threads_artifact(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    store = agent()
    thread = str(store.comment(artifact, Anchor.of("Batch the tax quote."), "Measured?")["thread_id"])

    call(store, lambda s: s.resolve(thread, resolved=True))

    assert [p["activity"] for p in reader(conn).present(artifact)] == ["here"]


def test_a_list_or_a_feed_names_no_artifact(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    call(agent(), lambda s: s.artifacts())
    call(agent(), lambda s: s.feed(None, 0, 10))

    assert reader(conn).present(artifact) == []


def test_a_person_reading_on_the_web_is_never_present(conn: Connection, artifact: str) -> None:
    ana = Store(conn, accounts.person_scope(person(conn, "ana", "Ana Lima")), base_url=BASE_URL)

    call(ana, lambda s: s.read(artifact))

    assert reader(conn).present(artifact) == []
    refused(Code.READ_ONLY, lambda: Presence(ana).say(artifact, Activity.READING))


def test_what_an_agent_says_it_is_doing_is_shown_with_its_note(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    said = Presence(agent()).say(artifact, Activity.REVISING, note="Tightening the summary")

    assert (said["activity"], said["note"]) == ("revising", "Tightening the summary")
    [present] = reader(conn).present(artifact)
    assert (present["activity"], present["note"], present["expires_at"]) == (
        "revising",
        "Tightening the summary",
        said["expires_at"],
    )


def test_its_calls_keep_what_it_said_and_the_call_that_does_it_ends_it(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    store = agent()
    Presence(store).say(artifact, Activity.REVISING, note="Tightening the summary")
    aged(conn, NOTED_EVERY)

    call(store, lambda s: s.read(artifact))
    assert [p["activity"] for p in reader(conn).present(artifact)] == ["revising"]

    call(
        store,
        lambda s: s.publish(title="Checkout", content_type="text/html", content=PAGE, artifact_id=artifact),
        Activity.REVISING,
    )
    [present] = reader(conn).present(artifact)
    assert (present["activity"], present["note"]) == ("here", "")


def test_replying_names_its_thread_and_a_comment_ends_it(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    store = agent()
    thread = str(store.comment(artifact, Anchor.of("Batch the tax quote."), "Measured?")["thread_id"])

    Presence(store).say(artifact, Activity.REPLYING, thread_id=thread)
    assert [p["thread_id"] for p in reader(conn).present(artifact)] == [thread]

    call(store, lambda s: s.reply(thread, "Twice, under load."), Activity.REPLYING)
    assert [(p["activity"], p["thread_id"]) for p in reader(conn).present(artifact)] == [("here", None)]


def test_replying_needs_a_thread_on_the_artifact_and_reading_names_none(agent: MakeAgent, artifact: str) -> None:
    store = agent()
    other = str(store.publish(title="Other", content_type="text/html", content=PAGE)["artifact_id"])
    thread = str(store.comment(other, None, "On the other page.")["thread_id"])
    said = Presence(store)

    refused(Code.INVALID, lambda: said.say(artifact, Activity.REPLYING))
    refused(Code.INVALID, lambda: said.say(artifact, Activity.READING, thread_id=thread))
    refused(Code.NOT_FOUND, lambda: said.say(artifact, Activity.REPLYING, thread_id=thread))


def test_done_ends_its_presence_at_once(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    store = agent()
    call(store, lambda s: s.read(artifact))

    assert Presence(store).say(artifact, None) == {"artifact_id": artifact, "activity": "done"}

    assert reader(conn).present(artifact) == []


def test_a_presence_past_its_expiry_is_gone_and_a_call_starts_it_afresh(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    store = agent()
    Presence(store).say(artifact, Activity.REVISING, note="Tightening the summary")
    aged(conn, MOST_FOR)

    assert reader(conn).present(artifact) == []

    call(store, lambda s: s.read(artifact))
    [present] = reader(conn).present(artifact)
    assert (present["activity"], present["note"]) == ("here", "")
    assert present["since"] == present["seen_at"]


def test_a_call_is_noted_at_most_once_in_a_while(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    store = agent()
    call(store, lambda s: s.read(artifact))
    [first] = reader(conn).present(artifact)

    call(store, lambda s: s.read(artifact))
    assert [p["seen_at"] for p in reader(conn).present(artifact)] == [first["seen_at"]]

    aged(conn, NOTED_EVERY)
    call(store, lambda s: s.read(artifact))
    [later] = reader(conn).present(artifact)
    assert str(later["seen_at"]) > str(first["seen_at"])


def test_a_call_keeps_a_short_activity_present_however_soon_it_comes(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    store = agent()
    said = Presence(store).say(artifact, Activity.READING, lasting=timedelta(seconds=10))

    call(store, lambda s: s.read(artifact))

    [present] = reader(conn).present(artifact)
    assert present["activity"] == "reading"
    assert str(present["expires_at"]) > str(said["expires_at"])


def test_the_same_activity_said_again_keeps_when_it_started(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    said = Presence(agent())
    said.say(artifact, Activity.READING)
    aged(conn, timedelta(minutes=1))
    [before] = reader(conn).present(artifact)

    said.say(artifact, Activity.READING, note="The threads now")
    assert [p["since"] for p in reader(conn).present(artifact)] == [before["since"]]

    said.say(artifact, Activity.REVISING)
    assert [p["since"] for p in reader(conn).present(artifact)] != [before["since"]]


def test_each_agent_is_present_apart_the_longest_at_it_first(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    Presence(agent()).say(artifact, Activity.REVISING)
    aged(conn, timedelta(seconds=30))
    sam = person(conn, "sam", "Sam Okafor")
    _, secret = accounts.mint(conn, sam, "reviewer", "canopy/sam", {"read"})
    scope = accounts.token_scope(conn, secret)
    assert scope is not None

    Presence(Store(conn, scope, base_url=BASE_URL)).say(artifact, Activity.READING)

    present = reader(conn).present(artifact)
    assert [p["activity"] for p in present] == ["revising", "reading"]
    assert [p["author"] for p in present][1] == {
        "id": "agent:dev:sam:reviewer",
        "display_name": "reviewer",
        "kind": "agent",
        "on_behalf_of": "dev:sam",
        "on_behalf_of_name": "Sam Okafor",
    }


def test_an_artifact_outside_the_scope_is_refused(agent: MakeAgent, artifact: str) -> None:
    elsewhere = Presence(agent("canopy/kim"))

    refused(Code.OUT_OF_SCOPE, lambda: elsewhere.say(artifact, Activity.READING))
    refused(Code.OUT_OF_SCOPE, lambda: elsewhere.present(artifact))
    refused(Code.NOT_FOUND, lambda: elsewhere.say("a_missing", Activity.READING))


def test_a_note_and_a_time_are_held_to_their_bounds(agent: MakeAgent, artifact: str) -> None:
    said = Presence(agent())

    refused(Code.TOO_LONG, lambda: said.say(artifact, Activity.READING, note="x" * (MAX_NOTE + 1)))
    refused(Code.INVALID, lambda: said.say(artifact, Activity.READING, lasting=MOST_FOR + timedelta(seconds=1)))
    refused(Code.INVALID, lambda: said.say(artifact, Activity.READING, lasting=timedelta(seconds=1)))


def test_what_an_agent_said_it_was_revising_is_the_note_of_the_version_it_published(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    store = agent()
    call(store, lambda s: Presence(s).say(artifact, Activity.REVISING, note="Batched the quote"))
    call(
        store,
        lambda s: s.publish(
            title="Checkout",
            content_type="text/html",
            content=PAGE + "<p>v2</p>",
            artifact_id=artifact,
        ),
        Activity.REVISING,
    )
    # A version published saying nothing first has no note, and a later note never lands on an earlier version.
    call(store, lambda s: s.publish(title="Checkout", content_type="text/html", content=PAGE, artifact_id=artifact))

    notes = [v["note"] for v in reader_store(conn).versions(artifact)["versions"]]  # type: ignore[union-attr]

    assert notes == ["", "Batched the quote", ""]


def reader_store(conn: Connection) -> Store:
    """The store as Ana reads it, signed in on the web.

    Returns:
        It.
    """
    return Store(conn, accounts.person_scope(person(conn, "ana", "Ana Lima")), base_url=BASE_URL)


def test_an_agent_not_heard_from_for_a_while_is_quiet_until_it_calls(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    Presence(agent()).say(artifact, Activity.REVISING)
    assert [p["quiet"] for p in reader(conn).present(artifact)] == [False]

    aged(conn, QUIET_AFTER)
    assert [p["quiet"] for p in reader(conn).present(artifact)] == [True]

    call(agent(), lambda s: s.read(artifact))
    assert [(p["activity"], p["quiet"]) for p in reader(conn).present(artifact)] == [("revising", False)]


def test_an_agent_waiting_is_never_quiet_as_its_call_is_open(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    Presence(agent()).say(artifact, Activity.WAITING)

    aged(conn, QUIET_AFTER)

    assert [p["quiet"] for p in reader(conn).present(artifact)] == [False]


def test_a_call_during_a_wait_is_noted_once_in_a_while_and_moves_not_its_end(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    Presence(agent()).say(artifact, Activity.WAITING, lasting=timedelta(minutes=1))
    [waiting] = reader(conn).present(artifact)

    call(agent(), lambda s: s.read(artifact))
    assert reader(conn).present(artifact) == [waiting]

    conn.execute("UPDATE presence SET seen_at = seen_at - %s", (NOTED_EVERY,))
    call(agent(), lambda s: s.read(artifact))
    [noted_since] = reader(conn).present(artifact)
    assert (noted_since["activity"], noted_since["expires_at"]) == ("waiting", waiting["expires_at"])


def test_an_agent_that_does_something_else_after_its_wait_was_cut_is_here_as_any_that_calls(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    waiting = Presence(agent()).say(artifact, Activity.WAITING, lasting=timedelta(minutes=5))
    Presence(agent()).waited(artifact, str(waiting["expires_at"]), lasting=WAIT_GRACE)

    call(agent(), lambda s: s.read(artifact))
    aged(conn, WAIT_GRACE)

    assert [p["activity"] for p in reader(conn).present(artifact)] == ["here"]


def test_what_an_agent_did_leaves_it_present_no_longer_than_a_call_does(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    Presence(agent()).say(artifact, Activity.REVISING, lasting=MOST_FOR)
    call(agent(), lambda s: s.read(artifact), Activity.REVISING)

    aged(conn, NOTED_FOR)

    assert reader(conn).present(artifact) == []


def test_a_wait_that_is_over_ends_its_own_waiting_and_no_other(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    old = str(Presence(agent()).say(artifact, Activity.WAITING)["expires_at"])
    new = str(Presence(agent()).say(artifact, Activity.WAITING, lasting=MOST_FOR)["expires_at"])

    Presence(agent()).waited(artifact, old)
    assert [p["activity"] for p in reader(conn).present(artifact)] == ["waiting"]

    Presence(agent()).waited(artifact, new)
    assert reader(conn).present(artifact) == []


def asked(conn: Connection, artifact: str, body: str = "Measured?") -> str:
    """Comment as Ana on the page's passage.

    Returns:
        The thread's id.
    """
    return str(reader_store(conn).comment(artifact, Anchor.of("Batch the tax quote."), body)["thread_id"])


def at_work(conn: Connection, artifact: str) -> dict[str, object]:
    """What each agent present is at work on, as Ana's page is told.

    Returns:
        By its name, the threads.
    """
    return {
        str(p["author"]["display_name"]): p["threads"]
        for p in reader(conn).present(artifact)
        if isinstance(p["author"], dict)
    }


def test_an_agent_revising_is_at_work_on_the_comments_it_was_given_before_it_said_so(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    given = asked(conn, artifact)
    receipts.saw(agent(), [given])
    unread = asked(conn, artifact, "And this?")

    Presence(agent()).say(artifact, Activity.REVISING, note="Adding the measurement")
    assert at_work(conn, artifact) == {"canopy worker": [given]}

    # Read since, it is not what the agent set out to do, until it says so again, though it has been at it all along.
    receipts.saw(agent(), [unread])
    assert at_work(conn, artifact) == {"canopy worker": [given]}
    Presence(agent()).say(artifact, Activity.REVISING, note="And the second")
    assert at_work(conn, artifact) == {"canopy worker": [given, unread]}

    call(agent(), lambda s: s.read(artifact), completes=Activity.REVISING)
    assert at_work(conn, artifact) == {"canopy worker": []}


def test_a_thread_written_in_last_is_the_last_an_agent_is_at_work_on(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    first, second = asked(conn, artifact), asked(conn, artifact, "And this?")
    reader_store(conn).reply(first, "Against what?")
    receipts.saw(agent(), [first, second])

    Presence(agent()).say(artifact, Activity.REVISING)

    assert at_work(conn, artifact) == {"canopy worker": [second, first]}


def test_more_said_as_an_agent_works_leaves_it_at_work_on_the_thread(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = asked(conn, artifact)
    receipts.saw(agent(), [thread])
    Presence(agent()).say(artifact, Activity.REVISING)

    reader_store(conn).reply(thread, "And bolder.")
    assert at_work(conn, artifact) == {"canopy worker": [thread]}
    receipts.saw(agent(), [thread])
    assert at_work(conn, artifact) == {"canopy worker": [thread]}


def test_an_agent_is_not_at_work_on_what_another_read_or_what_is_answered_or_over(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    others, answered, resolved = (asked(conn, artifact, body) for body in ("Measured?", "And this?", "Or this?"))
    checker = agent(name="checker")
    receipts.saw(checker, [others])
    receipts.saw(agent(), [answered, resolved])

    Presence(agent()).say(artifact, Activity.REVISING)
    assert at_work(conn, artifact) == {"canopy worker": [answered, resolved]}

    checker.reply(answered, "Yes.")
    reader_store(conn).resolve(resolved, resolved=True)
    assert at_work(conn, artifact) == {"canopy worker": []}
    # What is said once it was answered is new: nobody is at work on that.
    reader_store(conn).reply(answered, "By how much?")
    assert at_work(conn, artifact) == {"canopy worker": []}
    Presence(agent()).say(artifact, Activity.REVISING, note="Something else")
    assert at_work(conn, artifact) == {"canopy worker": []}


def test_what_an_agent_left_long_ago_is_not_what_it_revises_now(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = asked(conn, artifact)
    receipts.saw(agent(), [thread])
    conn.execute("UPDATE holds SET given_at = given_at - %(by)s, until = until - %(by)s", {"by": MOST_HELD})

    # The next session of the same agent, at something else.
    Presence(agent()).say(artifact, Activity.REVISING)

    assert at_work(conn, artifact) == {"canopy worker": []}


def test_a_comment_whose_time_is_ahead_of_the_databases_clock_is_worked_on_all_the_same(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = asked(conn, artifact)
    [row] = conn.execute(
        "UPDATE comments SET created_at = now() + interval '100 milliseconds' RETURNING created_at",
    ).fetchall()
    ahead = row["created_at"]
    assert isinstance(ahead, datetime)
    receipts.saw(agent(), [thread], {thread: ahead})
    conn.execute("UPDATE comments SET created_at = created_at - interval '1 second'")
    conn.execute("UPDATE threads SET seen_at = seen_at - interval '1 second'")
    conn.execute("UPDATE holds SET given_at = given_at - interval '1 second'")

    Presence(agent()).say(artifact, Activity.REVISING)

    assert at_work(conn, artifact) == {"canopy worker": [thread]}


def test_what_an_agent_let_go_of_it_is_not_at_work_on_until_it_reads_it_again(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = asked(conn, artifact)
    receipts.saw(agent(), [thread])
    Presence(agent()).say(artifact, None)

    Presence(agent()).say(artifact, Activity.REVISING, note="Something else")
    assert at_work(conn, artifact) == {"canopy worker": []}

    receipts.saw(agent(), [thread])
    Presence(agent()).say(artifact, Activity.REVISING)
    assert at_work(conn, artifact) == {"canopy worker": [thread]}


def test_the_thread_a_presence_names_is_the_one_whoever_wrote_it(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    first, second = asked(conn, artifact), asked(conn, artifact, "And this?")
    Presence(agent()).say(artifact, Activity.REVISING, thread_id=first)

    # As a process from before `threads` was kept writes over it.
    conn.execute("UPDATE presence SET activity = 'replying', thread_id = %s", (second,))

    assert at_work(conn, artifact) == {"canopy worker": [second]}


def test_an_agent_at_it_past_its_hold_is_at_work_on_it_still(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = asked(conn, artifact)
    receipts.saw(agent(), [thread])
    Presence(agent()).say(artifact, Activity.REVISING, lasting=MOST_FOR)
    conn.execute("UPDATE holds SET given_at = given_at - %(by)s, until = until - %(by)s", {"by": MOST_HELD})
    conn.execute("UPDATE comments SET created_at = created_at - %s", (MOST_HELD,))

    Presence(agent()).say(artifact, Activity.REVISING, note="Nearly there")

    assert at_work(conn, artifact) == {"canopy worker": [thread]}


def test_an_agent_that_names_a_thread_as_it_revises_is_at_work_on_that_one(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    first, second = asked(conn, artifact), asked(conn, artifact, "And this?")
    receipts.saw(agent(), [first, second])

    Presence(agent()).say(artifact, Activity.REVISING, thread_id=first)
    assert at_work(conn, artifact) == {"canopy worker": [first]}

    Presence(agent()).say(artifact, Activity.REPLYING, thread_id=second)
    assert at_work(conn, artifact) == {"canopy worker": [second]}
    Presence(agent()).say(artifact, Activity.READING)
    assert at_work(conn, artifact) == {"canopy worker": []}


def test_two_sessions_of_one_agent_are_one_and_show_what_either_said_last(
    conn: Connection,
    agent: MakeAgent,
    artifact: str,
) -> None:
    thread = asked(conn, artifact)
    one, other = agent(), agent()
    receipts.saw(one, [thread])

    # They share a token: what one was given, the other is shown at work on.
    Presence(other).say(artifact, Activity.REVISING, note="Something else")
    assert at_work(conn, artifact) == {"canopy worker": [thread]}

    Presence(one).say(artifact, Activity.REVISING, note="Measuring it")
    Presence(other).say(artifact, Activity.WAITING)
    [present] = reader(conn).present(artifact)
    assert (present["activity"], present["threads"]) == ("waiting", [])
