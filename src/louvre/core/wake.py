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
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Mapping
from collections.abc import Set as AbstractSet
from contextlib import asynccontextmanager, suppress

import anyio

#: What a request hears from its client by: ASGI's receive, whose last message says the client has gone.
type Receive = Callable[[], Awaitable[Mapping[str, object]]]


class Wake:
    """Tells listeners, each in an event loop, of the writes other threads commit."""

    def __init__(self) -> None:
        """Start with nobody listening."""
        self._lock = threading.Lock()
        self._listeners: set[Listener] = set()
        #: Whether the server is stopping, so nobody waits any more.
        self.closed = False

    @asynccontextmanager
    async def listening(self, artifact_id: str | None, receive: Receive | None = None) -> AsyncIterator["Listener"]:
        """Listen for writes to an artifact, or to any for None, for a request, while the block lasts.

        Its client's leaving, which `receive` says once the request's body is read, ends its waits as a write does.

        Yields:
            The listener.
        """
        listener = Listener(self, artifact_id, asyncio.get_running_loop())
        leaving = None if receive is None else asyncio.create_task(listener.hear(receive))
        with self._lock:
            self._listeners.add(listener)
        try:
            yield listener
        finally:
            with self._lock:
                self._listeners.discard(listener)
            if leaving is not None:
                leaving.cancel()

    def notify(self, artifact_ids: Collection[str]) -> None:
        """Say a write to `artifact_ids` committed, from any thread; for none, one that did not say which it reached."""
        with self._lock:
            listeners = [x for x in self._listeners if not artifact_ids or x.hears(artifact_ids)]
        for listener in listeners:
            listener.wake()

    def close(self) -> None:
        """End every wait, those to come included: the server is stopping, and would stop only once they had."""
        self.closed = True
        self.notify(())


class Listener:
    """One request, waiting for a write to an artifact, to one of several, or to any."""

    def __init__(self, wake: Wake, artifact_id: str | None, loop: asyncio.AbstractEventLoop) -> None:
        """Listen to `wake` for writes to `artifact_id`, or to any for None, waiting in `loop`."""
        #: The ids listened on, artifacts' and boards', or None for every write: replaced whole, never changed in place.
        self.listens: AbstractSet[str] | None = None if artifact_id is None else frozenset({artifact_id})
        #: Whether the request's client has closed its connection, so nobody is there to answer.
        self.gone = False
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

    async def hear(self, receive: Receive) -> None:
        """Hear from the client by `receive` until it has gone, and end the wait then."""
        while (await receive())["type"] != "http.disconnect":
            pass
        self.gone = True
        self._woken.set()

    def hears(self, artifact_ids: Collection[str]) -> bool:
        """Say whether a write to `artifact_ids` is one it listens for.

        Returns:
            True when it is.
        """
        listens = self.listens
        return listens is None or not listens.isdisjoint(artifact_ids)

    def wake(self) -> None:
        """End the wait, from any thread."""
        # A loop that has closed has nobody left waiting in it.
        with suppress(RuntimeError):
            self._loop.call_soon_threadsafe(self._woken.set)
