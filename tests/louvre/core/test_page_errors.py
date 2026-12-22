"""What a page threw as it ran is recorded once a version, held to a bound, and read by its agent, who is then told."""

from typing import Final

import pytest
from canopy_artifacts.contract.refusals import Code, Refused

from louvre.core import accounts, page_errors
from louvre.core.db import Connection
from louvre.core.page_errors import MOST, Kind
from louvre.core.store import Store
from louvre.core.wait import Waiting
from tests.conftest import BASE_URL, MakeAgent, person

#: A page whose chart throws.
PAGE: Final = "<h1>Latency</h1><script>draw()</script>"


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
    return str(sam.publish(title="Latency", content_type="text/html", content=PAGE)["artifact_id"])


def test_an_error_is_recorded_once_and_its_agent_reading_it_is_told(
    conn: Connection,
    sam: Store,
    artifact: str,
) -> None:
    reader = ana(conn)

    first = page_errors.record(reader, artifact, 1, Kind.ERROR, "draw is not defined", where="line 1:9")
    again = page_errors.record(reader, artifact, 1, Kind.ERROR, "draw is not defined", where="line 1:9")
    unread = page_errors.of(reader, artifact)
    read = page_errors.of(sam, artifact, 1)

    assert (first, again) == (True, False)
    errors = read["errors"]
    assert isinstance(errors, list)
    assert [(e["kind"], e["message"], e["where"]) for e in errors] == [("error", "draw is not defined", "line 1:9")]
    assert unread["errors"][0]["told_at"] is None  # type: ignore[index]
    assert page_errors.of(reader, artifact)["errors"][0]["told_at"] is not None  # type: ignore[index]


def test_a_version_records_at_most_its_bound(conn: Connection, artifact: str) -> None:
    reader = ana(conn)

    recorded = [page_errors.record(reader, artifact, 1, Kind.REFUSED, f"img-src refused {n}") for n in range(MOST + 1)]

    assert recorded == [True] * MOST + [False]


def test_a_version_it_does_not_have_is_refused(conn: Connection, artifact: str) -> None:
    with pytest.raises(Refused) as refused:
        page_errors.record(ana(conn), artifact, 9, Kind.ERROR, "x")

    assert refused.value.code == Code.NOT_FOUND


def test_a_waiting_agent_learns_the_error_its_page_threw(conn: Connection, sam: Store, artifact: str) -> None:
    page_errors.record(ana(conn), artifact, 1, Kind.ERROR, "draw is not defined")

    found = Waiting(sam).wait(artifact_id=artifact)
    again = Waiting(sam, pause=lambda _s: None, clock=iter([0.0, 0.0, 99.0]).__next__).wait(
        artifact_id=artifact,
        errors_since=int(str(found["errors_since"])),
    )

    errors = found["errors"]
    assert isinstance(errors, list)
    assert [e["message"] for e in errors] == ["draw is not defined"]
    assert found["timed_out"] is False
    assert (again["errors"], again["timed_out"]) == ([], True)
