"""Pending feedback: what people said that no agent has read, for the next session on the work (REQUIREMENTS U15).

`feedback_wait` (louvre.core.wait) serves an agent still there. Most comments are written later: the person reads
tonight what an agent published this afternoon, and that session is gone. A new one holds no cursor, so `pending`
finds what waits from what Louvre already keeps: a thread whose newest word is a person's, newer than when an agent
last read it (louvre.core.receipts), and an open decision with an answer newer than when an agent last read its
answers. It gives each, newest first, with the people's words since, and the feeds' cursors as they stand, to pass to
`feedback_wait` after. An agent's read is its seeing them, as any read is (U18): its receipts read Seen.

Louvre is still called, never calling (C1): the agent, or what it runs as a session starts (`louvre pending`), asks.
"""

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Final

from louvre.core import patches, receipts
from louvre.core.store import Row, Store, iso

#: The most threads, and the most decisions, one answer holds: the newest. `more` says how many more wait.
MOST: Final = 50
#: The most seconds, by the clock, the answer puts into finding the places of a person's edits. What asks as a session
#: starts gives up after a few (louvre.personal.pickup.TIMEOUT), and all this found would then read Seen by nobody.
FINDING_WITHIN: Final = 1.0


def pending(store: Store, origin: Mapping[str, str] | None = None) -> dict[str, object]:
    """Find what people said that no agent has read, on the artifacts the scope reaches whose origin holds `origin`.

    Reading it through an agent's call marks it seen.

    Returns:
        `threads`, each with its artifact, its passage, and the people's comments no agent has read, oldest first;
        `decisions`, each open one with the answers no agent has read; both newest first, at most `MOST` each;
        `edits`, the patches those threads carry, as `edits_read` gives them (louvre.core.patches), with the places
            found `FINDING_WITHIN` its time;
        `more`, how many of each were left out; and `since` and `decisions_since`, the feeds' cursors as they stand,
        to pass to `feedback_wait`.

    Raises:
        Refused: `out_of_scope` for a scope that may not read.
    """
    where = {"filter": json.dumps(dict(origin or {})), "most": MOST} | store.reach()
    with store.reading():
        conn = store.connection
        threads = conn.execute(_THREADS, where).fetchall()
        comments = conn.execute(
            "SELECT c.id, c.thread_id, c.body, c.created_at, w.display_name FROM comments c"
            " JOIN authors w ON w.id = c.author_id WHERE c.thread_id = ANY(%(ids)s) AND c.deleted_at IS NULL"
            " AND w.kind = 'person' ORDER BY c.n",
            {"ids": [str(t["thread_id"]) for t in threads]},
        ).fetchall()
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
    found_threads = [_thread(t, comments) for t in threads]
    found_decisions = [_decision(d, answers) for d in decisions]
    # Before they are marked seen: were this to fail, they would read Seen and no agent have them.
    edits = patches.carried(store, [str(t["thread_id"]) for t in threads], within=FINDING_WITHIN)
    # Seen up to what was read, not now: a comment or answer written since this read is still to find.
    receipts.saw(store, *_newest(threads, "thread_id", "person_at"))
    receipts.saw_answers(store, *_newest(decisions, "decision_id", "answered_at"))
    assert cursors is not None  # noqa: S101  (an aggregate answers one row)
    return {
        "threads": found_threads,
        "decisions": found_decisions,
        "edits": edits,
        "more": {"threads": _more(threads), "decisions": _more(decisions)},
        "since": int(str(cursors["since"])),
        "decisions_since": int(str(cursors["decisions_since"])),
    }


#: A thread waits when its newest comment is a person's, newer than when an agent last read it and than any agent's
#: word in it; deleted comments are not words. Past `MOST`, the rest's count is all the answer gives of them.
_THREADS: Final = (
    "SELECT t.id AS thread_id, t.artifact_id, a.title, a.origin, t.exact, t.state, count(*) OVER () AS total,"
    " greatest(t.seen_at, max(c.created_at) FILTER (WHERE w.kind = 'agent')) AS read_at,"
    " max(c.created_at) FILTER (WHERE w.kind = 'person') AS person_at"
    " FROM threads t JOIN artifacts a ON a.id = t.artifact_id"
    " JOIN comments c ON c.thread_id = t.id AND c.deleted_at IS NULL JOIN authors w ON w.id = c.author_id"
    " WHERE a.deleted_at IS NULL AND (%(all)s OR a.namespace = ANY(%(namespaces)s))"
    " AND a.origin @> %(filter)s::jsonb"
    " GROUP BY t.id, a.id"
    " HAVING max(c.created_at) FILTER (WHERE w.kind = 'person') = max(c.created_at)"
    " AND (t.seen_at IS NULL OR t.seen_at < max(c.created_at))"
    " ORDER BY person_at DESC, t.n DESC LIMIT %(most)s"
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


def _thread(thread: Row, comments: Sequence[Row]) -> dict[str, object]:
    read_at = thread["read_at"]
    unread = [
        c
        for c in comments
        if c["thread_id"] == thread["thread_id"] and (read_at is None or _after(c["created_at"], read_at))
    ]
    return {
        "thread_id": thread["thread_id"],
        "artifact_id": thread["artifact_id"],
        "artifact_title": thread["title"],
        "origin": thread["origin"],
        "passage": thread["exact"],
        "state": thread["state"],
        "comments": [
            {"id": c["id"], "name": c["display_name"], "body": c["body"], "created_at": iso(c["created_at"])}
            for c in unread
        ],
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
