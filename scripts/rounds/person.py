"""The person's side of a round: what they do in the browser, what it costs them, and what they wait for."""

import math
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final

from playwright.sync_api import Error as Refused
from playwright.sync_api import FloatRect, Frame, Locator, Page

from scripts.rounds.agent import THINK


class Size(StrEnum):
    """The screen the person is at."""

    LAPTOP = "laptop"
    PHONE = "phone"


class Gesture(StrEnum):
    """What a person does, each with its cost."""

    CLICK = "click"
    SELECT = "select"
    KEY = "key"
    SWIPE = "swipe"


#: What each gesture takes a person, in seconds: assumed, and the same for every build.
COST: Final[Mapping[Size, Mapping[Gesture, float]]] = {
    Size.LAPTOP: {Gesture.CLICK: 1.3, Gesture.SELECT: 2.4, Gesture.KEY: 0.5, Gesture.SWIPE: 0.8},
    Size.PHONE: {Gesture.CLICK: 1.0, Gesture.SELECT: 3.0, Gesture.KEY: 0.8, Gesture.SWIPE: 0.8},
}
#: What finding a control away from where the eyes are adds, in seconds.
FIND: Final = 1.2
#: What it takes to work out what to do when nothing on the screen says it, in seconds.
WONDER: Final = 5.0

#: Where some words are in the page inside the frame, from its top: the first text that holds them.
WORDS_AT: Final = """words => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
        const node = walker.currentNode;
        const at = node.data.indexOf(words);
        if (at >= 0 && node.parentElement.closest('style, script, [data-louvre]') === null) {
            const range = document.createRange();
            range.setStart(node, at);
            range.setEnd(node, at + words.length);
            const box = range.getBoundingClientRect();
            return [box.top, box.bottom];
        }
    }
    return null;
}"""
#: Whether an element's middle is on the screen, and nothing over it: not past the edge of what it scrolls in, say.
ON_SCREEN: Final = """element => {
    const box = element.getBoundingClientRect();
    return element.contains(document.elementFromPoint((box.left + box.right) / 2, (box.top + box.bottom) / 2));
}"""
#: Selects from the first character of some words to the last of others, as a reader does.
SELECT: Final = """([start, end]) => {
    const find = (words) => {
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
            const at = walker.currentNode.data.indexOf(words);
            if (at >= 0) return [walker.currentNode, at];
        }
        throw new Error(`no ${words}`);
    };
    const [from, i] = find(start);
    const [to, j] = find(end);
    getSelection().setBaseAndExtent(from, i, to, j + end.length);
}"""


@dataclass
class Round:
    """One round, as it went."""

    name: str
    clicks: int = 0
    secs: float = 0.0
    #: How much of `secs` was waiting on Louvre.
    wait: float = 0.0
    #: The longest single wait.
    longest: float = 0.0
    #: How often nothing on the screen said what to do.
    lost: int = 0
    #: How often the page jumped away from what the person was at.
    jumps: int = 0
    steps: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class At:
    """Where words are on the screen, in pixels from its top, and where what covers its foot begins."""

    top: float
    bottom: float
    low: float


class NeverCameError(RuntimeError):
    """What a round waits for did not come, so the round cannot be played to its end."""


class Person:  # noqa: PLR0904  (a person does many things)
    """A person at a page, each of whose gestures is counted against the round they are in."""

    def __init__(self, page: Page, size: Size) -> None:
        """Sit down at `page`."""
        self.page, self.size, self.phone = page, size, size is Size.PHONE
        self.rounds: list[Round] = []
        self._told = 0.0

    @property
    def now(self) -> Round:
        """The round being played."""
        return self.rounds[-1]

    @property
    def frame(self) -> Frame:
        """The artifact's page, inside Louvre's."""
        return next(f for f in self.page.frames if "/content/" in f.url)

    @property
    def inside(self) -> Locator:
        """The artifact's page's body, to find things in."""
        return self.page.frame_locator("iframe.exhibit").locator("body")

    def tool(self, words: str) -> Locator:
        """Find a button of the toolbar's by its words.

        Returns:
            It.
        """
        return self.page.locator(".toolbar button", has_text=words)

    def round(self, name: str) -> None:
        """Begin a round."""
        self.rounds.append(Round(name))

    def did(self, what: str, gesture: Gesture = Gesture.CLICK, *, find: bool = False, times: int = 1) -> None:
        """Count a gesture, `find` when what it is on was away from the eyes."""
        if gesture in {Gesture.CLICK, Gesture.SELECT}:
            self.now.clicks += times
        self.now.secs += times * COST[self.size][gesture] + (FIND if find else 0)
        self.now.steps.append(what + (f" x{times}" if times > 1 else ""))

    def lost(self, why: str) -> None:
        """Count a time nothing on the screen said what to do."""
        self.now.lost += 1
        self.now.secs += WONDER
        self.now.steps.append(f"LOST: {why}")

    def press(self, on: Locator, what: str, *, find: bool = False) -> None:
        """Click or tap something."""
        on.first.click()
        self.did(what, find=find)

    def reach(self, on: Locator, what: str, *, among: bool = False) -> None:
        """Press a control of the toolbar, swiping to it first when it is not on the screen.

        One `among` others like it, as a version is, they know to look for past the edge; of any other, nothing says
        that it is there.
        """
        if not on.first.evaluate(ON_SCREEN):
            if not among:
                self.lost(f"{what} is off the screen's edge, and nothing says so")
            self.did("swipe to it", Gesture.SWIPE)
        self.press(on, what, find=True)

    def ready(self) -> None:
        """Let the artifact's page load, which is not counted."""
        self.inside.wait_for()
        exhibit = self.page.locator("iframe.exhibit")
        self.poll(lambda: (exhibit.bounding_box() or {"height": 0})["height"] > 200)
        self.page.wait_for_timeout(500)

    def poll(self, test: Callable[[], bool], limit: float = 9) -> None:
        """Wait for something that is not counted.

        Raises:
            NeverCameError: It did not come in `limit` seconds.
        """
        if not self._came(test, limit):
            raise NeverCameError("the page")

    def told_agent(self) -> None:
        """Note that the agent has just been told something, and is at work from now."""
        self._told = time.monotonic()

    def until(self, test: Callable[[], bool], what: str, limit: float = 20, less: float = 0.0) -> bool:
        """Wait on Louvre for something, counted from when they look for it, and not before the agent has worked `less`.

        Returns:
            Whether it came in `limit` seconds; a wait that ends without it is not counted.
        """
        since = time.monotonic()
        if not self._came(test, limit):
            return False
        waited = max(0.0, time.monotonic() - max(since, self._told + less if less else 0.0))
        self.now.secs += waited
        self.now.wait += waited
        self.now.longest = max(self.now.longest, waited)
        self.now.steps.append(f"[{waited:.1f} s for {what}]")
        return True

    def at(self, words: str) -> At | None:
        """Look for words of the artifact's page on the screen.

        Returns:
            Where they are, or None when they are not in the page.
        """
        exhibit = self.page.locator("iframe.exhibit")
        try:
            found = self.frame.evaluate(WORDS_AT, words)
            frame = exhibit.bounding_box()
        except (Refused, StopIteration):
            # The frame is on its way to another version.
            return None
        if not found or not frame:
            return None
        low: float = self._height()
        if self.phone and self.page.evaluate("document.body.classList.contains('sheet-open')"):
            low = _box(self.page.locator("aside.rail"))["y"]
        return At(frame["y"] + found[0], frame["y"] + found[1], low)

    def bring(self, words: str) -> None:
        """Scroll until words of the page are on the screen, as a reader does.

        Raises:
            NeverCameError: They are not in the page.
        """
        height = self._height()
        for _ in range(6):
            at = self.at(words)
            if at is None:
                raise NeverCameError(f"{words!r}, in the page")
            if at.top >= 60 and at.bottom <= at.low:
                return
            if at.top >= 60 and at.bottom <= height:
                self.press(self.page.locator(".sheet-head .action", has_text="Close"), "close the sheet over it")
                self.page.wait_for_timeout(250)
                continue
            by = at.top - height * 0.35
            self.page.evaluate("by => scrollBy(0, by)", by)
            self.page.wait_for_timeout(200)
            self.did("scroll", Gesture.SWIPE, times=max(1, math.ceil(abs(by) / (height * 0.7))))

    def to_top(self) -> None:
        """Scroll to the page's top, if it is far from it."""
        if self.page.evaluate("scrollY") > 150:
            self.page.evaluate("scrollTo(0, 0)")
            self.did("scroll", Gesture.SWIPE)
            self.page.wait_for_timeout(200)

    def select(self, start: str, end: str) -> None:
        """Select the page's words from `start` to `end`, and press the "comment" that comes."""
        self.bring(start)
        self.frame.evaluate(SELECT, [start, end])
        self.did("select words", Gesture.SELECT)
        self.press(self.page.locator("button.add"), "'comment'")
        self._placed(start)

    def comment(self, start: str, end: str, text: str) -> None:
        """Say something of the page's words."""
        self.select(start, end)
        self.write(text)

    def write(self, text: str) -> None:
        """Write the comment begun, and send it. The typing is not counted: it is the same whatever Louvre does."""
        self._send(self.draft, text)

    def reply(self, text: str) -> None:
        """Write a reply in the thread that is open, and send it."""
        box = self.page.locator(".thread.is-active form textarea").last
        if not box.evaluate("box => box === document.activeElement"):
            self.press(box, "click in the reply field")
        self._send(box, text)

    @property
    def draft(self) -> Locator:
        """The field of the comment begun."""
        return self.page.locator(".thread[data-id=draft] textarea")

    def comment_on_page(self, text: str) -> None:
        """Say something of the whole page, from the toolbar."""
        if not self.tool("Comment on the page").count():
            self.press(self.tool("Changes"), "leave the changes", find=True)
        self.press(self.tool("Comment on the page"), "'Comment on the page'", find=True)
        self.write(text)

    def lands(self, words: str) -> None:
        """Wait for the version whose words these are.

        Raises:
            NeverCameError: It did not come.
        """
        if not self.until(lambda: self.at(words) is not None, words, less=THINK):
            raise NeverCameError(f"the version that says {words!r}")

    def see(self, words: str, note: str | None = None) -> None:
        """Do what it takes until a change is on the screen, marked and uncovered.

        Raises:
            NeverCameError: Nothing brought it there.
        """
        named = note or words
        for _ in range(9):
            self.page.wait_for_timeout(350)
            if "changes=" not in self.page.url:
                offered = self.page.locator(".toast button", has_text="Show changes")
                if offered.count():
                    self.press(offered, "'Show changes' in the toast", find=True)
                else:
                    self.press(self.tool("Changes"), "'Changes' in the toolbar", find=True)
                self.ready()
                continue
            if not self._noted(named):
                self.page.wait_for_timeout(500)
                if not self._noted(named):
                    current = self.page.locator(".compare-bar a.pill[data-current]").get_attribute("aria-label") or ""
                    before = f"Since version {int(current.split()[-1]) - 1}"
                    self.press(
                        self.page.locator(f".compare-bar a.pill[aria-label='{before}']"),
                        "'since' an earlier version",
                        find=True,
                    )
                    self.ready()
                    continue
            at = self.at(words)
            if at and at.top >= 40 and at.bottom <= at.low:
                return
            self.bring(words)
        raise NeverCameError(f"{words!r}, marked, on the screen")

    def heard(self, words: str) -> None:
        """Notice an agent's reply: on the screen, or found once they wonder where it is."""
        said = self.page.get_by_text(words)

        def on_screen() -> bool:
            if not self.page.locator(".rail", has_text=words).count():
                return False
            box = said.first.bounding_box()
            return box is not None and 0 <= box["y"] < self._height()

        if self.until(on_screen, words, limit=THINK + 5, less=THINK):
            return
        self.lost("the agent answered, and nothing on the screen said so")
        if "changes=" not in self.page.url and self.until(on_screen, f"{words}, late", limit=16):
            return
        if "changes=" in self.page.url:
            self.press(self.tool("Changes"), "leave the changes", find=True)
        self.page.wait_for_timeout(400)
        if not on_screen():
            if not self.phone and any(words in text for text in self.page.locator(".rail").all_text_contents()):
                said.first.scroll_into_view_if_needed()
                self.did("scroll down to it", Gesture.SWIPE, times=2)
                return
            new = self.tool("new")
            thread = self.tool("Open") if self.phone else self.page.locator(".thread-open", has_text=words)
            self.press(new if new.count() else thread, "open the thread", find=True)
        self.page.wait_for_timeout(600)

    def edit(self, words: str, new: str) -> None:
        """Rewrite words of the page in place, send that to the agent, and wait for its version.

        Raises:
            NeverCameError: It did not come.
        """
        page, frame = self.page, self.page.frame_locator("iframe.exhibit")
        if not self.tool("Edit").count():
            self.press(self.tool("Changes"), "leave the changes", find=True)
        self.press(self.tool("Edit"), "'Edit'", find=True)
        frame.locator("html[data-louvre-edit]").wait_for(state="attached")
        page.wait_for_timeout(250)
        self.bring(words)
        if self.phone:
            frame.get_by_text(words).first.click()
            page.wait_for_timeout(300)
            self.did("tap it")
            self.press(page.get_by_role("button", name="Edit words", exact=True), "'Edit words'", find=True)
        else:
            frame.get_by_text(words).first.dblclick()
            self.did("double-click it")
        frame.locator("[contenteditable]").wait_for()
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type(new)
        page.keyboard.press("Enter")
        self.did("Enter", Gesture.KEY)
        page.locator(".edit-tray .edit").first.wait_for()
        versions = page.locator(".toolbar .versions a.pill[aria-label^=Version]")
        had = versions.count()
        self.press(page.get_by_role("button", name="Send to the agent"), "'Send to the agent'", find=True)
        self.told_agent()
        if not self.until(lambda: versions.count() > had, "the version", less=THINK):
            raise NeverCameError("the version that takes the edit")
        page.wait_for_timeout(700)

    def _height(self) -> int:
        size = self.page.viewport_size
        return size["height"] if size else 0

    def _came(self, test: Callable[[], bool], limit: float) -> bool:
        since = time.monotonic()
        while not test():
            if time.monotonic() - since > limit:
                return False
            self.page.wait_for_timeout(40)
        return True

    def _placed(self, words: str) -> None:
        """Look for the comment's field beside the words; if the page jumped away from them, go back to them."""
        self.page.wait_for_timeout(500)
        box, at, height = _box(self.page.locator(".thread[data-id=draft]")), self.at(words), self._height()
        if 0 <= box["y"] < height and at and at.top > 0 and at.bottom < height:
            return
        self.now.jumps += 1
        self.now.secs += FIND
        self.now.steps.append("JUMPED away")
        self.bring(words)

    def _send(self, box: Locator, text: str) -> None:
        box.fill(text)
        if self.phone:
            self.press(box.locator("xpath=ancestor::form//button[@type='submit']"), "send")
        else:
            box.press("Control+Enter")
            self.did("Ctrl+Enter", Gesture.KEY)
        self.told_agent()

    def _noted(self, words: str) -> bool:
        """Say whether the comparison names a change with these words in its margin.

        Returns:
            True when it does.
        """
        return any(words in text for text in self.page.locator(".rail > .change").all_text_contents())


def told(on: Locator, *words: str) -> bool:
    """Say whether something on the page says any of these words, in any case.

    Returns:
        True when it does.
    """
    text = " ".join(on.all_inner_texts()).lower()
    return any(word in text for word in words)


def _box(on: Locator) -> FloatRect | dict[str, Any]:
    box = on.bounding_box()
    if box is None:
        raise NeverCameError("something the person looks at")
    return box
