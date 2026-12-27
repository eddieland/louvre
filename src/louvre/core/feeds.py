"""A feed's visible pages and their continuations (L3).

An event keeps its seq for life. A reader passing an archived event needs a different continuation from one who saw
it before archive, even if both end on the very same visible event. Each position means "through high except missed".
Only events in this subscription count. Read everything in the caller's snapshot, then keep the position separately
before returning the page. Losing a response cannot consume the page. An empty poll allocates nothing.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from louvre.core.db import Connection, limited

if TYPE_CHECKING:
    from louvre.core.store import Store


class Feed(StrEnum):
    """The two independent event sequences."""

    COMMENTS = "comments"
    DECISIONS = "decisions"


@dataclass(frozen=True)
class Position:
    """What the reader has passed in this stream once the page ends."""

    stream: bytes
    since: int
    size: int
    high: int
    missed: str

    def through(self, conn: Connection) -> int:
        """Keep a continuation for a nonempty page, reusing it on retries and forks that meet again.

        Returns:
            An integer to pass back on this same feed and filter. A previous cursor never changes meaning.
        """
        if not self.size:
            return self.since
        with conn.transaction():
            limited(conn)
            # Most clients follow one path. A second path (a different set of gaps) gets a fresh number.
            # The unique key arbitrates concurrent calls without ever changing an already issued position.
            while True:
                row = conn.execute(
                    """
                    WITH known AS (
                        SELECT position FROM feed_positions WHERE stream = %(stream)s AND high = %(high)s
                        AND missed = %(missed)s::int8multirange AND position > %(since)s ORDER BY position LIMIT 1
                    ), made AS (
                        INSERT INTO feed_positions (stream, position, high, missed)
                        SELECT %(stream)s, greatest(%(since)s, base, coalesce((
                            SELECT max(position) FROM feed_positions WHERE stream = %(stream)s
                        ), 0)) + %(size)s, %(high)s, %(missed)s::int8multirange
                        FROM feed_start WHERE NOT EXISTS (SELECT FROM known)
                        ON CONFLICT DO NOTHING RETURNING position
                    )
                    SELECT position FROM known UNION ALL SELECT position FROM made
                    """,
                    {
                        "stream": self.stream,
                        "since": self.since,
                        "size": self.size,
                        "high": self.high,
                        "missed": self.missed,
                    },
                ).fetchone()
                if row:
                    return int(row["position"])


def page(
    store: "Store",
    feed: Feed,
    origin: Mapping[str, str] | None,
    since: int,
    limit: int,
) -> tuple[list[int], Position]:
    """Read a page in the store's open snapshot.

    Returns:
        The visible event numbers in delivery order and the gaps to keep for a later restore.
    """
    stream, scope = _stream(store, feed, origin)
    conn = store.connection
    previous = conn.execute(
        "SELECT high, missed::text FROM feed_positions WHERE stream = %s AND position = %s",
        (stream, since),
    ).fetchone()
    # A cursor issued before this migration was a raw seq.
    high = int(previous["high"]) if previous else since
    missed = str(previous["missed"]) if previous else "{}"
    params = scope | {"high": high, "missed": missed, "limit": limit}
    rows = conn.execute(
        "SELECT seq FROM feed_entries WHERE feed = %(feed)s AND deleted_at IS NULL"
        " AND (%(all)s OR namespace = ANY(%(namespaces)s)) AND origin @> %(filter)s::jsonb"
        " AND (seq > %(high)s OR (%(missed)s::int8multirange <> '{}' AND seq <@ %(missed)s::int8multirange))"
        " ORDER BY greatest(returned, seq), seq LIMIT %(limit)s",
        params,
    ).fetchall()
    seqs = [int(row["seq"]) for row in rows]
    if not seqs:
        return [], Position(stream, since, 0, high, missed)
    end = max(high, *seqs)
    if missed == "{}" and end - high == len(seqs):
        return seqs, Position(stream, since, len(seqs), end, missed)
    # A page can stop part-way through a restore. Include even visible events still owed after the page break.
    gaps = conn.execute(
        """
        SELECT ((%(missed)s::int8multirange + coalesce((
            SELECT range_agg(int8range(seq, seq, '[]')) FROM feed_entries
            WHERE feed = %(feed)s AND seq > %(high)s AND seq <= %(end)s
            AND (%(all)s OR namespace = ANY(%(namespaces)s)) AND origin @> %(filter)s::jsonb
        ), '{}')) - (
            SELECT range_agg(int8range(n, n, '[]')) FROM unnest(%(seqs)s::bigint[]) n
        ))::text AS missed
        """,
        params | {"end": end, "seqs": seqs},
    ).fetchone()
    assert gaps is not None  # noqa: S101  (one expression)
    return seqs, Position(stream, since, len(seqs), end, str(gaps["missed"]))


def current(store: "Store", feed: Feed, origin: Mapping[str, str] | None) -> Position:
    """Find the cursor for feedback_pending in its snapshot, without fetching every event into the client.

    Returns:
        The end of the visible feed. Hidden events above it will be found naturally on the next page.
    """
    stream, scope = _stream(store, feed, origin)
    row = store.connection.execute(
        """
        WITH totals AS (
            SELECT count(*) FILTER (WHERE deleted_at IS NULL) AS size,
                   coalesce(max(seq) FILTER (WHERE deleted_at IS NULL), 0) AS high,
                   coalesce(range_agg(int8range(seq, seq, '[]')) FILTER (WHERE deleted_at IS NOT NULL), '{}') AS hidden
            FROM feed_entries WHERE feed = %(feed)s AND (%(all)s OR namespace = ANY(%(namespaces)s))
            AND origin @> %(filter)s::jsonb
        )
        SELECT size, high, (hidden * int8multirange(int8range(0, high, '[]')))::text AS missed FROM totals
        """,
        scope,
    ).fetchone()
    assert row is not None  # noqa: S101  (one aggregate)
    return Position(stream, 0, int(row["size"]), int(row["high"]), str(row["missed"]))


def _stream(store: "Store", feed: Feed, origin: Mapping[str, str] | None) -> tuple[bytes, dict[str, object]]:
    reach = store.reach()
    filters = dict(origin or {})
    key = [feed, store.scope.token_id or store.scope.account_id, reach, filters]
    stream = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).digest()
    return stream, {"feed": feed, "filter": json.dumps(filters)} | reach
