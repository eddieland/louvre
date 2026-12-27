"""A feed position follows its reader across pages, retries and a server upgrade."""

from unittest import mock

from louvre.core import db
from louvre.core.db import Connection
from tests.conftest import MakeAgent


def test_an_old_sequence_cursor_still_starts_after_the_event_it_passed(
    conn: Connection,
    agent: MakeAgent,
) -> None:
    # Run the real upgrade in an isolated schema. In the old feed a subscriber passed every event up to a seq,
    # including the ones in another namespace. Keep those integers free even after issuing new cursors.
    with conn.transaction(force_rollback=True):
        conn.execute("CREATE SCHEMA before_positions")
        conn.execute("SET LOCAL search_path TO before_positions")
        prior = [m for m in db.migrations() if m[0] < 20]
        with mock.patch.object(db, "migrations", autospec=True, return_value=prior):
            db.migrate(conn)
        # The two migration runs share this test's outer transaction. Model the earlier installation time.
        conn.execute("UPDATE schema_migrations SET applied_at = now() - interval '1 day'")
        other = agent(namespace="elsewhere")
        away = str(other.publish(title="Away", content_type="text/html", content="A")["artifact_id"])
        other.comment(away, None, "Out of scope.")
        worker = agent()
        live = str(worker.publish(title="Live", content_type="text/html", content="B")["artifact_id"])
        hidden = str(worker.publish(title="Hidden", content_type="text/html", content="C")["artifact_id"])
        old = int(str(worker.comment(live, None, "Read before upgrade.")["seq"]))
        worker.comment(hidden, None, "Unseen.")
        worker.delete_artifact(hidden)

        db.migrate(conn)
        worker.comment(live, None, "New.")
        *fresh, end = worker.feed()
        assert [row["body"] for row in fresh] == ["Read before upgrade.", "New."]
        assert int(str(end["through"])) > old
        new, continued = worker.feed(since=old)
        assert new == fresh[1]
        assert continued == end
        worker.restore_artifact(hidden)
        restored, last = worker.feed(since=int(str(continued["through"])))
        assert restored["body"] == "Unseen."
        assert worker.feed(since=int(str(last["through"]))) == [last]


def test_a_page_break_can_split_a_restored_batch_even_on_the_first_read(agent: MakeAgent) -> None:
    worker = agent()
    one, two, live = [
        str(worker.publish(title=title, content_type="text/html", content="Page")["artifact_id"])
        for title in ("First", "Second", "Still here")
    ]
    for page, body in [(one, "A"), (two, "B"), (one, "C")]:
        worker.comment(page, None, body)
    worker.set_archived([two, one], archived=True)
    worker.comment(live, None, "Live")
    worker.set_archived([two, one], archived=False)
    worker.comment(one, None, "New")

    first, second, cursor = worker.feed(limit=2)
    assert [first["body"], second["body"]] == ["Live", "A"]
    *rest, end = worker.feed(since=int(str(cursor["through"])))
    assert [event["body"] for event in rest] == ["B", "C", "New"]
    assert worker.feed(since=int(str(end["through"]))) == [end]
