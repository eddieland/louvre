"""An artifact's token: what a page watching it hears has changed, and what changes nothing it shows."""

from collections.abc import Callable
from typing import Final

import pytest
from canopy_artifacts.contract.refusals import Code, Refused

from louvre.core import accounts, pending, receipts, watch
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.presence import Activity, Presence, noted
from louvre.core.store import Store
from louvre.core.watch import Part
from tests.conftest import MakeAgent, person

#: What happens to an artifact: by its agent, and by a person reading it, given its id.
type Happens = Callable[[Store, Store, str], object]

#: What happens, and what of the page it changes.
HAPPENS: Final[dict[str, tuple[Happens, set[Part]]]] = {
    "nothing": (lambda _sam, _ana, _a: None, set()),
    "a version": (
        # Its threads' receipts say a version came after them.
        lambda sam, _ana, a: sam.publish(title="R", content_type="text/markdown", content="# R2", artifact_id=a),
        {Part.ARTIFACT, Part.THREADS},
    ),
    "a comment": (lambda _sam, ana, a: ana.comment(a, None, "Ship it?"), {Part.THREADS}),
    "an agent": (lambda sam, _ana, a: Presence(sam).say(a, Activity.REVISING, note="Shorter"), {Part.PRESENCE}),
    "a question": (
        lambda sam, _ana, a: Decisions(sam).ask(a, "Ship it?", [Option("Yes"), Option("No")]),
        {Part.DECISIONS},
    ),
    "another artifact": (
        lambda sam, _ana, _a: sam.publish(title="Other", content_type="text/markdown", content="# Other"),
        set(),
    ),
}


@pytest.fixture
def sam(agent: MakeAgent) -> Store:
    """Sam's agent."""
    return agent()


@pytest.fixture
def ana(conn: Connection) -> Store:
    """Ana, signed in on the web."""
    return Store(conn, accounts.person_scope(person(conn, "ana")))


@pytest.fixture
def artifact(sam: Store) -> str:
    """The page, published by Sam's agent."""
    return str(sam.publish(title="R", content_type="text/markdown", content="# R")["artifact_id"])


@pytest.mark.parametrize("what", HAPPENS)
def test_a_token_changes_with_what_the_page_shows(sam: Store, ana: Store, artifact: str, what: str) -> None:
    happens, parts = HAPPENS[what]
    before = watch.token(ana, artifact)

    happens(sam, ana, artifact)

    assert set(watch.changed(before, watch.token(ana, artifact))) == parts
    assert len(before) <= watch.MAX_TOKEN


def test_a_comment_seen_or_being_answered_changes_its_receipt(sam: Store, ana: Store, artifact: str) -> None:
    thread = str(ana.comment(artifact, None, "Ship it?")["thread_id"])
    asked = watch.token(ana, artifact)

    receipts.saw(sam, [thread])
    seen = watch.token(ana, artifact)
    Presence(sam).say(artifact, Activity.REPLYING, thread_id=thread)

    assert watch.changed(asked, seen) == [Part.THREADS]
    assert watch.changed(seen, watch.token(ana, artifact)) == [Part.THREADS, Part.PRESENCE]


def test_a_comment_seen_as_of_a_time_before_anothers_changes_its_receipt(
    sam: Store,
    ana: Store,
    artifact: str,
) -> None:
    older, newer = (str(ana.comment(artifact, None, words)["thread_id"]) for words in ("Ship it?", "When?"))
    receipts.saw(sam, [newer])
    before = watch.token(ana, artifact)

    pending.pending(sam)

    assert receipts.of(ana, artifact)[older]["seen_at"] is not None
    assert watch.changed(before, watch.token(ana, artifact)) == [Part.THREADS]


def test_a_versions_note_kept_after_it_is_published_changes_the_artifact(sam: Store, ana: Store, artifact: str) -> None:
    Presence(sam).say(artifact, Activity.REVISING, note="Shorter")
    sam.publish(title="R", content_type="text/markdown", content="# R2", artifact_id=artifact)
    published = watch.token(ana, artifact)

    noted(sam, completes=Activity.REVISING)

    assert watch.changed(published, watch.token(ana, artifact)) == [Part.ARTIFACT, Part.PRESENCE]


def test_an_agent_calling_again_changes_nothing(conn: Connection, sam: Store, ana: Store, artifact: str) -> None:
    Presence(sam).say(artifact, Activity.READING)
    before = watch.token(ana, artifact)

    conn.execute("UPDATE presence SET seen_at = seen_at - interval '20 seconds'")
    noted(sam)

    assert watch.changed(before, watch.token(ana, artifact)) == []


def test_everything_has_changed_since_a_token_that_is_none(ana: Store, artifact: str) -> None:
    assert watch.changed("", watch.token(ana, artifact)) == list(Part)


def test_a_reader_gets_no_token_for_what_they_may_not_read(agent: MakeAgent, artifact: str) -> None:
    with pytest.raises(Refused) as refused:
        watch.token(agent(namespace="canopy/other"), artifact)

    assert refused.value.code == Code.OUT_OF_SCOPE


def test_an_agents_own_thread_read_over_and_over_changes_nothing(sam: Store, agent: MakeAgent, artifact: str) -> None:
    thread = str(sam.comment(artifact, None, "I left the old table in.")["thread_id"])
    checker = agent(name="checker")
    receipts.saw(checker, [thread])
    read = watch.token(sam, artifact)

    receipts.saw(checker, [thread])

    assert watch.changed(read, watch.token(sam, artifact)) == []


def test_an_agent_at_work_on_a_comment_or_saying_so_again_is_heard_once(sam: Store, ana: Store, artifact: str) -> None:
    thread = str(ana.comment(artifact, None, "Ship it?")["thread_id"])
    receipts.saw(sam, [thread])
    seen = watch.token(ana, artifact)

    Presence(sam).say(artifact, Activity.REVISING, note="Shorter")
    working = watch.token(ana, artifact)
    Presence(sam).say(artifact, Activity.REVISING, note="Shorter")

    assert watch.changed(seen, working) == [Part.THREADS, Part.PRESENCE]
    assert watch.changed(working, watch.token(ana, artifact)) == []
