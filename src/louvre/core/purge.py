"""Purging what people archived: an operator's step, never a person's or an agent's (issue #87).

An artifact its owner archives stays in the database, restorable, until an operator purges it: its row goes, and with
it, by the schema's cascades, its versions, files, threads, comments, decisions, reads, and presence. A file's bytes
are kept once by their hash (`blobs`), so a purge then removes the bytes no file names any more.

`plan` says what a purge would remove and changes nothing; `purge` removes it. Both take the artifacts archived
before a cutoff, so a person who archived something by mistake has until then to restore it.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from psycopg.sql import SQL

from louvre.core.db import Connection


@dataclass(frozen=True)
class Archived:
    """An archived artifact a purge removes."""

    #: Its id.
    id: str
    #: Its namespace.
    namespace: str
    #: Its title.
    title: str
    #: When its owner archived it.
    archived_at: datetime


@dataclass(frozen=True)
class Purge:
    """What a purge removes, or would."""

    #: The archived artifacts, the earliest archived first.
    artifacts: Sequence[Archived]
    #: How many files' bytes no file names once the artifacts are gone.
    blobs: int
    #: How many bytes those are.
    size: int


def plan(conn: Connection, archived_before: datetime) -> Purge:
    """Say what `purge` would remove, changing nothing.

    Returns:
        The artifacts archived before `archived_before`, and the bytes no other file names.
    """
    with conn.transaction():
        artifacts = _archived(conn, archived_before, locked=False)
        row = conn.execute(
            "SELECT count(*) AS n, coalesce(sum(length(b.data)), 0) AS size FROM blobs b WHERE NOT EXISTS"
            " (SELECT 1 FROM files f WHERE f.sha256 = b.sha256 AND f.artifact_id <> ALL(%s))",
            ([a.id for a in artifacts],),
        ).fetchone()
    assert row is not None  # noqa: S101  (an aggregate always answers a row)
    return Purge(artifacts, int(row["n"]), int(row["size"]))


def purge(conn: Connection, archived_before: datetime) -> Purge:
    """Remove the artifacts archived before `archived_before` for good, and the bytes no file names any more.

    The artifacts are locked first, so an owner restoring one at the same moment either restores it before the purge,
    which then leaves it, or waits and finds it gone.

    Returns:
        What it removed.
    """
    with conn.transaction():
        artifacts = _archived(conn, archived_before, locked=True)
        conn.execute("DELETE FROM artifacts WHERE id = ANY(%s)", ([a.id for a in artifacts],))
        # A publish that stores a file whose bytes a purge is removing at that moment fails on the files' foreign key,
        # loudly, and its agent publishes again: a rare race, and no reason to hold every publish to a purge's lock.
        sizes = conn.execute(
            "DELETE FROM blobs b WHERE NOT EXISTS (SELECT 1 FROM files f WHERE f.sha256 = b.sha256)"
            " RETURNING length(b.data) AS size",
        ).fetchall()
    return Purge(artifacts, len(sizes), sum(int(r["size"]) for r in sizes))


def _archived(conn: Connection, before: datetime, *, locked: bool) -> list[Archived]:
    rows = conn.execute(
        SQL(
            "SELECT id, namespace, title, deleted_at FROM artifacts WHERE deleted_at < %s ORDER BY deleted_at, n{}",
        ).format(
            SQL(" FOR UPDATE" if locked else ""),
        ),
        (before,),
    ).fetchall()
    return [Archived(r["id"], r["namespace"], r["title"], r["deleted_at"]) for r in rows]
