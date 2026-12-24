"""Waiting for people: one call that returns when a person comments or answers, or at its timeout (REQUIREMENTS U15).

An agent in a review loop publishes, then waits for the person reading to say something. Paging `comment_feed` and
`decision_feed` for that spends a call, and its tokens, on every empty page; a `Wait` reads both feeds itself, look
after look, and answers once either holds a change a person made, on the artifact waited on, past the cursors given, or
once a page it waits on records an error as it runs in a reader's browser (louvre.core.page_errors). The agent's
cursors come back moved past what it read, so the next wait starts where this one ended.

Whoever runs the wait (louvre.mcp.server) looks, then waits for a write in this process (louvre.core.wake), or for
`POLL_EVERY`, and looks again. The looks a wake brings on answer a person's comment at once; the others find a write
that came through another instance (D010). Each look opens a store of its own, so nothing is held between them, no
connection and no thread, and a wait runs on any instance and behind a pooler in transaction mode (D013). Louvre is
still called, never calling (C1): the wait is the agent's call. While it waits on an artifact, the agent is present
there `waiting` (louvre.core.presence), so the person reading knows their next comment reaches it.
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
#: How long a wait goes without looking when nothing wakes it: how late it learns of a write through another instance.
POLL_EVERY: Final = timedelta(seconds=1)
#: How long the agent stays present waiting past the wait's end, so the page does not blink between two waits.
GRACE: Final = timedelta(seconds=15)
#: How long a client that has left may take to wait again before its agent is no longer shown waiting: one that makes a
#: call again by itself does so at once.
AGAIN_WITHIN: Final = timedelta(seconds=1)
#: When some clients cut a call short, for their agent to make again: that takes it a few seconds, and not `GRACE`. How
#: far from it a cut may fall is `AGAIN_WITHIN`.
CUT_AT: Final = timedelta(seconds=60)


class Wait:
    """One wait for people's comments and answers, its cursors moving on with each look."""

    def __init__(
        self,
        *,
        artifact_id: str | None = None,
        origin: Mapping[str, str] | None = None,
        since: int = 0,
        decisions_since: int = 0,
        errors_since: int = 0,
        lasting: timedelta = WAIT_FOR,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Wait, from now by `clock` and for `lasting`, for a person's change past the cursors.

        On `artifact_id`, or on the artifacts whose origin holds `origin`, of those each look's store reaches.
        """
        #: The artifact waited on, or None for every one in reach.
        self.artifact_id = artifact_id
        self._origin = origin
        self._since = since
        self._decisions_since = decisions_since
        self._errors_since = errors_since
        self._lasting = lasting
        self._clock = clock
        self._began = clock()
        self._deadline = clock() + lasting.total_seconds()
        self._looked = False
        #: Until when the agent is shown waiting on the artifact, once it is.
        self._shown_until: str | None = None

    @property
    def pause(self) -> float:
        """How long to wait for a write before the next look, in seconds."""
        return max(0.0, min(POLL_EVERY.total_seconds(), self._deadline - self._clock()))

    def look(self, store: Store, *, last: bool = False) -> dict[str, object] | None:
        """Read what people have done since the look before, through `store`, held to its scope.

        Returns:
            None while there is nothing and the wait goes on. Once there is something, or the time is up, or this look
            is the `last`: `comments`, the people's changes to comments and threads, as `comment_feed` gives them;
            `decisions`, their answers and the like, as `decision_feed` gives them; `edits`, the patches those
            comments' threads carry, as `edits_read` gives them (louvre.core.patches); `errors`, what the pages threw
            as they ran, as `page_errors` gives them; `since`, `decisions_since`, and `errors_since`, the cursors to
            pass the next wait, or the feeds; and `timed_out`, true when nothing came.

        Raises:
            Refused: `out_of_scope` for a scope that may not read, or an artifact outside it; `not_found` for no such
                artifact; `invalid` for a cursor that is no seq.
        """
        artifact_id = self.artifact_id
        if artifact_id is not None:
            if not self._looked:
                with store.reading():
                    store.artifact_row(artifact_id)
                self._shown_until = _say_waiting(store, artifact_id, self._lasting)
            elif self._shown_until is not None and not Presence(store).is_present(artifact_id):
                # Another session of the same agent, which shares its presence, has left: this one is waiting still.
                left = timedelta(seconds=max(0.0, self._deadline - self._clock()))
                self._shown_until = _say_waiting(store, artifact_id, left)
        self._looked = True
        # Read before the feeds, so a wait whose time runs out while it reads them looks once more.
        done = last or self._clock() >= self._deadline
        comments, self._since = _people(store.feed(self._origin, self._since), artifact_id)
        decisions, self._decisions_since = _people(
            Decisions(store).feed(self._origin, self._decisions_since),
            artifact_id,
        )
        errors, self._errors_since = page_errors.since(
            store,
            self._errors_since,
            artifact_id=artifact_id,
            origin=self._origin,
        )
        if not (comments or decisions or errors or done):
            return None
        if artifact_id is not None:
            # The call is on the artifact, whichever look answers it, so it keeps its agent present there.
            store.named.add(artifact_id)
        return {
            "comments": comments,
            "decisions": decisions,
            "edits": patches.carried(store, {str(c["thread_id"]) for c in comments}),
            "errors": errors,
            "since": self._since,
            "decisions_since": self._decisions_since,
            "errors_since": self._errors_since,
            "timed_out": not (comments or decisions or errors),
        }

    @property
    def cut(self) -> bool:
        """Whether the wait has lasted as long as some clients let a call, so one leaving now is likely to be back."""
        return abs(self._clock() - self._began - CUT_AT.total_seconds()) <= AGAIN_WITHIN.total_seconds()

    def leave(self, store: Store, *, lasting: timedelta) -> None:
        """Stop showing the agent waiting once `lasting` has passed, its client having gone, unless it waits again."""
        if self.artifact_id is not None and self._shown_until is not None:
            Presence(store).waited(self.artifact_id, self._shown_until, lasting=lasting)


def _say_waiting(store: Store, artifact_id: str, lasting: timedelta) -> str | None:
    """Show the scope's agent waiting on the artifact for the wait and a little past it; a person shows nothing.

    Returns:
        Until when it is shown, or None for a person.
    """
    author = store.scope.author
    if author.kind == "agent" and author.on_behalf_of is not None:
        said = Presence(store).say(artifact_id, Activity.WAITING, lasting=max(LEAST_FOR, lasting + GRACE))
        return str(said["expires_at"])
    return None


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
