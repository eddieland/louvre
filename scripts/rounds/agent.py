"""The agent's side of a round: it waits for a word over MCP, and answers as the louvre-artifacts skill says."""

import itertools
import json
import threading
import time
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any, Final

#: How long the agent takes to revise, in seconds: left out of what a person waits.
THINK: Final = 2.0
#: How long after it publishes it answers and resolves, in seconds: left out too, by `Agent.on`.
GAP: Final = 1.5

#: What the person said, as `feedback_wait` gives it.
type Said = dict[str, Any]
#: What an agent does about it.
type Does = Callable[[Said], None]
#: Publishes a page as its state has it: a new one, or with an id, that one's next version.
type Makes = Callable[[dict[str, Any], str | None], str]


class Client:
    """Louvre's MCP tools, for one token."""

    def __init__(self, url: str, token: str) -> None:
        """Call the instance at `url` with `token`."""
        self._url, self._token, self._ids = f"{url}/mcp", token, itertools.count(1)
        # Past any proxy of the machine's: the instance is on it.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, name: str, **arguments: object) -> dict[str, Any]:
        """Call a tool.

        Returns:
            What it answered.

        Raises:
            RuntimeError: It refused.
        """
        asked = {
            "jsonrpc": "2.0",
            "id": next(self._ids),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        }
        request = urllib.request.Request(  # noqa: S310  (the instance's own address)
            self._url,
            json.dumps(asked).encode(),
            {
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "Authorization": f"Bearer {self._token}",
            },
        )
        with self._opener.open(request, timeout=120) as response:
            answer = json.load(response)
        if answer.get("error") or answer["result"].get("isError"):
            raise RuntimeError(json.dumps(answer)[:900])
        return json.loads(answer["result"]["content"][0]["text"])


class Agent:
    """Waits on one artifact, and does what it was last told to on each word from the person."""

    def __init__(self, client: Client, artifact: str) -> None:
        """Start waiting."""
        #: What went wrong on its side, to print at the end.
        self.errors: list[str] = []
        #: Set while it has nothing in hand.
        self._idle = threading.Event()
        self._idle.set()
        self._client, self._artifact = client, artifact
        self._does: Does | None = None
        self._stopped = False
        threading.Thread(target=self._run, daemon=True).start()

    def on(self, does: Does) -> None:
        """Do this on the person's next word, once done with the last: what is left of that is no wait on Louvre."""
        self.rest()
        self._does = does

    def rest(self) -> None:
        """Wait until it has nothing in hand.

        Raises:
            RuntimeError: It is still at work after far longer than its work takes.
        """
        if not self._idle.wait(5 * (THINK + GAP)):
            raise RuntimeError("the agent is not done")

    def stop(self) -> None:
        """Wait for nothing more."""
        self._stopped = True

    def _run(self) -> None:
        now = self._client.call("feedback_pending")
        since = {"since": now["since"], "decisions_since": now["decisions_since"], "errors_since": 0}
        while not self._stopped:
            try:
                said = self._client.call("feedback_wait", artifact_id=self._artifact, **since)
                since = {name: said[name] for name in since}
                if self._does and (said["comments"] or said["decisions"]):
                    self._idle.clear()
                    self._does(said)
            except (OSError, RuntimeError, LookupError) as e:
                if not self._stopped:
                    self.errors.append(repr(e))
                    time.sleep(0.3)
            finally:
                self._idle.set()


class Hand:
    """An agent's hand on one artifact: it revises, answers, and resolves, in the order the skill gives."""

    def __init__(self, client: Client, make: Makes, state: Mapping[str, Any] | None = None) -> None:
        """Publish the first version, by `make`."""
        self._client, self._make = client, make
        #: What the rounds have changed of the page.
        self.state: dict[str, Any] = dict(state or {})
        #: The artifact.
        self.id = make(self.state, None)

    def publish(self, **new: object) -> None:
        """Publish the page with these changes."""
        self.state |= new
        self._make(self.state, self.id)

    def revise(self, saying: str, reply: str | None = None, **new: object) -> Does:
        """Say it is at work, publish these changes, answer if it has something to say, and resolve.

        Returns:
            What does so.
        """

        def go(said: Said) -> None:
            thread = (said["comments"] or [{}])[-1].get("thread_id")
            self._client.call("presence_set", artifact_id=self.id, activity="revising", note=saying)
            time.sleep(THINK)
            self.publish(**new)
            time.sleep(GAP)
            if thread and reply:
                self._client.call("comment_reply", thread_id=thread, body=reply)
            if thread:
                self._client.call("thread_resolve", thread_id=thread, resolved=True)

        return go

    def ask(self, question: str) -> Does:
        """Answer with a question, and change nothing.

        Returns:
            What does so.
        """

        def go(said: Said) -> None:
            thread = said["comments"][-1]["thread_id"]
            self._client.call("presence_set", artifact_id=self.id, activity="replying", thread_id=thread)
            time.sleep(THINK)
            self._client.call("comment_reply", thread_id=thread, body=question)

        return go
