"""Receipts: what became of a person's comment, from what the server sees agents do (REQUIREMENTS U18).

A person who comments and waits wants to know whether it reached anyone. Each thread whose newest word is a person's
has a receipt of three steps, each the time it happened or None, every one observed and none asked of the agent:

- **seen**: an agent's call read the thread since that comment, through `thread_list`, `comment_feed`,
  `feedback_wait`, or `edits_read` (`saw`);
- **working**: a version was published since it, or an agent is at work on it now (louvre.core.presence.at_work): it
  read it, or knew of it, before it said it is replying in the thread or revising the page, and has not gone quiet;
- **done**: an agent wrote in the thread since it, or resolved it.

Where every agent that was given the thread has had its time and left it unanswered, and none is at work on it, the
receipt says so too, `left`: who read it last, and when, for the next agent that asks what waits is given it
(louvre.core.pending).

A later step implies the earlier, so a step reached is never shown unreached before it. A receipt is the moment's view,
derived on reading; it is in no feed (D011), and only when a thread was last seen is kept, on the thread, and which
agents were given it (louvre.core.holds). A decision keeps when an agent last read its answers the same way
(`saw_answers`), so the next session finds those none has read (louvre.core.pending).
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from typing import LiteralString

from louvre.core import holds
from louvre.core.presence import at_work
from louvre.core.store import Row, Store, Via, iso


def saw(
    store: Store,
    thread_ids: Iterable[str],
    through: Mapping[str, datetime] | None = None,
    *,
    given: bool = False,
) -> None:
    """Note that an agent's call, through `store`, read the threads `thread_ids`; a person's notes nothing.

    The agent then holds them, those it left before only where they are `given` to it (louvre.core.holds). A thread is
    written only when a person has commented in it since an agent last saw it, so reading over and over writes nothing.
    A thread is seen up to the newest comment its call read where `through` gives it, else up to now, which can pass a
    comment written while the call ran: `pending`, which finds unread threads by this mark alone, gives it, as a call
    that may take long after its read does (`fed`).
    """
    found = sorted(set(thread_ids))
    if not found or not _by_agent(store):
        return
    with store.writing():
        unread = _mark(
            store,
            found,
            through,
            "UPDATE threads t SET seen_at = coalesce(r.at, now())"
            " FROM unnest(%s::text[], %s::timestamptz[]) AS r(id, at)"
            " WHERE t.id = r.id AND (t.seen_at IS NULL OR t.seen_at < coalesce(r.at, now()) AND t.seen_at < ("
            " SELECT max(c.created_at) FROM comments c JOIN authors w ON w.id = c.author_id"
            " WHERE c.thread_id = t.id AND w.kind = 'person')) RETURNING t.id",
        )
        holds.give(store, found, found if given else unread)


def saw_answers(store: Store, decision_ids: Iterable[str], through: Mapping[str, datetime] | None = None) -> None:
    """Note that an agent's call, through `store`, read the answers to the decisions `decision_ids`, as `saw` does.

    A decision is written only when a person has answered it since an agent last saw it, and is seen up to the newest
    answer its call read where `through` gives it, else up to now. A feed's page can mark a decision seen past an
    answer on a later page; the agent paging it holds the cursor that reaches that answer.
    """
    found = sorted(set(decision_ids))
    if not found or not _by_agent(store):
        return
    with store.writing():
        _mark(
            store,
            found,
            through,
            "UPDATE decisions d SET seen_at = coalesce(r.at, now())"
            " FROM unnest(%s::text[], %s::timestamptz[]) AS r(id, at)"
            " WHERE d.id = r.id AND (d.seen_at IS NULL OR d.seen_at < coalesce(r.at, now()) AND d.seen_at < ("
            " SELECT max(x.answered_at) FROM answers x WHERE x.decision_id = d.id)) RETURNING d.id",
        )


def fed(store: Store, thread_ids: Iterable[str], seqs: Iterable[int]) -> dict[str, datetime]:
    """Find how far into each thread the comment feed read at `seqs` reaches, for `saw`.

    The feed's own times are to the millisecond, and would fall short of the comments they are of.

    Returns:
        By thread id, when the newest of its comments there was written.
    """
    return _reached(
        store,
        thread_ids,
        seqs,
        "SELECT ch.thread_id AS id, max(c.created_at) AS at FROM changes ch JOIN comments c ON c.id = ch.comment_id"
        " WHERE ch.thread_id = ANY(%s) AND ch.seq = ANY(%s) GROUP BY ch.thread_id",
    )


def fed_answers(store: Store, decision_ids: Iterable[str], seqs: Iterable[int]) -> dict[str, datetime]:
    """Find how far into each decision's answers the decision feed read at `seqs` reaches, for `saw_answers`.

    Returns:
        By decision id, when the newest of its answers there was given.
    """
    return _reached(
        store,
        decision_ids,
        seqs,
        "SELECT decision_id AS id, max(at) AS at FROM decision_events"
        " WHERE decision_id = ANY(%s) AND seq = ANY(%s) AND kind = 'decision_answered' GROUP BY decision_id",
    )


def of(store: Store, artifact_id: str) -> dict[str, dict[str, object]]:
    """Give each thread on an artifact whose newest comment is a person's its receipt.

    Returns:
        By thread id, `seen_at`, `working_at`, and `done_at`, each a time or None; and `left`, None but for an open
        thread that agents read and left: the last one's `name`, when it read it, `read_at`, and the newest `version`
        published since the comment, which may answer it, or None.

    Raises:
        Refused: `not_found` or `out_of_scope` for the artifact.
    """
    with store.reading():
        store.artifact_row(artifact_id)
        conn = store.connection
        threads = conn.execute(
            "SELECT t.id, t.state, t.seen_at, max(c.created_at) FILTER (WHERE w.kind = 'person') AS person_at,"
            " max(c.created_at) AS newest_at,"
            # What waits is told by the words still there, as `pending` tells it.
            " max(c.created_at) FILTER (WHERE w.kind = 'person' AND c.deleted_at IS NULL) AS asked_at,"
            " max(c.created_at) FILTER (WHERE c.deleted_at IS NULL) AS said_at"
            " FROM threads t JOIN comments c ON c.thread_id = t.id"
            " JOIN authors w ON w.id = c.author_id WHERE t.artifact_id = %s GROUP BY t.id",
            (artifact_id,),
        ).fetchall()
        versions = conn.execute(
            "SELECT n, created_at FROM versions WHERE artifact_id = %s ORDER BY n",
            (artifact_id,),
        ).fetchall()
        agents = conn.execute(
            "SELECT c.thread_id, c.created_at AS at FROM comments c JOIN threads t ON t.id = c.thread_id"
            " JOIN authors w ON w.id = c.author_id WHERE t.artifact_id = %(a)s AND w.kind = 'agent'"
            " UNION ALL SELECT ch.thread_id, ch.at FROM changes ch JOIN threads t ON t.id = ch.thread_id"
            " JOIN authors w ON w.id = ch.author_id"
            " WHERE t.artifact_id = %(a)s AND w.kind = 'agent' AND ch.kind = 'thread_resolved'",
            {"a": artifact_id},
        ).fetchall()
        working = [w for w in at_work(store, artifact_id) if not w["quiet"]]
        given = holds.of(store, [str(t["id"]) for t in threads if t["state"] == "open"])
    return {
        str(t["id"]): _receipt(t, versions, agents, working)
        | {"left": None if any(w["thread_id"] == t["id"] for w in working) else _left(t, versions, given)}
        for t in threads
        if t["person_at"] is not None and t["person_at"] == t["newest_at"]
    }


def _receipt(
    thread: Row,
    versions: Iterable[Row],
    agents: Iterable[Row],
    at_it: Iterable[Row],
) -> dict[str, object]:
    after = _time(thread["person_at"])
    seen_at = thread["seen_at"]
    seen = _time(seen_at) if seen_at is not None and _time(seen_at) >= after else None
    done = _first(at for r in agents if r["thread_id"] == thread["id"] and (at := _time(r["at"])) > after)
    working = _first(
        [
            *(at for v in versions if (at := _time(v["created_at"])) > after),
            # It may have been at it for an earlier comment, and then have said so again once it had read this one.
            *(max(_time(w["since"]), seen or after) for w in at_it if w["thread_id"] == thread["id"] and w["read"]),
        ],
    )
    # A later step implies the earlier: what was done was worked on, and what was worked on was seen.
    working = _first(at for at in (working, done) if at is not None)
    seen = _first(at for at in (seen, working) if at is not None)
    return {"seen_at": iso(seen), "working_at": iso(working), "done_at": iso(done)}


def _left(thread: Row, versions: Iterable[Row], given: Iterable[Row]) -> dict[str, object] | None:
    """Say who read a thread last, once each agent given it has had its time.

    Returns:
        Its name, when it read it, and the newest version since the comment; None while an agent has it still, once
        a person has said more, which none has read, or where what was asked has been deleted.
    """
    if thread["asked_at"] is None or thread["asked_at"] != thread["said_at"]:
        return None
    after, seen_at = _time(thread["asked_at"]), thread["seen_at"]
    readers = [g for g in given if g["thread_id"] == thread["id"]]
    if not readers or seen_at is None or _time(seen_at) < after or any(int(str(g["seconds"])) > 0 for g in readers):
        return None
    last = max(readers, key=lambda g: _time(g["given_at"]))
    since = [v["n"] for v in versions if _time(v["created_at"]) > after]
    return {
        "name": last["display_name"],
        "read_at": iso(_time(last["given_at"])),
        "version": since[-1] if since else None,
    }


def _first(times: Iterable[datetime]) -> datetime | None:
    return min(times, default=None)


def _time(value: object) -> datetime:
    assert isinstance(value, datetime)  # noqa: S101  (a timestamptz column reads as a datetime)
    return value


def _reached(store: Store, ids: Iterable[str], seqs: Iterable[int], query: LiteralString) -> dict[str, datetime]:
    with store.reading():
        rows = store.connection.execute(query, (sorted(set(ids)), list(seqs))).fetchall()
    return {str(r["id"]): _time(r["at"]) for r in rows}


def _by_agent(store: Store) -> bool:
    return store.scope.via == Via.MCP and store.scope.author.kind == "agent"


def _mark(
    store: Store,
    ids: Sequence[str],
    through: Mapping[str, datetime] | None,
    update: LiteralString,
) -> list[str]:
    """Run `update` over `ids`, each with the time `through` gives it or none, inside a write.

    Returns:
        Those it changed.
    """
    times = through or {}
    return [str(r["id"]) for r in store.connection.execute(update, (ids, [times.get(i) for i in ids])).fetchall()]
