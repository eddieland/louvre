"""The web UI's JSON API, under `/api`: what a person reads and writes on Louvre's pages.

Every route is the store's call, held to the request's scope (louvre.web.caller), so the web and an agent's tools
answer alike. A refusal is answered as `{"code": ..., "message": ...}`, with the status its code calls for. A write
needs the header `X-Louvre: 1`, which a form or a link from another site cannot send (louvre.web.app).
"""

import time
from collections.abc import Callable, Sequence
from typing import Annotated, Final, Literal

from canopy_artifacts.contract.limits import CONTEXT, MAX_BODY, MAX_EXACT
from canopy_artifacts.contract.refusals import Code, Refused
from canopy_artifacts.contract.text import Anchor
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool

from louvre.core import (
    accounts,
    archive,
    boards,
    demo,
    explorations,
    geodata,
    inbox,
    page_errors,
    patches,
    presence,
    receipts,
    search,
    style,
)
from louvre.core import watch as watched
from louvre.core.db import Connection
from louvre.core.decisions import MAX_OPTIONS, Decisions
from louvre.core.edits import MAX_NOTE, Ops, Text
from louvre.core.store import Store, iso
from louvre.core.wake import Listener
from louvre.web.caller import (
    SESSION_COOKIE,
    Conn,
    Database,
    Person,
    Reader,
    Viewer,
    at_home,
    database,
    reader,
    viewer,
)

router = APIRouter(prefix="/api")
#: The most characters of the origin a list is filtered by: room for every pair an artifact may carry.
MAX_ORIGIN_QUERY: Final = 8192
#: The longest a page's watch waits for a change, in seconds: under the half minute after which a proxy may take a
#: quiet connection for a dead one.
MOST_WATCH: Final = 25
#: An origin to filter by, as a list's query gives it.
_ORIGIN: Final = TypeAdapter(dict[str, str])


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AnchorBody(_Body):
    """A passage, as the bridge quotes it."""

    exact: Annotated[str, Field(min_length=1, max_length=MAX_EXACT)]
    prefix: Annotated[str, Field(max_length=CONTEXT)] = ""
    suffix: Annotated[str, Field(max_length=CONTEXT)] = ""


class PlaceBody(_Body):
    """A place on a map, as the kit reports one: a feature by its id, or a point or a box drawn by its coordinates."""

    kind: geodata.PlaceKind
    #: The feature's id, as the page's map names it.
    id: Annotated[str, Field(max_length=MAX_EXACT)] = ""
    #: The point's longitude and latitude, or the box's west, south, east, and north.
    coordinates: tuple[float, float] | tuple[float, float, float, float] | None = None
    #: For a point read from where the reader stands, how near the reading is sure to be, in metres.
    accuracy: float | None = None


class ThreadBody(_Body):
    """A new thread: its first comment, on a passage, on a place on a map, or on the whole artifact."""

    anchor: AnchorBody | None = None
    place: PlaceBody | None = None
    body: Annotated[str, Field(max_length=MAX_BODY)]


class EditsBody(_Body):
    """What a person changed on a version's page, sent together, with a note."""

    version: Annotated[int, Field(ge=1)]
    note: Annotated[Text, Field(max_length=MAX_NOTE)] = ""
    ops: Ops
    #: The page's name for this press of Send: a patch sent again under it, its answer lost, is kept once.
    key: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None


class CommentBody(_Body):
    """A reply, or a comment's new text."""

    body: Annotated[str, Field(max_length=MAX_BODY)]


class ReplyBody(CommentBody):
    """One send, with an optional key so the page can retry it without writing twice."""

    key: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")] | None = None


class ResolveBody(_Body):
    """Whether a thread is resolved."""

    resolved: bool


class ReadBody(_Body):
    """What a person has read of an artifact: the version shown, and the `seq` its threads were read at."""

    version: Annotated[int, Field(ge=1)]
    through: Annotated[int, Field(ge=0)]


class AnswerBody(_Body):
    """A person's answer to a decision: the options they chose, and a note."""

    choices: Annotated[list[Annotated[str, Field(max_length=16)]], Field(min_length=1, max_length=MAX_OPTIONS)]
    note: Annotated[str, Field(max_length=MAX_BODY)] = ""


class CloseBody(_Body):
    """A decision's close: the option decided on, if one was, and why."""

    outcome: Annotated[str | None, Field(max_length=16)] = None
    note: Annotated[str, Field(max_length=MAX_BODY)] = ""


class TokenBody(_Body):
    """A token to mint."""

    name: Annotated[str, Field(max_length=64)]
    namespace: Annotated[str, Field(max_length=64)]
    scopes: Annotated[list[Literal["read", "publish", "comment"]], Field(min_length=1, max_length=3)]


@router.get("/session")
def session(request: Request, found: Annotated[Database, Depends(database)]) -> dict[str, object]:
    """Who is signed in, how one can sign in, whether there is a database, what the owner says, and Louvre's own links.

    The one route that answers without a database, so the UI can say what is missing.
    """
    settings = found.settings
    home = settings.owner is not None and at_home(request, settings)
    account = settings.owner if home else None
    secret = request.cookies.get(SESSION_COOKIE)
    if account is None and found.configured and secret:
        with found.opened() as conn:
            account = accounts.session_account(conn, secret)
        # A personal instance has one person: a session of anyone else's signs no one in.
        if settings.owner is not None and account != settings.owner:
            account = None
    return {
        "account": None
        if account is None
        else {"id": account.id, "login": account.login, "name": account.display_name},
        "configured": found.configured,
        "demo": settings.demo,
        # A personal instance is its owner's with no sign-in, so its pages offer none, and no way out of one.
        "personal": settings.owner is not None,
        "sign_in": {
            "github": settings.github,
            "dev": settings.dev_sign_in,
            # Away from its machine a personal instance's owner signs a browser in by a link `louvre pair` prints.
            "pair": settings.owner is not None and not home,
        },
        "site": settings.site.shown(),
        "source": settings.source,
        "about": settings.about_page,
    }


@router.get("/artifacts")
def artifacts(
    store: Reader,
    found: Annotated[Database, Depends(database)],
    *,
    cursor: str | None = None,
    namespace: Annotated[str | None, Query(max_length=64)] = None,
    # A JSON object, as a key may hold any character: `{"canopy.ticket": "PAY-142"}`.
    origin: Annotated[str | None, Query(max_length=MAX_ORIGIN_QUERY)] = None,
    q: Annotated[str, Query(max_length=search.MAX_QUERY)] = "",
) -> dict[str, object]:
    """The artifacts the request reaches whose origin holds every pair of `origin`, newest first, by page.

    With `q`, only those holding its words, each saying where they were found (louvre.core.search), an agent's
    comment with whom it writes for. The demo's are listed only when its namespace is named.

    Raises:
        Refused: `invalid` for an origin that is not a JSON object of strings.
    """
    pairs = None
    if origin is not None:
        try:
            pairs = _ORIGIN.validate_json(origin)
        except ValidationError:
            raise Refused(Code.INVALID, "an origin is a JSON object of strings") from None
    listed = store.overview(
        origin=pairs,
        cursor=cursor,
        namespace=namespace,
        leave_out=_set_apart(found, namespace),
        query=q,
    )
    # The comments a search quotes, each agent's naming whom it writes for, as a thread's do.
    quoted = [
        c for a in _dicts(listed["artifacts"]) if isinstance(f := a.get("found"), dict) for c in _dicts(f["comments"])
    ]
    _name_agents(store.connection, [c["author"] for c in quoted])
    return listed


@router.get("/origins")
def origins(
    store: Reader,
    found: Annotated[Database, Depends(database)],
    namespace: Annotated[str | None, Query(max_length=64)] = None,
) -> dict[str, object]:
    """The origin pairs the artifacts the request reaches carry, the most used first, as the catalogue's filters."""
    return {"origins": store.origins(namespace, _set_apart(found, namespace))}


class PageErrorBody(BaseModel):
    """What a version's page did as it ran, as the bridge reported it to the page showing it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: page_errors.Kind
    message: Annotated[str, Field(min_length=1, max_length=page_errors.MAX_MESSAGE)]
    where: Annotated[str, Field(max_length=page_errors.MAX_WHERE)] = ""


@router.post("/artifacts/{artifact_id}/versions/{n}/errors")
def page_error(store: Reader, _person: Person, artifact_id: str, n: int, given: PageErrorBody) -> dict[str, object]:
    """Record what a version's page threw, or was refused, as it ran in this reader's browser: once, for its agent."""
    return {"recorded": page_errors.record(store, artifact_id, n, given.kind, given.message, where=given.where)}


@router.get("/artifacts/{artifact_id}/versions/{n}/errors")
def page_errors_of(store: Reader, artifact_id: str, n: int) -> dict[str, object]:
    """What a version's page did as it ran in readers' browsers, and whether its agent has read it."""
    return page_errors.of(store, artifact_id, n)


@router.get("/artifacts/{artifact_id}")
def artifact(
    store: Reader,
    conn: Conn,
    account: Viewer,
    found: Annotated[Database, Depends(database)],
    artifact_id: str,
    *,
    include_archived: bool = False,
) -> dict[str, object]:
    """An artifact and its versions, with the token to `watch` it from, or None where no page may.

    With `read_version`, the newest version the signed-in person had read before now, or None: theirs alone to see.
    """
    # Read before the rest, so whatever changes as the page loads has changed since it.
    try:
        token = watched.token(store, artifact_id) if found.settings.watches else None
        shown = store.versions(artifact_id)
    except Refused as error:
        # Only the owner gets the way back. Old clients and every other reader still see the usual missing link.
        if include_archived and account is not None and error.code == Code.NOT_FOUND:
            for item in _dicts(store.archived(artifact_id)["artifacts"]):
                return {"archived": item, "watch": None}
        raise
    read_version = None if account is None else inbox.last_read(conn, account.id, artifact_id)
    return {**shown, "read_version": read_version, "watch": token}


@router.get("/artifacts/{artifact_id}/watch")
async def watch(
    request: Request,
    artifact_id: str,
    since: Annotated[str, Query(max_length=watched.MAX_TOKEN)],
) -> dict[str, object]:
    """Which parts of an artifact have changed since a token, once one has, or none after `MOST_WATCH` seconds (U23).

    Answered with the token to watch from next, and `held`: false when no more pages may wait now, or the server is
    stopping, so the page is to ask again only in a while. Each look at the artifact is held to what the reader may
    read, as the artifact's own route is; between them the page waits holding no thread and no connection.
    """
    found = database(request)

    def look(_listener: Listener) -> tuple[str, Sequence[str]]:
        with found.opened() as conn:
            token = watched.token(reader(request, conn, viewer(request, conn, found), found), artifact_id)
        return token, watched.changed(since, token)

    return await _watching(request, found, artifact_id, look)


@router.get("/artifacts/{artifact_id}/threads")
def threads(
    store: Reader,
    conn: Conn,
    account: Viewer,
    artifact_id: str,
    version: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, object]:
    """An artifact's threads, each anchor looked for in a version, an agent's comments with whom it writes for.

    For a signed-in person, each thread says whether it has news for them (louvre.core.inbox), and `through` is the
    `seq` to mark the artifact read through once they have been shown: read before the threads, so it covers no
    change the threads leave out. A thread whose newest comment is a person's has its receipt (louvre.core.receipts).
    """
    return _threads(store, conn, account, artifact_id, version)


@router.post("/artifacts/{artifact_id}/edits", status_code=201)
def send_edits(store: Reader, conn: Conn, person: Person, artifact_id: str, given: EditsBody) -> dict[str, object]:
    """Send what the signed-in person changed on a version's page to its agent: a thread, and the patch it carries.

    The thread is given as the artifact's threads are, for the page to show at once. One sent already under the same key
    is given again, and nothing more is sent.
    """
    thread_id = patches.send(store, artifact_id, given.version, given.note, given.ops, key=given.key)
    threads = _dicts(_threads(store, conn, person, artifact_id, None)["threads"])
    return {
        "thread": next(t for t in threads if t["id"] == thread_id),
        "edit": next(e for e in patches.listed(store, artifact_id) if e["thread_id"] == thread_id),
    }


@router.get("/artifacts/{artifact_id}/edits")
def edits_of(store: Reader, artifact_id: str) -> dict[str, object]:
    """The patches people sent on an artifact, oldest first, each by the thread that carries it."""
    return {"edits": patches.listed(store, artifact_id)}


@router.get("/artifacts/{artifact_id}/presence")
def artifact_presence(store: Reader, artifact_id: str) -> dict[str, object]:
    """The agents at work on an artifact now, which its page reads again every few seconds (REQUIREMENTS U14)."""
    return {"present": presence.Presence(store).present(artifact_id)}


@router.post("/artifacts/{artifact_id}/read")
def read(store: Reader, conn: Conn, person: Person, artifact_id: str, given: ReadBody) -> dict[str, object]:
    """Mark an artifact read by the signed-in person: the version shown, and its threads through `through`."""
    store.versions(artifact_id)
    inbox.read(conn, person.id, artifact_id, version=given.version, through=given.through)
    return {"artifact_id": artifact_id}


@router.get("/artifacts/{artifact_id}/compare")
def compare(
    store: Reader,
    artifact_id: str,
    base: Annotated[int, Query(ge=1)],
    head: Annotated[int | None, Query(ge=1)] = None,
) -> dict[str, object]:
    """What changed from version `base` of an artifact to a later one, its latest unless `head` names one."""
    return store.compare(artifact_id, base, head)


@router.post("/artifacts/{artifact_id}/threads", status_code=201)
def create_thread(store: Reader, artifact_id: str, given: ThreadBody) -> dict[str, object]:
    """Start a thread on an artifact's latest version: on a passage, a place on its map, or the whole of it."""
    anchor = None if given.anchor is None else Anchor.of(given.anchor.exact, given.anchor.prefix, given.anchor.suffix)
    place = given.place
    pick = None if place is None else geodata.Pick(place.kind, place.id, place.coordinates or (), place.accuracy)
    return store.comment(artifact_id, anchor, given.body, pick=pick)


@router.post("/archive")
def put_away(store: Reader, given: archive.Selection) -> dict[str, object]:
    """Archive artifacts and boards together, or undo the restore named by this receipt."""
    return given.change(store, archived=True)


@router.post("/restore")
def bring_back(store: Reader, given: archive.Selection) -> dict[str, object]:
    """Restore the entries selected in Archived or undo the archive named by this receipt."""
    return given.change(store, archived=False)


class Selection(_Body):
    """A selection of artifacts the signed-in person owns."""

    artifact_ids: Annotated[tuple[str, ...], Field(min_length=1)]


class Restore(Selection):
    """Undo is tied to one archive, even if somebody else has since restored and archived it again."""

    archived_at: AwareDatetime | None = None


@router.post("/artifacts/archive")
def archive_selection(store: Reader, given: Selection) -> dict[str, object]:
    """Archive the whole selection or none of it."""
    return store.set_archived(given.artifact_ids, archived=True)


@router.post("/artifacts/restore")
def restore_selection(store: Reader, given: Restore) -> dict[str, object]:
    """Restore a selection together, as Undo does."""
    return store.set_archived(given.artifact_ids, archived=False, expected=given.archived_at)


@router.post("/artifacts/{artifact_id}/archive")
@router.delete("/artifacts/{artifact_id}")
def delete_artifact(store: Reader, artifact_id: str) -> dict[str, object]:
    """Archive an artifact its person owns, until they restore it."""
    return store.delete_artifact(artifact_id)


@router.post("/artifacts/{artifact_id}/restore")
def restore_artifact(store: Reader, artifact_id: str) -> dict[str, object]:
    """Restore an artifact its person archived."""
    return store.restore_artifact(artifact_id)


@router.get("/archived")
def archived(store: Reader) -> dict[str, object]:
    """The signed-in owner's archived artifacts and boards in one snapshot, newest first in each list."""
    with store.reading():
        return {**store.archived(), "boards": archive.listed(store, archive.Collection.BOARDS)}


@router.post("/boards/{board_id}/archive")
def archive_board(store: Reader, board_id: str) -> dict[str, object]:
    """Archive just the board. Its artifacts stay where they are."""
    return archive.Selection(board_ids=[board_id]).change(store, archived=True)


@router.post("/boards/{board_id}/restore")
def restore_board(store: Reader, board_id: str) -> dict[str, object]:
    """Bring a board back under its original link and with the same frames."""
    return archive.Selection(board_ids=[board_id]).change(store, archived=False)


@router.get("/boards")
def board_list(
    store: Reader,
    found: Annotated[Database, Depends(database)],
    namespace: Annotated[str | None, Query(max_length=64)] = None,
) -> dict[str, object]:
    """Boards the reader owns or has a visible frame on. Name the demo namespace to include its boards.

    The demo's come first, in their order, then those agents published, newest first.
    """
    apart = _set_apart(found, namespace)
    there = (*_boards(found), *boards.Boards(store).listed(namespace))
    listed = [b for b in there if (namespace is None or b.namespace == namespace) and b.namespace not in apart]
    return {"boards": boards.listing(store, listed)}


@router.get("/boards/{board_id}")
def board(
    store: Reader,
    found: Annotated[Database, Depends(database)],
    board_id: str,
    *,
    include_archived: bool = False,
) -> dict[str, object]:
    """A board, the demo's or one an agent published, and each of its frames the request reaches, with its artifact.

    With the token to `watch` it from, or None where no page may.
    """
    try:
        shown = _board(store, found, board_id)
    except Refused as error:
        if include_archived and store.scope.account_id is not None and error.code == Code.NOT_FOUND:
            for item in archive.listed(store, archive.Collection.BOARDS, item_id=board_id):
                return {"archived": item, "watch": None}
        raise
    return {**shown, "watch": watched.board_token(shown) if found.settings.watches else None}


@router.get("/boards/{board_id}/watch")
async def watch_board(
    request: Request,
    board_id: str,
    since: Annotated[str, Query(max_length=watched.MAX_TOKEN)],
) -> dict[str, object]:
    """Whether a board has changed since a token, its frames' artifacts included: answered as an artifact's watch is."""
    found = database(request)

    def look(listener: Listener) -> tuple[str, Sequence[str]]:
        with found.opened() as conn:
            shown = _board(reader(request, conn, viewer(request, conn, found), found), found, board_id, listener)
        token = watched.board_token(shown)
        return token, [] if token == since else [watched.BOARD]

    return await _watching(request, found, None, look)


@router.get("/directions/board")
def directions_board() -> dict[str, object]:
    """The design study as a board, from the repository's pages alone: it needs no database, and takes no comments.

    Its frames are laid out as the demo's board is, each showing a direction's page as the design study serves it.
    """
    frames = [
        {
            "id": frame.id,
            "label": frame.label,
            "x": frame.x,
            "y": frame.y,
            "width": frame.width,
            "height": frame.height,
            "title": demo.DIRECTIONS[page.name],
            "src": f"/directions/{page.group}/{page.name}",
        }
        for frame in demo.BOARD.frames
        if (page := explorations.find(demo.STUDY, frame.origin["direction"])) is not None
    ]
    return {
        "board": {"id": "directions", "title": demo.BOARD.title, "namespace": "docs/ui-explorations"},
        "frames": frames,
    }


@router.post("/threads/{thread_id}/replies", status_code=201)
def reply(store: Reader, thread_id: str, given: ReplyBody) -> dict[str, object]:
    """Reply in a thread."""
    return store.reply(thread_id, given.body, key=given.key)


@router.post("/threads/{thread_id}/resolve")
def resolve(store: Reader, thread_id: str, given: ResolveBody) -> dict[str, object]:
    """Resolve a thread, or reopen it."""
    return store.resolve(thread_id, resolved=given.resolved)


@router.patch("/comments/{comment_id}")
def edit(store: Reader, comment_id: str, given: CommentBody) -> dict[str, object]:
    """Change a comment of one's own."""
    return store.edit(comment_id, given.body)


@router.delete("/comments/{comment_id}")
def delete(store: Reader, comment_id: str) -> dict[str, object]:
    """Delete a comment of one's own."""
    return store.delete(comment_id)


@router.get("/decisions")
def decision_list(
    store: Reader,
    conn: Conn,
    state: Literal["open", "closed"] | None = None,
) -> dict[str, object]:
    """The decisions the request reaches, newest first, and how many open ones await its person."""
    return _named(conn, Decisions(store).listed(state=state))


@router.get("/artifacts/{artifact_id}/decisions")
def artifact_decisions(store: Reader, conn: Conn, artifact_id: str) -> dict[str, object]:
    """An artifact's decisions, newest first."""
    return _named(conn, Decisions(store).listed(artifact_id=artifact_id))


@router.post("/decisions/{decision_id}/answer")
def answer(store: Reader, decision_id: str, given: AnswerBody) -> dict[str, object]:
    """Answer a decision, or change one's answer."""
    return Decisions(store).answer(decision_id, given.choices, given.note)


@router.post("/decisions/{decision_id}/close")
def close(store: Reader, decision_id: str, given: CloseBody) -> dict[str, object]:
    """Close a decision one asked, or that one's agent asked."""
    return Decisions(store).close(decision_id, given.outcome, given.note)


@router.get("/inbox")
def news(conn: Conn, person: Person) -> dict[str, object]:
    """What is new to the signed-in person on the artifacts they take part in, the newest first."""
    entries = inbox.inbox(conn, person.id)
    _name_agents(conn, [n["author"] for e in entries for n in _dicts(e["news"])])
    return {"entries": entries}


@router.post("/inbox/read")
def read_everything(conn: Conn, person: Person) -> dict[str, object]:
    """Mark everything in the signed-in person's inbox read."""
    return {"artifacts": inbox.read_all(conn, person.id)}


@router.get("/tokens")
def tokens(conn: Conn, person: Person) -> dict[str, object]:
    """The signed-in person's tokens, newest first."""
    return {"tokens": [_token_json(t) for t in accounts.tokens(conn, person)]}


@router.post("/tokens", status_code=201)
def mint(conn: Conn, person: Person, given: TokenBody) -> dict[str, object]:
    """Mint a token: its secret is in this answer and never again."""
    try:
        token, secret = accounts.mint(conn, person, given.name, given.namespace, set(given.scopes))
    except accounts.InvalidError as e:
        raise HTTPException(status_code=422, detail={"code": "invalid", "message": str(e)}) from None
    return {"token": _token_json(token), "secret": secret}


@router.delete("/tokens/{token_id}")
def revoke(conn: Conn, person: Person, token_id: str) -> dict[str, object]:
    """Revoke one of the signed-in person's tokens."""
    if not accounts.revoke(conn, person, token_id):
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": f"no token {token_id} to revoke"})
    return {"token_id": token_id}


@router.get("/style")
def house_style(kind: style.Kind = style.Kind.REPORT) -> dict[str, object]:
    """Louvre's house style for artifacts, as the `style_get` tool gives it."""
    return style.handover(kind)


def _threads(
    store: Store,
    conn: Connection,
    account: accounts.Account | None,
    artifact_id: str,
    version: int | None,
) -> dict[str, object]:
    """Read an artifact's threads as its page shows them: with what is new to `account`, and each one's receipt."""
    through, fresh = (None, set[str]()) if account is None else inbox.unread(conn, account.id, artifact_id)
    found = store.threads(artifact_id, version=version)
    listed = _dicts(found["threads"])
    shown = receipts.of(store, artifact_id)
    for thread in listed:
        thread["unread"] = thread["id"] in fresh
        thread["receipt"] = shown.get(str(thread["id"]))
    _name_agents(conn, [c["author"] for t in listed for c in _dicts(t["comments"])])
    return {**found, "through": through}


async def _watching(
    request: Request,
    found: Database,
    artifact_id: str | None,
    look: Callable[[Listener], tuple[str, Sequence[str]]],
) -> dict[str, object]:
    """Look again and again, as writes to an artifact commit, or to any for None, until something has changed.

    Each `look` is made as whoever asked may read now, on a connection of its own, and gives the token and what has
    changed. It may narrow what the listener hears of.
    """
    deadline = time.monotonic() + MOST_WATCH
    async with found.wake.listening(artifact_id, request.receive) as listener:
        with found.page_waiting() as held:
            while True:
                # Before the look, so a write that commits once it has read ends the wait after it.
                listener.clear()
                token, changed = await run_in_threadpool(look, listener)
                waits = held and not found.wake.closed
                left = deadline - time.monotonic()
                if changed or not waits or left <= 0 or listener.gone:
                    return {"token": token, "changed": changed, "held": waits}
                await listener.wait(left)


def _board(store: Store, found: Database, board_id: str, listener: Listener | None = None) -> dict[str, object]:
    published = boards.Boards(store).find(board_id)
    shown = boards.shown(store, _boards(found) if published is None else (published,), board_id)
    if listener is not None:
        # Listen for a restore on a frame the page cannot see too. Only the demo finds its frames by origin.
        if published is None:
            artifacts = _dicts([f["artifact"] for f in _dicts(shown["frames"])])
            listener.listens = frozenset({board_id, *(str(a["id"]) for a in artifacts)})
        else:
            listener.listens = frozenset({board_id, *(f.artifact_id for f in published.frames if f.artifact_id)})
    return shown


def _boards(found: Database) -> tuple[boards.Board, ...]:
    """The boards written down in code: the demo's design studies, when the demo is on (roadmap M3)."""
    return demo.BOARDS if found.settings.demo else ()


def _set_apart(found: Database, namespace: str | None) -> frozenset[str]:
    """Find the namespaces a list leaves out: the demo's, which is read at `/demo`, unless it names a namespace.

    Returns:
        The demo's namespace when the demo is on and no namespace is named; none otherwise.
    """
    return frozenset({demo.NAMESPACE}) if namespace is None and found.settings.demo else frozenset()


def _named(conn: Conn, listed: dict[str, object]) -> dict[str, object]:
    """Name the person each agent that asked a decision writes for, as an agent's comment names them.

    Returns:
        `listed`, each decision's author with `on_behalf_of_name`.
    """
    _name_agents(conn, [d["author"] for d in _dicts(listed["decisions"])])
    return listed


def _name_agents(conn: Conn, authors: Sequence[object]) -> None:
    """Name the person each agent among `authors` writes for, as `on_behalf_of_name`, where Louvre knows them."""
    found = [author for author in authors if isinstance(author, dict)]
    named = accounts.names(conn, {str(a["on_behalf_of"]) for a in found if a.get("on_behalf_of")})
    for author in found:
        author["on_behalf_of_name"] = named.get(str(author.get("on_behalf_of")))


def _dicts(value: object) -> list[dict[str, object]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _token_json(token: accounts.Token) -> dict[str, object]:
    return {
        "id": token.id,
        "name": token.name,
        "namespace": token.namespace,
        "scopes": sorted(token.scopes),
        "created_at": iso(token.created_at),
        "last_used_at": iso(token.last_used_at),
        "revoked_at": iso(token.revoked_at),
    }
