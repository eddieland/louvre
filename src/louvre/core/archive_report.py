"""What is off the shelf and what still points to it (M25). Short read-only scans.

A board retains its frames in JSON, even when the board itself has no visible frames. A blob can be named at many
paths, by old versions and across namespaces. Account for each hash once, outside the artifacts' own byte counts.
"""

from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, LiteralString

from psycopg.rows import DictRow

from louvre.core.db import Connection

#: Bound the lifetime of a snapshot, including on an instance with many files.
_BATCH: Final = 500


@dataclass(frozen=True)
class Entry:
    """An archived artifact and its references. Content is the UTF-8 source, excluding derived text and indexes."""

    id: str
    namespace: str
    title: str
    since: datetime
    versions: int
    content_bytes: int
    boards: int
    frames: int
    decisions: int
    answers: int
    threads: int
    comments: int
    files: int
    blobs: int
    #: Count each hash once on this artifact. Another artifact may name some of the same bytes.
    file_bytes: int


@dataclass(frozen=True)
class Blob:
    """One blob named by an archived version or by no file at all."""

    sha256: str
    size: int
    #: Paths on versions of archived artifacts, then of active ones.
    archived: int
    active: int
    #: Each artifact that names it, once, across all versions.
    artifacts: Sequence[str]
    #: When its last active reference went away. Unknown if nothing names it.
    since: datetime | None


@dataclass(frozen=True)
class Report:
    """The artifacts, their file bytes and any stray bytes, and board frames whose targets are missing."""

    entries: Sequence[Entry]
    blobs: Sequence[Blob]
    #: Board id and the missing artifact's id, once per frame.
    dangling: Sequence[tuple[str, str]]


def inspect_archive(conn: Connection) -> Report:
    """Read counts without loading the content or the file bytes into the client.

    Returns:
        The whole report. No migration, even on first use.
    """
    boards: Counter[str] = Counter()
    frames: Counter[str] = Counter()
    missing: list[tuple[str, str]] = []
    for board in _scan(conn, _BOARDS):
        for target in board["targets"]:
            if target["missing"]:
                missing.extend([(board["id"], target["id"])] * target["frames"])
            else:
                boards[target["id"]] += 1
                frames[target["id"]] += target["frames"]
    entries = [Entry(**row, boards=boards[row["id"]], frames=frames[row["id"]]) for row in _scan(conn, _ARTIFACTS)]
    blobs = [Blob(**row) for row in _scan(conn, _BLOBS, key="sha256") if row["archived"] or not row["active"]]
    return Report(sorted(entries, key=lambda item: (item.since, item.id)), blobs, sorted(missing))


def _scan(conn: Connection, query: LiteralString, *, key: str = "id") -> Iterator[DictRow]:
    """Walk an immutable key in short transactions. Never hold a snapshot while yielding or printing.

    Yields:
        The rows as each batch found them. A concurrent change can appear in only part of the report.
    """
    after = ""
    while True:
        with conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout = '5s'; SET LOCAL lock_timeout = '1s'")
            rows = conn.execute(query, (after, _BATCH)).fetchall()
        yield from rows
        if len(rows) < _BATCH:
            return
        after = str(rows[-1][key])


#: One row per board, even when all its frames are hidden. Count the same target once for each board.
_BOARDS: Final = """
SELECT b.id, coalesce((
    SELECT jsonb_agg(jsonb_build_object('id', f.id, 'frames', f.frames, 'missing', a.id IS NULL))
    FROM (
        SELECT frame->>'artifact_id' AS id, count(*) AS frames FROM jsonb_array_elements(b.frames) frame GROUP BY 1
    ) f LEFT JOIN artifacts a ON a.id = f.id
    WHERE a.deleted_at IS NOT NULL OR a.id IS NULL
), '[]') AS targets
FROM boards b WHERE b.id > %s ORDER BY b.id LIMIT %s
"""

#: Count each branch separately. A thread's replies must not multiply its artifact's versions or frames.
_ARTIFACTS: Final = """
SELECT a.id, a.namespace, a.title, a.deleted_at AS since,
       v.versions, v.content_bytes,
       d.decisions, d.answers, t.threads, t.comments, f.files, f.blobs, f.file_bytes
FROM (SELECT id, namespace, title, deleted_at FROM artifacts
      WHERE deleted_at IS NOT NULL AND id > %s ORDER BY id LIMIT %s) a
CROSS JOIN LATERAL (
    SELECT count(*) AS versions, coalesce(sum(octet_length(content)), 0) AS content_bytes
    FROM versions WHERE artifact_id = a.id
) v
CROSS JOIN LATERAL (
    SELECT count(DISTINCT q.id) AS decisions, count(r.decision_id) AS answers
    FROM decisions q LEFT JOIN answers r ON r.decision_id = q.id WHERE q.artifact_id = a.id
) d
CROSS JOIN LATERAL (
    SELECT count(DISTINCT h.id) AS threads, count(c.id) AS comments
    FROM threads h LEFT JOIN comments c ON c.thread_id = h.id WHERE h.artifact_id = a.id
) t
CROSS JOIN LATERAL (
    SELECT coalesce(sum(paths), 0)::bigint AS files, count(*) AS blobs, coalesce(sum(size), 0) AS file_bytes
    FROM (
        SELECT count(*) AS paths, max(size) AS size FROM files WHERE artifact_id = a.id GROUP BY sha256
    ) hashes
) f
ORDER BY a.id
"""

#: Include even active-only blobs in the walk so a batch always has a last key. Discard those after the read.
_BLOBS: Final = """
SELECT b.sha256, octet_length(b.data) AS size, r.archived, r.active, coalesce(r.artifacts, '{}') AS artifacts,
       CASE WHEN r.active = 0 THEN r.last_archive END AS since
FROM (SELECT sha256, data FROM blobs WHERE sha256 > %s ORDER BY sha256 LIMIT %s) b
CROSS JOIN LATERAL (
    SELECT count(a.deleted_at) AS archived, count(*) - count(a.deleted_at) AS active,
           array_agg(DISTINCT a.id ORDER BY a.id) AS artifacts, max(a.deleted_at) AS last_archive
    FROM files f JOIN artifacts a ON a.id = f.artifact_id WHERE f.sha256 = b.sha256
) r
ORDER BY b.sha256
"""
