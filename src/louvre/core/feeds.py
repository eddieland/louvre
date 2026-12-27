"""A feed's visible pages and their continuations (L3).

An event keeps its seq for life. A reader passing an archived event needs a different continuation from one who saw
it before archive, even if both end on the very same visible event. Each position means "through high except missed".
An artifact wait leaves the other artifacts' events in missed too. Read everything in the caller's snapshot, then
keep the position separately before returning the page. Losing a response cannot consume the page. An empty poll
allocates nothing.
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
    expired: bool = False
    renew: bool = False

    def end(self, conn: Connection) -> dict[str, object]:
        """Make the end line, warning only when the reader's saved gaps have expired.

        Returns:
            The cursor and, on expiry, a warning that this page started again from zero.
        """
        line: dict[str, object] = {"kind": "end", "through": self.through(conn)}
        if self.expired:
            line["cursor_expired"] = True
        return line

    def through(self, conn: Connection) -> int:
        """Keep a continuation for a nonempty page, reusing it on retries and forks that meet again.

        Returns:
            An integer to pass back on this same feed and filter. A kept cursor never changes meaning.
        """
        if not (self.size or self.expired or self.renew):
            return self.since
        with conn.transaction():
            limited(conn)
            # Prune a bounded batch on use. No timer, no sweep of all the streams and no lock on a busy page.
            conn.execute(
                """
                DELETE FROM feed_positions WHERE (stream, position) IN (
                    SELECT stream, position FROM feed_positions WHERE kept_on < current_date - 30
                    AND position <= (SELECT first FROM feed_floor)
                    ORDER BY kept_on LIMIT 128 FOR UPDATE SKIP LOCKED
                )
                """,
            )
            if not self.size:
                if self.renew:
                    conn.execute(
                        "UPDATE feed_positions SET kept_on = current_date WHERE stream = %s AND position = %s"
                        " AND kept_on < current_date",
                        (self.stream, self.since),
                    )
                return self.since
            # Most clients follow one path. A second path (a different set of gaps) gets a fresh number.
            # The unique key arbitrates concurrent calls without ever changing an already issued position.
            while True:
                row = conn.execute(
                    """
                    WITH known AS (
                        SELECT position FROM feed_positions WHERE stream = %(stream)s AND high = %(high)s
                        AND missed = %(missed)s::int8multirange AND position > %(since)s
                        AND kept_on >= current_date - 30 ORDER BY position LIMIT 1
                    ), renewed AS (
                        UPDATE feed_positions SET kept_on = current_date WHERE stream = %(stream)s
                        AND position = (SELECT position FROM known) AND kept_on < current_date
                    ), made AS (
                        INSERT INTO feed_positions (stream, position, high, missed)
                        SELECT %(stream)s, greatest(%(since)s, first, coalesce((
                            SELECT max(position) FROM feed_positions WHERE stream = %(stream)s
                        ), 0)) + %(size)s, %(high)s, %(missed)s::int8multirange
                        FROM feed_floor WHERE NOT EXISTS (SELECT FROM known)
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
    *,
    artifact_id: str | None = None,
) -> tuple[list[int], Position]:
    """Read a page in the store's open snapshot.

    Returns:
        The visible event numbers in delivery order and the gaps to keep for a later restore.
    """
    stream, scope = _stream(store, feed, origin)
    conn = store.connection
    previous = conn.execute(
        "SELECT p.high, p.missed::text, p.kept_on < current_date AS renew,"
        " p.position IS NULL AND %s > s.base AS expired FROM feed_start s"
        " LEFT JOIN feed_positions p ON p.stream = %s AND p.position = %s AND p.kept_on >= current_date - 30",
        (since, stream, since),
    ).fetchone()
    assert previous is not None  # noqa: S101  (one feed_start row)
    # A pre-0020 cursor is a seq. An expired position can exceed every seq, so start that feed over.
    # Reset since as well as high so even an empty page hands back a usable cursor.
    expired = bool(previous["expired"])
    if expired:
        since = 0
    high = int(previous["high"] or since)
    missed = str(previous["missed"] or "{}")
    params = scope | {"high": high, "missed": missed, "limit": limit, "artifact": artifact_id}
    rows = conn.execute(
        "SELECT seq FROM feed_entries WHERE feed = %(feed)s AND deleted_at IS NULL"
        " AND (%(artifact)s::text IS NULL OR artifact_id = %(artifact)s)"
        " AND (%(all)s OR namespace = ANY(%(namespaces)s)) AND origin @> %(filter)s::jsonb"
        " AND (seq > %(high)s OR (%(missed)s::int8multirange <> '{}' AND seq <@ %(missed)s::int8multirange))"
        " ORDER BY greatest(returned, seq), seq LIMIT %(limit)s",
        params,
    ).fetchall()
    seqs = [int(row["seq"]) for row in rows]
    if not seqs:
        return [], Position(stream, since, 0, high, missed, expired, bool(previous["renew"]))
    end = max(high, *seqs)
    if missed == "{}" and end - high == len(seqs):
        return seqs, Position(stream, since, len(seqs), end, missed, expired)
    # Count gaps over the whole subscription. A page can stop mid-restore, and a wait on one artifact
    # must still owe the reader every intervening event on another when they switch back to the feed.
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
    return seqs, Position(stream, since, len(seqs), end, str(gaps["missed"]), expired)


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
