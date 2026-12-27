"""The first minutes in a personal instance, in Chromium: nothing published, then an agent's first page.

It empties the test database for itself, so it is not among `test_flows.py`'s flows, which share one with the demo.
"""

import dataclasses
import os
from collections.abc import Iterator
from typing import Final

import pytest
from playwright.sync_api import Browser, expect

from louvre.core import accounts
from louvre.core.accounts import Account
from louvre.core.db import Connection
from louvre.core.store import Store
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


def test_archiving_the_last_page_keeps_both_ways_back(browser: Browser, new_instance: str, conn: Connection) -> None:
    accounts.upsert_account(conn, OWNER)
    _, secret = accounts.mint(conn, OWNER, "Writer", "studio/ana", {"publish", "read"})
    scope = accounts.token_scope(conn, secret)
    assert scope is not None
    Store(conn, scope, base_url=new_instance).publish(title="Only page", content_type="text/markdown", content="# One")
    page = browser.new_page(viewport={"width": 390, "height": 844})
    try:
        page.goto(new_instance)
        for undo in (True, False):
            page.get_by_role("checkbox", name="Select Only page").press("Space")
            page.get_by_role("button", name="Archive 1 artifact").press("Enter")
            expect(page.get_by_role("heading", name="No active artifacts")).to_be_visible()
            expect(page.get_by_role("button", name="Undo")).to_be_focused()
            if undo:
                page.keyboard.press("Enter")
            else:
                page.reload()
                page.get_by_role("link", name="Archived", exact=True).press("Enter")
                page.get_by_role("button", name="Restore Only page").press("Enter")
                expect(page.get_by_text("Nothing archived.")).to_be_visible()
                page.get_by_role("link", name="Every artifact").press("Enter")
            expect(page.get_by_role("link", name="Only page")).to_be_visible()
    finally:
        page.close()
