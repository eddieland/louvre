"""The wake: a write that commits ends the waits listening for it, whichever thread makes it, and none is lost."""

import asyncio
import threading
from collections.abc import Collection
from typing import Final
from unittest import mock

import pytest
from canopy_artifacts.contract.refusals import Refused

from louvre.core import accounts, db
from louvre.core.db import Connection
from louvre.core.store import Store
from louvre.core.wake import Listener, Wake
from tests.conftest import MakeAgent, person

#: How long a wait is asked to last: past any test's deadline, so only a wake ends it.
LONG: Final = 60.0
#: How long a wait that is woken may take to end, in seconds.
DEADLINE: Final = 5.0


async def ended(listener: Listener) -> None:
    """Wait for a write, failing the test if none ends the wait in time."""
    async with asyncio.timeout(DEADLINE):
        await listener.wait(LONG)


def test_a_write_in_another_thread_ends_the_wait() -> None:
    wake = Wake()

    async def waits() -> None:
        async with wake.listening("a_1") as listener:
            waiting = asyncio.create_task(ended(listener))
            await asyncio.sleep(0)
            threading.Thread(target=wake.notify, args=({"a_1"},)).start()
            await waiting

    asyncio.run(waits())


def test_a_write_between_the_read_and_the_wait_still_ends_it() -> None:
    wake = Wake()

    async def waits() -> None:
        async with wake.listening("a_1") as listener:
            listener.clear()
            # Here the wait's read ends, and the write it could not see commits.
            await asyncio.to_thread(wake.notify, {"a_1"})
            await ended(listener)

    asyncio.run(waits())


@pytest.mark.parametrize(
    ("listened", "written", "wakes"),
    [
        ("a_1", {"a_1"}, True),
        ("a_1", {"a_2", "a_1"}, True),
        ("a_1", {"a_2"}, False),
        # One that listens to every artifact, and a write that did not say which it reached.
        (None, {"a_2"}, True),
        ("a_1", set[str](), True),
    ],
)
def test_a_write_wakes_who_listens_to_its_artifact(listened: str | None, written: set[str], *, wakes: bool) -> None:
    wake = Wake()

    async def told() -> bool:
        async with wake.listening(listened) as listener:
            with mock.patch.object(listener, "wake", autospec=True) as woken:
                wake.notify(written)
            return woken.called

    assert asyncio.run(told()) is wakes


def test_a_listener_hears_from_then_on_only_of_what_it_narrows_to() -> None:
    wake = Wake()

    async def told(written: str) -> bool:
        async with wake.listening(None) as listener:
            listener.listens = frozenset({"b_1", "a_1"})
            with mock.patch.object(listener, "wake", autospec=True) as woken:
                wake.notify({written})
            return woken.called

    assert [asyncio.run(told(i)) for i in ("b_1", "a_1", "a_2")] == [True, True, False]


def test_nobody_is_told_once_they_stop_listening() -> None:
    wake = Wake()

    async def told() -> bool:
        async with wake.listening("a_1") as listener:
            pass
        with mock.patch.object(listener, "wake", autospec=True) as woken:
            wake.notify({"a_1"})
            return woken.called

    assert not asyncio.run(told())


def test_a_client_that_leaves_ends_the_wait() -> None:
    async def waits() -> bool:
        said = iter(["http.request", "http.disconnect"])

        async def receive() -> dict[str, object]:
            await asyncio.sleep(0)
            return {"type": next(said)}

        async with Wake().listening("a_1", receive) as listener:
            await ended(listener)
            return listener.gone

    assert asyncio.run(waits())


def test_a_closed_wake_ends_every_wait_and_those_to_come() -> None:
    wake = Wake()

    async def waits() -> None:
        async with wake.listening("a_1") as listener:
            waiting = asyncio.create_task(ended(listener))
            await asyncio.sleep(0)
            wake.close()
            await waiting
            listener.clear()
            await ended(listener)

    asyncio.run(waits())


def test_a_store_wakes_once_its_write_has_committed_and_never_for_one_that_did_not(
    database_url: str,
    conn: Connection,
    agent: MakeAgent,
) -> None:
    artifact = str(agent().publish(title="R", content_type="text/markdown", content="# R")["artifact_id"])
    seen: list[tuple[set[str], int]] = []

    def told(_wake: Wake, artifact_ids: Collection[str]) -> None:
        # Read on a connection of its own, as whoever is woken reads.
        with db.connect(database_url) as other:
            row = other.execute("SELECT count(*) AS n FROM comments").fetchone()
        assert row is not None
        seen.append((set(artifact_ids), int(str(row["n"]))))

    ana = Store(conn, accounts.person_scope(person(conn, "ana")), wake=Wake())
    with mock.patch.object(Wake, "notify", autospec=True, side_effect=told):
        # A write within another commits with it, so it says nothing of its own.
        with ana.writing():
            ana.comment(artifact, None, "One.")
        # One refused as it writes rolls back, and there is nothing to read.
        with pytest.raises(Refused):
            ana.resolve("t_missing", resolved=True)

    assert seen == [({artifact}, 1)]
