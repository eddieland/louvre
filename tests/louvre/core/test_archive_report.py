"""Counts across batches. A frame is a reference even when the board itself no longer shows."""

from datetime import UTC, datetime
from hashlib import sha256
from unittest import mock

from psycopg.pq import TransactionStatus

from louvre.core import accounts, archive_report
from louvre.core.archive_report import inspect_archive
from louvre.core.boards import Boards, Framed
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.files import File, Type
from louvre.core.store import Store
from tests.conftest import MakeAgent, person


def test_a_report_counts_each_reference_and_each_blob_once(agent: MakeAgent, conn: Connection) -> None:
    worker = agent()
    sam = Store(conn, accounts.person_scope(person(conn, "sam")))
    shared = File("shared.txt", Type.TEXT, b"shared")
    old = File("old.txt", Type.TEXT, b"old")
    first = worker.publish(title="É", content_type="text/html", content="é", files=[old, shared])
    artifact = str(first["artifact_id"])
    worker.publish(title="É", content_type="text/html", content="III", files=[old], artifact_id=artifact)
    other = str(worker.publish(title="Other", content_type="text/html", content="I", files=[old])["artifact_id"])
    # The shared blob is named only on an older version of a live artifact in another namespace.
    another = agent(namespace="elsewhere")
    active = str(another.publish(title="Live", content_type="text/html", content="I", files=[shared])["artifact_id"])
    another.publish(title="Live", content_type="text/html", content="II", artifact_id=active)
    tile = Framed(artifact, "Phone", 390, 844)
    board = str(Boards(worker).publish(title="Study", rows=[[tile, tile]])["board_id"])
    thread = str(sam.comment(artifact, None, "One.")["thread_id"])
    sam.reply(thread, "Two.")
    decision = Decisions(worker).ask(artifact, "Which?", [Option("One"), Option("Two")])
    Decisions(sam).answer(str(decision["decision_id"]), ["o1"])
    sam.delete_artifact(artifact)
    sam.delete_artifact(other)
    since = datetime(2000, 12, 1, tzinfo=UTC)
    conn.execute("UPDATE artifacts SET deleted_at = %s WHERE id = %s", (since, artifact))
    orphan = sha256(b"lost").hexdigest()
    conn.execute("INSERT INTO blobs (sha256, data) VALUES (%s, %s)", (orphan, b"lost"))

    report = inspect_archive(conn)

    entry, second = report.entries
    assert (entry.id, entry.since, entry.versions, entry.content_bytes) == (artifact, since, 2, 5)
    assert entry.references == {board: 2}
    assert (entry.decisions, entry.answers, entry.open_decisions, entry.open_threads) == (1, 1, 1, 1)
    assert (entry.threads, entry.comments, entry.files, entry.blobs, entry.file_bytes) == (1, 2, 3, 2, 9)
    by_hash = {b.sha256: b for b in report.blobs}
    only = by_hash[sha256(old.data).hexdigest()]
    live = by_hash[sha256(shared.data).hexdigest()]
    assert (only.archived, only.active, only.size, only.since) == (3, 0, 3, second.since)
    assert (live.archived, live.active, live.size, live.since) == (1, 1, 6, None)
    assert (by_hash[orphan].size, by_hash[orphan].artifacts, by_hash[orphan].since) == (4, [], None)
    with mock.patch.object(archive_report, "_BATCH", 1):
        assert inspect_archive(conn) == report
    assert conn.info.transaction_status == TransactionStatus.IDLE
    sam.restore_artifact(artifact)
    assert len(inspect_archive(conn).entries) == 1


def test_a_missing_target_is_distinct_from_an_archived_one(agent: MakeAgent, conn: Connection) -> None:
    worker = agent()
    page = str(worker.publish(title="Old", content_type="text/html", content="I")["artifact_id"])
    frame = Framed(page, "Phone", 390, 844)
    board = Boards(worker).publish(title="Study", rows=[[frame, frame]])
    worker.delete_artifact(page)
    # A board retains the id even if the artifact has since gone for good.
    conn.execute("UPDATE boards SET frames = jsonb_set(frames, '{0,artifact_id}', '\"missing\"')")
    report = inspect_archive(conn)
    assert report.dangling == [(board["board_id"], "missing")]
    assert report.entries[0].references == {board["board_id"]: 1}
