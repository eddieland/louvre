"""What a version's page did as it ran in a reader's browser: the errors it threw, and the loads its policy refused.

`style_check` reads a page before it is published (U6); it cannot run it. What breaks as it runs shows only in a
reader's browser: a chart that throws is a blank there, and the person has to say so. The bridge (D008) reports each
uncaught error, unhandled rejection, and load the page's policy refused to Louvre's page, which records it here on the
version, once, with its message and where, at most `MOST` a version. An agent reads them with `page_errors`, and
`feedback_wait` returns with the first a version records (louvre.core.wait), so it can publish a version that works
before the person comments. When an agent last read them is kept, so the page can say its agent was told.

What the bridge reports is the page's own word: the page's scripts can report anything the bridge can. So a report is
taken for what it is, words about the page held to a bound, shown to the page's agent and its readers, and nothing more.
"""

import json
from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Final

from canopy_artifacts.contract.refusals import Code, Refused

from louvre.core.store import Row, Store, Via, bounded, iso

#: The most errors a version records: past them a page that throws on every frame records nothing more.
MOST: Final = 20
#: The most characters of an error's message, and of where it happened.
MAX_MESSAGE: Final = 500
MAX_WHERE: Final = 200


class Kind(StrEnum):
    """What went wrong as a page ran."""

    #: A script threw, and nothing caught it.
    ERROR = "error"
    #: A promise was rejected, and nothing handled it.
    REJECTION = "rejection"
    #: The page's policy refused a load, such as a script or an image from another site (D008).
    REFUSED = "refused"


def record(store: Store, artifact_id: str, version: int, kind: Kind, message: str, *, where: str = "") -> bool:
    """Record what a version's page did as it ran, as a reader's browser reported it, unless it is recorded already.

    Returns:
        Whether it was new: false for one recorded before, or past the version's `MOST`.

    Raises:
        Refused: `not_found` or `out_of_scope` for the artifact, `not_found` for a version it does not have;
            `too_long` for a message or a place past its bound.
    """
    bounded("message", message, MAX_MESSAGE)
    bounded("where", where, MAX_WHERE)
    with store.writing():
        store.artifact_row(artifact_id)
        row = store.connection.execute(
            "INSERT INTO page_errors (artifact_id, version, kind, message, location)"
            " SELECT v.artifact_id, v.n, %(kind)s, %(message)s, %(where)s FROM versions v"
            " WHERE v.artifact_id = %(artifact)s AND v.n = %(version)s"
            " AND (SELECT count(*) FROM page_errors e WHERE e.artifact_id = v.artifact_id AND e.version = v.n)"
            " < %(most)s"
            " ON CONFLICT DO NOTHING RETURNING n",
            {
                "artifact": artifact_id,
                "version": version,
                "kind": kind.value,
                "message": message,
                "where": where,
                "most": MOST,
            },
        ).fetchone()
        if row is None and not _has(store, artifact_id, version):
            raise Refused(Code.NOT_FOUND, f"{artifact_id} has no version {version}")
    return row is not None


def of(store: Store, artifact_id: str, version: int | None = None) -> dict[str, object]:
    """Read what a version's page did as it ran, its latest unless named; an agent's read is its being told.

    Returns:
        The artifact's id, the version, and its errors, oldest first: each its kind, message, where, when it was
        recorded, and when an agent last read it.

    Raises:
        Refused: `not_found` or `out_of_scope` for the artifact.
    """
    with store.reading():
        artifact = store.artifact_row(artifact_id)
        n = int(str(artifact["latest_version"])) if version is None else version
        rows = store.connection.execute(
            "SELECT * FROM page_errors WHERE artifact_id = %s AND version = %s ORDER BY n",
            (artifact_id, n),
        ).fetchall()
    told(store, (int(str(r["n"])) for r in rows))
    return {"artifact_id": artifact_id, "version": n, "errors": [_json(r) for r in rows]}


def since(
    store: Store,
    after: int,
    *,
    artifact_id: str | None = None,
    origin: Mapping[str, str] | None = None,
) -> tuple[list[dict[str, object]], int]:
    """Read the errors recorded past `after`, on `artifact_id`, or on the artifacts of `origin` the scope reaches.

    Returns:
        Them, oldest first, each with its artifact and version, and the cursor past the last.
    """
    with store.reading():
        rows = store.connection.execute(
            "SELECT e.* FROM page_errors e JOIN artifacts a ON a.id = e.artifact_id"
            " WHERE e.n > %(after)s AND a.deleted_at IS NULL AND (%(all)s OR a.namespace = ANY(%(namespaces)s))"
            " AND (%(artifact)s::text IS NULL OR a.id = %(artifact)s) AND a.origin @> %(filter)s::jsonb"
            " ORDER BY e.n LIMIT %(most)s",
            {"after": after, "artifact": artifact_id, "filter": json.dumps(dict(origin or {})), "most": MOST}
            | store.reach(),
        ).fetchall()
    return [_json(r) for r in rows], max([after, *(int(str(r["n"])) for r in rows)])


def told(store: Store, ns: Iterable[int]) -> None:
    """Note that an agent's call, through `store`, read the errors `ns`; a person's notes nothing."""
    author = store.scope.author
    found = sorted(set(ns))
    if store.scope.via != Via.MCP or author.kind != "agent" or not found:
        return
    with store.writing():
        store.connection.execute("UPDATE page_errors SET told_at = now() WHERE n = ANY(%s)", (found,))


def _has(store: Store, artifact_id: str, version: int) -> bool:
    return (
        store.connection.execute(
            "SELECT 1 FROM versions WHERE artifact_id = %s AND n = %s",
            (artifact_id, version),
        ).fetchone()
        is not None
    )


def _json(row: Row) -> dict[str, object]:
    return {
        "n": row["n"],
        "artifact_id": row["artifact_id"],
        "version": row["version"],
        "kind": row["kind"],
        "message": row["message"],
        "where": row["location"],
        "recorded_at": iso(row["recorded_at"]),
        "told_at": iso(row["told_at"]),
    }
