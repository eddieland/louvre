"""A deployment's configuration, read from its environment."""

import pytest

from louvre.web.settings import SOURCE, Settings


def test_the_pages_link_to_louvre_s_source_unless_told_not_to() -> None:
    settings = Settings.from_environ({})

    assert settings.source_link is True
    assert settings.source == SOURCE == "https://github.com/eddieland/louvre"


@pytest.mark.parametrize("value", ["0", "false", "no", "off", "OFF"])
def test_the_source_link_is_turned_off_in_the_environment(value: str) -> None:
    settings = Settings.from_environ({"LOUVRE_SOURCE_LINK": value})

    assert settings.source_link is False
    assert not settings.source


@pytest.mark.parametrize("value", ["1", "true", " yes ", ""])
def test_the_source_link_stays_on_when_set_on_or_blank(value: str) -> None:
    assert Settings.from_environ({"LOUVRE_SOURCE_LINK": value}).source_link is True


def test_the_about_page_is_on_unless_told_not_to() -> None:
    assert Settings.from_environ({}).about_page is True


@pytest.mark.parametrize("value", ["0", "false", "no", "off", "OFF"])
def test_the_about_page_is_turned_off_in_the_environment(value: str) -> None:
    assert Settings.from_environ({"LOUVRE_ABOUT_PAGE": value}).about_page is False
