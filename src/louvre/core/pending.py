"""Pending feedback: what people said that no agent answers, for the next session on the work (REQUIREMENTS U15).

`feedback_wait` (louvre.core.wait) serves an agent still there. Most comments are written later: the person reads
tonight what an agent published this afternoon, and that session is gone. A new one holds no cursor, so `pending`
finds what waits from what Louvre already keeps: a thread whose newest word is a person's, which no agent has read
(louvre.core.receipts), or which each agent that was given it has had to itself and left unanswered
(louvre.core.holds); and an open decision with an answer newer than when an agent last read its answers. It gives
each, newest first, with what the people said, and the feeds' cursors as they stand, to pass to `feedback_wait` after.
An agent's read is its seeing them, as any read is (U18): its receipts read Seen, and the threads are its own a while.
What another agent has now is said, and until when, so one that starts meanwhile knows to ask again.

Louvre is still called, never calling (C1): the agent, or what it runs as a session starts (`louvre pending`), asks.
"""

import json
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Final

from louvre.core import holds, patches, receipts
from louvre.core.store import Row, Store, Via, iso

#: The most threads, and the most decisions, one answer holds: the newest. `more` says how many more wait.
MOST: Final = 50
#: The most seconds, by the clock, the answer puts into finding the places of a person's edits. What asks as a session
#: starts gives up after a few (louvre.personal.pickup.TIMEOUT), and all this found would then read Seen by nobody.
FINDING_WITHIN: Final = 1.0


def pending(store: Store, origin: Mapping[str, str] | None = None) -> dict[str, object]:
    """Find what people said that no agent answers, on the artifacts the scope reaches whose origin holds `origin`.

    Reading it through an agent's call marks it seen, and gives it to that agent: of two that ask at once, one is given
    each thread, and the other is told that it is held.

    Returns:
        `threads`, each with its artifact, its passage, and what people said there since an agent last wrote, oldest
        first, and where an agent read it before and left it, `read_by`, who and when, and `versions`, those published
        since, which may answer it; `decisions`, each open one with the answers no agent has read; both newest first,
        at most `MOST` each; `held`, those a session was given before and has still, by whom, until when, and in
        how many `seconds` that is; `edits`, the patches `threads` carry, as `edits_read` gives them
        (louvre.core.patches), with the places found `FINDING_WITHIN` its time; `more`, how many of each were left out;
        and `since` and `decisions_since`, the feeds' cursors as they stand, to pass to `feedback_wait`.

    Raises:
        Refused: `out_of_scope` for a scope that may not read.
    """
    where = {"filter": json.dumps(dict(origin or {})), "most": MOST} | store.reach()
    with store.reading():
        conn = store.connection
        waiting = conn.execute(_WAITING, where | {"only": None}).fetchall()
        decisions = conn.execute(_DECISIONS, where).fetchall()
        answers = conn.execute(
            "SELECT x.decision_id, x.choices, x.note, x.answered_at, c.display_name FROM answers x"
            " JOIN accounts c ON c.id = x.account_id WHERE x.decision_id = ANY(%(ids)s) ORDER BY x.answered_at",
            {"ids": [str(d["decision_id"]) for d in decisions]},
        ).fetchall()
        cursors = conn.execute(
            "SELECT (SELECT coalesce(max(seq), 0) FROM changes) AS since,"
            " (SELECT coalesce(max(seq), 0) FROM decision_events) AS decisions_since",
        ).fetchone()
    found_decisions = [_decision(d, answers) for d in decisions]
    # Before they are marked seen: were this to fail, they would read Seen and no agent have them.
    edits = patches.carried(store, _ids(waiting), within=FINDING_WITHIN)
    threads, held, more_held = _taken(store, where, _ids(waiting))
    # Seen up to what was read, not now: an answer given since this read is still to find.
    receipts.saw_answers(store, *_newest(decisions, "decision_id", "answered_at"))
    assert cursors is not None  # noqa: S101  (an aggregate answers one row)
    given = {str(t["thread_id"]) for t in threads}
    return {
        "threads": threads,
        "decisions": found_decisions,
        "held": held,
        "edits": [e for e in edits if e["thread_id"] in given],
        "more": {"threads": _more(waiting), "decisions": _more(decisions), "held": more_held},
        "since": int(str(cursors["since"])),
        "decisions_since": int(str(cursors["decisions_since"])),
    }


#: The threads whose newest comment is a person's, newer than any agent's word in it; deleted comments are not words.
#: Past `MOST`, the rest's count is all the answer gives of them. `only` names those to look among, or none for all.
_PERSONS: Final = (
    "SELECT t.id AS thread_id, t.artifact_id, a.title, a.origin, t.exact, t.state, count(*) OVER () AS total,"
    " max(c.created_at) FILTER (WHERE w.kind = 'agent') AS answered_at, max(c.created_at) AS person_at"
    " FROM threads t JOIN artifacts a ON a.id = t.artifact_id"
    " JOIN comments c ON c.thread_id = t.id AND c.deleted_at IS NULL JOIN authors w ON w.id = c.author_id"
    " WHERE a.deleted_at IS NULL AND (%(all)s OR a.namespace = ANY(%(namespaces)s))"
    " AND a.origin @> %(filter)s::jsonb AND (%(only)s::text[] IS NULL OR t.id = ANY(%(only)s))"
)
_THEIRS_IS_NEWEST: Final = (
    " GROUP BY t.id, a.id HAVING max(c.created_at) FILTER (WHERE w.kind = 'person') = max(c.created_at)"
)
_NEWEST_FIRST: Final = " ORDER BY person_at DESC, t.n DESC LIMIT %(most)s"
#: Of those, the ones that wait for an agent: that none has read, or that are open and were given to some, each of whose
#: holds has ended. One read before holds were kept has none, and does not wait.
_WAITING: Final = (
    f"{_PERSONS}{_THEIRS_IS_NEWEST} AND (t.seen_at IS NULL OR t.seen_at < max(c.created_at)"
    f" OR t.state = 'open' AND {holds.UNTIL} <= now()){_NEWEST_FIRST}"
)
#: And the ones an agent has now, but for those just `given`: not given again until its hold ends, or a person writes.
_HELD: Final = (
    f"{_PERSONS} AND t.id IN (SELECT h.thread_id FROM holds h WHERE h.until > now())"  # noqa: S608  (constant SQL)
    f" AND t.id <> ALL(%(given)s){_THEIRS_IS_NEWEST}"
    f" AND t.state = 'open' AND t.seen_at >= max(c.created_at){_NEWEST_FIRST}"
)
#: A decision waits while it is open and holds an answer newer than when an agent last read its answers.
_DECISIONS: Final = (
    "SELECT d.id AS decision_id, d.artifact_id, a.title, a.origin, d.question, d.options, d.seen_at,"
    " count(*) OVER () AS total,"
    " (SELECT max(x.answered_at) FROM answers x WHERE x.decision_id = d.id) AS answered_at"
    " FROM decisions d JOIN artifacts a ON a.id = d.artifact_id"
    " WHERE d.state = 'open' AND a.deleted_at IS NULL AND (%(all)s OR a.namespace = ANY(%(namespaces)s))"
    " AND a.origin @> %(filter)s::jsonb"
    " AND EXISTS (SELECT 1 FROM answers x WHERE x.decision_id = d.id"
    " AND (d.seen_at IS NULL OR x.answered_at > d.seen_at))"
    " ORDER BY answered_at DESC, d.n DESC LIMIT %(most)s"
)


def _taken(
    store: Store,
    where: Mapping[str, object],
    waiting: Collection[str],
) -> tuple[list[dict[str, object]], list[dict[str, object]], int]:
    """Give the scope's agent the threads `waiting`, as they are now, but for those another took since they were found.

    A person is shown them, and given none.

    Returns:
        The threads, those held by others, and how many more of those there are.
    """
    taking = bool(waiting) and store.scope.via == Via.MCP
    # Nothing is written, and nobody woken, where there is nothing to give.
    with store.writing() if taking else store.reading():
        conn = store.connection
        if taking:
            # Whoever asks at the same moment waits here, and then finds them held.
            conn.execute("SELECT 1 FROM threads WHERE id = ANY(%s) ORDER BY id FOR NO KEY UPDATE", (sorted(waiting),))
        rows = conn.execute(_WAITING, {**where, "only": list(waiting)}).fetchall() if waiting else []
        ids = _ids(rows)
        comments = conn.execute(
            "SELECT c.id, c.thread_id, c.body, c.created_at, w.display_name FROM comments c"
            " JOIN authors w ON w.id = c.author_id WHERE c.thread_id = ANY(%(ids)s) AND c.deleted_at IS NULL"
            " AND w.kind = 'person' ORDER BY c.n",
            {"ids": ids},
        ).fetchall()
        versions = conn.execute(
            "SELECT artifact_id, n, created_at FROM versions WHERE artifact_id = ANY(%(ids)s) ORDER BY n",
            {"ids": [str(r["artifact_id"]) for r in rows]},
        ).fetchall()
        readers = holds.of(store, ids)
        threads = [_thread(r, comments, versions, readers) for r in rows]
        # Seen up to what was read, not now: a comment written since is still to find.
        receipts.saw(store, *_newest(rows, "thread_id", "person_at"), given=True)
        others = conn.execute(_HELD, {**where, "only": None, "given": ids}).fetchall()
        given = holds.of(store, _ids(others))
    return threads, [_held(r, given) for r in others], _more(others)


def _thread(
    thread: Row,
    comments: Collection[Row],
    versions: Collection[Row],
    given: Collection[Row],
) -> dict[str, object]:
    answered_at = thread["answered_at"]
    said = [
        c
        for c in comments
        if c["thread_id"] == thread["thread_id"] and (answered_at is None or _after(c["created_at"], answered_at))
    ]
    readers = [
        g
        for g in given
        if g["thread_id"] == thread["thread_id"] and said and _after(g["given_at"], said[0]["created_at"])
    ]
    return _on(thread) | {
        "comments": [
            {"id": c["id"], "name": c["display_name"], "body": c["body"], "created_at": iso(c["created_at"])}
            for c in said
        ],
        "read_by": [{"name": r["display_name"], "at": iso(r["given_at"])} for r in readers],
        "versions": [
            v["n"]
            for v in versions
            if readers and v["artifact_id"] == thread["artifact_id"] and _after(v["created_at"], said[0]["created_at"])
        ],
    }


def _held(thread: Row, given: Collection[Row]) -> dict[str, object]:
    # Whoever holds it longest is first.
    by = next(g for g in given if g["thread_id"] == thread["thread_id"])
    return _on(thread) | {"by": by["display_name"], "until": iso(by["until"]), "seconds": by["seconds"]}


def _on(thread: Row) -> dict[str, object]:
    return {
        "thread_id": thread["thread_id"],
        "artifact_id": thread["artifact_id"],
        "artifact_title": thread["title"],
        "origin": thread["origin"],
        "passage": thread["exact"],
        "state": thread["state"],
    }


def _decision(decision: Row, answers: Sequence[Row]) -> dict[str, object]:
    seen_at = decision["seen_at"]
    labels = _labels(decision["options"])
    return {
        "decision_id": decision["decision_id"],
        "artifact_id": decision["artifact_id"],
        "artifact_title": decision["title"],
        "origin": decision["origin"],
        "question": decision["question"],
        "answers": [
            {
                "name": a["display_name"],
                "choices": [labels.get(str(choice), str(choice)) for choice in _list(a["choices"])],
                "note": a["note"],
                "answered_at": iso(a["answered_at"]),
            }
            for a in answers
            if a["decision_id"] == decision["decision_id"] and (seen_at is None or _after(a["answered_at"], seen_at))
        ],
    }


def _ids(rows: Collection[Row]) -> list[str]:
    return [str(r["thread_id"]) for r in rows]


def _newest(rows: Sequence[Row], key: str, at: str) -> tuple[list[str], dict[str, datetime]]:
    times = {str(r[key]): r[at] for r in rows}
    return list(times), {k: v for k, v in times.items() if isinstance(v, datetime)}


def _more(rows: Sequence[Row]) -> int:
    return int(str(rows[0]["total"])) - len(rows) if rows else 0


def _labels(options: object) -> dict[str, str]:
    return {str(option.get("id")): str(option.get("label")) for option in _list(options) if isinstance(option, dict)}


def _list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _after(at: object, than: object) -> bool:
    assert isinstance(at, datetime) and isinstance(than, datetime)  # noqa: PT018, S101  (timestamptz columns)
    return at > than
