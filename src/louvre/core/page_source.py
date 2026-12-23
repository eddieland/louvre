"""An HTML page's source, read for its elements and its words, each with where in the source it is.

The contract reads a version's text from its markup (`visible_text`), and anchors quote that text. What it does not say
is where in the source a passage was, which an agent changing its page needs. `Page` reads the same text, and keeps the
place of each element and of each run of text between tags, so that words quoted from the page, or an element named by
its words, lead back to the source (louvre.core.edit_sources).

Its elements are those a browser makes of the markup, near enough: an end tag HTML lets a page leave out is supplied,
and what a browser makes of a page with its tags crossed, or adds to one, as a `tbody`, is not worked out. So neither an
element's index nor its words are enough to find it, nor a passage's words: the text either side has to agree too, and
a difference finds nothing rather than the wrong thing. An `id` that no other element has is enough for an element.

A page is anyone's, and may be made to be slow to read. One nested past `MOST_OPEN` is not read, and reading and finding
take only what time a `Budget` allows.
"""

import html
import re
import time
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from functools import cached_property, lru_cache
from html.parser import HTMLParser
from typing import Final, Literal, override

from canopy_artifacts.contract.text import Anchor, collapse, visible_text

from louvre.core.edits import MAX_LABEL, MAX_OPENING, Quote, Target
from louvre.core.source_diff import Change, Place, line_starts

#: The most elements open at once in a page that is read. A browser nests no deeper.
MOST_OPEN: Final = 512
#: The most seconds of work one answer puts into finding places. Most pages near the content limit read in half of it.
MOST_SECONDS: Final = 3.0
#: How many tags and texts are read between looks at the budget.
_BETWEEN_LOOKS: Final = 256
#: How many of an element's first characters `Page` looks it up by: fewer than any words cut short have.
_LOOKED_UP: Final = 16
#: The most times a passage's words may be in an element, and still be told apart.
_MOST_ALIKE: Final = 10_000
#: The most characters of a run of text a change is tried in: a try reads all of it.
_MOST_TRIED: Final = 20_000
#: Elements that hold nothing, so never stay open.
_VOID: Final = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    },
)
#: Elements of other languages than HTML, where a tag that closes itself does.
_FOREIGN: Final = frozenset({"svg", "math"})
#: Elements whose text is not read for tags or character references, or is a control's: no change is put in them.
_RAW: Final = frozenset({"iframe", "noembed", "noframes", "plaintext", "textarea", "xmp"})
#: Elements whose start ends an open paragraph, whose own end tag HTML lets a page leave out.
_ENDS_P: Final = frozenset(
    {
        "address",
        "article",
        "aside",
        "blockquote",
        "center",
        "dd",
        "details",
        "dialog",
        "dir",
        "div",
        "dl",
        "dt",
        "fieldset",
        "figcaption",
        "figure",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hgroup",
        "hr",
        "li",
        "main",
        "menu",
        "nav",
        "ol",
        "p",
        "pre",
        "search",
        "section",
        "summary",
        "table",
        "ul",
    },
)
#: Where an open paragraph outside does not end: a cell or a control holds blocks of its own.
_P_WITHIN: Final = frozenset({"td", "th", "caption", "button", "object", "foreignobject"})
_LIST: Final = frozenset({"ul", "ol", "menu"})
_CELLS: Final = frozenset({"td", "th"})
_ROWS: Final = _CELLS | {"tr"}
_SECTIONS: Final = _ROWS | {"thead", "tbody", "tfoot", "caption", "colgroup"}
_TABLE: Final = frozenset({"table"})
#: Each element whose start ends others left open, by HTML's optional end tags: which it ends, and within what.
_IMPLIED: Final[Mapping[str, tuple[frozenset[str], frozenset[str]]]] = {
    "li": (frozenset({"li"}), _LIST),
    "dt": (frozenset({"dt", "dd"}), frozenset({"dl"})),
    "dd": (frozenset({"dt", "dd"}), frozenset({"dl"})),
    "td": (_CELLS, _TABLE),
    "th": (_CELLS, _TABLE),
    "tr": (_ROWS, _TABLE),
    "thead": (_SECTIONS, _TABLE),
    "tbody": (_SECTIONS, _TABLE),
    "tfoot": (_SECTIONS, _TABLE),
    "option": (frozenset({"option"}), frozenset({"select", "datalist"})),
    "optgroup": (frozenset({"option", "optgroup"}), frozenset({"select"})),
    "body": (frozenset({"head"}), frozenset()),
}
#: A character reference, as `html.unescape` reads one.
_REFERENCE: Final = re.compile(r"&(?:#[0-9]+;?|#[xX][0-9a-fA-F]+;?|[^\t\n\f <&#;]{1,32};?)")
_WORD: Final = re.compile(r"\S+")


class TooMuchError(Exception):
    """A page is nested too deep, or takes too long, to be read for its places."""


class Budget:
    """The work one answer may put into finding places, in seconds of its own thread's processor time.

    It is looked at between steps, so what is under way when it runs out is finished.
    """

    def __init__(self, seconds: float = MOST_SECONDS, clock: Callable[[], float] = time.thread_time) -> None:
        """Allow `seconds` from now, as `clock` tells them."""
        self._clock = clock
        self._until = clock() + seconds

    def spent(self) -> bool:
        """Look whether it has run out.

        Returns:
            Whether it has.
        """
        return self._clock() >= self._until


@dataclass
class Element:
    """An element of a page's source."""

    tag: str
    id: str
    #: Its alt, aria-label, and title, those it has.
    labels: Sequence[str]
    #: Where its start tag starts in the source, and where it ends: past its end tag, or before what ended it.
    start: int
    end: int
    #: The span of its words in the page's raw text (`Page`).
    raw: int
    raw_end: int

    @property
    def place(self) -> Place:
        """Where it is in the source, its tags with it."""
        return Place(self.start, self.end)


@dataclass(frozen=True)
class _Piece:
    """A stretch of a page's raw text that one stretch of the source shows."""

    raw: int
    #: Its characters of the raw text.
    length: int
    at: int
    #: Its characters of the source: a character reference's differ from what it shows.
    source: int

    @property
    def literal(self) -> bool:
        """Whether each of its characters is one of the source's, so it can be parted."""
        return self.length == self.source


@dataclass(frozen=True)
class Run:
    """A page's text between two tags, as its source writes it."""

    raw: int
    raw_end: int
    at: int
    end: int
    pieces: Sequence[_Piece]

    def place(self, start: int, end: int) -> Place:
        """Find a span of the raw text in the source; one that parts a character reference takes it whole.

        Returns:
            Its place.
        """
        first = self._piece(start)
        last = self._piece(end - 1)
        return Place(
            first.at + (start - first.raw if first.literal else 0),
            last.at + (end - last.raw if last.literal else last.source),
        )

    def whole(self, start: int, end: int) -> bool:
        """Look for a character reference that a span of the raw text parts.

        Returns:
            Whether there is none.
        """
        first = self._piece(start)
        last = self._piece(end - 1)
        return (first.literal or start == first.raw) and (last.literal or end == last.raw + last.length)

    def takes(self, content: str, changes: Iterable[Change]) -> bool:
        """Read the run again with those of `changes` in it made.

        Changed words can join what is beside them into a tag or a character reference: `<` and `b`, `&` and `lt;`.

        Returns:
            Whether it then shows them, and all else it showed.
        """
        if self.end - self.at > _MOST_TRIED:
            return False
        own = sorted((c for c in changes if self.at <= c.place.start < self.end), key=lambda c: c.place.start)
        source: list[str] = []
        shown: list[str] = []
        at = self.at
        for change in own:
            source += [content[at : change.place.start], change.text]
            shown += [html.unescape(content[at : change.place.start]), html.unescape(change.text)]
            at = change.place.end
        source.append(content[at : self.end])
        shown.append(html.unescape(content[at : self.end]))
        try:
            page = Page("".join(source))
        except ValueError:
            # Python reads no character reference of thousands of digits, which words put in can make of two short ones.
            return False
        return not page.elements and page.raw == "".join(shown)

    def _piece(self, raw: int) -> _Piece:
        return self.pieces[bisect_right(self.pieces, raw, key=lambda p: p.raw) - 1]


class Page:
    """An HTML page's source, read for its elements and its text, each with its place.

    Its text is the contract's (`visible_text`), the words anchors and ops quote. `raw` is that text before each run of
    whitespace is one space, as the page's own text nodes hold it; every span here is of `raw` but where it says `text`.
    """

    def __init__(self, content: str, budget: Budget | None = None) -> None:
        """Read `content`, within `budget`.

        Raises:
            TooMuchError: It is nested past `MOST_OPEN`, or the budget ran out.
        """
        reader = _Reader(content, budget)
        reader.read()
        self.elements = reader.elements
        self.raw = "".join(reader.parts)
        self._runs = reader.runs
        self._scripted = any(e.tag == "script" for e in self.elements)
        self._by_tag: dict[str, list[Element]] = {}
        for element in self.elements:
            self._by_tag.setdefault(element.tag, []).append(element)
        # Each word's start in the raw text, and in the text, where one space parts it from the last.
        self._words: list[int] = []
        self._starts: list[int] = []
        words: list[str] = []
        at = 0
        for word in _WORD.finditer(self.raw):
            self._words.append(word.start())
            self._starts.append(at)
            words.append(word.group())
            at += len(word.group()) + 1
        self.text = " ".join(words)

    def find(self, target: Target) -> Element | None:
        """Find the element an op names.

        Returns:
            It, or None where that is in doubt.
        """
        named = self._by_tag.get(target.tag, [])
        by_index = named[target.index] if target.index < len(named) else None
        there = by_index is not None and by_index.id == target.id and self._is(by_index, target)
        # A script moves an index from the source's, so with one the element there has to be the only one like it.
        if there and not self._scripted:
            return by_index
        only = self._only(target)
        if there and only is not None:
            return only
        if target.id:
            of_id = self._by_id.get(target.id, [])
            if len(of_id) == 1 and of_id[0].tag == target.tag:
                return of_id[0]
        return only

    def words(self, element: Element, quote: Quote) -> tuple[int, int] | None:
        """Find the words a text op replaced, in its element.

        Returns:
            Their span of the raw text, or None where they are not there with the text either side that the op quotes,
            though the source has them once: a script may have written the ones meant. None too where two copies do.
        """
        anchor = Anchor.of(quote.exact, quote.prefix, quote.suffix)
        start, end = self._text_span(element)
        beside: list[int] = []
        at = self.text.find(anchor.exact, start, end) if anchor.exact else -1
        seen = 0
        while at != -1:
            seen += 1
            if seen > _MOST_ALIKE:
                return None
            if self._sides(at, at + len(anchor.exact), anchor):
                beside.append(at)
            at = self.text.find(anchor.exact, at + 1, end)
        return self.raw_span(beside[0], beside[0] + len(anchor.exact)) if len(beside) == 1 else None

    def raw_span(self, start: int, end: int) -> tuple[int, int]:
        """Find a span of the text, which starts and ends in words, in the raw text.

        Returns:
            Its span there.
        """
        return self._raw_at(start), self._raw_at(end - 1) + 1

    def run(self, start: int, end: int) -> Run | None:
        """Find the run of the source a span of the raw text is in.

        Returns:
            It, or None for a span that crosses a tag, parts a character reference, or is where no change is put.
        """
        k = bisect_right(self._runs, start, key=lambda r: r.raw) - 1
        if k < 0 or not (self._runs[k].raw <= start and end <= self._runs[k].raw_end):
            return None
        return self._runs[k] if self._runs[k].pieces and self._runs[k].whole(start, end) else None

    def _is(self, element: Element, target: Target) -> bool:
        """Hold an element of the target's tag to its opening words, and the text either side of them.

        Words on one side are not enough, though they are the source's only ones: a script may have written a copy of
        the element beside it, and the copy be the one meant.

        Returns:
            Whether they agree.
        """
        if not self._agrees(element, target):
            return False
        if target.quote is None:
            return True
        start, _ = self._text_span(element)
        anchor = Anchor.of(target.quote.exact, target.quote.prefix, target.quote.suffix)
        return self._sides(start, start + len(anchor.exact), anchor)

    def _only(self, target: Target) -> Element | None:
        """Look for the one element a target's words name.

        Returns:
            It, or None where there is none, or more than one.
        """
        only: Element | None = None
        words = "" if target.quote is None else collapse(target.quote.exact)
        for element in self._by_words.get((target.tag, _first(words)), []):
            if self._is(element, target):
                if only is not None:
                    return None
                only = element
        return only

    @cached_property
    def _by_words(self) -> Mapping[tuple[str, str], Sequence[Element]]:
        """Each tag's elements, by the first word each opens with, cut at `_LOOKED_UP`."""
        by_words: dict[tuple[str, str], list[Element]] = {}
        for element in self.elements:
            start, end = self._text_span(element)
            words = self.text[start : min(end, start + _LOOKED_UP)]
            by_words.setdefault((element.tag, _first(words)), []).append(element)
        return by_words

    @cached_property
    def _by_id(self) -> Mapping[str, Sequence[Element]]:
        by_id: dict[str, list[Element]] = {}
        for element in self.elements:
            by_id.setdefault(element.id, []).append(element)
        return by_id

    def _agrees(self, element: Element, target: Target) -> bool:
        """Hold an element of the target's tag to its words, or for one with none, to its label.

        Returns:
            Whether it opens with them, or has it.
        """
        start, end = self._text_span(element)
        if target.quote is None:
            label = target.label
            return (
                label is not None
                and start >= end
                and any(v.strip()[:MAX_LABEL].strip() == label for v in element.labels)
            )
        words = collapse(target.quote.exact)
        past = start + len(words)
        if not words or past > end or not self.text.startswith(words, start):
            return False
        # Opening words cut short may end in a word; a cell's `1` is not the `100` of another.
        return past == end or self.text[past] == " " or len(words) >= MAX_OPENING // 2

    def _sides(self, start: int, end: int, anchor: Anchor) -> bool:
        before = self.text[max(0, start - len(anchor.prefix) - 1) : start].rstrip()
        after = self.text[end : end + len(anchor.suffix) + 1].lstrip()
        return (before.endswith(anchor.prefix) if anchor.prefix else start == 0) and (
            after.startswith(anchor.suffix) if anchor.suffix else end >= len(self.text)
        )

    def _text_span(self, element: Element) -> tuple[int, int]:
        """Find an element's words in the text.

        Returns:
            Their span there, empty for one with none.
        """
        first = bisect_right(self._words, element.raw) - 1
        if first < 0 or self._word_end(first) <= element.raw:
            first += 1
        last = bisect_right(self._words, element.raw_end - 1) - 1
        if first > last:
            return 0, 0
        start = self._starts[first] + max(0, element.raw - self._words[first])
        end = self._starts[last] + min(self._word_end(last), element.raw_end) - self._words[last]
        return start, end

    def _word_end(self, word: int) -> int:
        following = self._starts[word + 1] - 1 if word + 1 < len(self._starts) else len(self.text)
        return self._words[word] + following - self._starts[word]

    def _raw_at(self, at: int) -> int:
        word = bisect_right(self._starts, at) - 1
        return self._words[word] + at - self._starts[word]


def _first(words: str) -> str:
    return words[:_LOOKED_UP].split(" ", 1)[0]


@dataclass(frozen=True)
class _Tag:
    """A start tag, or an end tag, as the parser met it."""

    name: str
    attrs: Sequence[tuple[str, str | None]] = ()
    ends: bool = False
    closed: bool = False


class _Reader(HTMLParser):
    """Reads a page's elements and its text, as the contract's reader does, and keeps where in the source each is.

    The stdlib's parser says where each tag, comment, and text starts, and nothing of where it ends: that is where the
    next one starts. So it is read whole first, and gone through after.
    """

    def __init__(self, content: str, budget: Budget | None) -> None:
        """Read `content`, on `read`, within `budget`."""
        super().__init__(convert_charrefs=True)
        self.elements: list[Element] = []
        #: The page's text, in the pieces its text and its tags add.
        self.parts: list[str] = []
        self.runs: list[Run] = []
        self._content = content
        self._budget = budget
        self._steps = 0
        self._lines = line_starts(content)
        #: What was met, and where: a tag, the pieces of text the parser read, or None for what shows nothing, as a
        #: comment. A bare `<` parts a run of text in the parser's eyes, and not in a reader's.
        self._met: list[tuple[int, _Tag | list[str] | None]] = []
        self._raw = 0
        self._open: list[Element] = []
        #: How many of each tag are open, so that an end with nothing to end costs no look through them.
        self._tags: Counter[str] = Counter()
        self._hidden = 0
        self._trim = 0, 0

    def read(self) -> None:
        """Read the page: its elements, its text, and the runs of it.

        Raises:
            TooMuchError: It is nested past `MOST_OPEN`, or the budget ran out.
        """
        self.feed(self._content)
        self.close()
        starts = [*(at for at, _ in self._met), len(self._content)]
        for (at, met), end in zip(self._met, starts[1:], strict=True):
            self._step()
            if len(self._open) > MOST_OPEN:
                raise TooMuchError
            match met:
                case list():
                    if not self._hidden:
                        self._text("".join(met), at, end)
                case _Tag(ends=True):
                    self._end(met.name, at, end)
                case _Tag():
                    self._start(met, at, end)
                case None:
                    pass
        for element in self._open:
            self._close(element, len(self._content), implied=True)

    @override
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._meet(_Tag(tag, tuple(attrs)))

    @override
    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._meet(_Tag(tag, tuple(attrs), closed=True))

    @override
    def handle_endtag(self, tag: str) -> None:
        self._meet(_Tag(tag, ends=True))

    @override
    def handle_data(self, data: str) -> None:
        if self._met and isinstance(run := self._met[-1][1], list):
            self._step()
            run.append(data)
        else:
            self._meet([data])

    @override
    def handle_comment(self, data: str) -> None:
        self._meet(None)

    @override
    def handle_decl(self, decl: str) -> None:
        self._meet(None)

    @override
    def handle_pi(self, data: str) -> None:
        self._meet(None)

    @override
    def unknown_decl(self, data: str) -> None:
        self._meet(None)

    def _step(self) -> None:
        """Look at the budget every so many steps: tags and texts, as the parser meets them and as they are read.

        Raises:
            TooMuchError: It ran out.
        """
        if self._budget is not None and self._steps % _BETWEEN_LOOKS == 0 and self._budget.spent():
            raise TooMuchError
        self._steps += 1

    def _meet(self, met: _Tag | list[str] | None) -> None:
        self._step()
        line, column = self.getpos()
        self._met.append((self._lines[line - 1] + column, met))

    def _start(self, tag: _Tag, at: int, end: int) -> None:
        kind = _kind(tag.name)
        if self._hidden:
            if kind == "hidden" and not tag.closed:
                self._hidden += 1
            elif kind == "block":
                self._space()
            return
        self._imply(tag.name, at)
        if kind == "block":
            self._space()
        attrs = {name: value or "" for name, value in tag.attrs}
        labels = tuple(attrs[name] for name in ("alt", "aria-label", "title") if attrs.get(name, "").strip())
        element = Element(tag.name, attrs.get("id", ""), labels, at, end, self._raw, self._raw)
        self.elements.append(element)
        if tag.closed and (kind == "hidden" or self._any_open(_FOREIGN)):
            return
        if tag.name not in _VOID:
            self._open.append(element)
            self._tags[element.tag] += 1
            self._hidden = int(kind == "hidden")

    def _end(self, name: str, at: int, end: int) -> None:
        kind = _kind(name)
        if self._hidden:
            if kind == "hidden":
                self._hidden -= 1
            if self._hidden:
                if kind == "block":
                    self._space()
                return
        if self._tags[name]:
            opened = next(k for k in reversed(range(len(self._open))) if self._open[k].tag == name)
            within = self._open[opened + 1 :]
            if kind == "inline" and any(_kind(e.tag) == "block" for e in within):
                # A block outlives a phrase that ends inside it.
                self._close(self._open.pop(opened), end)
            else:
                for element in within:
                    self._close(element, at, implied=True)
                self._close(self._open[opened], end)
                del self._open[opened:]
        if kind == "block":
            self._space()

    def _imply(self, name: str, at: int) -> None:
        """End what the start of an element `name` ends, where the page left its end tag out."""
        ended, within = _IMPLIED.get(name, (frozenset[str](), frozenset[str]()))
        self._end_open(ended, within, at)
        if name in _ENDS_P:
            self._end_open(frozenset({"p"}), _P_WITHIN, at)

    def _end_open(self, ended: frozenset[str], within: frozenset[str], at: int) -> None:
        if not self._any_open(ended):
            return
        first = len(self._open)
        for k in reversed(range(len(self._open))):
            if self._open[k].tag in within:
                break
            if self._open[k].tag in ended:
                first = k
        for element in self._open[first:]:
            self._close(element, at, implied=True)
        del self._open[first:]

    def _any_open(self, tags: Iterable[str]) -> bool:
        return any(self._tags[tag] for tag in tags)

    def _close(self, element: Element, end: int, *, implied: bool = False) -> None:
        element.end = self._trimmed(end) if implied else end
        element.raw_end = self._raw
        self._tags[element.tag] -= 1

    def _trimmed(self, end: int) -> int:
        """Leave out the whitespace before `end`; all the elements that end there ask, so the last answer is kept.

        Returns:
            Where it starts.
        """
        if self._trim[0] != end:
            start = end
            while start and self._content[start - 1].isspace():
                start -= 1
            self._trim = end, start
        return self._trim[1]

    def _space(self) -> None:
        self.parts.append(" ")
        self._raw += 1

    def _text(self, shown: str, at: int, end: int) -> None:
        pieces: list[_Piece] = []
        if not (self._open and self._open[-1].tag in _RAW):
            source = self._content[at:end]
            # What the parser read is what the pieces show, or the run is not one a change is put in. Nor is one where
            # Python refuses a character reference, of thousands of digits.
            with suppress(ValueError):
                if html.unescape(source) == shown:
                    pieces = list(_pieces(source, self._raw, at))
        self.runs.append(Run(self._raw, self._raw + len(shown), at, end, tuple(pieces)))
        self.parts.append(shown)
        self._raw += len(shown)


def _pieces(source: str, raw: int, at: int) -> Iterator[_Piece]:
    """Part a run of text at its character references.

    Yields:
        Each stretch of it, from `raw` in the page's raw text, and from `at` in its source.
    """
    done = 0
    for reference in _REFERENCE.finditer(source):
        shown = html.unescape(reference.group())
        if shown == reference.group():
            continue
        if reference.start() > done:
            length = reference.start() - done
            yield _Piece(raw, length, at + done, length)
            raw += length
        if shown:
            yield _Piece(raw, len(shown), at + reference.start(), len(reference.group()))
        raw += len(shown)
        done = reference.end()
    if done < len(source):
        yield _Piece(raw, len(source) - done, at + done, len(source) - done)


@lru_cache(maxsize=256)
def _kind(tag: str) -> Literal["inline", "block", "hidden"]:
    """Say what the contract's text makes of a tag: it hides its contents, parts the words either side, or neither.

    Returns:
        Which.
    """
    match visible_text("text/html", f"a<{tag}>b"):
        case "a":
            return "hidden"
        case "ab":
            return "inline"
        case _:
            return "block"
