"""Changes to a version's content at known places, and the unified diff that makes them (louvre.core.edit_sources)."""

import re
from bisect import bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

#: How many unchanged lines a diff shows either side of a change, as `git diff` does.
CONTEXT_LINES: Final = 3


@dataclass(frozen=True)
class Place:
    """A run of a version's content."""

    #: Where it starts, in characters from the content's start.
    start: int
    #: Where it ends, past its last character.
    end: int


@dataclass(frozen=True)
class Change:
    """Words of the source, and what goes in their place, as it is written there."""

    place: Place
    text: str


def unified(content: str, changes: Iterable[Change], name: str) -> str:
    """Write the changes as a unified diff, for `git apply` or `patch`, of a file `name` that is the content.

    `difflib` would find the changed lines by comparing the whole of both; they are known, so only they are read. A line
    ends at a line feed alone, as `git` and `patch` read one.

    Returns:
        The diff, or nothing where the changes change nothing.
    """
    starts = line_starts(content)
    if starts[-1] == len(content):
        starts.pop()
    blocks: list[_Hunk] = []
    for change in sorted(changes, key=lambda c: c.place.start):
        if content[change.place.start : change.place.end] == change.text:
            continue
        first = bisect_right(starts, change.place.start) - 1
        last = bisect_right(starts, change.place.end - 1) - 1
        if blocks and first <= blocks[-1].last:
            blocks[-1] = _Hunk(blocks[-1].first, max(last, blocks[-1].last), (*blocks[-1].changes, change))
        else:
            blocks.append(_Hunk(first, last, (change,)))
    hunks: list[list[_Hunk]] = []
    for block in blocks:
        if hunks and block.first - hunks[-1][-1].last - 1 <= 2 * CONTEXT_LINES:
            hunks[-1].append(block)
        else:
            hunks.append([block])
    grown = 0
    written: list[str] = []
    for hunk in hunks:
        text, more = _hunk(content, starts, hunk, grown)
        written.append(text)
        grown += more
    return f"--- a/{name}\n+++ b/{name}\n{''.join(written)}" if written else ""


def made(content: str, changes: Iterable[Change], within: Place | None = None) -> str:
    """Make the changes in the content, or in a stretch of it that holds them.

    Returns:
        What it then is.
    """
    at, end = (0, len(content)) if within is None else (within.start, within.end)
    parts: list[str] = []
    for change in sorted(changes, key=lambda c: c.place.start):
        parts += [content[at : change.place.start], change.text]
        at = change.place.end
    return "".join([*parts, content[at:end]])


def apart(place: Place, changes: Iterable[Change]) -> bool:
    """Hold a run of the content apart from `changes`.

    Returns:
        Whether none of them is in it.
    """
    return all(place.end <= c.place.start or c.place.end <= place.start for c in changes)


def line_starts(content: str) -> list[int]:
    """Find where each line of the content starts, a line ending at a line feed alone.

    Returns:
        Each one's index; the last is the content's length when it ends with a line feed.
    """
    return [0, *(m.end() for m in re.finditer(r"\n", content))]


@dataclass(frozen=True)
class _Hunk:
    """Lines a diff changes, from 0, the last included, and the changes in them."""

    first: int
    last: int
    changes: Sequence[Change]


def _hunk(content: str, starts: Sequence[int], blocks: Sequence[_Hunk], grown: int) -> tuple[str, int]:
    """Write one hunk of a diff, `grown` lines further on in the new file than in the old.

    Returns:
        The hunk, and how many lines it adds.
    """

    def lines(first: int, past: int) -> str:
        ends = (*starts[first : first + 1], len(content))
        return content[ends[0] : starts[past] if past < len(starts) else len(content)]

    first = max(0, blocks[0].first - CONTEXT_LINES)
    past = min(len(starts), blocks[-1].last + 1 + CONTEXT_LINES)
    body: list[str] = []
    added = 0
    at = first
    for block in blocks:
        body += _marked(" ", lines(at, block.first))
        old = lines(block.first, block.last + 1)
        start = starts[block.first]
        new = _marked("+", made(content, block.changes, Place(start, start + len(old))))
        body += [*_marked("-", old), *new]
        added += len(new) - (block.last + 1 - block.first)
        at = block.last + 1
    body += _marked(" ", lines(at, past))
    count = past - first
    # A side with no lines is said to be after the line before it.
    new_first = first + grown + (1 if count + added else 0)
    return f"@@ -{first + 1},{count} +{new_first},{count + added} @@\n{''.join(body)}", added


def _marked(mark: str, text: str) -> list[str]:
    """Mark each line of a diff's hunk, and say where the file's last line has no line feed.

    Returns:
        The lines.
    """
    lines = [f"{mark}{line}\n" for line in text.split("\n")]
    if text.endswith("\n") or not text:
        lines.pop()
    else:
        lines[-1] += "\\ No newline at end of file\n"
    return lines
