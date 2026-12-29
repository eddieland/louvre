"""A read-only preview of a cleanup across every version and namespace."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256

from louvre.core import accounts
from louvre.core.archive import Selection
from louvre.core.boards import Boards, Framed
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.files import File, Type
from louvre.core.purge import plan
from louvre.core.store import Store
from tests.conftest import MakeAgent, person


def test_only_files_exclusive_to_the_candidates_count_once(agent: MakeAgent, conn: Connection) -> None:
    worker = agent()
    # An old version in another namespace, and an artifact archived exactly at the cutoff, both keep bytes.
    other = agent(namespace="workshop")
    exclusive = File("paper.txt", Type.TEXT, b"paper")
    active = File("thick.txt", Type.TEXT, b"thick")
    recent = File("thin.txt", Type.TEXT, b"thin")
    files = [exclusive, active, recent]
    old = str(worker.publish(title="Old", content_type="text/html", content="é", files=files)["artifact_id"])
    second = str(other.publish(title="Two", content_type="text/html", content="A", files=[exclusive])["artifact_id"])
    young = str(worker.publish(title="New", content_type="text/html", content="B", files=[recent])["artifact_id"])
    live = str(other.publish(title="Live", content_type="text/html", content="C", files=[active])["artifact_id"])
    other.publish(title="Live", content_type="text/html", content="D", artifact_id=live)
    worker.publish(title="Old", content_type="text/html", content="E", files=[exclusive], artifact_id=old)
    sam = Store(conn, accounts.person_scope(person(conn, "sam")))
    thread = str(sam.comment(old, None, "Resolved.")["thread_id"])
    sam.resolve(thread, resolved=True)
    sam.set_archived([old, second, young], archived=True)
    cutoff = datetime(2000, 1, 1, tzinfo=UTC)
    conn.execute("UPDATE artifacts SET deleted_at = %s WHERE id = ANY(%s)", (cutoff - timedelta(days=1), [old, second]))
    conn.execute("UPDATE artifacts SET deleted_at = %s WHERE id = %s", (cutoff, young))
    conn.execute("INSERT INTO blobs (sha256, data) VALUES (%s, %s)", (sha256(b"stray").hexdigest(), b"stray"))

    preview = plan(conn, cutoff)

    assert {a.id for a in preview.artifacts} == {old, second}
    assert sum(a.content_bytes for a in preview.artifacts) == 4
    assert [(b.size, b.archived) for b in preview.exclusive] == [(5, 3)]
    assert {b.sha256 for b in preview.shared} == {sha256(f.data).hexdigest() for f in [active, recent]}
    assert conn.execute("SELECT count(*) AS n FROM blobs").fetchone() == {"n": 4}
    assert conn.execute("SELECT count(*) AS n FROM threads").fetchone() == {"n": 1}
    assert plan(conn, cutoff) == preview
    sam.restore_artifact(old)
    assert not plan(conn, cutoff).exclusive
    sam.delete_artifact(old)
    assert [a.id for a in plan(conn, cutoff).artifacts] == [second]


def test_references_and_open_reviews_keep_their_artifacts(agent: MakeAgent, conn: Connection) -> None:
    worker = agent()
    file = File("ink.txt", Type.TEXT, b"ink")
    framed, asked, discussed, free = [
        str(worker.publish(title=title, content_type="text/html", content="I", files=[file])["artifact_id"])
        for title in ["Study", "Choice", "Draft", "Notes"]
    ]
    tile = Framed(framed, "Phone", 390, 844)
    layout = Boards(worker)
    active = str(layout.publish(title="Live", rows=[[tile]])["board_id"])
    archived = str(layout.publish(title="Shelved", rows=[[tile, tile]])["board_id"])
    worker.comment(discussed, None, "Keep this.")
    Decisions(worker).ask(asked, "Which?", [Option("One"), Option("Two")])
    Selection(artifact_ids=[framed, asked, discussed, free], board_ids=[archived]).change(worker, archived=True)

    preview = plan(conn, datetime.now(UTC) + timedelta(days=1))

    assert [a.id for a in preview.artifacts] == [free]
    assert [b.id for b in preview.boards] == [archived]
    assert preview.boards[0].targets == {framed: 2}
    assert preview.boards[0].layout_bytes > 0
    blocked = {a.id: a for a in preview.blocked}
    assert blocked[framed].references == {active: 1, archived: 2}
    assert blocked[asked].open_decisions == blocked[discussed].open_threads == 1
    assert not preview.exclusive
    assert preview.shared[0].size == 3
    assert conn.execute("SELECT count(*) AS n FROM board_records").fetchone() == {"n": 2}
