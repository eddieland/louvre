"""A feed position follows its reader across pages, retries and a server upgrade."""

from unittest import mock

from louvre.core import db
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.wait import Wait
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
        # Write the old archive shape directly, before restore times were kept.
        conn.execute("UPDATE artifacts SET deleted_at = now() WHERE id = %s", (hidden,))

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


def test_keep_cursors_for_thirty_days_then_warn_and_restart_at_zero(
    conn: Connection,
    agent: MakeAgent,
) -> None:
    worker = agent()
    decisions = Decisions(worker)
    page = str(worker.publish(title="Review", content_type="text/html", content="Page")["artifact_id"])

    def send(label: str) -> None:
        worker.comment(page, None, label)
        decisions.ask(page, label, [Option("Yes"), Option("No")])

    # Advance the installation clock as well as the age of its saved positions.
    with conn.transaction(force_rollback=True):
        send("First")
        start = Wait().look(worker, last=True)
        assert start
        assert (start["since"], start["decisions_since"]) == (1, 1)
        conn.execute("UPDATE feed_positions SET kept_on = current_date - 30")
        assert worker.feed(since=1) == [{"kind": "end", "through": 1}]
        assert decisions.feed()[-1] == {"kind": "end", "through": 1}
        assert not conn.execute("SELECT FROM feed_positions WHERE kept_on <> current_date").fetchall()
        conn.execute("UPDATE feed_start SET started_on = current_date - 31")
        conn.execute("UPDATE feed_positions SET kept_on = current_date - 31")
        send("Next")
        comment, continued = worker.feed(since=1, limit=1)
        assert comment["body"] == "First"
        through = int(str(continued["through"]))
        assert through > 1
        assert continued == {"kind": "end", "through": through, "cursor_expired": True}
        assert not conn.execute("SELECT FROM feed_positions WHERE position = 1").fetchall()
        # Cleaning up a much busier subscription must not change this reader's next number.
        conn.execute(
            "INSERT INTO feed_positions (stream, position, high, missed, kept_on)"
            " VALUES ('other', 100000, 100000, '{}', current_date - 31)",
        )
        event, end = decisions.feed(since=1, limit=1)
        assert not conn.execute("SELECT FROM feed_positions WHERE stream = 'other'").fetchall()
        assert isinstance(event, dict)
        assert event["question"] == "First"
        assert end == continued
        # Retrying the replay is stable. Its warning clears on the next page.
        assert worker.feed(since=1, limit=1) == [comment, continued]
        second, finish = worker.feed(since=through)
        assert second["body"] == "Next"
        assert "cursor_expired" not in finish
        next_event, last = decisions.feed(since=through)
        assert isinstance(next_event, dict)
        assert next_event["question"] == "Next"
        assert last == finish
        kept = int(str(finish["through"]))
        waited = Wait(since=1, decisions_since=kept).look(worker, last=True)
        assert waited
        assert waited["expired_cursors"] == ["since"]
        assert waited["decisions_since"] == kept
