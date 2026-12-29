"""Every page at every screen size, dark first (REQUIREMENTS U4): no sideways scroll, no page errors, and a screenshot.

The screenshots are checked in under docs/screenshots/, with a gallery, README.md, that lists them all. Two tests here
run in every test run, with no browser: each screenshot is checked in, and the gallery is current. The rest drive
Chromium, so they run only when asked: `make screens` checks every page at every size, as CI's screens job does, and
`make screenshots` also rewrites the screenshots and the gallery, for the diff to be reviewed with the change.
"""

import json
import os
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import pytest
from playwright.sync_api import APIRequestContext, Browser, Page, Route, expect

from tests.conftest import WRITES, scrolled

#: The repository's root in a checkout.
ROOT: Final = Path(__file__).resolve().parents[3]
#: Where the screenshots and their gallery are checked in.
SHOTS: Final = ROOT / "docs" / "screenshots"
#: `1` drives the browser and checks every page; `update` also rewrites the screenshots and the gallery.
MODE: Final = os.environ.get("LOUVRE_SCREENS", "")
#: What Lee was typing on the retry plan when it was archived.
REPLY: Final = "The retry takes another three seconds. I'll check on a slow connection too."
#: How long a page may take to settle before the test fails, in seconds.
DEADLINE: Final = 15.0
#: The name each person a scene signs in as signs in with, by their login.
NAMES: Final = {"ana": "Ana Ruiz", "kim": "Kim Lee", "lee": "Lee Chen"}


@dataclass(frozen=True)
class Screen:
    """A screen size and color scheme a page is held to."""

    #: The name the screenshot's file takes.
    name: str
    #: What the gallery calls it.
    label: str
    width: int
    height: int
    #: `dark`, the operator's (REQUIREMENTS U2), or `light`.
    scheme: str
    #: A phone or a tablet: touch, and a mobile viewport.
    touch: bool


@dataclass(frozen=True)
class Scene:
    """A page, in the state the screenshot shows it."""

    #: The name of the screenshot's directory.
    name: str
    #: What the gallery calls it.
    label: str
    #: The page's path; a name of `DEMO`'s in braces, such as `{checkout}`, stands for that artifact's id.
    path: str
    #: What to do on the page before it is checked, such as opening a thread.
    act: Callable[[Page], None] | None = None
    #: Whether the reader is signed in, or reads the demo without signing in.
    signed_in: bool = True
    #: Who signs in: Ana, unless a scene's act would leave what other scenes show changed for her.
    login: str = "ana"
    #: Whether the deployment is an organization's, its owner's words on its pages (tests.conftest.OWNED).
    owned: bool = False


def _catalogue_shown(page: Page) -> None:
    """A quiet network can precede the list itself on a busy machine."""
    page.locator(".catalogue .entry").first.wait_for()
    if page.url.endswith("/demo"):
        page.get_by_role("heading", name="Boards", exact=True).wait_for()


def _archived_link(page: Page) -> None:
    """The owner sees the explanation and their way back."""
    page.get_by_role("button", name="Restore", exact=True).wait_for()


def _chosen(page: Page) -> None:
    """Two of Lee's three studies selected, before archiving."""
    for title in ("The compact checkout", "Checkout in two steps"):
        page.get_by_role("checkbox", name=f"Select {title}").check()
    expect(page.get_by_role("button", name="Archive 2 artifacts")).to_be_enabled()


def _mixed(page: Page) -> None:
    """An active board and one of its frames, selected in the catalogue."""
    page.get_by_role("checkbox", name="Select board Checkout layouts").check()
    page.get_by_role("checkbox", name="Select A shorter path to payment").check()
    expect(page.get_by_role("button", name="Archive 2 items")).to_be_enabled()


def _restore(page: Page) -> None:
    """A board and an artifact put away separately and selected to bring back together."""
    page.get_by_role("checkbox", name="Select board Earlier checkouts").check()
    page.get_by_role("checkbox", name="Select Where to show the delivery estimate").check()
    expect(page.get_by_role("button", name="Restore 2 items")).to_be_enabled()


def _put_away(page: Page) -> None:
    """The board's own archive control, for its owner alone."""
    _board_shown(page)
    page.get_by_role("button", name="Archive this board").press("Enter")
    expect(page.get_by_role("button", name="Keep it")).to_be_focused()


def _undo(page: Page) -> None:
    """The selection put away, with a way back for one or both."""
    _chosen(page)
    page.get_by_role("button", name="Archive 2 artifacts").press("Enter")
    expect(page.get_by_role("button", name="Undo both")).to_be_focused()
    expect(page.get_by_role("checkbox")).to_have_count(1)


def _interrupted(page: Page) -> None:
    """A reply left in the field when Lee archived the page."""
    page.get_by_role("textbox", name="Reply", exact=True).fill(REPLY)
    page.get_by_role("button", name="Archive this artifact").press("Enter")
    page.get_by_role("button", name="Archive", exact=True).press("Enter")
    expect(page.get_by_role("textbox", name="Unsent reply")).to_have_value(REPLY)
    expect(page.get_by_role("button", name="Undo", exact=True)).to_be_focused()


def _open_thread(page: Page) -> None:
    page.click('mark[data-thread="t1"]')
    page.wait_for_selector('.thread[data-id="t1"].is-active', state="visible")


def _artifact_shown(page: Page) -> None:
    """Wait until the bridge has marked the artifact's passages and the margin has placed their threads."""
    page.frame_locator("iframe.exhibit").locator("[data-louvre] span").first.wait_for()
    page.wait_for_function("() => document.querySelector('iframe.exhibit').offsetHeight > 480")


def _older_shown(page: Page) -> None:
    """The older version drawn, and the latest marked read, so no other scene offers what changed since it."""
    _artifact_shown(page)
    path = page.url.split("?")[0].replace("/a/", "/api/artifacts/")
    given = {"version": 2, "through": 0}
    assert page.context.request.post(f"{path}/read", data=given, headers=WRITES).ok


def _changes_shown(page: Page) -> None:
    """Wait until the bridge has marked what changed, then open the summary: in the margin, or in the sheet."""
    page.wait_for_selector(".changes-summary", state="attached")
    page.wait_for_function("() => document.querySelector('iframe.exhibit').offsetHeight > 480")
    next(f for f in page.frames if "/content/" in f.url).wait_for_function(
        "() => CSS.highlights.get('louvre-change')?.size === 2",
    )
    page.click(".compare-bar .action")
    page.wait_for_selector(".changes-summary.is-active", state="visible")


def _board_shown(page: Page) -> None:
    """Wait until the board is fitted to the screen and the pages it draws have loaded."""
    page.wait_for_selector(".world[data-ready]:not([data-zooming])", state="attached")
    # A new iframe's initial blank document is itself already loaded. Wait for each live page to draw text.
    page.locator(".board-frame iframe").first.wait_for()
    for frame in page.frames[1:]:
        frame.wait_for_function("() => Boolean(document.body?.innerText.trim())", timeout=DEADLINE * 1000)
        frame.wait_for_load_state("load")
        frame.evaluate("document.fonts.ready")


def _report_open(page: Page) -> None:
    """The report drawn, and its first thread open."""
    _artifact_shown(page)
    page.frame_locator("iframe.exhibit").locator("svg rect").first.wait_for()
    page.keyboard.press("j")
    page.wait_for_selector(".thread.is-active", state="visible")


def _map_drawn(page: Page) -> None:
    """The artifact drawn, scrolled to its map, and the map drawn, as the kit draws one only in view."""
    _artifact_shown(page)
    frame = page.frame_locator("iframe.exhibit")
    frame.locator(".l-map").scroll_into_view_if_needed()
    frame.locator(".l-map[data-drawn]").wait_for(state="attached", timeout=DEADLINE * 1000)


def _map_changes_shown(page: Page) -> None:
    """The map's changes since its first version lit, and the moved pole's note open, the map panned to it."""
    # While comparing, no thread is numbered in the frame: the changes are lit instead.
    page.wait_for_selector(".changes-summary", state="attached")
    page.wait_for_function("() => document.querySelector('iframe.exhibit').offsetHeight > 480")
    frame = page.frame_locator("iframe.exhibit")
    frame.locator(".l-map").scroll_into_view_if_needed()
    frame.locator(".l-map[data-drawn]").wait_for(state="attached", timeout=DEADLINE * 1000)
    # A tap on the pole that moved, lit where it stands now, opens its note: in the margin, or in the sheet.
    map_frame = next(f for f in page.frames if "/content/" in f.url)
    map_frame.wait_for_function(
        "() => document.querySelector('.l-map').louvreMap"
        ".queryRenderedFeatures({ layers: ['change-now-points'] }).length",
        timeout=DEADLINE * 1000,
    )
    x, y = frame.locator(".l-map").evaluate("(e) => Object.values(e.louvreMap.project([-9.13796, 38.71087]))")
    frame.locator(".l-map").click(position={"x": x, "y": y})
    page.wait_for_selector(".thread.change[data-kind=moved].is-active", state="visible")
    map_frame.wait_for_function(
        """() => {
            const map = document.querySelector('.l-map').louvreMap;
            return !map.isMoving() && map.areTilesLoaded()
                && map.queryRenderedFeatures({ layers: ['change-now-points'] }).length > 0;
        }""",
        timeout=DEADLINE * 1000,
    )
    # Its labels fade in once it stops: it is idle when they have.
    map_frame.wait_for_function(
        """() => new Promise((done) => {
            const map = document.querySelector('.l-map').louvreMap;
            map.once('idle', () => done(true));
            map.triggerRepaint();
        })""",
        timeout=DEADLINE * 1000,
    )


def _edited(page: Page) -> None:
    """The plan edited by hand and nothing sent: a line of it hidden, its title rewritten, and its lede selected."""
    _artifact_shown(page)
    page.get_by_role("button", name="Edit", exact=True).click()
    frame = page.frame_locator("iframe.exhibit")
    frame.locator(".l-meta").click()
    hide, picked = page.get_by_role("button", name="Hide", exact=True), page.locator(".edit-picked")
    hide.wait_for()
    hidden = picked.inner_text()
    hide.click()
    # Hiding selects what is next and scrolls to show it: a press as the page scrolls is not heard in the frame.
    expect(picked).not_to_have_text(hidden, use_inner_text=True)
    scrolled(page)
    frame.locator("h1").dblclick()
    frame.locator("h1[contenteditable]").wait_for()
    page.keyboard.press("ControlOrMeta+a")
    page.keyboard.type("Stored cards move to the new provider in four steps")
    page.keyboard.press("Enter")
    frame.locator(".l-lede").click()
    page.get_by_role("button", name="Smaller").click()
    page.wait_for_selector(".edit-tray .edit >> nth=2", state="attached")
    page.mouse.move(0, 0)


def _decision_waiting(page: Page) -> None:
    """The artifact drawn, with the decision that waits on the reader above it."""
    _artifact_shown(page)
    page.wait_for_selector(".decision[data-awaiting] .options", state="visible")


def _decided(page: Page) -> None:
    """The artifact drawn, and its decided decision opened to its answers."""
    _artifact_shown(page)
    page.click(".decision-toggle")
    page.wait_for_selector(".decision .answers", state="visible")
    page.mouse.move(0, 0)


def _decisions_listed(page: Page) -> None:
    """Every group of the list of decisions drawn."""
    page.wait_for_selector("#decisions-decided", state="visible")


def _inbox_news(page: Page) -> None:
    """News in Kim's inbox: Raj replies to her on the weekly report and resolves it, so no other scene shows it.

    Kim has read the report, her thread on it included, before Raj answers: each screen shows the same two changes.
    """
    origin = page.url.split("/inbox")[0]
    kim = page.context.request
    listed = kim.get(f"{origin}/api/artifacts?namespace=demo").json()["artifacts"]
    weekly = next(a["id"] for a in listed if a["title"].startswith(DEMO["weekly"]))
    made = kim.post(
        f"{origin}/api/artifacts/{weekly}/threads",
        data={
            "anchor": {"exact": "The tax quote now makes one call per cart."},
            "body": "Does this hold for carts with a promotion?",
        },
        headers=WRITES,
    ).json()
    assert kim.post(f"{origin}/api/inbox/read", headers=WRITES).ok
    browser = page.context.browser
    assert browser is not None
    raj = browser.new_context()
    try:
        assert raj.request.post(f"{origin}/auth/dev", data={"login": "raj", "name": "Raj Patel"}, headers=WRITES).ok
        thread = made["thread_id"]
        reply = {"body": "It does: the promotion's version is in the cache key, so a cart quotes once either way."}
        assert raj.request.post(f"{origin}/api/threads/{thread}/replies", data=reply, headers=WRITES).ok
        assert raj.request.post(f"{origin}/api/threads/{thread}/resolve", data={"resolved": True}, headers=WRITES).ok
    finally:
        raj.close()
    page.reload(wait_until="networkidle")
    page.wait_for_selector(".news-item", state="visible")


def _agents_at_work(page: Page) -> None:
    """Two of Lee's agents at work on Lee's plan: one revising it, one replying in Lee's thread on it.

    Said again before each screenshot, so neither expires while the matrix runs; a token minted again under the same
    name is the same agent.
    """
    origin = page.url.split("/a/")[0]
    lee = page.context.request
    artifact = page.url.split("/a/")[1].split("?")[0]
    [thread] = lee.get(f"{origin}/api/artifacts/{artifact}/threads?version=1").json()["threads"]
    worker, reviewer = (_minted(lee, origin, name) for name in ("canopy worker", "reviewer"))
    note = "Measuring the retry under load"
    _tool(lee, origin, worker, "presence_set", artifact_id=artifact, activity="revising", note=note)
    _tool(lee, origin, reviewer, "presence_set", artifact_id=artifact, activity="replying", thread_id=thread["id"])
    page.reload(wait_until="networkidle")
    page.evaluate("document.fonts.ready")
    # The plan is short: its frame is drawn once the bridge has marked its passage.
    page.frame_locator("iframe.exhibit").locator("[data-louvre] span").first.wait_for()
    page.wait_for_selector(".presence .presence-agent >> nth=1", state="visible")
    page.wait_for_selector(".thread .working", state="attached")


def _back_after_three(page: Page) -> None:
    """A plan of Lee's, opened three versions after Lee read it: published anew for each screen, as opening reads it."""
    origin = page.url.split("/a/")[0]
    lee = page.context.request
    worker = _minted(lee, origin, "canopy worker")
    made = {"title": "Retry the fraud check once", "content_type": "text/markdown"}
    artifact = _tool(lee, origin, worker, "artifact_publish", content=AT_WORK, **made)["artifact_id"]
    assert lee.post(
        f"{origin}/api/artifacts/{artifact}/read",
        data={"version": 1, "through": 0},
        headers=WRITES,
    ).ok
    revised = AT_WORK
    for note, was, now in (
        ("Saying what a decline costs", "it would have approved.", "it would have approved, 40 a day."),
        ("", "We retry it twice", "We retry it once"),
        ("Taking the second wait out", "which doubles the wait at submit", "which adds 300 ms at submit"),
    ):
        if note:
            _tool(lee, origin, worker, "presence_set", artifact_id=artifact, activity="revising", note=note)
        revised = revised.replace(was, now)
        _tool(lee, origin, worker, "artifact_publish", artifact_id=artifact, content=revised, **made)
    page.goto(f"{origin}/a/{artifact}", wait_until="networkidle")
    page.wait_for_selector(".since", state="visible")


def _minted(lee: APIRequestContext, origin: str, name: str) -> str:
    """Mint a token for an agent of Lee's in studio/lee.

    Returns:
        Its secret.
    """
    given = {"name": name, "namespace": "studio/lee", "scopes": ["read", "publish", "comment"]}
    return str(lee.post(f"{origin}/api/tokens", data=given, headers=WRITES).json()["secret"])


def _tool(lee: APIRequestContext, base_url: str, secret: str, name: str, **arguments: object) -> dict[str, object]:
    """Call a tool over MCP with an agent's token, as its runtime would.

    Returns:
        What it returned.
    """
    response = lee.post(
        f"{base_url}/mcp",
        data={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
        headers={"Authorization": f"Bearer {secret}", "Accept": "application/json, text/event-stream"},
    )
    result = response.json()["result"]
    assert not result["isError"], result
    return json.loads(result["content"][0]["text"])


#: Every screen, dark first; light at one phone and one laptop size.
SCREENS: Final = (
    Screen("phone-small-dark", "Small phone, 360", 360, 780, "dark", touch=True),
    Screen("phone-dark", "Phone, 390", 390, 844, "dark", touch=True),
    Screen("tablet-dark", "Tablet, 820", 820, 1180, "dark", touch=True),
    Screen("tablet-landscape-dark", "Tablet landscape, 1180", 1180, 820, "dark", touch=True),
    Screen("laptop-dark", "Laptop, 1440", 1440, 900, "dark", touch=False),
    Screen("wide-dark", "Wide, 1920", 1920, 1080, "dark", touch=False),
    Screen("phone-light", "Phone, 390", 390, 844, "light", touch=True),
    Screen("laptop-light", "Laptop, 1440", 1440, 900, "light", touch=False),
)
#: Lee's three directions alone, by their ticket.
STUDY: Final = "/?origin=%7B%22ticket%22%3A%22PAY-88%22%7D"
#: Every page the web app serves, each in the state worth looking at.
SCENES: Final = (
    Scene("front-door", "The catalogue, before signing in", "/", signed_in=False),
    Scene("catalogue", "The demo, signed in", "/demo", _catalogue_shown),
    Scene("archive-selection", "Two artifacts selected", STUDY, _chosen, login="lee"),
    Scene("archive-undo", "Just archived, with Undo", STUDY, _undo, login="lee"),
    Scene("archive-mixed", "A board and a page selected together", "/", _mixed, login="lee"),
    Scene("archive-board", "Putting away a board", "/b/{study_board}", _put_away, login="lee"),
    Scene("archived", "Restoring a board and a page", "/archived", _restore, login="lee"),
    Scene("archived-board", "A saved link to an archived board", "/b/{old_board}", _archived_link, login="lee"),
    Scene("archived-link", "A saved link to an archived artifact", "/a/{archived}?v=1", _archived_link, login="lee"),
    Scene("unsent-reply", "A reply kept after Archive", "/a/{at_work}?t={at_work_thread}", _interrupted, login="lee"),
    # The origin is JSON, percent-encoded: its braces would read as a name of DEMO's.
    Scene(
        "catalogue-origin",
        "The demo, filtered by a ticket",
        "/demo?origin=%7B%22canopy.ticket%22%3A%22LOUVRE-M1%22%7D",
        _catalogue_shown,
    ),
    Scene("catalogue-search", "The demo, searched for a word", "/demo?q=cache", _catalogue_shown),
    Scene("reader", "The demo, read without signing in", "/demo", _catalogue_shown, signed_in=False),
    Scene("sign-in", "Signing in", "/sign-in", signed_in=False),
    Scene("about", "About Louvre: its name, how to say it, and what it is for", "/about", signed_in=False),
    Scene("artifact", "An artifact, a thread open", "/a/{checkout}", _report_open),
    Scene("artifact-older", "An artifact's older version", "/a/{checkout}?v=1", _older_shown),
    Scene("changes", "An artifact's changes since its first version", "/a/{checkout}?changes=1", _changes_shown),
    Scene("markdown", "A Markdown artifact, in the house style", "/a/{notes}", _artifact_shown),
    Scene("decision", "An artifact, a decision waiting on the reader", "/a/{checkout}", _decision_waiting),
    Scene("decided", "An artifact, its decision decided and opened", "/a/{notes}", _decided),
    Scene("decisions", "Decisions, waiting on the reader, open, and decided", "/decisions", _decisions_listed),
    Scene("house-style", "An HTML artifact in the house style", "/a/{weekly}", _artifact_shown),
    Scene("house-style-decision", "A decision in the house style", "/a/{decision}", _artifact_shown),
    Scene("house-style-plan", "A plan in the house style", "/a/{plan}", _artifact_shown),
    Scene("editing", "An artifact edited by hand, its changes not yet sent", "/a/{plan}", _edited),
    # Lee's own artifact, in Lee's namespace, so no other scene shows its agents.
    Scene("presence", "An artifact, two agents at work on it", "/a/{at_work}", _agents_at_work, login="lee"),
    Scene(
        "since",
        "An artifact, three versions after its reader was last here",
        "/a/{at_work}",
        _back_after_three,
        login="lee",
    ),
    Scene("house-style-map", "A map in the house style, drawn by the map kit", "/a/{map}", _map_drawn),
    Scene("geodata", "GeoJSON, drawn by Louvre as a map, a decision on its places", "/a/{poles}", _map_drawn),
    Scene(
        "geodata-changes",
        "GeoJSON's changes since its first version, a moved feature's note open",
        "/a/{poles}?changes=1",
        _map_changes_shown,
    ),
    Scene("board", "A board, fitted to the screen", "/b/design-study", _board_shown),
    Scene(
        "board-frame",
        "A board's frame, opened at its size",
        "/a/{gallery}?board=design-study&frame=gallery-phone",
        _artifact_shown,
    ),
    Scene("inbox", "The inbox, with a reply and a thread resolved", "/inbox", _inbox_news, login="kim"),
    Scene("tokens", "Tokens", "/tokens"),
    Scene(
        "owned-front-door",
        "An organization's Louvre: its banner, sign-in note, and footer",
        "/",
        signed_in=False,
        owned=True,
    ),
    Scene("owned-tokens", "An organization's Louvre: its note on minting tokens", "/tokens", owned=True),
    Scene(
        "owned-artifact",
        "An organization's Louvre: an artifact under its banner",
        "/a/{checkout}",
        _report_open,
        owned=True,
    ),
    Scene("directions", "Design directions", "/directions"),
    Scene("directions-board", "Design directions, as a board", "/directions/board", _board_shown, signed_in=False),
    Scene("gallery", "Direction: Gallery, a thread open", "/directions/2026-10-23-directions/gallery", _open_thread),
    Scene("studio", "Direction: Studio, a thread open", "/directions/2026-10-23-directions/studio", _open_thread),
    Scene("margins", "Direction: Margins, a thread open", "/directions/2026-10-23-directions/margins", _open_thread),
    Scene("annotated", "Blend: Annotated, a thread open", "/directions/2026-10-23-blends/annotated", _open_thread),
    Scene("open", "Blend: Open, a thread open", "/directions/2026-10-23-blends/open", _open_thread),
)
#: The demo's artifacts, by the name a scene's path gives each, and how its title starts.
DEMO: Final = {
    "checkout": "Checkout latency",
    "notes": "Release notes",
    "weekly": "Payments, week",
    "decision": "Where should checkout cache",
    "plan": "Stored cards move",
    "map": "Declines at submit",
    "poles": "Three Baixa street poles",
    "gallery": "Direction: Gallery",
}

browser_only = pytest.mark.skipif(MODE not in {"1", "update"}, reason="drives a browser: run `make screens`")


def test_every_screenshot_is_checked_in() -> None:
    if MODE == "update":
        pytest.skip("the screenshots are being written")
    missing = [_shot(scene, screen) for scene in SCENES for screen in SCREENS if not _shot(scene, screen).is_file()]
    assert not missing, "screenshots missing; run `make screenshots`:\n" + "\n".join(str(p) for p in missing)


def test_the_gallery_lists_every_screenshot() -> None:
    gallery = SHOTS / "README.md"
    if MODE == "update":
        gallery.parent.mkdir(parents=True, exist_ok=True)
        gallery.write_text(_gallery(), encoding="utf-8")
    assert gallery.read_text(encoding="utf-8") == _gallery(), "the gallery is stale; run `make screenshots`"


@pytest.fixture(scope="module")
def demo(live_app: str) -> dict[str, str]:
    """The demo's artifacts' ids, by the names scenes' paths give them."""
    with urllib.request.urlopen(f"{live_app}/api/artifacts?namespace=demo") as response:  # noqa: S310  (the test's own server)
        listed = json.load(response)["artifacts"]
    return {name: next(a["id"] for a in listed if a["title"].startswith(t)) for name, t in DEMO.items()}


#: The plan Lee's agent publishes for the presence scene, and the passage Lee comments on.
AT_WORK: Final = """# Retry the fraud check once

The fraud check times out at p99 under load, so checkout declines carts it would have approved.

We retry it twice before declining, which doubles the wait at submit.
"""


@pytest.fixture(scope="module")
def at_work(live_app: str, browser: Browser) -> dict[str, str]:
    """Lee's plan, published by Lee's agent in studio/lee, with a thread of Lee's on it, by the name `at_work`."""
    context = browser.new_context()
    try:
        lee = context.request
        signed_in = lee.post(f"{live_app}/auth/dev", data={"login": "lee", "name": NAMES["lee"]}, headers=WRITES)
        assert signed_in.ok
        secret = _minted(lee, live_app, "canopy worker")
        made = _tool(
            lee,
            live_app,
            secret,
            "artifact_publish",
            title="Retry the fraud check once",
            content_type="text/markdown",
            content=AT_WORK,
        )
        artifact = str(made["artifact_id"])
        thread = {"anchor": {"exact": "which doubles the wait at submit"}, "body": "How long is the wait now?"}
        comment = lee.post(f"{live_app}/api/artifacts/{artifact}/threads", data=thread, headers=WRITES)
        assert comment.ok
        thread_id = str(comment.json()["thread_id"])
        # Its publish keeps the agent present for a while; each screenshot says what it is doing afresh instead.
        _tool(lee, live_app, secret, "presence_set", artifact_id=artifact, activity="done")
    finally:
        context.close()
    return {"at_work": artifact, "at_work_thread": thread_id}


@pytest.fixture(scope="module")
def studies(live_app: str, browser: Browser) -> dict[str, str]:
    """Lee's checkout studies and boards, including the ones Lee and an agent archived."""
    context = browser.new_context()
    try:
        lee = context.request
        assert lee.post(f"{live_app}/auth/dev", data={"login": "lee", "name": NAMES["lee"]}, headers=WRITES).ok
        secret = _minted(lee, live_app, "canopy worker")

        def study(title: str) -> str:
            made = _tool(
                lee,
                live_app,
                secret,
                "artifact_publish",
                title=title,
                content_type="text/markdown",
                content=f"# {title}",
                origin={"ticket": "PAY-88"},
            )
            return str(made["artifact_id"])

        def board(title: str, pages: Iterable[str]) -> str:
            row = [{"artifact_id": page, "label": "Phone, 390", "width": 390, "height": 844} for page in pages]
            made = _tool(lee, live_app, secret, "board_publish", title=title, rows=[row])
            return str(made["board_id"])

        old = study("A single page for cards and wallets")
        chosen = study("Where to show the delivery estimate")
        earlier = board("Earlier checkouts", [old, chosen])
        _tool(lee, live_app, secret, "artifact_archive", artifact_id=old)
        assert lee.post(f"{live_app}/api/artifacts/{chosen}/archive", headers=WRITES).ok
        _tool(lee, live_app, secret, "board_archive", board_id=earlier)
        pages = [
            study(title) for title in ("The compact checkout", "Checkout in two steps", "A shorter path to payment")
        ]
        return {"archived": chosen, "old_board": earlier, "study_board": board("Checkout layouts", pages)}
    finally:
        context.close()


@browser_only
@pytest.mark.parametrize("screen", SCREENS, ids=[s.name for s in SCREENS])
@pytest.mark.parametrize("scene", SCENES, ids=[s.name for s in SCENES])
def test_a_page_fits_the_screen(
    request: pytest.FixtureRequest,
    live_app: str,
    demo: Mapping[str, str],
    at_work: Mapping[str, str],
    browser: Browser,
    scene: Scene,
    screen: Screen,
) -> None:
    studies_shown = request.getfixturevalue("studies") if scene.name.startswith("archive") else {}
    app = str(request.getfixturevalue("owned_app")) if scene.owned else live_app
    context = browser.new_context(
        viewport={"width": screen.width, "height": screen.height},
        color_scheme="dark" if screen.scheme == "dark" else "light",
        is_mobile=screen.touch,
        has_touch=screen.touch,
        reduced_motion="reduce",
    )
    if scene.signed_in:
        who = {"login": scene.login, "name": NAMES[scene.login]}
        signed = context.request.post(f"{app}/auth/dev", data=who, headers=WRITES)
        assert signed.status == 204
    # An artifact's or a board's page keeps a request open to hear of changes, so its network is never idle, which is
    # how a page is known to have loaded here. It gets the answer a page past the server's cap does, and falls back to
    # its polls; tests/louvre/web/test_flows.py holds the watch itself.
    context.route("**/api/*/*/watch?*", _unwatched)
    errors: list[str] = []
    page = context.new_page()
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    try:
        page.goto(app + scene.path.format_map({**demo, **at_work, **studies_shown}), wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        if scene.act:
            scene.act(page)
        _settle(page)
        overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
        assert overflow <= 0, f"{scene.name} scrolls sideways by {overflow}px on {screen.name}"
        assert not errors, f"{scene.name} on {screen.name}: " + "; ".join(errors)
        if MODE == "update":
            _shot(scene, screen).parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=_shot(scene, screen), animations="disabled", caret="hide")
        if scene.act is _interrupted:
            page.get_by_role("button", name="Undo", exact=True).press("Enter")
            expect(page.get_by_role("textbox", name="Reply", exact=True)).to_have_value(REPLY)
        if scene.act is _undo:
            page.get_by_role("button", name="Undo both").press("Enter")
            expect(page.get_by_role("checkbox")).to_have_count(3)
    finally:
        context.close()


def _unwatched(route: Route) -> None:
    """Answer a page's watch at once, as the server answers one it does not let wait."""
    route.fulfill(json={"token": "", "changed": [], "held": False})


def _shot(scene: Scene, screen: Screen) -> Path:
    return SHOTS / scene.name / f"{screen.name}.png"


def _settle(page: Page) -> None:
    """Wait until the page has stopped scrolling, as a thread opened on a phone scrolls its passage into view."""
    page.wait_for_function(
        """() => {
            const settled = window.__lastScrollY === window.scrollY;
            window.__lastScrollY = window.scrollY;
            return settled;
        }""",
        polling=100,
        timeout=DEADLINE * 1000,
    )


def _gallery() -> str:
    narrow = [s for s in SCREENS if s.scheme == "dark" and s.width < 1000]
    wide = [s for s in SCREENS if s.scheme == "dark" and s.width >= 1000]
    light = [s for s in SCREENS if s.scheme == "light"]
    lines = [
        "# Screenshots",
        "",
        "Every page the web app serves, at every screen size it is held to, dark first, with light at a phone and a",
        "laptop (REQUIREMENTS U4). Generated by `make screenshots` from `tests/louvre/web/test_screens.py`, which also",
        "checks that no page scrolls sideways or logs an error at any size. Do not edit this file by hand.",
    ]
    for scene in SCENES:
        lines += ["", f"## {scene.label}", "", f"`{scene.path}`"]
        for title, screens in (("Narrow, dark", narrow), ("Wide, dark", wide), ("Light", light)):
            lines += ["", f"{title}:", "", "| " + " | ".join(s.label for s in screens) + " |"]
            lines += ["| " + " | ".join("---" for _ in screens) + " |"]
            cells = [f"![{scene.label}, {s.label}, {s.scheme}]({scene.name}/{s.name}.png)" for s in screens]
            lines += ["| " + " | ".join(cells) + " |"]
    return "\n".join(lines) + "\n"
