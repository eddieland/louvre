"""Waiting for people: one call that returns when a person comments or answers, or at its timeout (REQUIREMENTS U15).

An agent in a review loop publishes, then waits for the person reading to say something. Paging `comment_feed` and
`decision_feed` for that spends a call, and its tokens, on every empty page; `Waiting.wait` reads both feeds itself, a
read every `POLL_EVERY`, and returns once either holds a change a person made, on the artifact waited on, past the
cursors given, or once a page it waits on records an error as it runs in a reader's browser (louvre.core.page_errors).
The agent's cursors come back moved past what it read, so the next wait starts where this one ended.

Each read is a transaction of its own, and nothing is held between them, so a wait runs on any instance and behind a
pooler in transaction mode (D010, D013). Louvre is still called, never calling (C1): the wait is the agent's call.
While it waits on an artifact, the agent is present there `waiting` (louvre.core.presence), so the person reading
knows their next comment reaches it.
"""

import time
from collections.abc import Callable, Mapping, Sequence
from datetime import timedelta
from typing import Final

from louvre.core import page_errors, patches
from louvre.core.decisions import Decisions
from louvre.core.presence import LEAST_FOR, Activity, Presence
from louvre.core.store import Store

#: How long a wait lasts unless it names another time, and the most it may name. A minute and under suits the MCP
#: clients whose calls time out at sixty seconds; a wait that ends with nothing is simply made again.
WAIT_FOR: Final = timedelta(seconds=50)
MOST_WAIT: Final = timedelta(minutes=5)
#: How often a wait reads the feeds.
POLL_EVERY: Final = timedelta(seconds=1)
#: How long the agent stays present waiting past the wait's end, so the page does not blink between two waits.
GRACE: Final = timedelta(seconds=15)


class Waiting:
    """Waits for people's comments and answers on the artifacts a store's scope reaches."""

    def __init__(
        self,
        store: Store,
        *,
        clock: Callable[[], float] = time.monotonic,
        pause: Callable[[float], None] = time.sleep,
    ) -> None:
        """Wait through `store`, held to its scope, telling time by `clock` and waiting between reads with `pause`."""
        self._store = store
        self._clock = clock
        self._pause = pause

    def wait(
        self,
        *,
        artifact_id: str | None = None,
        origin: Mapping[str, str] | None = None,
        since: int = 0,
        decisions_since: int = 0,
        errors_since: int = 0,
        lasting: timedelta = WAIT_FOR,
    ) -> dict[str, object]:
        """Wait up to `lasting` for a person's change past the cursors, on `artifact_id`, or the artifacts of `origin`.

        Returns:
            `comments`, the people's changes to comments and threads, as `comment_feed` gives them; `decisions`, their
            answers and the like, as `decision_feed` gives them; `edits`, the patches those comments' threads carry, as
            `edits_read` gives them (louvre.core.patches); `errors`, what the pages threw as they ran, as
            `page_errors` gives them; `since`, `decisions_since`, and `errors_since`, the cursors to pass the next
            wait, or the feeds; and `timed_out`, true when nothing came.

        Raises:
            Refused: `out_of_scope` for a scope that may not read, or an artifact outside it; `not_found` for no such
                artifact; `invalid` for a cursor that is no seq.
        """
        store = self._store
        if artifact_id is not None:
            with store.reading():
                store.artifact_row(artifact_id)
            _say_waiting(store, artifact_id, lasting)
        deadline = self._clock() + lasting.total_seconds()
        while True:
            comments, since = _people(store.feed(origin, since), artifact_id)
            decisions, decisions_since = _people(Decisions(store).feed(origin, decisions_since), artifact_id)
            errors, errors_since = page_errors.since(store, errors_since, artifact_id=artifact_id, origin=origin)
            left = deadline - self._clock()
            if comments or decisions or errors or left <= 0:
                return {
                    "comments": comments,
                    "decisions": decisions,
                    "edits": patches.carried(store, {str(c["thread_id"]) for c in comments}),
                    "errors": errors,
                    "since": since,
                    "decisions_since": decisions_since,
                    "errors_since": errors_since,
                    "timed_out": not (comments or decisions or errors),
                }
            self._pause(min(POLL_EVERY.total_seconds(), left))


def _say_waiting(store: Store, artifact_id: str, lasting: timedelta) -> None:
    """Show the scope's agent waiting on the artifact for the wait and a little past it; a person shows nothing."""
    author = store.scope.author
    if author.kind == "agent" and author.on_behalf_of is not None:
        Presence(store).say(artifact_id, Activity.WAITING, lasting=max(LEAST_FOR, lasting + GRACE))


def _people(page: Sequence[object], artifact_id: str | None) -> tuple[list[dict[str, object]], int]:
    """Keep a feed's page's changes made by a person, on `artifact_id` when it names one.

    Returns:
        Those changes, and the `seq` the page runs through, from its `end` line.
    """
    *changes, end = page
    assert isinstance(end, dict)  # noqa: S101  (a feed's page ends with its end line)
    kept = [
        change
        for change in changes
        if isinstance(change, dict)
        and _by_person(change)
        and (artifact_id is None or change.get("artifact_id") == artifact_id)
    ]
    return kept, int(str(end["through"]))


def _by_person(change: Mapping[object, object]) -> bool:
    author = change.get("author")
    return isinstance(author, dict) and author.get("kind") == "person"
