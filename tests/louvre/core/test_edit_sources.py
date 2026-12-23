"""A person's edits are found in the source they were made from, or not claimed, and the diff makes the text ones."""

import subprocess
import tempfile
import time
from collections.abc import Callable, Sequence
from contextlib import suppress
from html.parser import HTMLParser
from itertools import count, pairwise
from pathlib import Path
from typing import Final, Literal
from unittest import mock

import pytest
from canopy_artifacts.contract.limits import CONTEXT
from canopy_artifacts.contract.text import collapse, markdown_html, visible_text
from hypothesis import given, settings
from hypothesis import strategies as st

from louvre.core.edit_sources import MOST_DIFF, MOST_MARKDOWN, MOST_QUOTED, Found, found, place_json
from louvre.core.edits import HideOp, Op, Opening, Quote, ReorderOp, Target, TextOp
from louvre.core.page_source import MOST_OPEN, MOST_SECONDS, Budget, Page, TooMuchError

#: The two types a page is written in.
type PageType = Literal["text/html", "text/markdown"]
#: A report whose markup is wrapped, whose words are written with references, and whose cells hold the same words.
REPORT: Final = """<!doctype html>
<html><head><title>Checkout</title><style>p { color: red }</style></head><body>
<h1 id="top">Checkout</h1>
<!-- The finding. -->
<p class="lede">R&amp;D says the cache
  is <em>slow</em> under load, at 420&nbsp;ms.
<p>We should shard it.
<table><tr><td>us<td>0<tr><td>eu<td>0</table>
<ul><li>Measure<li>Shard<ul><li>By key</ul><li>Ship</ul>
<img src="p95.png" alt="p95 by day"><hr>
<div>We should shard it.</div>
</body></html>
"""


def passage(text: str, words: str, *, after: str = "", most: int = 4000) -> dict[str, str]:
    """Quote `words` of a page's text, the first past `after`, as the bridge does: with the text either side."""
    start = text.index(words, text.index(after) + len(after) if after else 0)
    end = start + len(words)
    return {
        "exact": words[:most],
        "prefix": collapse(text[max(0, start - CONTEXT) : start]),
        "suffix": collapse(text[end : end + CONTEXT]),
    }


def target(text: str, tag: str, index: int, words: str | None, *, after: str = "", **given: object) -> Target:
    """Name an element as the bridge does: its tag, which of them it is, and its opening words."""
    quote = None if words is None else Opening.model_validate(passage(text, words, after=after, most=160))
    fields = {"id": "", "classes": (), "label": None, **given}
    return Target.model_validate({"tag": tag, "index": index, "quote": quote, **fields})


def reworded(on: Target, text: str, words: str, to: str, *, after: str = "") -> TextOp:
    """Change `words` of an element, the first past `after`, to `to`."""
    return TextOp(op="text", target=on, quote=Quote.model_validate(passage(text, words, after=after)), after=to)


def patched(content: str, diff: str, name: str = "page.html") -> str:
    """Apply a diff with `git apply`, as an agent does."""
    if not diff:
        return content
    with tempfile.TemporaryDirectory() as directory:
        page = Path(directory) / name
        page.write_bytes(content.encode())
        subprocess.run(
            ["git", "apply", "-"],  # noqa: S607
            input=diff.encode(),
            cwd=directory,
            check=True,
            capture_output=True,
        )
        return page.read_bytes().decode()


def sources(content: str, at: Found) -> list[str | None]:
    """Read what each op's place holds."""
    return [None if p is None else content[p.start : p.end] for p in at.places]


TEXT: Final = visible_text("text/html", REPORT)


@pytest.mark.parametrize(
    ("on", "source"),
    [
        (target(TEXT, "h1", 0, "Checkout", id="top"), '<h1 id="top">Checkout</h1>'),
        # Its end tag left out, it ends where the next paragraph starts.
        (target(TEXT, "p", 1, "We should shard it."), "<p>We should shard it."),
        # Two cells hold the same word: the index says which.
        (target(TEXT, "td", 3, "0", after="eu"), "<td>0"),
        (target(TEXT, "li", 1, "Shard By key"), "<li>Shard<ul><li>By key</ul>"),
        # An index a script moved: the words name it, or its id does whatever its words now are.
        (target(TEXT, "em", 7, "slow"), "<em>slow</em>"),
        (target(TEXT, "h1", 3, "Measure", id="top"), '<h1 id="top">Checkout</h1>'),
        # No words of its own, but a label.
        (target(TEXT, "img", 0, None, label="p95 by day"), '<img src="p95.png" alt="p95 by day">'),
    ],
)
def test_an_element_is_found_by_its_index_and_words_then_its_id_then_its_words(on: Target, source: str) -> None:
    assert sources(REPORT, found("text/html", REPORT, [HideOp(op="hide", target=on)])) == [source]


@pytest.mark.parametrize(
    "on",
    [
        # Words the page no longer opens with, words it never had, and a tag it never had.
        target(TEXT, "p", 0, "We should shard it.", after="We should shard it."),
        Target.model_validate(
            {"tag": "p", "index": 1, "id": "", "classes": [], "quote": None, "label": None},
        ),
        target(TEXT, "section", 0, "Checkout"),
        target(TEXT, "hr", 0, None),
        target(TEXT, "h1", 0, None, id="elsewhere"),
    ],
)
def test_an_element_in_doubt_has_no_source(on: Target) -> None:
    assert found("text/html", REPORT, [HideOp(op="hide", target=on)]).places == [None]


def test_on_a_page_with_a_script_an_index_alone_never_picks_between_like_elements() -> None:
    # The script wrote a row first, so the page's second cell is the source's first.
    rows = "<table>" + "<tr><td>0</td></tr>" * 60 + "</table>"
    text = visible_text("text/html", rows)
    middle = target(text, "td", 30, "0", after="0 " * 30)

    still = found("text/html", rows, [HideOp(op="hide", target=middle)])
    scripted = found("text/html", rows + "<script>draw()</script>", [HideOp(op="hide", target=middle)])

    assert sources(rows, still) == ["<td>0</td>"]
    assert still.places[0] is not None
    assert still.places[0].start == rows.index("<td>") + 30 * len("<tr><td>0</td></tr>")
    assert scripted.places == [None]


def test_a_copy_a_script_wrote_beside_an_element_is_not_taken_for_it() -> None:
    # The copy is the first "Slow." and the source's the second, as only the words after each say.
    page = "<h1>Report</h1><p>Slow.</p><p>Shard it.</p><script>copy()</script>"
    copy = target("Report Slow. Slow. Shard it.", "p", 0, "Slow.")

    assert found("text/html", page, [HideOp(op="hide", target=copy)]).places == [None]


@pytest.mark.parametrize(
    ("page", "tag", "index", "words", "after"),
    [
        # A browser gives a table a body its source leaves out, so May's is the browser's second and the source's first.
        (
            "<table><tr><th>Region</table>May<table><tbody><tr><td>us<td>0</table>June<table><tbody><tr><td>us<td>0</table>",
            "tbody",
            1,
            "us 0",
            "May",
        ),
        # And opens again, in the next paragraph, a `b` that was left open.
        ("<p><b>Cost\n<p>us <b>0</b> requests, eu <b>0</b> requests", "b", 2, "0", "us"),
    ],
)
def test_an_index_a_browser_s_own_elements_moved_is_held_to_the_text_either_side(
    page: str,
    tag: str,
    index: int,
    words: str,
    after: str,
) -> None:
    text = visible_text("text/html", page)

    [place] = found("text/html", page, [HideOp(op="hide", target=target(text, tag, index, words, after=after))]).places

    assert place is not None
    assert place.start == page.index(f"<{tag}>", page.index(after))


def test_words_a_script_added_are_not_taken_for_the_source_s_only_ones() -> None:
    page = '<p id="s">Cache slow.</p><script>more()</script>'
    text = "Cache slow. Disk slow."
    on = target(text, "p", 0, text, id="s")

    at = found("text/html", page, [reworded(on, text, "slow.", "fast.", after="Disk")])

    assert (at.applied, at.diff, sources(page, at)) == ([], "", ['<p id="s">Cache slow.</p>'])


def test_the_diff_makes_the_text_ops_whose_words_no_tag_crosses() -> None:
    lede = target(TEXT, "p", 0, "R&D says the cache is slow under load, at 420 ms.")
    ops: list[Op] = [
        reworded(lede, TEXT, "the cache", "every <cache>"),
        reworded(lede, TEXT, "is slow", "is fast"),
        reworded(lede, TEXT, "420 ms.", "410\xa0ms & falling."),
        reworded(lede, TEXT, "R&D says", ""),
        # Typed over two lines: how the page breaks a line is its author's to say.
        reworded(lede, TEXT, "under load", "under\nload"),
        # The words the first op took already.
        reworded(lede, TEXT, "cache", "store"),
    ]

    at = found("text/html", REPORT, ops)

    assert at.applied == [0, 2, 3]
    assert patched(REPORT, at.diff) == REPORT.replace("R&amp;D says the cache", " every &lt;cache&gt;").replace(
        "420&nbsp;ms.",
        "410&nbsp;ms &amp; falling.",
    )
    whole = '<p class="lede">R&amp;D says the cache\n  is <em>slow</em> under load, at 420&nbsp;ms.'
    assert sources(REPORT, at) == ["the cache", whole, "420&nbsp;ms.", "R&amp;D says", "under load", "cache"]


def test_words_twice_in_an_element_are_told_apart_by_the_text_either_side_or_left() -> None:
    page = "<p>one fee, then one fee, and a fee</p><p>" + "again " * 40 + "</p>"
    text = visible_text("text/html", page)
    first = target(text, "p", 0, "one fee, then one fee, and a fee")
    second = target(text, "p", 1, text[text.index("again") :][:155])
    ambiguous = TextOp.model_validate(
        {
            "op": "text",
            "target": second,
            "quote": {"exact": "again", "prefix": "again again again again again", "suffix": "again again again again"},
            "after": "once",
        },
    )

    at = found("text/html", page, [reworded(first, text, "fee", "charge", after="then one"), ambiguous])

    assert at.applied == [0]
    assert patched(page, at.diff) == page.replace("then one fee", "then one charge")
    assert at.places[1] is not None
    assert page[at.places[1].start :].startswith("<p>again")


def test_a_change_that_would_join_a_tag_or_a_reference_is_left_for_the_agent() -> None:
    page = "<p>x &5 and a <6</p>"
    text = visible_text("text/html", page)
    assert text == "x &5 and a <6"
    on = target(text, "p", 0, text)

    at = found("text/html", page, [reworded(on, text, "5", "lt;"), reworded(on, text, "6", "b")])

    assert (at.applied, at.diff) == ([], "")


@pytest.mark.parametrize("raw", ["iframe", "noembed", "noframes", "xmp"])
def test_a_reference_python_refuses_is_no_reason_to_refuse_the_page(raw: str) -> None:
    """Python reads no number of over 4,300 digits, and the contract's parser no reference in these elements."""
    page = f"<p>Slow.</p><{raw}>&#{'1' * 5_000};</{raw}>"
    text = visible_text("text/html", page)

    at = found("text/html", page, [reworded(target(text, "p", 0, "Slow."), text, "Slow.", "Fast.")])

    assert (at.applied, sources(page, at)) == ([0], ["Slow."])


def test_a_change_that_would_make_a_reference_python_refuses_is_left_for_the_agent() -> None:
    page = f"<p>&#a{'1' * 4_299}</p>"
    text = visible_text("text/html", page)

    at = found("text/html", page, [reworded(target(text, "p", 0, text[:120]), text, "a", "11")])

    assert (at.applied, at.diff, sources(page, at)) == ([], "", ["a"])


def test_a_diff_too_long_to_read_is_not_written_and_its_op_is_left_with_its_place() -> None:
    page = f"<p>{'word ' * MOST_DIFF}</p><p>Shard it.</p>\n"
    text = visible_text("text/html", page)

    at = found("text/html", page, [reworded(target(text, "p", 1, "Shard it."), text, "Shard", "Split")])

    assert (at.applied, at.diff, sources(page, at)) == ([], "", ["Shard"])


def test_a_place_is_given_in_lines_and_columns_from_one_its_text_cut_short() -> None:
    page = f"<main>\n<p>\n  Shard it.</p>\n<p>{'word ' * 200}</p></main>"
    text = visible_text("text/html", page)
    ops = [
        reworded(target(text, "p", 0, "Shard it."), text, "Shard", "Split"),
        HideOp(op="hide", target=target(text, "p", 1, text[10:165])),
    ]

    at = found("text/html", page, ops)

    [words, long] = [place_json(page, p) for p in at.places if p is not None]
    assert words == {"line": 3, "column": 3, "end_line": 3, "end_column": 8, "text": "Shard"}
    assert (long["line"], long["column"], long["end_line"]) == (4, 1, 4)
    assert len(str(long["text"])) == MOST_QUOTED + 1


def test_a_reorder_gives_the_place_of_the_sibling_too() -> None:
    first, last = target(TEXT, "li", 0, "Measure"), target(TEXT, "li", 3, "Ship")

    at = found("text/html", REPORT, [ReorderOp(op="reorder", target=last, before=first)])

    assert sources(REPORT, at) == ["<li>Ship"]
    [before] = at.befores
    assert before is not None
    assert REPORT[before.start : before.end] == "<li>Measure"


#: Markdown with what a report has, wrapped, nested, and in a table.
NOTES: Final = """# Checkout

The cache is *slow* under
load, see [the run][run].

- Measure
- Shard
  - By key & region

| Region | p95 |
| ------ | --- |
| us     | 420 |
| eu     | 310 |

```sh
louvre up
```

> Ship it.

[run]: https://ci.test/slow
"""
NOTED: Final = visible_text("text/markdown", NOTES)


def test_markdown_s_elements_are_found_on_their_lines() -> None:
    ops = [
        HideOp(op="hide", target=target(NOTED, "p", 0, "The cache is slow under load, see the run.")),
        HideOp(op="hide", target=target(NOTED, "li", 2, "By key & region")),
        HideOp(op="hide", target=target(NOTED, "td", 3, "310")),
        HideOp(op="hide", target=target(NOTED, "code", 0, "louvre up")),
        HideOp(op="hide", target=target(NOTED, "p", 0, "Ship it.")),
    ]

    at = found("text/markdown", NOTES, ops)

    assert sources(NOTES, at) == [
        "The cache is *slow* under\nload, see [the run][run].",
        "  - By key & region",
        "| eu     | 310 |",
        "```sh\nlouvre up\n```",
        "> Ship it.",
    ]


@pytest.mark.parametrize(
    ("tag", "index", "opening", "words", "to", "line"),
    [
        (
            "p",
            0,
            "The cache is slow under load, see the run.",
            "The cache",
            "A *cache*",
            r"A \*cache\* is *slow* under",
        ),
        ("p", 0, "The cache is slow under load, see the run.", "slow", "a_b 3.5", "The cache is *a_b 3.5* under"),
        ("p", 0, "The cache is slow under load, see the run.", "The cache", "# It", r"\# It is *slow* under"),
        ("li", 2, "By key & region", "key & region", "key", "  - By key"),
        ("td", 3, "310", "310", "a|b", r"| eu     | a\|b |"),
        ("code", 0, "louvre up", "up", "*down*", "louvre *down*"),
        ("h1", 0, "Checkout", "Checkout", "[run]", r"# \[run\]"),
    ],
)
def test_markdown_words_go_in_as_they_read(
    tag: str,
    index: int,
    opening: str,
    words: str,
    to: str,
    line: str,
) -> None:
    at = found("text/markdown", NOTES, [reworded(target(NOTED, tag, index, opening), NOTED, words, to)])

    assert at.applied == [0]
    made = patched(NOTES, at.diff, "page.md")
    assert line in made.split("\n")
    assert visible_text("text/markdown", made) == NOTED.replace(words, to, 1)


@pytest.mark.parametrize(
    ("words", "to"),
    [
        # In the source on two lines, and across a mark.
        ("under load,", "at rest,"),
        ("is slow", "is fast"),
    ],
)
def test_markdown_words_not_in_the_source_as_they_are_are_left_with_their_lines(words: str, to: str) -> None:
    on = target(NOTED, "p", 0, "The cache is slow under load, see the run.")

    at = found("text/markdown", NOTES, [reworded(on, NOTED, words, to)])

    assert (at.applied, at.diff) == ([], "")
    assert sources(NOTES, at) == ["The cache is *slow* under\nload, see [the run][run]."]


TABLE: Final = "| before | after |\n|---|---|\n| *very* slow | very slow |\n"


@pytest.mark.parametrize(
    ("source", "tag", "opening", "words"),
    [
        (TABLE, "td", "very slow", "very slow"),
        (
            'A *very* slow page, see [the log](x.md "very slow") now.\n',
            "p",
            "A very slow page, see the log now.",
            "very slow",
        ),
        ("Set my\\_var here, see [docs](https://x/my_var).\n", "p", "Set my_var here, see docs.", "my_var"),
        ("R&amp;D costs, see [plan](http://x/R&D).\n", "p", "R&D costs, see plan.", "R&D"),
    ],
)
@pytest.mark.parametrize("to", ["", "fast"])
def test_a_copy_of_markdown_words_elsewhere_in_their_lines_is_not_taken_for_them(
    source: str,
    tag: str,
    opening: str,
    words: str,
    to: str,
) -> None:
    text = visible_text("text/markdown", source)

    at = found("text/markdown", source, [reworded(target(text, tag, 0, opening), text, words, to)])

    assert (at.applied, at.diff, sources(source, at)) == ([], "", [source.rstrip().rsplit("\n", 1)[-1]])


def test_markdown_words_whose_copy_is_elsewhere_in_their_lines_are_still_found() -> None:
    text = visible_text("text/markdown", TABLE)
    on = target(text, "td", 1, "very slow", after="very slow")

    at = found("text/markdown", TABLE, [reworded(on, text, "very slow", "", after="very slow")])

    assert at.applied == [0]
    assert "| *very* slow |  |" in patched(TABLE, at.diff, "page.md")


def test_an_op_left_out_of_a_markdown_diff_leaves_the_rest_in_it() -> None:
    source = f"{TABLE}\nThe cache is slow.\n\nShard [run] now.\n\n[run]: https://ci.test/slow\n"
    text = visible_text("text/markdown", source)
    ops = [
        # Its place is another cell's.
        reworded(target(text, "td", 0, "very slow"), text, "very slow", "fast"),
        reworded(target(text, "p", 0, "The cache is slow."), text, "slow.", "fast."),
        # Its place is its own, but the link goes by the word.
        reworded(target(text, "p", 1, "Shard run now."), text, "run", "it"),
        reworded(target(text, "p", 1, "Shard run now."), text, "now.", "*soon*."),
    ]

    at = found("text/markdown", source, ops)

    assert at.applied == [1, 3]
    assert patched(source, at.diff, "page.md") == source.replace("cache is slow.", "cache is fast.").replace(
        "now.",
        r"\*soon\*\.",
    )


@pytest.mark.parametrize("nested", ["<div>", "<span>", "<b><p>x</p>"])
def test_a_page_nested_past_any_browser_s_depth_has_no_places(nested: str) -> None:
    page = nested * (MOST_OPEN + 1) + "Slow."
    text = visible_text("text/html", page)

    with pytest.raises(TooMuchError):
        Page(page)
    assert found("text/html", page, [HideOp(op="hide", target=target(text, "div", 0, "Slow."))]).places == [None]


def test_an_end_tag_with_nothing_to_end_costs_no_look_through_what_is_open() -> None:
    """Told by the time each takes beside the other: with a look through all that is open, it was over 10 times."""
    strays = "</i>" * 50_000

    flat, deep = _seconds(lambda: Page(strays)), _seconds(lambda: Page("<span>" * MOST_OPEN + strays))

    assert deep < 4 * flat


def _bare(size: int) -> str:
    return "<p>x</p>" + "<3 " * 162_000 * size


def _spaced(size: int) -> str:
    return "<p>x</p>" + "<b>" * 100 * size + " " * 475_000 * size


@pytest.mark.parametrize("page", [_bare, _spaced])
def test_a_page_near_the_content_limit_costs_its_length_and_no_more_than_the_budget(page: Callable[[int], str]) -> None:
    """The first took 67 seconds, each bare `<` copying the text before it; the second 40, each end the space.

    A slow machine may run out of its budget on the whole page, and stops there. That a page four times as long takes
    about four times the work, not sixteen, is told by the time each takes beside the other.
    """

    def within() -> None:
        with suppress(TooMuchError):
            Page(page(4), Budget())

    assert _seconds(within) < 2 * MOST_SECONDS
    assert _seconds(lambda: Page(page(4))) < 10 * _seconds(lambda: Page(page(1)))


@pytest.mark.parametrize("page", ["<3 ", "x<br>", "<!-- c -->"])
def test_the_parser_stops_once_the_budget_runs_out(page: str) -> None:
    """The clock tells one more second each time it is looked at."""
    with (
        mock.patch.object(HTMLParser, "close", autospec=True, side_effect=AssertionError("read to its end")),
        pytest.raises(TooMuchError),
    ):
        Page(page * 10_000, Budget(10, clock=count().__next__))


def test_markdown_past_its_size_has_no_places() -> None:
    source = "Slow.\n\n" + "a" * (MOST_MARKDOWN - 7)
    op = HideOp(op="hide", target=target(visible_text("text/markdown", source), "p", 0, "Slow."))

    assert found("text/markdown", source, [op]).places != [None]
    assert found("text/markdown", f"{source}a", [op]).places == [None]


def test_many_ops_on_a_page_of_like_elements_cost_little_more_than_one() -> None:
    page = "<p>0" * 20_000
    text = visible_text("text/html", page)
    op = HideOp(op="hide", target=target(text, "p", 10_000, "0", after="0 " * 10_000))
    unhurried = Budget(60)

    one = _seconds(lambda: found("text/html", page, [op], unhurried))
    fifty = _seconds(lambda: found("text/html", page, [op] * 50, unhurried))

    assert fifty < 4 * one


def _seconds(work: Callable[[], object]) -> float:
    began = time.thread_time()
    work()
    return time.thread_time() - began


@pytest.mark.parametrize(("content_type", "page"), [("text/html", "<p>Slow.</p>\n"), ("text/markdown", "Slow.\n")])
def test_ops_past_the_budget_have_no_place_and_are_not_in_the_diff(content_type: PageType, page: str) -> None:
    op = reworded(target("Slow.", "p", 0, "Slow."), "Slow.", "Slow.", "Fast.")

    whole = found(content_type, page, [op], Budget(1_000, clock=count().__next__))
    # A clock that tells one more second each time it is looked at.
    cut = [found(content_type, page, [op], Budget(n, clock=count().__next__)) for n in range(20)]

    assert whole.applied == [0]
    assert (cut[0].places, cut[0].diff) == ([None], "")
    assert cut[-1] == whole
    for at in cut:
        assert patched(page, at.diff, "page.html" if content_type == "text/html" else "page.md") == (
            page.replace("Slow", "Fast") if at.applied else page
        )


#: What parts two words of a generated page, as its source writes it, all one space to a reader, and what crosses a tag.
_GAPS: Final = st.sampled_from([" ", "\n", "\r\n  ", " \t", "&nbsp;", "&#32;"])
#: A word: how a page's source writes it, and how a reader sees it.
_WORDS: Final = st.sampled_from(
    [
        ("cache", "cache"),
        ("R&amp;D", "R&D"),
        ("&lt;b&gt;", "<b>"),
        ("&copy;", "©"),
        ("a&b", "a&b"),
        ("é", "é"),
        ("x", "x"),
    ],
)
_WRAPS: Final = st.sampled_from([("", ""), ("", ""), ("", ""), ("<b>", "</b>"), ("<!-- c -->", "")])
#: What a person types on one line: any text Postgres keeps.
_TYPED: Final = st.text(
    st.one_of(st.sampled_from("ab &<>;#x\xa0"), st.characters(codec="utf-8", exclude_characters="\x00\n\r")),
    max_size=12,
)


@st.composite
def _paragraphs(draw: st.DrawFn) -> tuple[str, list[list[tuple[str, bool]]]]:
    """Write a page of paragraphs.

    Returns:
        Its source, and each paragraph's words as a reader sees them, each with whether a tag or a comment is beside it.
    """
    source = draw(st.sampled_from(["", "<!doctype html>\n", "<title>T &amp; t</title>\r\n"]))
    shown: list[list[tuple[str, bool]]] = []
    for _ in range(draw(st.integers(1, 9))):
        paragraph: list[tuple[str, bool]] = []
        source += "<p>" + draw(st.sampled_from(["", "\n"]))
        for written, reads in draw(st.lists(_WORDS, min_size=1, max_size=6)):
            before, after = draw(_WRAPS)
            source += (draw(_GAPS) if paragraph else "") + before + written + after
            paragraph.append((reads, bool(before)))
        source += draw(st.sampled_from(["</p>", "</p>\n", "\n"]))
        shown.append(paragraph)
    return source, shown


@settings(max_examples=150, deadline=None)
@given(page=_paragraphs(), typed=st.lists(_TYPED, min_size=1, max_size=4), data=st.data())
def test_applying_the_diff_makes_exactly_the_text_edits(
    page: tuple[str, list[list[tuple[str, bool]]]],
    typed: list[str],
    data: st.DataObject,
) -> None:
    source, paragraphs = page
    text = " ".join(" ".join(w for w, _ in p) for p in paragraphs)
    assert visible_text("text/html", source) == text
    ops: list[TextOp] = []
    spans: list[tuple[int, int, str]] = []
    plain: list[bool] = []
    chosen = data.draw(st.lists(st.integers(0, len(paragraphs) - 1), unique=True, max_size=len(typed)))
    for n, to in zip(chosen, typed, strict=False):
        words = paragraphs[n]
        at = len(" ".join(" ".join(w for w, _ in p) for p in paragraphs[:n])) + (1 if n else 0)
        first = data.draw(st.integers(0, len(words) - 1))
        last = data.draw(st.integers(first, len(words) - 1))
        start = at + len(" ".join(w for w, _ in words[:first])) + (1 if first else 0)
        end = start + len(" ".join(w for w, _ in words[first : last + 1]))
        ops.append(_op(text, "p", n, " ".join(w for w, _ in words), at, (start, end), to))
        # As the op keeps it: characters that draw nothing are left out of what a person typed.
        spans.append((start, end, ops[-1].after))
        plain.append(not any(marked for _, marked in words) and len({w for w, _ in words}) == len(words))

    at = found("text/html", source, ops)

    # Words no tag crosses, that nothing else in their paragraph could be taken for, are always changed.
    assert {n for n, sure in enumerate(plain) if sure} <= set(at.applied)
    assert visible_text("text/html", patched(source, at.diff)) == _edited(text, [spans[n] for n in at.applied])
    assert patched(source, at.diff).count("<p>") == source.count("<p>")


def _op(text: str, tag: str, index: int, opening: str, at: int, span: tuple[int, int], to: str) -> TextOp:
    def quote(start: int, end: int) -> dict[str, str]:
        return {
            "exact": text[start:end],
            "prefix": collapse(text[max(0, start - CONTEXT) : start]),
            "suffix": collapse(text[end : end + CONTEXT]),
        }

    on = {"tag": tag, "index": index, "id": "", "classes": (), "quote": quote(at, at + len(opening)), "label": None}
    return TextOp.model_validate({"op": "text", "target": on, "quote": quote(*span), "after": to})


def _edited(text: str, spans: Sequence[tuple[int, int, str]]) -> str:
    for start, end, to in sorted(spans, reverse=True):
        text = text[:start] + to + text[end:]
    return collapse(text)


@settings(max_examples=100, deadline=None)
@given(
    paragraphs=st.lists(
        st.lists(st.sampled_from(["cache", "slow", "420", "us", "x_y", "C++"]), min_size=1, max_size=5),
        min_size=1,
        max_size=8,
    ),
    marks=st.lists(st.sampled_from(["", "", "## ", "- ", "> ", "1. "]), min_size=8, max_size=8),
    typed=st.lists(
        st.one_of(
            st.text("ab*_`[]()#+-.!|&<>\\~=: 1", max_size=8),
            st.text(st.characters(codec="utf-8", exclude_characters="\x00\n\r"), max_size=6),
        ),
        min_size=1,
        max_size=3,
    ),
)
def test_applying_a_markdown_diff_makes_exactly_the_text_edits(
    paragraphs: list[list[str]],
    marks: list[str],
    typed: list[str],
) -> None:
    source = "\n\n".join(mark + " ".join(words) for mark, words in zip(marks, paragraphs, strict=False)) + "\n"
    text = visible_text("text/markdown", source)
    ops: list[TextOp] = []
    spans: list[tuple[int, int, str]] = []
    at = 0
    seen: dict[str, int] = {}
    for n, (mark, words) in enumerate(zip(marks, paragraphs, strict=False)):
        opening = " ".join(words)
        tag = {"## ": "h2", "- ": "li", "1. ": "li"}.get(mark, "p")
        if n < len(typed):
            span = (at, at + len(words[0]))
            ops.append(_op(text, tag, seen.get(tag, 0), opening, at, span, typed[n]))
            spans.append((*span, ops[-1].after))
        seen[tag] = seen.get(tag, 0) + 1
        at += len(opening) + 1

    found_ = found("text/markdown", source, ops)

    made = patched(source, found_.diff, "page.md")
    assert visible_text("text/markdown", made) == _edited(text, [spans[n] for n in found_.applied])


@settings(max_examples=300, deadline=None)
@given(
    st.lists(
        st.sampled_from(
            [
                *(
                    "<p>",
                    "</p>",
                    "<b>",
                    "</b>",
                    "<div>",
                    "</div>",
                    "<br>",
                    "<br/>",
                    "<td>",
                    "<tr>",
                    "<table>",
                    "</table>",
                ),
                *("<li>", "<ul>", "</ul>", "<script>", "</script>", "<template>", "</template>", "<title>", "</title>"),
                *("<svg>", "</svg>", "<path/>", "<textarea>", "</textarea>", "<!-- x -->", "<!", "</", "<", ">", "&"),
                *("&amp;", "&amp", "&lt", "&notit;", "&#x41;", "&#65", ";", "a", " ", "\n", "\r\n", "\xa0", "x y", "é"),
                *("<noscript>", "</noscript>", "<xmp>", "</xmp>", "<p id='a", "'>", "<?", "<a href=x>", "</a>"),
            ],
        ),
        max_size=25,
    ).map("".join),
)
def test_a_page_s_words_are_the_contract_s_each_with_its_place(content: str) -> None:
    page = Page(content)

    assert page.text == visible_text("text/html", content)
    for element in page.elements:
        assert content[element.start] == "<"
        assert element.start < element.end <= len(content)
        assert element.raw <= element.raw_end
    assert all(before.start <= after.start for before, after in pairwise(page.elements))


@settings(max_examples=200, deadline=None)
@given(
    st.lists(
        st.sampled_from(
            [
                *(
                    "# ",
                    "- ",
                    "1. ",
                    "> ",
                    "```",
                    "    ",
                    "|",
                    "---",
                    "===",
                    "*",
                    "**",
                    "`",
                    "[",
                    "](u)",
                    "![",
                    "~~",
                    "<b>",
                ),
                *(
                    "a",
                    "b c",
                    " ",
                    "\n",
                    "\n\n",
                    "\r\n",
                    "\\",
                    "<https://x.test>",
                    "| a | b |\n|---|---|\n| c | d |\n",
                    "&amp;",
                ),
            ],
        ),
        max_size=25,
    ).map("".join),
)
def test_every_element_markdown_renders_with_words_has_its_lines(source: str) -> None:
    page = Page(markdown_html(source))
    seen: dict[str, int] = {}
    ops: list[Op] = []
    for element in page.elements:
        words = collapse(page.raw[element.raw : element.raw_end])
        if words:
            before, after = collapse(page.raw[: element.raw]), collapse(page.raw[element.raw :])[len(words[:160]) :]
            quote = {"exact": words[:160], "prefix": before[-CONTEXT:], "suffix": after[:CONTEXT]}
            on = {"tag": element.tag, "index": seen.get(element.tag, 0), "id": "", "classes": (), "label": None}
            ops.append(HideOp(op="hide", target=Target.model_validate({**on, "quote": quote})))
        seen[element.tag] = seen.get(element.tag, 0) + 1

    assert None not in found("text/markdown", source, ops).places
