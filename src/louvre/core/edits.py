"""Direct edits: what a person changed on an open page, as ops their agent finds in its source (REQUIREMENTS U22).

A person edits the page itself: its words, an element's style, whether it shows, and where it is among its siblings.
Each change is an op, and what they send together is a patch (louvre.core.patches). An op is declarative, the whole of
one change to one element, and names its element by words first, as every anchor does (L2), never by pixels.

`ui/src/bridge/edits.ts` is the same union and the same bounds on the page's side: a change to one is a change to both.
A new kind of op is one more member of `Op`, one more case in `line`, and no migration. The page's own scripts can
report any op the bridge can (D008), so an op is held to its bounds here, and is words for the agent to read, never
markup or a style Louvre applies.
"""

import re
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Annotated, Final, Literal, Self, assert_never

from canopy_artifacts.contract.limits import MAX_BODY, MAX_CONTENT, MAX_EXACT
from canopy_artifacts.contract.text import collapse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

#: The most ops a patch holds.
MOST_OPS: Final = 50
#: The most characters of the note sent with a patch: half a comment, so the patch's comment always has room for ops.
MAX_NOTE: Final = MAX_BODY // 2
#: The most characters of a style's value.
MAX_VALUE: Final = 64
#: The most characters of an element's opening words that a target quotes.
MAX_OPENING: Final = 160
#: The most characters of an element's own label.
MAX_LABEL: Final = 200
#: The most classes a target names, and the most characters of one.
MAX_CLASSES: Final = 8
MAX_CLASS: Final = 64
#: The most characters of a tag's name.
MAX_TAG: Final = 32
#: The most characters of an id, and of the text either side of a passage.
MAX_ID: Final = 128
#: The most characters of a page's words that a line of a patch's comment quotes.
QUOTED: Final = 60
#: The most properties of a restyled element that a line names.
MOST_STYLED: Final = 5


class StyleProperty(StrEnum):
    """A CSS property a `style` op may set: what a person restyles by hand, and nothing that loads or runs."""

    COLOR = "color"
    BACKGROUND_COLOR = "background-color"
    FONT_SIZE = "font-size"
    FONT_WEIGHT = "font-weight"
    FONT_STYLE = "font-style"
    TEXT_ALIGN = "text-align"
    LINE_HEIGHT = "line-height"
    LETTER_SPACING = "letter-spacing"
    PADDING = "padding"
    MARGIN = "margin"
    BORDER_RADIUS = "border-radius"
    BORDER_COLOR = "border-color"
    BORDER_WIDTH = "border-width"
    OPACITY = "opacity"
    GAP = "gap"


def keepable(value: str) -> str:
    """Hold a string to what Postgres keeps: no NUL, and no half of a character that JavaScript writes as two.

    Returns:
        The string.

    Raises:
        ValueError: It has one.
    """
    if "\x00" in value:
        raise ValueError("a NUL is not text")
    if _HALF.search(value):
        raise ValueError("half a character is not text")
    return value


def _seen(value: str) -> str:
    return _UNSEEN.sub("", value)


def _trimmed(value: str) -> str:
    whole = value[1:] if _HALF.match(value) else value
    return whole[:-1] if _HALF.match(whole[-1:]) else whole


#: Characters that draw nothing, or turn others about, as `UNSEEN` of `ui/src/bridge/edits.ts`. The page's scripts could
#: write words in them, which its reader would then send unseen as their own. The joiners and the two selectors that
#: emoji and some scripts need are not among them.
_UNSEEN: Final = re.compile(
    r"[\x01-\x08\x0e-\x1f\x7f-\x9f\xad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b\u200e\u200f"
    r"\u202a-\u202e\u2060-\u206f\u3164\ufe00-\ufe0d\ufeff\uffa0\ufff0-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a"
    r"\U000e0000-\U000e0fff]",
)
#: Half of a character past the first 65,536, an emoji among them: a surrogate, which JavaScript's strings count by.
_HALF: Final = re.compile(r"[\ud800-\udfff]")
#: A string as an op carries one.
type Text = Annotated[StrictStr, AfterValidator(keepable)]
#: What a person put in, as they saw it.
type _Seen = Annotated[Text, AfterValidator(_seen)]
#: Text the bridge cut out of the page's, where a cut can leave half a character at an end: it is dropped, since the
#: person whose changes would be refused for it could do nothing about it.
type _Cut = Annotated[StrictStr, AfterValidator(_trimmed), AfterValidator(keepable)]
type _Side = Annotated[_Cut, Field(max_length=MAX_ID)]
type _Styles = Mapping[StyleProperty, Annotated[_Seen, Field(max_length=MAX_VALUE)]]


class _Given(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Opening(_Given):
    """An element's opening words, and the page's text either side of them."""

    exact: Annotated[_Cut, Field(min_length=1, max_length=MAX_OPENING)]
    prefix: _Side
    suffix: _Side


class Quote(_Given):
    """Words of the page as published, and its text either side of them."""

    exact: Annotated[Text, Field(min_length=1, max_length=MAX_EXACT)]
    prefix: _Side
    suffix: _Side


class Target(_Given):
    """The element an op is on, named so the page's agent finds it in its source."""

    #: Its tag's name, in lower case.
    tag: Annotated[Text, Field(max_length=MAX_TAG, pattern=r"^[a-z][a-z0-9-]*$")]
    #: Which of the page's elements of that tag it is, in document order as the page was loaded, from 0.
    index: Annotated[StrictInt, Field(ge=0, le=MAX_CONTENT)]
    #: Its id, or empty.
    id: Annotated[Text, Field(max_length=MAX_ID)]
    classes: Annotated[
        Sequence[Annotated[Text, Field(min_length=1, max_length=MAX_CLASS)]],
        Field(max_length=MAX_CLASSES),
    ]
    #: None when it has no words.
    quote: Opening | None
    #: For one with no words, its own label (its alt, aria-label, or title); else None.
    label: Annotated[_Cut, Field(max_length=MAX_LABEL)] | None

    @model_validator(mode="after")
    def _named_once(self) -> Self:
        if self.quote is not None and self.label is not None:
            raise ValueError("an element with words is named by them, not by a label the person was not shown")
        return self


class TextOp(_Given):
    """Words of an element replaced."""

    op: Literal["text"]
    target: Target
    #: The words replaced: the smallest run of whole words that changed.
    quote: Quote
    #: What they became; empty when they were deleted.
    after: Annotated[_Seen, Field(max_length=MAX_EXACT)]


class StyleOp(_Given):
    """An element restyled: every property set on it, and what the page computed for each before."""

    op: Literal["style"]
    target: Target
    set: Annotated[_Styles, Field(min_length=1)]
    was: _Styles

    @model_validator(mode="after")
    def _was_set(self) -> Self:
        if not self.was.keys() <= self.set.keys():
            raise ValueError("what a property was is said only of one that is set: the person was shown no other")
        return self


class HideOp(_Given):
    """An element hidden."""

    op: Literal["hide"]
    target: Target


class ReorderOp(_Given):
    """An element moved among its siblings."""

    op: Literal["reorder"]
    target: Target
    #: The sibling it now sits just before, or None when it is now the last.
    before: Target | None


#: One change a person made to a page.
type Op = Annotated[TextOp | StyleOp | HideOp | ReorderOp, Field(discriminator="op")]
#: What a person sends together.
type Ops = Annotated[Sequence[Op], Field(min_length=1, max_length=MOST_OPS)]


def in_words(note: str, ops: Sequence[Op]) -> str:
    """Say a patch as the comment that carries it: the note first, then a line for each op, as many as a comment holds.

    What a line quotes is the page's, whose scripts can say anything, so each is one line and quoted, however the words
    it quotes were broken: none can pass for a line of the person's own.

    Returns:
        The comment's body.
    """
    said = note.strip()
    head = f"{said}\n\n" if said else ""
    head += "Edited on the page:\n" if len(ops) == 1 else f"Edited on the page, {len(ops)} changes:\n"
    lines = [f"- {line(op)}" for op in ops]
    whole = head + "\n".join(lines)
    if len(whole) <= MAX_BODY:
        return whole
    # Room is kept for the line that says how many more there are.
    room = MAX_BODY - len(head) - len(_left(len(ops)))
    kept: list[str] = []
    for one in lines:
        room -= len(one) + 1
        if room < 0:
            break
        kept.append(one)
    return head + "\n".join([*kept, _left(len(ops) - len(kept))])


def line(op: Op) -> str:
    """Say an op in a line, as a person reads it in the comment that carries its patch.

    Returns:
        The line.
    """
    match op:
        case TextOp(quote=quote, after=after):
            put = f"to {_quoted(after)}" if after.strip() else "to nothing"
            return f"Changed {_quoted(quote.exact)} {put}"
        case StyleOp(target=target):
            changes = [_styled(op, name) for name in op.set]
            more = [f"and {len(changes) - MOST_STYLED} more"] if len(changes) > MOST_STYLED else []
            return f"Restyled {_named(target)}: {'; '.join([*changes[:MOST_STYLED], *more])}"
        case HideOp(target=target):
            return f"Hid {_named(target)}"
        case ReorderOp(target=target, before=before):
            return f"Moved {_named(target)} {'to the end' if before is None else f'before {_named(before)}'}"
        case _:
            assert_never(op)


def _left(n: int) -> str:
    return f"- and {n} more"


def _styled(op: StyleOp, name: StyleProperty) -> str:
    to = collapse(op.set[name]) or "none"
    was = collapse(op.was.get(name, ""))
    return f"{name.value} from {was} to {to}" if was else f"{name.value} to {to}"


def _named(target: Target) -> str:
    """Name an element in a line: its opening words or its label, and its tag; with neither, its tag, and id if any.

    Returns:
        The name.
    """
    words = target.label if target.quote is None else target.quote.exact
    if words and words.strip():
        return f"{_quoted(words)} ({target.tag})"
    return f"a {target.tag}" + (f" (#{collapse(target.id)})" if target.id.strip() else "")


def _quoted(words: str) -> str:
    one = collapse(words)
    return f'"{one if len(one) <= QUOTED else one[: QUOTED - 1].rstrip() + "…"}"'
