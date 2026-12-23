"""The wake: what a committed write tells the requests waiting for one, in this process (REQUIREMENTS U23).

An agent's `feedback_wait` (louvre.core.wait) answers when a person writes. Rather than sleep between its reads, it
listens here: `Store.writing` wakes whoever listens on the artifact once its write has committed, so what they read
next holds it. A listener starts listening, and forgets what woke it before, ahead of each read, so a write that
commits after the read, however soon, still ends the wait that follows it.

It reaches this process alone. A deployment runs several instances (D010), and a write may come through another, so a
wake is never the only way to learn of one: whoever waits also reads again every so often. The app makes one wake and
passes it to what writes and what waits.
"""

import asyncio
import threading
from collections.abc import Collection, Iterator
from contextlib import contextmanager, suppress

import anyio


class Wake:
    """Tells listeners, each in an event loop, of the writes other threads commit."""

    def __init__(self) -> None:
        """Start with nobody listening."""
        self._lock = threading.Lock()
        self._listeners: set[Listener] = set()
        #: Whether the server is stopping, so nobody waits any more.
        self.closed = False

    @contextmanager
    def listening(self, artifact_id: str | None) -> Iterator["Listener"]:
        """Listen for writes to an artifact, or to any for None, in the running event loop, while the block lasts.

        Yields:
            The listener.
        """
        listener = Listener(self, artifact_id, asyncio.get_running_loop())
        with self._lock:
            self._listeners.add(listener)
        try:
            yield listener
        finally:
            with self._lock:
                self._listeners.discard(listener)

    def notify(self, artifact_ids: Collection[str]) -> None:
        """Say a write to `artifact_ids` committed, from any thread; for none, one that did not say which it reached."""
        with self._lock:
            listeners = [x for x in self._listeners if not artifact_ids or x.artifact_id in {None, *artifact_ids}]
        for listener in listeners:
            listener.wake()

    def close(self) -> None:
        """End every wait, those to come included: the server is stopping, and would stop only once they had."""
        self.closed = True
        self.notify(())


class Listener:
    """One request, waiting for a write to an artifact, or to any."""

    def __init__(self, wake: Wake, artifact_id: str | None, loop: asyncio.AbstractEventLoop) -> None:
        """Listen to `wake` for writes to `artifact_id`, or to any for None, waiting in `loop`."""
        #: The artifact listened on, or None for every one.
        self.artifact_id = artifact_id
        self._wake = wake
        self._loop = loop
        self._woken = asyncio.Event()

    def clear(self) -> None:
        """Forget the writes so far, as the read about to be made will hold them."""
        self._woken.clear()

    async def wait(self, seconds: float) -> None:
        """Wait for a write since the last `clear`, for `seconds` at most, and not at all once the wake is closed."""
        if self._wake.closed:
            return
        with anyio.move_on_after(seconds):
            await self._woken.wait()

    def wake(self) -> None:
        """End the wait, from any thread."""
        # A loop that has closed has nobody left waiting in it.
        with suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self._woken.set)
