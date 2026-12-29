"""A preview only. Never remove a board, an artifact or a file (issue #87).

Even an archived board can come back, so every stored frame still counts. Do not assume that an old artifact
owns all the bytes it names, or that a blob without a path has been unreferenced for any particular time.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from louvre.core.archive_report import Blob, Board, Entry, inspect_archive
from louvre.core.db import Connection


@dataclass(frozen=True)
class Preview:
    """Archived candidates, the older artifacts still in use and the files of the candidates."""

    boards: Sequence[Board]
    artifacts: Sequence[Entry]
    blocked: Sequence[Entry]
    #: Each hash counted once, either named by candidates alone or shared with another artifact.
    exclusive: Sequence[Blob]
    shared: Sequence[Blob]


def plan(conn: Connection, archived_before: datetime) -> Preview:
    """Estimate what might be removed with the given age threshold, across every namespace.

    Returns:
        A preview from short read-only transactions. The store could change between batches.
    """
    report = inspect_archive(conn)
    boards = [board for board in report.boards if board.since < archived_before]
    artifacts: list[Entry] = []
    blocked: list[Entry] = []
    for entry in report.entries:
        if entry.since >= archived_before:
            continue
        if entry.references or entry.open_decisions or entry.open_threads:
            blocked.append(entry)
        else:
            artifacts.append(entry)

    candidates = {item.id for item in artifacts}
    exclusive: list[Blob] = []
    shared: list[Blob] = []
    for blob in report.blobs:
        if candidates.isdisjoint(blob.artifacts):
            continue
        # Check age again at the file read. A restore or a new archive may have landed since the first scan.
        if blob.since is not None and blob.since < archived_before and candidates.issuperset(blob.artifacts):
            exclusive.append(blob)
        else:
            shared.append(blob)
    return Preview(boards, artifacts, blocked, exclusive, shared)
