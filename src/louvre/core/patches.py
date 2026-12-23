"""Patches: what a person changed on an open page, sent to its agent together (REQUIREMENTS U22).

A person edits a page's words and elements in place, and sends the changes they kept as one patch of ops
(louvre.core.edits), with a note. It is sent as a comment is: `send` opens a thread on the whole artifact, whose comment
says the patch in words, so everything a thread does (its receipt, the inbox, search, `feedback_wait`, a reply,
resolving it) is done with it, and a reader that knows only threads reads what was asked. The patch is kept beside that
comment, and goes when it is deleted.

An agent reads a patch with `read`, each op with its place in the source of the version edited and a diff that makes
the text ones (louvre.core.edit_sources), and gets the same from `feedback_wait` and `feedback_pending` for the threads
they return (`carried`). A patch may be long and an agent's context short, so an answer is held to a length: past it, a
patch says how many ops are left, and `read` gives them from there.
"""

import json
import logging
import time
from collections.abc import Collection, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Final

from canopy_artifacts.contract.refusals import Code, Refused
from pydantic import TypeAdapter

from louvre.core import geodata, receipts
from louvre.core.edit_sources import Found, found, nowhere, place_json
from louvre.core.edits import MAX_NOTE, Op, Ops, ReorderOp, in_words
from louvre.core.page_source import Budget
from louvre.core.store import Row, Store, Via, bounded, iso

#: The most patches one answer lists: the oldest on an artifact. `more` says how many more there are.
MOST: Final = 50
#: The most characters of ops one patch gives at a time, and the most of patches one answer gives past its first. A
#: patch's diff has a bound of its own (`louvre.core.edit_sources.MOST_DIFF`).
MOST_OPS_SHOWN: Final = 12_000
MOST_SHOWN: Final = 24_000
#: How many answers of one server find places at a time: it is work, which threads only share, and a slow page's keeps
#: everyone else waiting. An answer that has no turn within `TURN_WITHIN` seconds gives its ops without places.
MOST_FINDING: Final = 2
TURN_WITHIN: Final = 1.0
#: Reads ops as they are kept.
_OPS: Final = TypeAdapter[Sequence[Op]](Ops)

_log = logging.getLogger(__name__)


def send(
    store: Store,
    artifact_id: str,
    version: int,
    note: str,
    ops: Sequence[Op],
    *,
    key: str | None = None,
) -> str:
    """Send a person's changes to a version of an artifact to its agent, in a new thread on the whole artifact.

    A page that never heard whether its patch arrived sends it again under the same `key`, the page's name for that one
    send: a patch the same person sent on the artifact under it is given as it is, and nothing is kept.

    Returns:
        The thread's id.

    Raises:
        Refused: `read_only` but for a person on the web; `too_long` for the note; `not_found` or `out_of_scope` for
            the artifact, `not_found` for a version it does not have; `invalid` for a map, which is no page to edit.
    """
    if store.scope.via != Via.WEB or store.scope.account_id is None:
        raise Refused(Code.READ_ONLY, "only a person edits a page, on the web")
    bounded("note", note, MAX_NOTE)
    send_key = None if key is None else f"{store.scope.account_id}/{artifact_id}/{key}"
    with store.writing():
        store.artifact_row(artifact_id)
        if send_key is not None and (kept := _kept(store, send_key)) is not None:
            return kept
        if _content(store, artifact_id, version)[0] == geodata.GEOJSON:
            raise Refused(Code.INVALID, "a map takes no edits: comment on a place on it instead")
        opened = store.comment(artifact_id, None, in_words(note, ops), version=version)
        store.connection.execute(
            "INSERT INTO patches (thread_id, comment_id, note, ops, send_key) VALUES (%s, %s, %s, %s, %s)",
            (
                opened["thread_id"],
                opened["comment_id"],
                note.strip(),
                json.dumps([op.model_dump(mode="json") for op in ops]),
                send_key,
            ),
        )
    return str(opened["thread_id"])


def listed(store: Store, artifact_id: str) -> list[dict[str, object]]:
    """List the patches people sent on an artifact, oldest first, as they sent them, for its page to show.

    Returns:
        Each one's thread, version, note, ops, and when it was sent.

    Raises:
        Refused: `not_found` or `out_of_scope` for the artifact.
    """
    with store.reading():
        store.artifact_row(artifact_id)
        rows = store.connection.execute(f"{_PATCHES} WHERE t.artifact_id = %s ORDER BY t.n", (artifact_id,)).fetchall()
    return [
        {
            "thread_id": r["thread_id"],
            "version": r["version"],
            "note": r["note"],
            "ops": r["ops"],
            "created_at": iso(r["created_at"]),
        }
        for r in rows
    ]


def read(store: Store, artifact_id: str, thread_id: str | None = None, skip: int = 0) -> dict[str, object]:
    """Read the patches on an artifact's open threads, oldest first, or the one on `thread_id`, past its `skip` ops.

    An agent's read is its seeing them, once they are found: its receipts read Seen, up to the comment that carried each
    and no further, as a reply after it is not read here.

    Returns:
        `edits`, the patches, at most `MOST`, and `more`, how many were left out.

    Raises:
        Refused: `not_found` or `out_of_scope` for the artifact, `not_found` for a thread on it with no patch;
            `invalid` for a `skip` of no one patch.
    """
    if thread_id is None and skip:
        raise Refused(Code.INVALID, "skip is into one patch: name its thread_id")
    with store.reading():
        store.artifact_row(artifact_id)
        rows = store.connection.execute(
            f"{_PATCHES} WHERE t.artifact_id = %(artifact)s"
            " AND CASE WHEN %(thread)s::text IS NULL THEN t.state = 'open' ELSE t.id = %(thread)s END ORDER BY t.n",
            {"artifact": artifact_id, "thread": thread_id},
        ).fetchall()
    if thread_id is not None and not rows:
        raise Refused(Code.NOT_FOUND, f"no thread {thread_id!r} on {artifact_id} carries edits")
    shown = rows[:MOST]
    given = _within(store, shown, skip)
    sent = {str(r["thread_id"]): r["created_at"] for r in shown}
    receipts.saw(store, sent, {k: at for k, at in sent.items() if isinstance(at, datetime)})
    return {"artifact_id": artifact_id, "edits": given, "more": len(rows) - len(shown)}


def carried(store: Store, thread_ids: Collection[str], *, within: float | None = None) -> list[dict[str, object]]:
    """Give the patches the open threads among `thread_ids` carry, as `read` gives them, for a call that returns them.

    A patch on a thread a person has resolved is one they no longer ask for: `read` still gives it, by its thread. For
    a caller that does not wait long, places are looked for only `within` so many seconds by the clock, once its turn
    has come; `read` finds the rest.

    Returns:
        The patches, oldest first; none for threads that carry none, or that the scope does not reach.
    """
    if not thread_ids:
        return []
    with store.reading():
        rows = store.connection.execute(
            f"{_PATCHES} JOIN artifacts a ON a.id = t.artifact_id WHERE t.id = ANY(%(threads)s) AND t.state = 'open'"
            " AND a.deleted_at IS NULL AND (%(all)s OR a.namespace = ANY(%(namespaces)s)) ORDER BY t.n",
            {"threads": sorted(thread_ids)} | store.reach(),
        ).fetchall()
    return _within(store, rows, within=within)


def _kept(store: Store, send_key: str) -> str | None:
    """Find the patch kept under a send's key, having waited for the same send where it is being kept now.

    Returns:
        Its thread's id, or None for no such patch.
    """
    store.connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (send_key,))
    row = store.connection.execute("SELECT thread_id FROM patches WHERE send_key = %s", (send_key,)).fetchone()
    return None if row is None else str(row["thread_id"])


#: A patch, with its thread's version and its comment's author and time.
_PATCHES: Final = (
    "SELECT p.thread_id, p.note, p.ops, t.artifact_id, t.anchored_version AS version, c.created_at,"
    " w.id AS author_id, w.display_name, w.kind, w.on_behalf_of FROM patches p JOIN threads t ON t.id = p.thread_id"
    " JOIN comments c ON c.id = p.comment_id JOIN authors w ON w.id = c.author_id"
)


def _within(
    store: Store,
    rows: Sequence[Row],
    skip: int = 0,
    *,
    within: float | None = None,
) -> list[dict[str, object]]:
    """Give patches as an agent reads them, held together to `MOST_SHOWN`: the first always, then each that fits.

    Returns:
        The patches; one past the bound has none of its ops, and says how many it has.
    """
    if not rows:
        return []
    with _turn(store, within) as budget:
        return _held(store, rows, skip, budget)


@contextmanager
def _turn(store: Store, within: float | None) -> Iterator[Budget]:
    """Take a turn at finding places, for one answer, while the block lasts.

    Yields:
        The work it may put in: none where its turn did not come.
    """
    turns = store.finding
    if turns is None:
        yield _budget(within)
    elif turns.acquire(timeout=TURN_WITHIN):
        try:
            yield _budget(within)
        finally:
            turns.release()
    else:
        yield Budget(0)


def _budget(within: float | None) -> Budget:
    return Budget() if within is None else Budget(within, clock=time.monotonic)


def _held(store: Store, rows: Sequence[Row], skip: int, budget: Budget) -> list[dict[str, object]]:
    given: list[dict[str, object]] = []
    left = MOST_SHOWN
    for row in rows:
        ops = _OPS.validate_python(row["ops"])
        head = {
            "thread_id": row["thread_id"],
            "artifact_id": row["artifact_id"],
            "version": row["version"],
            "author": {
                "id": row["author_id"],
                "display_name": row["display_name"],
                "kind": row["kind"],
                "on_behalf_of": row["on_behalf_of"],
            },
            "note": row["note"],
            "created_at": iso(row["created_at"]),
        }
        whole = head | _sourced(store, row, ops, skip, budget) if left > 0 else head
        size = len(json.dumps(whole, ensure_ascii=False))
        if left <= 0 or (given and size > left):
            given.append(head | {"ops": [], "diff": "", "applied": [], "more": len(ops)})
            left = 0
        else:
            given.append(whole)
            left -= size
    return given


def _sourced(store: Store, row: Row, ops: Sequence[Op], skip: int, budget: Budget) -> dict[str, object]:
    """Find a patch's ops in the version edited, while the answer's budget lasts, and give those past `skip` that fit.

    Returns:
        The ops, each with its number, `n`, and its `source`; the diff, once, with the first; the ops it makes; and
        how many ops are left.
    """
    with store.reading():
        content_type, content = _content(store, str(row["artifact_id"]), int(str(row["version"])))
    try:
        at = found(content_type, content, ops, budget)
    except Exception:  # noqa: BLE001  (whatever a page makes it raise)
        # A page is anyone's. One that breaks this must not keep its patch, and with it all other feedback, from the
        # agent: every answer that holds the thread would fail.
        _log.exception("no places for the edits on %s of %s", row["thread_id"], row["artifact_id"])
        at = nowhere(ops)
    shown: list[dict[str, object]] = []
    room = MOST_OPS_SHOWN
    for n in range(skip, len(ops)):
        one = _op_json(content, n, ops[n], at)
        room -= len(json.dumps(one, ensure_ascii=False))
        if shown and room < 0:
            break
        shown.append(one)
    return {
        "ops": shown,
        "diff": "" if skip else at.diff,
        "applied": list(at.applied),
        "more": max(0, len(ops) - skip - len(shown)),
    }


def _op_json(content: str, n: int, op: Op, at: Found) -> dict[str, object]:
    place, before = at.places[n], at.befores[n]
    given = {"n": n, **op.model_dump(mode="json"), "source": None if place is None else place_json(content, place)}
    if isinstance(op, ReorderOp):
        given["before_source"] = None if before is None else place_json(content, before)
    return given


def _content(store: Store, artifact_id: str, version: int) -> tuple[str, str]:
    """Read a version's content, inside a read or a write, its artifact already found in the scope.

    Returns:
        Its type, and the content.

    Raises:
        Refused: `not_found` for no such version.
    """
    row = store.connection.execute(
        "SELECT content_type, content FROM versions WHERE artifact_id = %s AND n = %s",
        (artifact_id, version),
    ).fetchone()
    if row is None:
        raise Refused(Code.NOT_FOUND, f"{artifact_id} has no version {version}")
    return str(row["content_type"]), str(row["content"])
