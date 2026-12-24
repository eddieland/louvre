"""Pending feedback: a new session finds what people said that waits, and is given it alone."""

from collections.abc import Mapping
from typing import Any, Final

import pytest
from canopy_artifacts.contract.text import Anchor

from louvre.core import accounts, receipts
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.pending import MOST, pending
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


def publish(store: Store, title: str = "Checkout", origin: dict[str, str] | None = None) -> str:
    """Publish the page as `title`, with `origin`.

    Returns:
        Its artifact's id.
    """
    return str(store.publish(title=title, content_type="text/html", content=PAGE, origin=origin)["artifact_id"])


def listed(found: Mapping[str, object], key: str) -> list[dict[str, Any]]:
    """The threads or decisions `pending` found.

    Returns:
        Them.
    """
    items = found[key]
    assert isinstance(items, list)
    return items


def test_comments_left_while_no_agent_ran_are_found_newest_first_and_then_seen(conn: Connection, sam: Store) -> None:
    first, second = publish(sam, "Checkout"), publish(sam, "Search")
    one = str(ana(conn).comment(first, PASSAGE, "Measured?")["thread_id"])
    two = str(ana(conn).comment(second, None, "Ship it?")["thread_id"])

    found = pending(sam)

    threads = listed(found, "threads")
    assert [(t["thread_id"], t["artifact_title"]) for t in threads] == [(two, "Search"), (one, "Checkout")]
    assert threads[1]["passage"] == "Batch the tax quote."
    assert [(c["name"], c["body"]) for c in threads[1]["comments"]] == [("Ana Lima", "Measured?")]
    assert found["since"] == 2
    assert receipts.of(ana(conn), first)[one]["seen_at"] is not None
    assert listed(pending(sam), "threads") == []


def test_only_a_persons_words_since_an_agent_wrote_wait(conn: Connection, sam: Store) -> None:
    artifact = publish(sam)
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])
    sam.reply(thread, "Yes: 40 ms.")
    assert listed(pending(sam), "threads") == []

    ana(conn).reply(thread, "Against what?")

    [found] = listed(pending(sam), "threads")
    assert [c["body"] for c in found["comments"]] == ["Against what?"]


def test_what_was_read_is_seen_up_to_its_newest_and_what_came_after_still_waits(conn: Connection, sam: Store) -> None:
    artifact = publish(sam)
    thread = str(ana(conn).comment(artifact, PASSAGE, "Measured?")["thread_id"])
    asked = str(Decisions(sam).ask(artifact, "Ship it?", [Option("Ship"), Option("Wait")])["decision_id"])
    Decisions(ana(conn)).answer(asked, ["o1"])
    read = conn.execute(
        "SELECT (SELECT max(created_at) FROM comments) AS comment_at,"
        " (SELECT max(answered_at) FROM answers) AS answer_at",
    ).fetchone()
    assert read is not None
    # Written after a call read the thread and the decision, before it noted them seen.
    ana(conn).reply(thread, "Against what?")
    Decisions(ana(conn)).answer(asked, ["o2"], "After the audit.")

    receipts.saw(sam, [thread], {thread: read["comment_at"]})
    receipts.saw_answers(sam, [asked], {asked: read["answer_at"]})

    found = pending(sam)
    [waiting] = listed(found, "threads")
    # With the one read, as no agent answered it.
    assert [c["body"] for c in waiting["comments"]] == ["Measured?", "Against what?"]
    [answered] = listed(found, "decisions")
    assert [a["note"] for a in answered["answers"]] == ["After the audit."]


def test_a_person_reading_notes_nothing_seen(conn: Connection, sam: Store) -> None:
    artifact = publish(sam)
    thread = str(ana(conn).comment(artifact, None, "Ship it?")["thread_id"])

    pending(ana(conn))

    assert receipts.of(ana(conn), artifact)[thread]["seen_at"] is None
    assert len(listed(pending(sam), "threads")) == 1


def test_an_origin_keeps_to_its_artifacts(conn: Connection, sam: Store) -> None:
    mine = publish(sam, origin={"repo": "eddieland/louvre"})
    other = publish(sam, origin={"repo": "eddieland/canopy"})
    ana(conn).comment(mine, None, "Here")
    ana(conn).comment(other, None, "There")

    found = pending(sam, {"repo": "eddieland/louvre"})

    assert [t["artifact_id"] for t in listed(found, "threads")] == [mine]
    assert [t["artifact_id"] for t in listed(pending(sam), "threads")] == [other]


def test_an_open_decisions_new_answers_wait_until_an_agent_reads_them(conn: Connection, sam: Store) -> None:
    artifact = publish(sam)
    decisions = Decisions(sam)
    asked = str(decisions.ask(artifact, "Ship it?", [Option("Ship"), Option("Wait")])["decision_id"])
    assert listed(pending(sam), "decisions") == []

    Decisions(ana(conn)).answer(asked, ["o2"], "After the audit.")

    [found] = listed(pending(sam), "decisions")
    assert (found["decision_id"], found["question"]) == (asked, "Ship it?")
    assert [(a["name"], a["choices"], a["note"]) for a in found["answers"]] == [
        ("Ana Lima", ["Wait"], "After the audit."),
    ]
    assert listed(pending(sam), "decisions") == []


def test_a_closed_decision_waits_on_nobody(conn: Connection, sam: Store) -> None:
    artifact = publish(sam)
    asked = str(Decisions(sam).ask(artifact, "Ship it?", [Option("Ship"), Option("Wait")])["decision_id"])
    Decisions(ana(conn)).answer(asked, ["o1"])
    Decisions(sam).close(asked, "o1")

    assert listed(pending(sam), "decisions") == []


def test_past_the_most_it_says_how_many_more_wait(conn: Connection, sam: Store) -> None:
    artifact = publish(sam)
    for n in range(MOST + 2):
        ana(conn).comment(artifact, None, f"Comment {n}")

    found = pending(sam)

    assert len(listed(found, "threads")) == MOST
    assert found["more"] == {"threads": 2, "decisions": 0, "held": 0}
    # The two left out were not read, so they wait still.
    assert len(listed(pending(sam), "threads")) == 2
