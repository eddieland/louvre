"""Where a person's direct edits apply in the source their agent wrote, and the diff that makes the text ones.

A page a person edits is the browser's; its agent has the source, HTML or Markdown. An op names its element by words
first (louvre.core.edits), so `found` looks the element up in the source, and gives its place there, or none. A place is
a claim an agent acts on, so one is given only without doubt: the page's scripts may have added, moved, or changed
elements since it loaded, and two cells may hold the same words. Past doubt, the op stands as the person made it, and
the agent finds the element from its words, as it would from a comment's.

An element is the one the op's index names among its tag's, when its opening words agree; else the one with its id;
else the only one its words name. A `text` op's words are then found inside it, told apart by the text either side.
Where they are one run of the source, with no tag among them, the diff puts what the person wrote in their place,
escaped so it reads as they typed it. What the source then shows is read again before a change is let in, so the diff
makes the edit and nothing else. The rest of a patch is for the agent to do by hand, from the places.
"""

import html
import re
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Final

from canopy_artifacts.contract.text import collapse, markdown_html, visible_text
from markdown_it import MarkdownIt
from markdown_it.token import Token

from louvre.core.edits import Op, ReorderOp, Target, TextOp
from louvre.core.page_source import Page
from louvre.core.source_diff import Change, Place, apart, made, unified

#: The most characters a diff holds. A change that would take it past them, as one on a page written on one long line
#: does, is left for the agent to make from its place, rather than fill its context with the line twice.
MOST_DIFF: Final = 12_000
#: The most characters of the source a place quotes: the rest is at its lines.
MOST_QUOTED: Final = 400
#: The most characters of a Markdown block a change is tried in: a try renders all of it.
_MOST_TRIED: Final = 20_000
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


def found(content_type: str, content: str, ops: Sequence[Op]) -> Found:
    """Find where each of a patch's ops applies in a version's content, and write the diff that makes its text ops.

    Returns:
        The places, and the diff.
    """
    return _in_markdown(content, ops) if content_type == "text/markdown" else _in_html(content, ops)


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


def _in_html(content: str, ops: Sequence[Op]) -> Found:
    page = Page(content)
    places: list[Place | None] = []
    changes: list[Change] = []
    applied: list[int] = []
    for n, op in enumerate(ops):
        element = page.find(op.target)
        place = None if element is None else element.place
        if element is not None and isinstance(op, TextOp):
            span = page.words(element, op.quote)
            run = None if span is None else page.run(*span)
            if span is not None and run is not None:
                place = run.place(*span)
                change = Change(place, _html_words(op.after))
                if _one_line(op.after) and apart(place, changes) and run.takes(content, [*changes, change]):
                    changes, took = _fitting(content, changes, change, "page.html")
                    if took:
                        applied.append(n)
        places.append(place)

    def find(target: Target) -> Place | None:
        element = page.find(target)
        return None if element is None else element.place

    return Found(places, _befores(ops, find), unified(content, changes, "page.html"), applied)


def _in_markdown(content: str, ops: Sequence[Op]) -> Found:
    """Find a patch's ops in Markdown: each element of the page it renders to is on the lines its token came from.

    Returns:
        The places, each an element's lines whole, and the diff.
    """
    page = Page(markdown_html(content))
    tokens = _MARKDOWN.parse(content)
    elements = list(_markdown_elements(tokens, (0, 0)))
    starts = [0, *(m.end() for m in _MARKDOWN_LINE.finditer(content))]
    if [tag for tag, _ in elements] != [e.tag for e in page.elements]:
        return Found([None] * len(ops), [None] * len(ops), "", [])
    on = {id(e): place for e, (_, place) in zip(page.elements, elements, strict=True)}

    def find(target: Target) -> Place | None:
        element = page.find(target)
        return None if element is None else _lines(content, starts, *on[id(element)])

    blocks = [_lines(content, starts, *t.map) for t in tokens if t.level == 0 and t.map]
    places = [find(op.target) for op in ops]
    wanted: list[_Wanted] = []
    for n, op in enumerate(ops):
        place = places[n]
        element = page.find(op.target)
        if place is None or element is None or not isinstance(op, TextOp):
            continue
        span = page.words(element, op.quote)
        at = _once(content, op.quote.exact, place)
        block = next((b for b in blocks if at is not None and b.start <= at.start and at.end <= b.end), None)
        if span is None or at is None or block is None:
            continue
        places[n] = at
        if _one_line(op.after):
            wanted.append(_Wanted(n, at, block, span, collapse(op.after)))
    for escape in (False, True):
        changes, applied = _markdown_changes(content, wanted, always_escape=escape)
        # Each was tried in its own block: the whole says a link's definition elsewhere, say, changed none of it.
        if _shows(content, changes, page, [w for w in wanted if w.n in applied]):
            return Found(places, _befores(ops, find), unified(content, changes, "page.md"), applied)
    return Found(places, _befores(ops, find), "", [])


def _befores(ops: Iterable[Op], find: Callable[[Target], Place | None]) -> list[Place | None]:
    """Find the sibling each reorder op moved its element before.

    Returns:
        A place to each op, None for one that names none.
    """
    return [find(op.before) if isinstance(op, ReorderOp) and op.before is not None else None for op in ops]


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


def _fitting(content: str, changes: list[Change], change: Change, name: str) -> tuple[list[Change], bool]:
    """Add a change, unless the diff would then be too long.

    Returns:
        The changes, and whether it was added.
    """
    more = [*changes, change]
    return (more, True) if len(unified(content, more, name)) <= MOST_DIFF else (changes, False)


@dataclass(frozen=True)
class _Wanted:
    """A text op to put in Markdown's diff."""

    n: int
    #: Its words in the source.
    place: Place
    #: The top-level block they are in.
    block: Place
    #: Its words in the page's raw text.
    span: tuple[int, int]
    after: str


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


def _markdown_changes(
    content: str,
    wanted: Iterable[_Wanted],
    *,
    always_escape: bool,
) -> tuple[list[Change], list[int]]:
    """Write each op's words as Markdown: as typed where that reads as typed, else escaped where that does.

    Returns:
        The changes, and the ops they make.
    """
    changes: list[Change] = []
    applied: list[int] = []
    for op in wanted:
        escaped = _MARKDOWN_MARKS.sub(r"\\\1", op.after)
        for text in (escaped,) if always_escape else (op.after, escaped):
            change = Change(op.place, text)
            if apart(op.place, changes) and _reads(content, change, op.block, op.after):
                changes, took = _fitting(content, changes, change, "page.md")
                if took:
                    applied.append(op.n)
                break
    return changes, applied


def _reads(content: str, change: Change, block: Place, after: str) -> bool:
    """Try a change in the Markdown block it is in.

    Returns:
        Whether the block then shows what the person typed in place of its words, in the same elements as before.
    """
    source = content[block.start : block.end]
    if len(source) > _MOST_TRIED:
        return False
    old, new = Page(markdown_html(source)), Page(markdown_html(made(content, [change], block)))
    if [e.tag for e in old.elements] != [e.tag for e in new.elements]:
        return False
    words = content[change.place.start : change.place.end]
    return any(
        new.text == collapse(old.text[:at] + after + old.text[at + len(words) :])
        for at in (m.start() for m in re.finditer(re.escape(words), old.text))
    )


def _shows(content: str, changes: Collection[Change], page: Page, ops: Iterable[_Wanted]) -> bool:
    """Make the changes to a whole Markdown version.

    Returns:
        Whether it then shows what `page`, its page before, did, with the ops made and nothing else changed.
    """
    if not changes:
        return True
    expected = page.raw
    for op in sorted(ops, key=lambda w: w.span, reverse=True):
        expected = expected[: op.span[0]] + op.after + expected[op.span[1] :]
    return visible_text("text/markdown", made(content, changes)) == collapse(expected)


def _line_column(content: str, at: int) -> tuple[int, int]:
    return content.count("\n", 0, at) + 1, at - (content.rfind("\n", 0, at) + 1) + 1
