"""Louvre serves canopy's artifacts contract from canopy's package, and adds to it without changing it (D010, D011)."""

import json
from collections.abc import Mapping, Sequence
from importlib import resources
from pathlib import Path
from typing import Final, cast

import pytest
from canopy_artifacts import contract
from canopy_artifacts.contract import tools as contract_tools
from canopy_artifacts.contract.refusals import Code

from louvre.core import render
from louvre.core.decisions import DecisionCode
from louvre.mcp.tools import TOOLS
from louvre.web.app import STATUS

#: The cases every reader of a page's text answers alike, as canopy's package ships them.
SHARED: Final = (resources.files(contract) / "anchors.json").read_text(encoding="utf-8")
#: The copy the page bridge's tests read (ui/src/bridge/text.test.ts), which cannot reach into a Python package.
COPY: Final = Path(__file__).parents[1] / "fixtures" / "anchors.json"
MARKDOWN: Final = cast("Sequence[Mapping[str, object]]", json.loads(SHARED)["markdown"])


def test_the_page_bridge_is_held_to_the_contracts_cases() -> None:
    assert COPY.read_text(encoding="utf-8") == SHARED, "copy canopy_artifacts/contract/anchors.json over the fixture"


@pytest.mark.parametrize("case", MARKDOWN, ids=[str(c["name"]) for c in MARKDOWN])
def test_a_markdown_page_in_the_house_style_reads_as_the_contract_says(case: Mapping[str, object]) -> None:
    source = "\n".join(cast("Sequence[str]", case["source"]))
    assert render.text_of("text/markdown", source) == case["text"]


def test_the_contracts_tools_are_served_first_and_as_they_are() -> None:
    served = [(t.name, t.description, t.request, t.hints) for t in TOOLS]
    theirs = [(t.name, t.description, t.request, t.hints) for t in contract_tools.TOOLS]
    assert served[: len(theirs)] == theirs


def test_every_refusal_has_a_status_on_the_web() -> None:
    assert STATUS.keys() == {*Code, *DecisionCode}
