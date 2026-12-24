"""The first minutes in a personal instance, in Chromium: nothing published, then an agent's first page.

It empties the test database for itself, so it is not among `test_flows.py`'s flows, which share one with the demo.
"""

import dataclasses
import os
from collections.abc import Iterator
from typing import Final

import pytest
from playwright.sync_api import Browser, expect

from louvre.core.accounts import Account
from louvre.core.db import Connection
from tests.conftest import MakeAgent, served, web_settings

pytestmark = pytest.mark.skipif(
    os.environ.get("LOUVRE_SCREENS", "") not in {"1", "update"},
    reason="drives a browser: run `make screens`",
)

OWNER: Final = Account("local:ana", "ana", "Ana Diaz")


@pytest.fixture
def new_instance(database_url: str, conn: Connection) -> Iterator[str]:
    """A personal instance with nothing in it, as `louvre up` leaves it, served on a free port."""
    del conn  # Opened first, as it empties the database.
    settings = web_settings(database_url)
    with served(dataclasses.replace(settings, owner=OWNER, dev_sign_in=False, base_url="")) as url:
        yield url


def test_the_empty_catalogue_says_what_to_do_and_shows_the_first_page_by_itself(
    browser: Browser,
    new_instance: str,
    agent: MakeAgent,
) -> None:
    page = browser.new_page()
    page.goto(new_instance)
    expect(page.get_by_role("heading", name="Nothing published yet")).to_be_visible()
    expect(page.locator("main")).to_contain_text("ask it to publish a page to Louvre")

    origin = {"repo": "acme/shop"}
    agent().publish(title="Findings", content_type="text/markdown", content="# Findings", origin=origin)

    expect(page.get_by_role("link", name="Findings")).to_be_visible()
    # With the filter by its origin, which there was none of before.
    expect(page.locator(".origin-filter")).to_contain_text("acme/shop")
    page.close()
