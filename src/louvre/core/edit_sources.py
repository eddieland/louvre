"""Where a person's direct edits apply in the source their agent wrote, and the diff that makes the text ones.

A page a person edits is the browser's; its agent has the source, HTML or Markdown. An op names its element by words
first (louvre.core.edits), so `found` looks the element up in the source, and gives its place there, or none. A place is
a claim an agent acts on, so one is given only without doubt: the page's scripts may have added, moved, or changed
elements since it loaded, and two cells may hold the same words. Past doubt, the op stands as the person made it, and
the agent finds the element from its words, as it would from a comment's.

An element is the one the op's index names among its tag's, when its opening words and the text either side of them
agree; else the one with its id; else the only one its words name. A `text` op's words are then found inside it, by the
text either side again. Where they are one run of the source, with no tag among them, the diff puts what the person
wrote in their place, escaped so it reads as they typed it. What the source then shows is read again before a change is
let in, so the diff makes the edit and nothing else. The rest of a patch is for the agent to do by hand, from the
places.

HTML's source says where each of its words shows. Markdown's does not: words in a cell may be written with a mark among
them, and the same words stand plain in the next cell, in a link's title, or in its address. So a place in Markdown is
tried before it is given: the words there are marked, and the page has to show the marks in the words the op is on.

All of it is held to a `Budget`. Once that has run out, the ops left have no place, and the diff leaves them out.
"""

import html
import re
from collections.abc import Callable, Iterable, Iterator, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from itertools import pairwise
from secrets import token_hex
from typing import Final

from canopy_artifacts.contract.text import collapse, markdown_html, visible_text
from markdown_it import MarkdownIt
from markdown_it.token import Token

from louvre.core.edits import Op, ReorderOp, Target, TextOp
from louvre.core.page_source import Budget, Element, Page, TooMuchError
from louvre.core.source_diff import Change, Place, apart, made, unified

#: The most characters a diff holds. A change that would take it past them, as one on a page written on one long line
#: does, is left for the agent to make from its place, rather than fill its context with the line twice.
MOST_DIFF: Final = 12_000
#: The most characters of the source a place quotes: the rest is at its lines.
MOST_QUOTED: Final = 400
#: The most characters of Markdown searched for places. It is rendered whole, and parsed whole, with no look at the
#: budget: at this size the slowest Markdown found takes just over a second of either, and prose a fiftieth of that.
MOST_MARKDOWN: Final = 100_000
#: A line's end as Markdown reads one.
_MARKDOWN_LINE: Final = re.compile(r"\r\n?|\n")
#: What Markdown may read as more than itself.
_MARKDOWN_MARKS: Final = re.compile(r"([\\`*_{}\[\]<>()#+\-.!|&~=:])")
#: The parser the contract renders Markdown with (`markdown_html`), for its tokens' lines. Were the two to differ, the
#: elements each gives would not match, and no place is given.
_MARKDOWN: Final = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])


@dataclass(frozen=True)
class Found:
    """What `found` found of a patch in a version's content."""

    #: Each op's place, or None where it is in doubt: a text op's words, or else its element; any other op's element.
    places: Sequence[Place | None]
    #: For a reorder op, the place of the sibling it now sits before; None for any other.
    befores: Sequence[Place | None]
    #: A unified diff of the content that makes the text ops in `applied`; empty when it makes none.
    diff: str
    #: The ops the diff makes, by index.
    applied: Sequence[int]


def found(content_type: str, content: str, ops: Sequence[Op], budget: Budget | None = None) -> Found:
    """Find where each of a patch's ops applies in a version's content, and write the diff that makes its text ops.

    Several patches read for one answer share its `budget`; one alone has its own.

    Returns:
        The places, and the diff; none for a page that is too much to read (`TooMuchError`, `MOST_MARKDOWN`).
    """
    budget = budget or Budget()
    if budget.spent() or (content_type == "text/markdown" and len(content) > MOST_MARKDOWN):
        return nowhere(ops)
    try:
        if content_type == "text/markdown":
            return _in_markdown(content, ops, budget) or nowhere(ops)
        return _in_html(content, ops, budget)
    except TooMuchError:
        return nowhere(ops)


def nowhere(ops: Sequence[Op]) -> Found:
    """Say that a patch's ops have no place found.

    Returns:
        It, with no diff.
    """
    return Found([None] * len(ops), [None] * len(ops), "", [])


def place_json(content: str, place: Place) -> dict[str, object]:
    """Give a place as an agent reads one: lines and columns from 1, its end past its last character, and its source.

    Returns:
        The place, its text cut at `MOST_QUOTED` characters, which "…" then says.
    """
    line, column = _line_column(content, place.start)
    end_line, end_column = _line_column(content, place.end)
    text = content[place.start : place.end]
    return {
        "line": line,
        "column": column,
        "end_line": end_line,
        "end_column": end_column,
        "text": text if len(text) <= MOST_QUOTED else text[:MOST_QUOTED] + "…",
    }


def _in_html(content: str, ops: Sequence[Op], budget: Budget) -> Found:
    page = Page(content, budget)
    places: list[Place | None] = []
    changes: list[Change] = []
    applied: list[int] = []
    for n, (op, element) in enumerate(zip(ops, _elements(page, [op.target for op in ops], budget), strict=True)):
        place = None if element is None else element.place
        if element is not None and isinstance(op, TextOp) and not budget.spent():
            span = page.words(element, op.quote)
            run = None if span is None else page.run(*span)
            if span is not None and run is not None:
                place = run.place(*span)
                change = Change(place, _html_words(op.after))
                if _one_line(op.after) and apart(place, changes) and run.takes(content, [*changes, change]):
                    changes, took = _fitting(content, changes, change)
                    if took:
                        applied.append(n)
        places.append(place)
    befores = [None if e is None else e.place for e in _elements(page, _befores(ops), budget)]
    return Found(places, befores, unified(content, changes, "page.html"), applied)


def _in_markdown(content: str, ops: Sequence[Op], budget: Budget) -> Found | None:
    """Find a patch's ops in Markdown: each element of the page it renders to is on the lines its token came from.

    Returns:
        The places, each an element's lines whole, and the diff; None where the lines are not sure.
    """
    page = Page(markdown_html(content), budget)
    if budget.spent():
        return None
    elements = list(_markdown_elements(_MARKDOWN.parse(content), (0, 0)))
    if [tag for tag, _ in elements] != [e.tag for e in page.elements]:
        return None
    starts = [0, *(m.end() for m in _MARKDOWN_LINE.finditer(content))]
    on = {id(e): lines for e, (_, lines) in zip(page.elements, elements, strict=True)}

    def lines(targets: Iterable[Target | None]) -> list[Place | None]:
        among = _elements(page, targets, budget)
        return [None if e is None else _lines(content, starts, *on[id(e)]) for e in among]

    places = lines(op.target for op in ops)
    # The words of each text op that are in its element's lines as they are, once, by where they are shown and written.
    asked: list[tuple[int, TextOp, _Words]] = []
    for n, (op, element) in enumerate(zip(ops, _elements(page, [op.target for op in ops], budget), strict=True)):
        within = places[n]
        if within is None or element is None or not isinstance(op, TextOp):
            continue
        span = page.words(element, op.quote)
        at = _once(content, op.quote.exact, within)
        if span is not None and at is not None:
            asked.append((n, op, _Words(at, span)))
    proven = _proven(content, page, {words for _, _, words in asked}, budget)
    edits: list[tuple[int, _Words, str]] = []
    for n, op, words in asked:
        if words in proven:
            places[n] = words.place
            if _one_line(op.after):
                edits.append((n, words, collapse(op.after)))
    changes, applied = _markdown_changes(content, page, edits, budget)
    return Found(places, lines(_befores(ops)), unified(content, changes, "page.md"), applied)


def _elements(page: Page, targets: Iterable[Target | None], budget: Budget) -> list[Element | None]:
    """Find the element each target names, while the budget lasts.

    Returns:
        An element to each target, or None.
    """
    return [None if target is None or budget.spent() else page.find(target) for target in targets]


def _befores(ops: Iterable[Op]) -> list[Target | None]:
    """List the sibling each reorder op moved its element before.

    Returns:
        A target to each op, None for one that names none.
    """
    return [op.before if isinstance(op, ReorderOp) else None for op in ops]


def _html_words(typed: str) -> str:
    """Write what a person typed as HTML's text.

    Returns:
        It, escaped, a space that does not break as its reference, so it shows in the source.
    """
    return html.escape(typed, quote=False).replace("\xa0", "&nbsp;")


def _one_line(typed: str) -> bool:
    """Look for a line break in what a person typed: how a page writes one is its author's to say.

    Returns:
        Whether there is none.
    """
    return "\n" not in typed and "\r" not in typed


def _fitting(content: str, changes: list[Change], change: Change) -> tuple[list[Change], bool]:
    """Add a change to an HTML page's, unless the diff would then be too long.

    Returns:
        The changes, and whether it was added.
    """
    more = [*changes, change]
    return (more, True) if len(unified(content, more, "page.html")) <= MOST_DIFF else (changes, False)


@dataclass(frozen=True)
class _Words:
    """Words of a Markdown page: where its source has them, and where the page shows them, if the two are the same."""

    place: Place
    #: Their span of the page's raw text.
    span: tuple[int, int]


@dataclass(frozen=True)
class _Rewrite:
    """Words of a Markdown page written anew."""

    n: int
    words: _Words
    #: What goes in the source.
    source: str
    #: What it is to show.
    shown: str


def _lines(content: str, starts: Sequence[int], first: int, past: int) -> Place:
    """Find the lines of a source that start at `starts`, from `first` to before `past`, from 0.

    Returns:
        Their place, whole, the blank lines after them left out.
    """
    start = starts[first]
    end = starts[past] if past < len(starts) else len(content)
    return Place(start, start + len(content[start:end].rstrip()))


def _markdown_elements(tokens: Iterable[Token], lines: tuple[int, int]) -> Iterator[tuple[str, tuple[int, int]]]:
    """List the elements Markdown renders to, in the page's order, each with the lines it came from.

    Yields:
        Each element's tag, and its first line and the one past its last: its own, or those of what holds it.
    """
    within = [lines]
    for token in tokens:
        here = (token.map[0], token.map[1]) if token.map else within[-1]
        if token.type in {"fence", "code_block"}:
            yield "pre", here
        # A soft break has a `br` for a parser told to write one: this one writes a line feed.
        if token.tag and token.nesting >= 0 and not token.hidden and token.type != "softbreak":
            yield token.tag, here
        if token.nesting > 0:
            within.append(here)
        elif token.nesting < 0:
            within.pop()
        if token.type == "inline":
            yield from _markdown_elements(token.children or (), here)


def _once(content: str, words: str, within: Place) -> Place | None:
    """Find words that are in a stretch of the source as they are, and once.

    Returns:
        Their place, or None.
    """
    at = content.find(words, within.start, within.end)
    if at == -1 or content.find(words, at + 1, within.end) != -1:
        return None
    return Place(at, at + len(words))


def _proven(content: str, page: Page, asked: Iterable[_Words], budget: Budget) -> AbstractSet[_Words]:
    """Try each words' place: marked there, near both their ends, they have to show the marks where they are shown.

    Returns:
        Those whose place is theirs.
    """
    # No page can hold it, so none can show it where it was not put.
    mark = f"q{token_hex(8)}"
    tries: list[_Rewrite] = []
    for n, words in enumerate(sorted(asked, key=lambda w: (w.place.start, w.span))):
        # The marks go inside the words, whose ends stay what a mark of Markdown's beside them needs.
        written = content[words.place.start : words.place.end]
        own = f"{mark}{n}q"
        marked = f"{written[0]}{own}{written[1:-1]}{own}{written[-1]}" if len(written) > 1 else f"{written}{own}"
        tries.append(_Rewrite(n, words, marked, marked))
    return {t.words for t in _holding(lambda made: _shows(content, page, made, budget), (), tries, budget)}


def _markdown_changes(
    content: str,
    page: Page,
    edits: Iterable[tuple[int, _Words, str]],
    budget: Budget,
) -> tuple[list[Change], list[int]]:
    """Write each op's words as Markdown: as typed where that reads as typed, or escaped where that does.

    Which it is depends on where they go, so each is tried the likelier way first, by how it reads in a sentence.

    Returns:
        The changes, and the ops they make.
    """

    def holds(rewrites: Sequence[_Rewrite]) -> bool:
        if len(unified(content, _changes(rewrites), "page.md")) > MOST_DIFF:
            return False
        return _shows(content, page, rewrites, budget)

    first: list[_Rewrite] = []
    second: list[_Rewrite] = []
    for n, words, after in edits:
        typed = _Rewrite(n, words, after, after)
        escaped = _Rewrite(n, words, _MARKDOWN_MARKS.sub(r"\\\1", after), after)
        plain = visible_text("text/markdown", f"x {after} x") == collapse(f"x {after} x")
        first.append(typed if plain else escaped)
        if typed != escaped:
            second.append(escaped if plain else typed)
    made = _holding(holds, (), first, budget)
    done = {r.n for r in made}
    made = _holding(holds, made, [r for r in second if r.n not in done], budget)
    return _changes(made), sorted(r.n for r in made)


def _changes(rewrites: Iterable[_Rewrite]) -> list[Change]:
    return [Change(r.words.place, r.source) for r in rewrites]


def _holding(
    holds: Callable[[Sequence[_Rewrite]], bool],
    kept: Sequence[_Rewrite],
    tried: Sequence[_Rewrite],
    budget: Budget,
) -> Sequence[_Rewrite]:
    """Add to `kept` those of `tried` that hold together with it, all in one try where they do, else by halves.

    Returns:
        Those kept, which hold.
    """
    if not tried or budget.spent():
        return kept
    every = (*kept, *tried)
    if holds(every):
        return every
    if len(tried) == 1:
        return kept
    half = len(tried) // 2
    return _holding(holds, _holding(holds, kept, tried[:half], budget), tried[half:], budget)


def _shows(content: str, page: Page, rewrites: Sequence[_Rewrite], budget: Budget) -> bool:
    """Write words of a Markdown version anew.

    Returns:
        Whether it then shows what `page`, its page before, did, in the same elements, with those words anew and
        nothing else changed; not where the budget runs out as it is read.
    """
    by_place = sorted(rewrites, key=lambda r: r.words.place.start)
    by_span = sorted(rewrites, key=lambda r: r.words.span)
    if any(a.words.place.end > b.words.place.start for a, b in pairwise(by_place)) or any(
        a.words.span[1] > b.words.span[0] for a, b in pairwise(by_span)
    ):
        return False
    try:
        new = Page(markdown_html(made(content, _changes(rewrites))), budget)
    except TooMuchError:
        return False
    expected: list[str] = []
    at = 0
    for rewrite in by_span:
        start, end = rewrite.words.span
        expected += [page.raw[at:start], rewrite.shown]
        at = end
    expected.append(page.raw[at:])
    return new.text == collapse("".join(expected)) and [e.tag for e in new.elements] == [e.tag for e in page.elements]


def _line_column(content: str, at: int) -> tuple[int, int]:
    return content.count("\n", 0, at) + 1, at - (content.rfind("\n", 0, at) + 1) + 1
