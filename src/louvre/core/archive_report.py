"""What is off the shelf and what still points to it (M25). One read-only snapshot of the whole store.

A board retains its frames in JSON, even when the board itself has no visible frames. A blob can be named at many
paths, by old versions and across namespaces. Account for each hash once, outside the artifacts' own byte counts.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from louvre.core.db import Connection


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
    with conn.transaction():
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        # Count each branch separately. A thread's replies must not multiply its artifact's versions or frames.
        entries = conn.execute(
            """
            WITH tiles AS (
                SELECT b.id, frame->>'artifact_id' AS target FROM boards b, jsonb_array_elements(b.frames) frame
            ), pins AS (
                SELECT target, count(DISTINCT id) AS boards, count(*) AS frames FROM tiles GROUP BY target
            )
            SELECT a.id, a.namespace, a.title, a.deleted_at AS since,
                   v.versions, v.content_bytes, coalesce(p.boards, 0) AS boards, coalesce(p.frames, 0) AS frames,
                   d.decisions, d.answers, t.threads, t.comments, f.files, f.blobs, f.file_bytes
            FROM artifacts a LEFT JOIN pins p ON p.target = a.id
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
            WHERE a.deleted_at IS NOT NULL ORDER BY a.deleted_at, a.id
            """,
        ).fetchall()
        blobs = conn.execute(
            """
            WITH refs AS (
                SELECT f.sha256, count(a.deleted_at) AS archived, count(*) - count(a.deleted_at) AS active,
                       array_agg(DISTINCT a.id ORDER BY a.id) AS artifacts, max(a.deleted_at) AS last_archive
                FROM files f JOIN artifacts a ON a.id = f.artifact_id GROUP BY f.sha256
            )
            SELECT b.sha256, octet_length(b.data) AS size, coalesce(r.archived, 0) AS archived,
                   coalesce(r.active, 0) AS active, coalesce(r.artifacts, '{}') AS artifacts,
                   CASE WHEN r.active = 0 THEN r.last_archive END AS since
            FROM blobs b LEFT JOIN refs r ON r.sha256 = b.sha256
            WHERE r.sha256 IS NULL OR r.archived > 0 ORDER BY b.sha256
            """,
        ).fetchall()
        missing = conn.execute(
            "SELECT b.id, frame->>'artifact_id' AS target FROM boards b, jsonb_array_elements(b.frames) frame"
            " WHERE NOT EXISTS (SELECT 1 FROM artifacts a WHERE a.id = frame->>'artifact_id') ORDER BY b.id, target",
        ).fetchall()
    return Report(
        [Entry(**row) for row in entries],
        [Blob(**row) for row in blobs],
        [(row["id"], row["target"]) for row in missing],
    )
