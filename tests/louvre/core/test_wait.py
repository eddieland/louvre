"""Waiting: one call returns when a person comments or answers on the artifact waited on, or at its timeout."""

from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any, Final

import pytest
from canopy_artifacts.contract.refusals import Code, Refused
from canopy_artifacts.contract.text import Anchor

from louvre.core import accounts
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.pending import pending
from louvre.core.presence import Activity, Presence, noted
from louvre.core.store import Store
from louvre.core.wait import POLL_EVERY, WAIT_FOR, Wait
from tests.conftest import BASE_URL, MakeAgent, person

#: A page with a passage to comment on.
PAGE: Final = "<h1>Checkout</h1><p>Batch the tax quote.</p>"
#: The passage.
PASSAGE: Final = Anchor.of("Batch the tax quote.")


class Clock:
    """A clock a wait tells time by, which moves only when the wait pauses, and runs `then` at its first pause."""

    def __init__(self, then: Callable[[], object] = lambda: None) -> None:
        """Start at zero, running `then` at the first pause."""
        self.now = 0.0
        self.pauses: list[float] = []
        self._then: Callable[[], object] | None = then

    def __call__(self) -> float:
        """Tell the time.

        Returns:
            It, in seconds.
        """
        return self.now

    def pause(self, seconds: float) -> None:
        """Pause, moving the clock on by `seconds`, and run what was to happen meanwhile, the first time."""
        self.pauses.append(seconds)
        self.now += seconds
        if self._then is not None:
            then, self._then = self._then, None
            then()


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


def changes(found: Mapping[str, object], key: str) -> list[dict[str, Any]]:
    """The changes a wait found, under `key`.

    Returns:
        Them.
    """
    listed = found[key]
    assert isinstance(listed, list)
    return listed


def wait(
    store: Store,
    clock: Clock,
    *,
    artifact_id: str | None = None,
    since: int = 0,
    lasting: timedelta = WAIT_FOR,
) -> dict[str, object]:
    """Wait through `store` by `clock`, a look after each pause, as the MCP server does when nothing wakes it.

    Returns:
        What the wait answered.
    """
    waiting = Wait(artifact_id=artifact_id, since=since, lasting=lasting, clock=clock)
    while (found := waiting.look(store)) is None:
        clock.pause(waiting.pause)
    return found


def test_a_comment_already_there_returns_at_once(conn: Connection, sam: Store, artifact: str) -> None:
    ana(conn).comment(artifact, PASSAGE, "Measured?")
    clock = Clock()

    found = wait(sam, clock, artifact_id=artifact)

    [comment] = changes(found, "comments")
    assert (comment["kind"], comment["body"], comment["author"]["kind"]) == ("comment_created", "Measured?", "person")
    assert found["decisions"] == []
    assert found["since"] == comment["seq"]
    assert found["timed_out"] is False
    assert clock.pauses == []


def test_a_comment_made_while_it_waits_ends_the_wait(conn: Connection, sam: Store, artifact: str) -> None:
    clock = Clock(lambda: ana(conn).comment(artifact, PASSAGE, "Measured?"))

    found = wait(sam, clock, artifact_id=artifact, lasting=timedelta(seconds=30))

    assert [c["body"] for c in found["comments"]] == ["Measured?"]  # type: ignore[attr-defined]
    assert clock.pauses == [POLL_EVERY.total_seconds()]


def test_nothing_coming_times_out_with_the_cursors_moved_past_what_it_read(sam: Store, artifact: str) -> None:
    sam.comment(artifact, PASSAGE, "Batching saves a call.")
    clock = Clock()

    found = wait(sam, clock, artifact_id=artifact, lasting=timedelta(seconds=3))

    assert (found["comments"], found["decisions"], found["timed_out"]) == ([], [], True)
    # Its own comment never ends a wait, and the next one starts past it.
    assert found["since"] == 1
    assert clock.now == 3


def test_the_next_wait_starts_where_the_last_ended(conn: Connection, sam: Store, artifact: str) -> None:
    ana(conn).comment(artifact, PASSAGE, "Measured?")
    first = wait(sam, Clock(), artifact_id=artifact)

    again = wait(
        sam,
        Clock(),
        artifact_id=artifact,
        since=int(str(first["since"])),
        lasting=timedelta(seconds=1),
    )

    assert again["timed_out"] is True


def test_a_comment_on_another_artifact_does_not_end_a_wait_on_this_one(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    other = str(sam.publish(title="Search", content_type="text/markdown", content="Index nightly.")["artifact_id"])
    ana(conn).comment(other, None, "Why nightly?")

    found = wait(sam, Clock(), artifact_id=artifact, lasting=timedelta(seconds=2))

    assert found["timed_out"] is True
    everywhere = wait(sam, Clock(), lasting=timedelta(seconds=2))
    assert [c["body"] for c in everywhere["comments"]] == ["Why nightly?"]  # type: ignore[attr-defined]


def test_an_answer_to_a_decision_ends_the_wait(conn: Connection, sam: Store, artifact: str) -> None:
    asked = str(
        Decisions(sam).ask(artifact, "Which first?", [Option("Batch"), Option("Pool")], asked=["ana"])["decision_id"],
    )
    Decisions(ana(conn)).answer(asked, ["o2"], "The pool.")

    found = wait(sam, Clock(), artifact_id=artifact)

    [answered] = changes(found, "decisions")
    assert (answered["kind"], answered["choices"], answered["note"]) == ("decision_answered", ["o2"], "The pool.")
    assert found["comments"] == []
    assert found["decisions_since"] == answered["seq"]


def test_people_see_the_agent_waiting_until_the_wait_is_done(conn: Connection, sam: Store, artifact: str) -> None:
    reader = Presence(ana(conn))
    seen: list[object] = []
    clock = Clock(lambda: seen.extend(p["activity"] for p in reader.present(artifact)))

    wait(sam, clock, artifact_id=artifact, lasting=timedelta(seconds=2))
    # The MCP server notes the call once it returns, as completing the wait.
    noted(sam, completes=Activity.WAITING)

    assert seen == ["waiting"]
    assert [p["activity"] for p in reader.present(artifact)] == ["here"]


def test_a_wait_on_an_artifact_out_of_reach_is_refused(conn: Connection, agent: MakeAgent, artifact: str) -> None:
    elsewhere = agent(namespace="canopy/other")

    with pytest.raises(Refused) as caught:
        wait(elsewhere, Clock(), artifact_id=artifact)

    assert caught.value.code == Code.OUT_OF_SCOPE
    del conn


def test_a_waits_last_look_answers_with_nothing_before_its_time_is_up(sam: Store, artifact: str) -> None:
    waiting = Wait(artifact_id=artifact, clock=Clock())

    assert waiting.look(sam) is None
    found = waiting.look(sam, last=True)

    assert found is not None
    assert found["timed_out"] is True


def test_wait_from_pending_sees_feedback_skipped_while_archived_once(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    reader = ana(conn)
    live = str(sam.publish(title="Open", content_type="text/html", content=PAGE)["artifact_id"])
    for page in (artifact, live):
        reader.comment(page, None, "Ready?")
        asked = Decisions(sam).ask(page, "Which?", [Option("One"), Option("Two")])
        Decisions(reader).answer(str(asked["decision_id"]), ["o1"])
    sam.delete_artifact(artifact)
    start = pending(sam)
    assert (start["since"], start["decisions_since"]) == (1, 2)
    waiting = Wait(since=int(str(start["since"])), decisions_since=int(str(start["decisions_since"])), clock=Clock())
    assert waiting.look(sam) is None

    sam.restore_artifact(artifact)

    found = waiting.look(sam)
    assert found is not None
    assert [c["artifact_id"] for c in changes(found, "comments")] == [artifact]
    assert [d["artifact_id"] for d in changes(found, "decisions")] == [artifact]
    assert waiting.look(sam) is None


def test_a_wait_only_passes_events_on_its_own_artifact(conn: Connection, sam: Store, artifact: str) -> None:
    other = str(sam.publish(title="Other", content_type="text/html", content=PAGE)["artifact_id"])
    reader = ana(conn)
    decisions = Decisions(sam)

    def review(page: str) -> None:
        reader.comment(page, None, page)
        question = decisions.ask(page, "Ready?", [Option("Yes"), Option("No")], asked=["ana"])
        Decisions(reader).answer(str(question["decision_id"]), ["o1"], page)

    review(other)
    empty = Wait(artifact_id=artifact).look(sam, last=True)
    assert empty
    assert (empty["since"], empty["decisions_since"]) == (0, 0)
    review(artifact)
    found = Wait(artifact_id=artifact).look(sam, last=True)
    assert found
    assert [c["body"] for c in changes(found, "comments")] == [artifact]
    assert [d["note"] for d in changes(found, "decisions")] == [artifact]

    since, answers = int(str(found["since"])), int(str(found["decisions_since"]))
    again = Wait(artifact_id=artifact, since=since, decisions_since=answers).look(sam, last=True)
    assert again
    assert again["timed_out"]
    assert (again["since"], again["decisions_since"]) == (since, answers)
    comment, end = sam.feed(since=since)
    assert comment["body"] == other
    assert sam.feed(since=int(str(end["through"]))) == [end]
    asked, answered, finish = decisions.feed(since=answers)
    assert isinstance(asked, dict)
    assert asked["artifact_id"] == other
    assert isinstance(answered, dict)
    assert answered["note"] == other
    assert isinstance(finish, dict)
    assert decisions.feed(since=finish["through"]) == [finish]


def test_a_wait_after_expiry_hears_the_next_comment_and_decision(conn: Connection, sam: Store, artifact: str) -> None:
    def resume(answer: Mapping[str, object]) -> dict[str, object]:
        waiting = Wait(since=int(str(answer["since"])), decisions_since=int(str(answer["decisions_since"])))
        result = waiting.look(sam, last=True)
        assert result
        return result

    with conn.transaction(force_rollback=True):
        # A real cursor from the second month is much larger than any event number on this instance.
        conn.execute("UPDATE feed_start SET started_on = current_date - 31")
        sam.comment(artifact, None, "Ready for review.")
        question = Decisions(sam).ask(artifact, "Ready?", [Option("Yes"), Option("No")], asked=["ana"])
        first = Wait().look(sam, last=True)
        assert first
        assert int(str(first["since"])) > 2**32
        conn.execute("UPDATE feed_start SET started_on = current_date - 62")
        conn.execute("UPDATE feed_positions SET kept_on = current_date - 31")
        sam.delete_artifact(artifact)
        empty = resume(first)
        assert empty["timed_out"]
        assert empty["expired_cursors"] == ["decisions_since", "since"]
        assert (empty["since"], empty["decisions_since"]) == (0, 0)

        sam.restore_artifact(artifact)
        reader = ana(conn)
        reader.comment(artifact, None, "Reviewed.")
        Decisions(reader).answer(str(question["decision_id"]), ["o1"], "Ship it.")
        again = resume(empty)
        assert [c["body"] for c in changes(again, "comments")] == ["Reviewed."]
        assert [d["note"] for d in changes(again, "decisions")] == ["Ship it."]
        assert "expired_cursors" not in again
        assert resume(again)["timed_out"]
