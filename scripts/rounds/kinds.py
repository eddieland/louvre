"""The rounds themselves, five or so on each kind of page: what the person says, and what the agent makes of it."""

import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

from playwright.sync_api import Error as Refused
from playwright.sync_api import Frame

from scripts.rounds import pages
from scripts.rounds.agent import GAP, THINK, Agent, Client, Hand, Said
from scripts.rounds.person import Gesture, NeverCameError, Person, told

#: The person's login in the instance the rounds are played on.
LOGIN: Final = "reader"
#: How long a person watches for what may never come before they do something about it, in seconds, the agent's work
#: apart.
PATIENCE: Final = 4.0


class Kind(StrEnum):
    """What is reviewed."""

    #: A report: words, a chart, a table.
    REPORT = "report"
    #: A screen in two directions, on a board.
    DESIGN = "design"
    #: A map.
    MAP = "map"
    #: The board itself, open while its pages change.
    BOARD = "board"
    #: The first five minutes, from where `louvre up` ends: nothing published yet.
    FIRST = "first"
    #: A page with many versions.
    LONG = "long"


@dataclass
class Play:
    """What a kind of round is played with."""

    me: Person
    client: Client
    url: str
    #: The agents at work, to stop at the end.
    agents: list[Agent] = field(default_factory=list)

    def agent(self, artifact: str) -> Agent:
        """Put an agent on an artifact, waiting for the person.

        Returns:
            It.
        """
        agent = Agent(self.client, artifact)
        self.agents.append(agent)
        return agent

    def open(self, artifact: str) -> None:
        """Open an artifact's page."""
        self.me.page.goto(f"{self.url}/a/{artifact}")
        self.me.ready()


def report(play: Play) -> None:
    """Review a report: words, the chart, two things at once, an edit in place, and a question back."""
    me, page = play.me, play.me.page
    hand = Hand(play.client, pages.report(play.client))
    agent = play.agent(hand.id)
    play.open(hand.id)

    me.round("words")
    agent.on(hand.revise("The p99 beside the p95", "Added the p99.", p99=" The p99 fell from 3.1 seconds to 1.9."))
    me.comment("The p95 of checkout", "760 ms", "Say the p99 too.")
    me.lands("The p99 fell")
    me.see("The p99 fell")

    me.round("the chart")
    agent.on(hand.revise("The target on the chart", "Drew the target.", target=1000))
    me.bring("Checkout fell under a second on Wednesday")
    me.inside.locator("svg").first.click(position={"x": 60, "y": 60})
    me.did("click the chart")
    me.press(page.locator("button.add"), "'comment'")
    me.write("Draw the target on it.")
    me.lands("target")
    me.see("target")

    me.round("two at once")
    agent.on(hand.revise("Frankfurt's number", "It was 814 ms; fixed.", eu="814 ms"))
    me.comment("418 ms", "418 ms", "That looks too low.")
    page.wait_for_timeout(900)
    me.select("We should roll", "on Monday")
    me.draft.fill("Tuesd")
    me.lands("814 ms")
    agent.rest()
    page.wait_for_timeout(300)
    tuesday = "We should roll the change out to every region on Tuesday."
    agent.on(hand.revise("Tuesday, not Monday", "Tuesday it is.", next=tuesday))
    me.write("Tuesday: Monday is a holiday.")
    me.lands("Tuesday")
    me.see("Tuesday")
    me.see("814")

    me.round("an edit in place")
    lede = "One cache change made checkout a third faster."
    agent.on(hand.revise("Your rewording of the lede", lede=lede))
    page.evaluate("scrollTo(0, 0)")
    me.did("scroll", Gesture.SWIPE)
    me.edit("Checkout got faster this week", lede)
    me.see("One cache change")

    me.round("it asks back")
    agent.on(hand.ask("Back to the old cache, or forward to a fix?"))
    me.comment("Then we take the old cache out", "new one.", "And if it goes wrong?")
    me.heard("Back to the old cache")
    risk = "If it goes wrong we go back to the old cache within a minute."
    agent.on(hand.revise("What we do if it goes wrong", "Said so.", risk=risk))
    me.reply("Back to the old one.")
    me.lands("If it goes wrong")
    me.see("If it goes wrong")


def design(play: Play) -> None:
    """Review two directions from their board: words, a button, an edit, both at once, and the choice of one.

    Raises:
        NeverCameError: The question did not close.
    """
    me, page = play.me, play.me.page
    a, b, board = _directions(play)
    agent_a, agent_b = play.agent(a.id), play.agent(b.id)
    page.goto(f"{play.url}/b/{board}")
    _hung(me)

    me.round("words on A")
    agent_a.on(a.revise("The time first", "Done.", note="By 6 pm, at your door"))
    _open(me, 0)
    me.comment("Arrives by 6 pm today", "today", "Lead with the time.")
    me.lands("By 6 pm")
    me.see("By 6 pm")

    me.round("the button on B")
    agent_b.on(b.revise("The button's words", "Done.", cta="Send my usual"))
    _back(me)
    _open(me, 1)
    me.bring("Yes, send it")
    me.inside.locator("button").click()
    me.did("click the button")
    page.wait_for_timeout(500)
    if page.locator("button.add").count():
        me.press(page.locator("button.add"), "'comment'")
        me.write("Say what it sends.")
    else:
        me.lost("a button takes no comment, and nothing says so")
        me.comment_on_page("The button: say what it sends.")
    me.lands("Send my usual")
    me.see("Send my usual")

    me.round("an edit on B")
    agent_b.on(b.revise("Your heading", head="The usual?"))
    me.bring("Your usual?")
    me.edit("Your usual?", "The usual?")
    me.see("The usual?", "The")

    me.round("both at once")
    _back(me)
    _open(me, 0)
    tighter = a.revise("Tighter rows", "Tighter, in both.", pad="6px", note="By 6 pm, at the door")

    def both(said: Said) -> None:
        tighter(said)
        b.publish(pad="6px", note="At the door by 6 pm")

    agent_a.on(both)
    me.comment("Oat milk", "carton", "Tighter rows, in both.")
    _back(me)
    # The agent is done with A, its answer and all, before it publishes B.
    work = THINK + GAP
    if not me.until(
        lambda: _tells(me, 0, "at the door") and _tells(me, 1, "At the door by"),
        "both on the board",
        limit=work + PATIENCE,
        less=work,
    ):
        agent_a.rest()
        _reload(me)

    me.round("the choice")
    _open(me, 0)
    asked = play.client.call(
        "decision_create",
        artifact_id=a.id,
        question="Which direction?",
        options=[{"label": "A, calm"}, {"label": "B, bold"}],
        asked=[LOGIN],
    )
    card = page.locator(".decision, [id^=decision-]")
    me.until(lambda: card.count() > 0, "the question")
    page.wait_for_timeout(300)
    page.evaluate("scrollTo(0, 0)")
    me.press(card.get_by_role("radio", name="B, bold"), "choose B")

    def close(_said: Said) -> None:
        time.sleep(THINK)
        play.client.call("decision_close", decision_id=asked["decision_id"], outcome="o2", note="B it is.")

    agent_a.on(close)
    me.press(card.get_by_role("button", name="Answer", exact=True), "'Answer'")
    me.told_agent()
    if not me.until(lambda: told(card, "decided"), "it closed", less=THINK):
        raise NeverCameError("the decision's end")


def map_(play: Play) -> None:
    """Review a map: a feature, words, a point with nothing on it, the whole page, and a question back."""
    me, page = play.me, play.me.page
    hand = Hand(play.client, pages.poles(play.client))
    agent = play.agent(hand.id)
    play.open(hand.id)

    def tap(lon: float, lat: float) -> None:
        me.inside.locator("#map[data-drawn]").wait_for(state="attached", timeout=15_000)
        drawn = me.inside.locator("#map")
        drawn.scroll_into_view_if_needed()
        x, y = drawn.evaluate("(map, at) => Object.values(map.louvreMap.project(at))", [lon, lat])
        drawn.click(position={"x": x, "y": y})
        me.did("tap the map")
        me.press(page.locator("button.add"), "'comment'")

    me.round("a pole")
    agent.on(hand.revise("Its state", "It is out.", rua="Lamp out"))
    tap(-9.1385, 38.7102)
    me.write("This lamp is out.")
    me.lands("Lamp out")
    me.see("Lamp out")

    me.round("words")
    agent.on(hand.revise("What Alameda needs", "Said so.", alameda="Leaning, prop first"))
    me.comment("Alameda 12", "12", "Prop this one first.")
    me.lands("prop first")
    me.see("prop first")

    me.round("a point")
    agent.on(hand.revise("The missing pole", "Added it.", extra=True))
    me.to_top()
    tap(-9.1355, 38.7092)
    me.write("There is a pole here too.")
    me.lands("Prata 7")
    me.see("Prata 7")

    me.round("the page")
    lean = "Four poles lean, all within a street of the river."
    agent.on(hand.revise("Its summary", "Reworded.", desc=lean))
    me.to_top()
    me.comment_on_page("Say how many lean now.")
    me.lands("Four poles")
    me.see("Four poles")

    me.round("it asks back")
    agent.on(hand.ask("Lean by how much?"))
    me.to_top()
    tap(-9.1340, 38.7068)
    me.write("Is this one urgent?")
    me.heard("Lean by how much?")
    urgent = "Four poles lean; past ten degrees is urgent."
    agent.on(hand.revise("What is urgent", "Said so.", desc=urgent))
    me.reply("Past ten degrees.")
    me.lands("past ten")
    me.see("past ten")


def board(play: Play) -> None:
    """Sit at a board while its agent works on its pages, as one compares directions."""
    me, page = play.me, play.me.page
    a, b, hung = _directions(play)
    agent_b = play.agent(b.id)
    page.goto(f"{play.url}/b/{hung}")
    _hung(me)

    me.round("one page changes")
    a.publish(note="By 6 pm, at your door")
    _comes(me, lambda: _tells(me, 0, "at your door"))

    me.round("what changed in it")
    _open(me, 0)
    me.see("at your door", "at your door")
    _back(me)

    me.round("the other changes")
    b.publish(cta="Yes, send it now")
    _comes(me, lambda: _tells(me, 1, "Yes, send it now"))

    me.round("a word on B, from the board")
    agent_b.on(b.revise("The time first", "Done.", note="At the door by 6 pm"))
    _open(me, 1)
    me.comment("Arrives by 6 pm today", "today", "Lead with the place.")
    _back(me)
    _comes(me, lambda: _tells(me, 1, "At the door by"), less=THINK)

    me.round("a third direction")
    c = Hand(play.client, pages.screen(play.client, "C"))
    _board(play.client, [a.id, b.id, c.id], hung)
    _comes(me, lambda: page.locator(".board-frame").count() == 3)


def first(play: Play) -> None:
    """Start with nothing published: what the empty catalogue says, the first page, and the first word on it."""
    me, page = play.me, play.me.page
    page.goto(play.url)
    empty = page.locator("main")
    empty.get_by_text("Nothing published yet").wait_for()

    me.round("what to do")
    if not told(empty, "publish a page to louvre"):
        me.lost("the empty catalogue does not say what to ask the agent")

    me.round("the first page")
    hand = Hand(play.client, pages.report(play.client))
    agent = play.agent(hand.id)
    entry = page.locator(".entry-link")
    if not me.until(lambda: entry.count() > 0, "the first page", limit=PATIENCE):
        me.lost("the catalogue does not show the page, nor say it is there")
        page.reload()
        me.did("reload the page", times=2 if me.phone else 1, find=True)
        entry.first.wait_for()
    me.press(entry, "open it")
    me.ready()

    me.round("the first word")
    agent.on(hand.revise("The p99 beside the p95", "Added the p99.", p99=" The p99 fell from 3.1 seconds to 1.9."))
    me.comment("The p95 of checkout", "760 ms", "Say the p99 too.")
    me.lands("The p99 fell")
    me.see("The p99 fell")


def long(play: Play) -> None:
    """Use the toolbar of a page with twelve versions: say something of the page, see the changes, read an old one."""
    me, page = play.me, play.me.page
    hand = Hand(play.client, pages.screen(play.client, "A"))
    for n in range(2, 13):
        hand.publish(note=f"Arrives by {n} pm today")
    agent = play.agent(hand.id)
    play.open(hand.id)

    me.round("the page")
    agent.on(hand.revise("Its heading", "Shorter.", head="The usual, again"))
    me.reach(me.tool("Comment"), "'Comment on the page'")
    me.write("A shorter heading.")
    me.lands("The usual, again")

    me.round("the changes")
    if "changes=" not in page.url:
        me.reach(me.tool("Changes"), "'Changes'")
        me.ready()
    me.reach(me.tool("Changes"), "leave the changes")

    me.round("an old version")
    me.reach(page.locator(".toolbar .versions a.pill[aria-label='Version 5']"), "version V", among=True)
    me.ready()
    me.reach(page.locator(".toolbar .versions a.pill[aria-label='Version 13']"), "the latest", among=True)


#: What plays each kind.
PLAYS: Final[Mapping[Kind, Callable[[Play], None]]] = {
    Kind.REPORT: report,
    Kind.DESIGN: design,
    Kind.MAP: map_,
    Kind.BOARD: board,
    Kind.FIRST: first,
    Kind.LONG: long,
}


def _directions(play: Play) -> tuple[Hand, Hand, str]:
    a, b = (Hand(play.client, pages.screen(play.client, d)) for d in "AB")
    return a, b, _board(play.client, [a.id, b.id])


def _board(client: Client, artifacts: Sequence[str], board_id: str | None = None) -> str:
    frames = [{"artifact_id": a, "label": "Phone, 390", "width": 390, "height": 844} for a in artifacts]
    again = {} if board_id is None else {"board_id": board_id}
    return client.call("board_publish", title="Order again, two ways", rows=[frames], **again)["board_id"]


def _hung(me: Person) -> None:
    """Let the board's pages load, which is not counted."""
    me.poll(lambda: me.page.locator(".board-frame[data-live] iframe").count() == 2)
    me.page.wait_for_timeout(700)


def _open(me: Person, nth: int) -> None:
    me.press(me.page.locator(".board-open").nth(nth), f"open direction {'ABC'[nth]}")
    me.page.locator("iframe.exhibit").wait_for()
    me.ready()


def _back(me: Person) -> None:
    me.press(me.page.locator(".toolbar .back"), "back to the board", find=True)
    _hung(me)


def _tells(me: Person, nth: int, words: str) -> bool:
    """Say whether the board tells of a frame's new version: by moving to it, or by saying that there is one.

    Returns:
        True when it does.
    """
    label = me.page.locator(".board-frame").nth(nth).locator(".board-label")
    return _shows(me, words) or told(label, "new", "version")


def _shows(me: Person, words: str) -> bool:
    def says(frame: Frame) -> bool:
        try:
            return words in frame.evaluate("document.body?.innerText || ''")
        except Refused:
            # The frame is on its way to another version.
            return False

    return any(says(f) for f in me.page.frames if "/content/" in f.url)


def _comes(me: Person, test: Callable[[], bool], less: float = 0.0) -> None:
    """Watch the board for something, and reload it when it does not come."""
    if not me.until(test, "the board", limit=less + PATIENCE, less=less):
        _reload(me)


def _reload(me: Person) -> None:
    me.lost("the board does not show what is new, nor say it is there")
    me.page.reload()
    me.poll(lambda: me.page.locator(".board-frame[data-live] iframe").count() >= 2)
    me.page.wait_for_timeout(700)
    me.did("reload the page", times=2 if me.phone else 1, find=True)
