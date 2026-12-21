"""Receipts: what became of a person's comment, from what the server sees agents do (REQUIREMENTS U18).

A person who comments and waits wants to know whether it reached anyone. Each thread whose newest word is a person's
has a receipt of three steps, each the time it happened or None, every one observed and none asked of the agent:

- **seen**: an agent's call read the thread since that comment, through `thread_list`, `comment_feed`, or
  `feedback_wait` (`saw`);
- **working**: a version was published since it, or an agent is replying in the thread now;
- **done**: an agent wrote in the thread since it, or resolved it.

A later step implies the earlier, so a step reached is never shown unreached before it. A receipt is the moment's view,
derived on reading; it is in no feed (D011), and only when a thread was last seen is kept, on the thread. A decision
keeps when an agent last read its answers the same way (`saw_answers`), so the next session finds those none has read
(louvre.core.pending).
"""

from collections.abc import Iterable
from datetime import datetime

from louvre.core.store import Row, Store, Via, iso


def saw(store: Store, thread_ids: Iterable[str]) -> None:
    """Note that an agent's call, through `store`, read the threads `thread_ids`; a person's notes nothing.

    A thread is written only when a person has commented in it since an agent last saw it, so reading over and over
    writes nothing.
    """
    author = store.scope.author
    ids = sorted(set(thread_ids))
    if store.scope.via != Via.MCP or author.kind != "agent" or not ids:
        return
    with store.writing():
        store.connection.execute(
            "UPDATE threads t SET seen_at = now() WHERE t.id = ANY(%s) AND (t.seen_at IS NULL OR t.seen_at < ("
            " SELECT max(c.created_at) FROM comments c JOIN authors w ON w.id = c.author_id"
            " WHERE c.thread_id = t.id AND w.kind = 'person'))",
            (ids,),
        )


def saw_answers(store: Store, decision_ids: Iterable[str]) -> None:
    """Note that an agent's call, through `store`, read the answers to the decisions `decision_ids`, as `saw` does.

    A decision is written only when a person has answered it since an agent last saw it.
    """
    author = store.scope.author
    ids = sorted(set(decision_ids))
    if store.scope.via != Via.MCP or author.kind != "agent" or not ids:
        return
    with store.writing():
        store.connection.execute(
            "UPDATE decisions d SET seen_at = now() WHERE d.id = ANY(%s) AND (d.seen_at IS NULL OR d.seen_at < ("
            " SELECT max(x.answered_at) FROM answers x WHERE x.decision_id = d.id))",
            (ids,),
        )


def of(store: Store, artifact_id: str) -> dict[str, dict[str, str | None]]:
    """Give each thread on an artifact whose newest comment is a person's its receipt.

    Returns:
        By thread id, `seen_at`, `working_at`, and `done_at`, each a time or None.

    Raises:
        Refused: `not_found` or `out_of_scope` for the artifact.
    """
    with store.reading():
        store.artifact_row(artifact_id)
        conn = store.connection
        threads = conn.execute(
            "SELECT t.id, t.seen_at, max(c.created_at) FILTER (WHERE w.kind = 'person') AS person_at,"
            " max(c.created_at) AS newest_at FROM threads t JOIN comments c ON c.thread_id = t.id"
            " JOIN authors w ON w.id = c.author_id WHERE t.artifact_id = %s GROUP BY t.id",
            (artifact_id,),
        ).fetchall()
        versions = [
            _time(r["created_at"])
            for r in conn.execute("SELECT created_at FROM versions WHERE artifact_id = %s", (artifact_id,)).fetchall()
        ]
        agents = conn.execute(
            "SELECT c.thread_id, c.created_at AS at FROM comments c JOIN threads t ON t.id = c.thread_id"
            " JOIN authors w ON w.id = c.author_id WHERE t.artifact_id = %(a)s AND w.kind = 'agent'"
            " UNION ALL SELECT ch.thread_id, ch.at FROM changes ch JOIN threads t ON t.id = ch.thread_id"
            " JOIN authors w ON w.id = ch.author_id"
            " WHERE t.artifact_id = %(a)s AND w.kind = 'agent' AND ch.kind = 'thread_resolved'",
            {"a": artifact_id},
        ).fetchall()
        replying = conn.execute(
            "SELECT thread_id, since FROM presence WHERE artifact_id = %s AND activity = 'replying'"
            " AND expires_at > now()",
            (artifact_id,),
        ).fetchall()
    return {
        str(t["id"]): _receipt(t, versions, agents, replying)
        for t in threads
        if t["person_at"] is not None and t["person_at"] == t["newest_at"]
    }


def _receipt(
    thread: Row,
    versions: Iterable[datetime],
    agents: Iterable[Row],
    replying: Iterable[Row],
) -> dict[str, str | None]:
    after = _time(thread["person_at"])
    done = _first(at for r in agents if r["thread_id"] == thread["id"] and (at := _time(r["at"])) > after)
    working = _first(
        [
            *(at for at in versions if at > after),
            *(_time(r["since"]) for r in replying if r["thread_id"] == thread["id"]),
        ],
    )
    seen_at = thread["seen_at"]
    seen = _time(seen_at) if seen_at is not None and _time(seen_at) >= after else None
    # A later step implies the earlier: what was done was worked on, and what was worked on was seen.
    working = _first(at for at in (working, done) if at is not None)
    seen = _first(at for at in (seen, working) if at is not None)
    return {"seen_at": iso(seen), "working_at": iso(working), "done_at": iso(done)}


def _first(times: Iterable[datetime]) -> datetime | None:
    return min(times, default=None)


def _time(value: object) -> datetime:
    assert isinstance(value, datetime)  # noqa: S101  (a timestamptz column reads as a datetime)
    return value
