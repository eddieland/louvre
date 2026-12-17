import stat
from pathlib import Path

import pytest

from louvre.personal import home as home_
from louvre.personal.home import Config, Home, PersonalError


def test_the_home_is_named_by_its_variable_or_is_in_the_users_data_directory(tmp_path: Path) -> None:
    assert home_.find({"LOUVRE_HOME": str(tmp_path / "mine")}).root == tmp_path / "mine"
    assert home_.find({"XDG_DATA_HOME": "/data"}).root == Path("/data/louvre")
    assert home_.find({}).root == Path.home() / ".local" / "share" / "louvre"


def test_a_configuration_is_read_back_as_it_was_written(personal_home: Home) -> None:
    config = Config(login="ana", name="Ana Diaz", namespace="ana", port=9000, demo=True)

    assert personal_home.load() is None
    personal_home.save(config)

    assert personal_home.load() == config
    assert config.url == "http://127.0.0.1:9000"


def test_a_file_that_is_no_configuration_is_refused(personal_home: Home) -> None:
    personal_home.prepare()
    personal_home.config_file.write_text('{"port": "many"}', encoding="utf-8")

    with pytest.raises(PersonalError, match="not a configuration"):
        personal_home.load()


def test_tokens_are_kept_for_their_owner_alone(personal_home: Home) -> None:
    assert personal_home.tokens() == {}

    personal_home.save_tokens({"Claude Code": "lvt_secret"})

    assert personal_home.tokens() == {"Claude Code": "lvt_secret"}
    assert stat.S_IMODE(personal_home.tokens_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(personal_home.root.stat().st_mode) == 0o700


def test_the_owner_is_named_after_the_user() -> None:
    login, name = home_.owner()

    assert login == login.lower()
    assert login
    assert name
