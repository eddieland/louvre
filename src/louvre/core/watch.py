"""Watching an artifact: a token for what its page shows, and which parts of it have changed since one (U23).

An open page asks to hear of a change (louvre.web.api.watch), naming the token of what it last knew. A token holds a
digest of each part the page reads apart: the artifact and its latest version, its threads and their receipts, the
agents present, and its decisions. The page gets a new token with each answer and reads again only what changed. It
means nothing to the page, and a token no longer understood, such as one from before an upgrade, has everything
changed since it. A board's token is one digest, of everything its page shows.
"""

import hashlib
import json
from collections.abc import Mapping
from enum import StrEnum
from typing import Final

from louvre.core.presence import IS_QUIET, QUIET_AFTER, Activity
from louvre.core.store import Store

#: The most characters of a token, with room to spare.
MAX_TOKEN: Final = 100
#: How many characters of each part's digest a token holds: a change that keeps them all shows at the page's next poll.
_DIGEST: Final = 16


class Part(StrEnum):
    """What a page reads of an artifact, apart from the rest: in the order a token holds their digests."""

    #: The artifact, its versions, and what its agent said of the latest.
    ARTIFACT = "artifact"
    #: Its threads, with their receipts.
    THREADS = "threads"
    #: The agents at work on it now.
    PRESENCE = "presence"
    #: Its decisions, and their answers.
    DECISIONS = "decisions"


#: What a board's page reads, all at once, as a watch on it names what changed.
BOARD: Final = "board"


def token(store: Store, artifact_id: str) -> str:
    """Make the token of an artifact as it is now.

    Returns:
        The token.

    Raises:
        Refused: `not_found` or `out_of_scope` for the artifact.
    """
    with store.reading():
        artifact = store.artifact_row(artifact_id)
        latest = artifact["latest_version"]
        found = store.connection.execute(
            "SELECT (SELECT v.note FROM versions v WHERE v.artifact_id = %(a)s AND v.n = %(latest)s) AS note,"
            " (SELECT max(ch.seq) FROM changes ch JOIN threads t ON t.id = ch.thread_id WHERE t.artifact_id = %(a)s)"
            " AS changed,"
            # Over every thread, not the latest: one can be marked as of a time before another's (receipts.saw).
            " (SELECT sum(extract(epoch FROM t.seen_at)) FROM threads t WHERE t.artifact_id = %(a)s) AS seen,"
            # A receipt says too that those given a thread left it, and no longer once another has it.
            " (SELECT concat(sum(extract(epoch FROM h.given_at)), ' ', count(*) FILTER (WHERE h.until <= now()))"
            " FROM holds h JOIN threads t ON t.id = h.thread_id WHERE t.artifact_id = %(a)s) AS held,"
            " (SELECT max(e.seq) FROM decision_events e JOIN decisions d ON d.id = e.decision_id"
            " WHERE d.artifact_id = %(a)s) AS decided",
            {"a": artifact_id, "latest": latest},
        ).fetchone()
        assert found is not None  # noqa: S101  (a SELECT of values is one row)
        # Not when each last called, which changes nothing the page shows.
        present = store.connection.execute(
            f"SELECT p.author_id, p.display_name, p.activity, p.note, p.thread_id, p.since, {IS_QUIET} AS quiet"  # noqa: S608  (constant SQL; values are bound)
            " FROM presence p WHERE p.artifact_id = %(a)s AND p.expires_at > now() ORDER BY p.author_id",
            {"a": artifact_id, "quiet": QUIET_AFTER},
        ).fetchall()
    # A thread's receipt says a version came after its comment, and that an agent is replying in it (receipts).
    replying = [(p["thread_id"], p["since"]) for p in present if p["activity"] == Activity.REPLYING and not p["quiet"]]
    return ".".join(
        (
            _digest(latest, artifact["title"], found["note"]),
            _digest(found["changed"], found["seen"], found["held"], latest, replying),
            _digest(*(tuple(p.values()) for p in present)),
            _digest(found["decided"]),
        ),
    )


def changed(was: str, now: str) -> list[Part]:
    """Say which parts differ from the token `was` to the token `now`.

    Returns:
        Them; every one when `was` is no token of this version of Louvre's.
    """
    before, after = was.split("."), now.split(".")
    if len(before) != len(after):
        return list(Part)
    return [part for part, a, b in zip(Part, before, after, strict=True) if a != b]


def board_token(shown: Mapping[str, object]) -> str:
    """Make the token of a board as `boards.shown` shows it now.

    Returns:
        The token.
    """
    return _digest(shown)


def _digest(*values: object) -> str:
    return hashlib.sha256(json.dumps(values, default=str).encode()).hexdigest()[:_DIGEST]
