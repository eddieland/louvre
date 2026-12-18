"""Purging what people archived: only what was archived before the cutoff, and only the bytes no file names."""

from datetime import UTC, datetime, timedelta
from typing import Final

from louvre.core import accounts
from louvre.core.db import Connection
from louvre.core.files import File, Type
from louvre.core.purge import plan, purge
from louvre.core.store import Store
from tests.conftest import MakeAgent, person

#: The smallest PNG: one transparent pixel.
PIXEL: Final = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b4944415478da6360"
    "00020000050001e9fadcd80000000049454e44ae426082",
)
#: A file two artifacts both carry, kept once.
SHARED: Final = File("data.csv", Type.CSV, b"region,p95\nus-east,410\n")
#: A page that names its files.
PAGE: Final = '<img src="p95.png" alt="p95"><a href="data.csv">The data</a>'


def test_a_purge_removes_only_what_was_archived_before_the_cutoff(agent: MakeAgent, conn: Connection) -> None:
    worker = agent()
    old = str(
        worker.publish(
            title="Old",
            content_type="text/html",
            content=PAGE,
            files=(File("p95.png", Type.PNG, PIXEL), SHARED),
        )["artifact_id"],
    )
    recent = str(worker.publish(title="Recent", content_type="text/html", content=PAGE, files=(SHARED,))["artifact_id"])
    kept = str(worker.publish(title="Kept", content_type="text/html", content=PAGE)["artifact_id"])
    sam = Store(conn, accounts.person_scope(person(conn, "sam", "Sam Okafor")))
    sam.comment(old, None, "Gone with it.")
    sam.delete_artifact(old)
    sam.delete_artifact(recent)
    now = datetime.now(UTC)
    conn.execute("UPDATE artifacts SET deleted_at = %s WHERE id = %s", (now - timedelta(days=40), old))
    cutoff = now - timedelta(days=30)

    planned = plan(conn, cutoff)
    purged = purge(conn, cutoff)

    assert [a.id for a in planned.artifacts] == [old]
    assert (planned.blobs, planned.size) == (1, len(PIXEL))
    assert purged == planned
    assert conn.execute("SELECT id FROM artifacts ORDER BY title").fetchall() == [{"id": kept}, {"id": recent}]
    assert conn.execute("SELECT count(*) AS n FROM threads").fetchone() == {"n": 0}
    assert conn.execute("SELECT count(*) AS n FROM blobs").fetchone() == {"n": 1}
    assert plan(conn, cutoff).artifacts == []
    sam.restore_artifact(recent)


def test_a_plan_changes_nothing(agent: MakeAgent, conn: Connection) -> None:
    worker = agent()
    artifact = str(worker.publish(title="Old", content_type="text/html", content=PAGE, files=(SHARED,))["artifact_id"])
    sam = Store(conn, accounts.person_scope(person(conn, "sam", "Sam Okafor")))
    sam.delete_artifact(artifact)

    planned = plan(conn, datetime.now(UTC) + timedelta(days=1))

    assert [a.title for a in planned.artifacts] == ["Old"]
    assert planned.blobs == 1
    sam.restore_artifact(artifact)
