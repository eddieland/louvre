"""What `louvre pending` says: what people said that waits for an agent, asked of an instance as one of its agents.

It is `feedback_pending` (louvre.core.pending), called over MCP with an agent's token, and said in a few lines short
enough for an agent's start-of-session hook to put in its context, and nothing at all when nothing waits. The call is
an agent's, so what it reads is seen, and the person's receipts read Seen: the agent whose session runs it is the one
that reads its lines.

Which instance, and as which agent: `LOUVRE_URL` and `LOUVRE_TOKEN`, as on another machine than the instance's, or else
the personal instance on this machine and the token `louvre up` minted for the agent named, or for the only one.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from louvre.personal.home import Home, PersonalError

#: The variables that name an instance and a token of its, over a personal instance on this machine.
URL_ENV: Final = "LOUVRE_URL"
TOKEN_ENV: Final = "LOUVRE_TOKEN"  # noqa: S105  (the variable's name, not a token)
#: How long the instance may take to answer, in seconds: a hook holds its session's start while it waits.
TIMEOUT: Final = 5.0
#: The most characters of a comment or a note a line quotes; the rest is the agent's to read whole.
QUOTED: Final = 160


@dataclass(frozen=True)
class Reach:
    """An instance, and the token its MCP server is called with."""

    url: str
    secret: str


def reach(home: Home, agent: str | None, environ: Mapping[str, str]) -> Reach:
    """Find the instance to ask, and the token to ask as.

    Returns:
        `LOUVRE_URL` and `LOUVRE_TOKEN` when both are set; otherwise the personal instance at `home`, with the token
        minted for `agent`, or for the only agent when it names none.

    Raises:
        PersonalError: No instance is set up, or no token is minted for the agent, or more than one and none named.
    """
    if environ.get(URL_ENV) and environ.get(TOKEN_ENV):
        return Reach(environ[URL_ENV].rstrip("/"), environ[TOKEN_ENV])
    config = home.load()
    if config is None:
        raise PersonalError(f"no personal instance is set up in {home.root}: run `louvre up`, or set {URL_ENV}")
    tokens = home.tokens()
    if agent is None and len(tokens) == 1:
        [agent] = tokens
    if agent is None:
        named = ", ".join(sorted(tokens)) or "none"
        raise PersonalError(f"name the agent asking with --agent: one of {named}")
    if agent not in tokens:
        raise PersonalError(f"`louvre up` minted no token for {agent}: run it again with {agent} installed")
    return Reach(config.url, tokens[agent])


def ask(found: Reach, origin: Mapping[str, str]) -> dict[str, object]:
    """Call `feedback_pending` on the instance.

    Returns:
        What it returned.

    Raises:
        PersonalError: The instance did not answer, or refused the call.
    """
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "feedback_pending", "arguments": {"origin": dict(origin)} if origin else {}},
    }
    request = urllib.request.Request(  # noqa: S310  (the instance's own address, http or https)
        f"{found.url}/mcp",
        data=json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {found.secret}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310  (as above)
            answer = json.loads(response.read())
    except urllib.error.HTTPError as e:
        raise PersonalError(f"Louvre at {found.url} refused: {e.code} {e.reason}") from None
    except (OSError, ValueError) as e:
        raise PersonalError(f"Louvre did not answer at {found.url}: {e}") from None
    return _result(answer)


def said(found: Mapping[str, object]) -> str:
    """Say what waits, for a person or an agent at the start of its session.

    Returns:
        A line saying how much waits, a line for each thread and decision, and a line on reading them whole and
        waiting after; and where a session has some already, a line saying when to ask again. Empty when nothing waits.
    """
    threads = _dicts(found.get("threads"))
    decisions = _dicts(found.get("decisions"))
    more = found.get("more")
    left = more if isinstance(more, dict) else {}
    comments = sum(len(_dicts(t.get("comments"))) for t in threads)
    answers = sum(len(_dicts(d.get("answers"))) for d in decisions)
    held = _dicts(found.get("held"))
    if not comments and not answers:
        return f"Louvre: {_held(held, left)}" if held else ""
    counts = " and ".join(n for n in (_count(comments, "comment"), _count(answers, "answer")) if not n.startswith("0 "))
    lines = [f"Louvre: people left {counts} that {'waits' if comments + answers == 1 else 'wait'} for an agent."]
    for thread in threads:
        on = f'"{thread.get("artifact_title")}" ({thread.get("artifact_id")}, thread {thread.get("thread_id")})'
        passage = thread.get("passage")
        where = f' on "{_quoted(str(passage))}"' if passage else ""
        lines.extend(
            f"- {on}: {c.get('name')}{where}: {_quoted(str(c.get('body')))}{_left(thread)}"
            for c in _dicts(thread.get("comments"))
        )
    for decision in decisions:
        title, artifact, decided = (decision.get(k) for k in ("artifact_title", "artifact_id", "decision_id"))
        on = f'"{title}" ({artifact}, decision {decided})'
        for answer in _dicts(decision.get("answers")):
            choices = ", ".join(str(c) for c in _list(answer.get("choices")))
            note = f". {_quoted(str(answer['note']))}" if answer.get("note") else ""
            lines.append(
                f'- {on}: {answer.get("name")} answered "{_quoted(str(decision.get("question")))}": {choices}{note}',
            )
    unlisted = sum(int(str(left.get(k, 0))) for k in ("threads", "decisions"))
    if unlisted:
        lines.append(f"- and {unlisted} more: call feedback_pending again for them.")
    if held:
        lines.append(f"- {_held(held, left)}")
    edited = [str(e.get("artifact_id")) for e in _dicts(found.get("edits"))]
    if edited:
        lines.append(f"- some are edits to the page itself, to make in its source: edits_read on {_listed(edited)}.")
    lines.append(
        "Read them whole with thread_list or decision_read, and answer before other work on those artifacts; then "
        f"feedback_wait with since={found.get('since')} and decisions_since={found.get('decisions_since')}.",
    )
    return "\n".join(lines)


def _left(thread: Mapping[str, object]) -> str:
    """Say who read a thread before and left it, and what was published since, which may answer it.

    Returns:
        It, to end the thread's line with; empty for one nobody read.
    """
    readers = _dicts(thread.get("read_by"))
    if not readers:
        return ""
    versions = [str(n) for n in _list(thread.get("versions"))]
    since = f"; version {versions[-1]} came since and may answer it" if versions else ""
    return f" ({readers[0].get('name')} read this at {readers[0].get('at')} and did not answer{since})"


def _held(held: Sequence[Mapping[str, object]], more: Mapping[str, object]) -> str:
    """Say how many comments a session was given before and has still, and when to ask for them.

    Returns:
        A sentence or two.
    """
    seconds = max(int(str(h.get("seconds"))) for h in held)
    count = len(held) + int(str(more.get("held", 0)))
    what, them = ("1 comment is", "it") if count == 1 else (f"{count} comments are", "them")
    return (
        f"{what} with a session that was given {them} before. Unless that was you, leave {them}, and call"
        f" feedback_pending again in {_count(seconds, 'second')} for what is still unanswered."
    )


def _result(answer: object) -> dict[str, object]:
    """Take a tool's result out of its JSON-RPC response.

    Returns:
        The JSON the tool returned.

    Raises:
        PersonalError: The response is an error, or not a tool's result.
    """
    if isinstance(answer, dict) and isinstance(error := answer.get("error"), dict):
        raise PersonalError(f"Louvre refused: {error.get('message')}")
    result = answer.get("result") if isinstance(answer, dict) else None
    content = result.get("content") if isinstance(result, dict) else None
    texts = [c.get("text") for c in _dicts(content)]
    if not texts or not isinstance(texts[0], str):
        raise PersonalError("Louvre answered with no result")
    try:
        found = json.loads(texts[0])
    except ValueError:
        raise PersonalError(f"Louvre answered with what is not JSON: {texts[0][:QUOTED]}") from None
    if isinstance(result, dict) and result.get("isError"):
        message = found.get("message") if isinstance(found, dict) else texts[0]
        raise PersonalError(f"Louvre refused: {message}")
    if not isinstance(found, dict):
        raise PersonalError("Louvre answered with what is not an object")
    return found


def _quoted(text: str) -> str:
    one = " ".join(text.split())
    return one if len(one) <= QUOTED else one[: QUOTED - 1].rstrip() + "…"


def _listed(ids: Sequence[str]) -> str:
    return ", ".join(dict.fromkeys(ids))


def _count(n: int, one: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


def _dicts(value: object) -> list[dict[str, object]]:
    return [item for item in _list(value) if isinstance(item, dict)]


def _list(value: object) -> Sequence[object]:
    return value if isinstance(value, list) else []
