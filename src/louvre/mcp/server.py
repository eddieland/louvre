"""Louvre's MCP server, on the MCP SDK's low-level server (D010): the SDK speaks the protocol, Louvre the tools.

The contract's tools are canopy's definitions (louvre.mcp.tools), listed as they are beside Louvre's own, and answered
by the store each call opens. Louvre's house style is resources and a prompt beside them (louvre.mcp.style), the same
for every token. A refusal, or arguments a tool's schema refuses, is a tool error, `isError`, whose text is one JSON
object, `{"code": ..., "message": ...}`. A call that waits for people looks at the store, waits for a write
(louvre.core.wake), and looks again, holding neither a thread nor a connection as it waits. Over HTTP it runs
stateless and answers in JSON: each request stands alone, so any instance of the app answers any request, and no
stream is left open.
"""

import json
import logging
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from datetime import timedelta
from enum import StrEnum
from functools import partial
from typing import Any, Final

import anyio
import canopy_mcp
import mcp_types as types
from canopy_artifacts.contract.refusals import Code, Refused
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError
from starlette.requests import Request
from starlette.types import Receive, Scope, Send

import louvre
from louvre.core import db, presence, wait
from louvre.core.store import Store
from louvre.core.wake import Wake
from louvre.mcp import style
from louvre.mcp.tools import TOOLS, Tool, Waits

#: The server's name, as `initialize` gives it.
NAME: Final = "louvre"
#: What a client is told the server is for, when it connects: many put it in their model's instructions.
INSTRUCTIONS: Final = (
    "Louvre hosts artifacts, pages people read and comment on: publish one with artifact_publish, read its threads "
    "with thread_list, and answer with comment_reply. Give every artifact you make an origin with a repo pair: the "
    "repository you work in, as owner/name, or the directory's name outside git, so people find a project's artifacts "
    "together and you can wait on yours. When people must choose (a direction, whether to ship), ask "
    "them with decision_create, which they answer on the artifact's page by choosing, and read what they chose with "
    "decision_read or decision_feed. Your token reaches one namespace. For an HTML page that looks "
    "like Louvre's own, call style_get with the kind of page, a report, a decision, a plan, or a map: its stylesheet, "
    "its guide, and a starter page for each kind are resources too, and the style prompt writes a page in it. "
    "style_chart draws a chart in it from data, and the map starter draws GeoJSON with the map kit Louvre serves. "
    "To publish where things are as data alone, call map_publish with GeoJSON, and Louvre draws its map. "
    "To show several artifacts side by side, such as a design's directions at a phone's and a laptop's size, put them "
    "on a board with board_publish. "
    "A page's images and data go beside it: publish them with it with "
    "files_publish. Before publishing an HTML page, check it with style_check. "
    "People see you at work on an artifact while you call tools on it; say what you are doing with presence_set. "
    "On comment_feed and decision_feed, cursor_expired means the feed restarted at 0 and may repeat events. "
    "While a person reviews with you, wait for their next comment or answer with feedback_wait rather than paging "
    "the feeds. People also comment after you have gone: before you start work on artifacts published before, call "
    "feedback_pending for what they said that waits for an agent: unread, or read by one that has since gone. What you "
    "are given is yours for two minutes, or as long as you say you are revising. They can also edit the page itself "
    "and send you the changes as a patch, in either's edits: apply its diff, do the rest from each op's source, "
    "publish, and resolve the thread; edits_read reads a long one on. A page that throws as it runs in a reader's "
    "browser tells you through feedback_wait and page_errors: fix it before they have to say so."
)

#: Opens the store a call reaches, from the request's context: the token's scope, in a connection of its own.
type OpenStore = Callable[[ServerRequestContext[Any, Any]], AbstractContextManager[Store]]
#: An ASGI application.
type App = Callable[[Scope, Receive, Send], Any]

_log = logging.getLogger(__name__)


def server(open_store: OpenStore, wake: Wake) -> Server[Any]:
    """Make the MCP server, whose tool calls reach the store `open_store` opens, and wait for the writes `wake` tells.

    Returns:
        The server.
    """

    async def list_tools(
        _ctx: ServerRequestContext[Any, Any],
        _params: types.PaginatedRequestParams | None,
    ) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[listed(t) for t in TOOLS])

    async def call_tool(
        ctx: ServerRequestContext[Any, Any],
        params: types.CallToolRequestParams,
    ) -> types.CallToolResult:
        found = next((t for t in TOOLS if t.name == params.name), None)
        if found is None:
            raise MCPError(types.INVALID_PARAMS, f"no tool named {params.name!r}")
        arguments, call = params.arguments or {}, found.call
        if isinstance(call, Waits):
            return await _wait(found, call, arguments, ctx, open_store, wake)
        # The store is synchronous: it runs in a worker thread, as a synchronous route would.
        answer = await anyio.to_thread.run_sync(_call, found, partial(call, arguments), ctx, open_store)
        assert answer is not None  # noqa: S101  (only a wait's look has nothing to say yet)
        return answer

    async def list_resources(
        _ctx: ServerRequestContext[Any, Any],
        _params: types.PaginatedRequestParams | None,
    ) -> types.ListResourcesResult:
        return types.ListResourcesResult(resources=style.resources())

    async def read_resource(
        _ctx: ServerRequestContext[Any, Any],
        params: types.ReadResourceRequestParams,
    ) -> types.ReadResourceResult:
        return style.read(params.uri)

    async def list_prompts(
        _ctx: ServerRequestContext[Any, Any],
        _params: types.PaginatedRequestParams | None,
    ) -> types.ListPromptsResult:
        return types.ListPromptsResult(prompts=style.prompts())

    async def get_prompt(
        _ctx: ServerRequestContext[Any, Any],
        params: types.GetPromptRequestParams,
    ) -> types.GetPromptResult:
        return style.prompt(params.name, params.arguments)

    return Server(
        NAME,
        version=louvre.version(),
        instructions=INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_read_resource=read_resource,
        on_list_prompts=list_prompts,
        on_get_prompt=get_prompt,
    )


def http(found: Server[Any]) -> App:
    """Serve `found` over streamable HTTP, stateless, each request answered in JSON.

    Returns:
        The ASGI app, which takes the request whatever its path.
    """
    # Every request carries a bearer token, never a cookie (D009), so a page another site serves gains nothing by
    # reaching it: the SDK's check of the Host and Origin headers, against DNS rebinding, is off.
    security = TransportSecuritySettings(enable_dns_rebinding_protection=False)

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        # A manager runs once and stops with its task group; one a request needs no app lifespan to start it.
        manager = StreamableHTTPSessionManager(found, json_response=True, stateless=True, security_settings=security)
        async with manager.run():
            await manager.handle_request(scope, receive, send)

    return app


def listed(found: Tool) -> types.Tool:
    """Describe a tool as `tools/list` lists it, as canopy's servers do theirs.

    Returns:
        Its name, description, and input schema, every reference inlined and no title, and what it does to the world.
    """
    return types.Tool(
        name=found.name,
        description=found.description,
        input_schema=canopy_mcp.schema(found.request),
        annotations=types.ToolAnnotations.model_validate(found.hints.listed()),
    )


async def _wait(  # noqa: PLR0917  (a call, and what it runs with)
    found: Tool,
    call: Waits,
    arguments: Mapping[str, object],
    ctx: ServerRequestContext[Any, Any],
    open_store: OpenStore,
    wake: Wake,
) -> types.CallToolResult:
    """Look at the store until a look answers, after each write `wake` tells of, or in a while without one.

    Returns:
        The answer.

    Raises:
        MCPError: The client left before there was one, and nobody reads this; or the database is too busy to look.
    """
    try:
        waiting = call.begin(arguments)
    except ValidationError as e:
        return _refused(Code.INVALID, _explain(e))
    # In process there is no request, nor a client that can leave.
    receive = ctx.request.receive if isinstance(ctx.request, Request) else None
    async with wake.listening(waiting.artifact_id, receive) as listener:
        # A wait nobody is there to hear must not go on: it would read a person's next comment, and mark it seen. One
        # whose client leaves during a look is not answered either.
        while not listener.gone:
            # Before the look, so a write that commits once it has read ends the wait after it.
            listener.clear()
            look = partial(call.look, waiting, last=wake.closed, gone=lambda: listener.gone)
            try:
                answer = await anyio.to_thread.run_sync(_call, found, look, ctx, open_store)
            except MCPError:
                # Too busy to look: the call is over, whatever its agent does next.
                await _left(waiting, ctx, open_store, wake)
                raise
            if answer is not None:
                return answer
            await listener.wait(waiting.pause)
    await _left(waiting, ctx, open_store, wake)
    raise MCPError(types.INTERNAL_ERROR, "the client left before anyone said anything")


async def _left(
    waiting: wait.Wait,
    ctx: ServerRequestContext[Any, Any],
    open_store: OpenStore,
    wake: Wake,
) -> None:
    """Stop showing an agent waiting whose client has gone, unless it waits again."""
    lasting = presence.WAIT_GRACE if waiting.cut else timedelta(0)
    if not waiting.cut and not wake.closed:
        # Then the write tells the pages open on the artifact at once: an expiry they learn of only as they poll.
        await anyio.sleep(wait.AGAIN_WITHIN.total_seconds())

    def leave() -> None:
        try:
            with open_store(ctx) as store:
                waiting.leave(store, lasting=lasting)
        except (Refused, *db.BUSY):
            _log.warning("an agent that left a wait is shown waiting until it would have ended")

    await anyio.to_thread.run_sync(leave)


def _call(
    found: Tool,
    do: Callable[[Store], str | None],
    ctx: ServerRequestContext[Any, Any],
    open_store: OpenStore,
) -> types.CallToolResult | None:
    try:
        with open_store(ctx) as store:
            # What an earlier call through the same store named is not this one's to note.
            store.named.clear()
            said = do(store)
            if said is None:
                return None
            if found.noted:
                _note(store, found)
            return _said(said)
    except ValidationError as e:
        return _refused(Code.INVALID, _explain(e))
    except Refused as e:
        return _refused(e.code, str(e))
    except OverflowError:
        # Postgres's integers are 64 bits; a JSON number need not be.
        return _refused(Code.INVALID, "a number is past the most the store holds")
    except db.BUSY:
        # Not a tool error: the contract's codes are canopy's (D011), and busy is no answer about the call's arguments.
        raise MCPError(types.INTERNAL_ERROR, db.BUSY_MESSAGE) from None


def _note(store: Store, found: Tool) -> None:
    """Keep the calling agent present on the artifacts its call named, unless the database is too busy to say so."""
    try:
        presence.noted(store, found.completes)
    except db.BUSY:
        # A presence is the moment's: missing one costs a page a minute of it, while failing the call it rode on would
        # cost the agent its work.
        _log.warning("presence not noted for %s: %s", found.name, db.BUSY_MESSAGE)


def _explain(error: ValidationError) -> str:
    """Say what is wrong with arguments, without echoing them: a value may be a whole page.

    Returns:
        Each problem, `where: what`, joined by semicolons.
    """
    return "; ".join(
        f"{'.'.join(str(at) for at in problem['loc']) or 'arguments'}: {problem['msg']}" for problem in error.errors()
    )


def _said(text: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=False)


def _refused(code: StrEnum, message: str) -> types.CallToolResult:
    text = json.dumps({"code": code.value, "message": message}, ensure_ascii=False)
    return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=True)
