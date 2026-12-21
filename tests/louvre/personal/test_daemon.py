import os
from unittest import mock

import pytest

from louvre.core.accounts import Account
from louvre.personal import daemon
from louvre.personal.home import Config, Home, PersonalError


def test_the_web_app_is_its_owners_at_its_own_address() -> None:
    config = Config(login="ana", name="Ana Diaz", namespace="ana", port=9000, demo=True)

    with mock.patch.dict(os.environ, {"LOUVRE_NAME": "Ana's Louvre", "LOUVRE_DEV_SIGN_IN": ""}):
        settings = daemon.settings(config, "host=/run dbname=postgres")

    assert settings.database_url == "host=/run dbname=postgres"
    assert settings.base_url == "http://127.0.0.1:9000"
    assert settings.owner == Account("local:ana", "ana", "Ana Diaz")
    assert settings.demo
    assert settings.site.name == "Ana's Louvre"


def test_the_daemon_runs_only_where_louvre_up_has(personal_home: Home) -> None:
    with pytest.raises(PersonalError, match="louvre up"):
        daemon.run(personal_home)


def test_away_from_its_machine_links_follow_the_address_a_request_came_to() -> None:
    config = Config(login="ana", name="Ana", namespace="ana", port=9000, listen=("100.64.0.7", "fd7a::1"))

    settings = daemon.settings(config, "host=/run dbname=postgres")

    assert settings.base_url == ""
    assert settings.listen == {"100.64.0.7", "fd7a::1"}
    assert config.away == ["http://100.64.0.7:9000", "http://[fd7a::1]:9000"]


def test_an_address_that_is_not_this_machines_is_said() -> None:
    with pytest.raises(PersonalError, match=r"cannot listen on 192\.0\.2\.1:"):
        daemon._bound("192.0.2.1", 9000)  # noqa: SLF001  (what `run` binds each address with)


def test_an_address_not_up_is_skipped_and_said_so_this_machines_still_answers() -> None:
    config = Config(login="ana", name="Ana", namespace="ana", port=0, listen=("192.0.2.1",))

    with mock.patch.object(daemon.log, "warning", autospec=True) as warned:
        bound = daemon._away(config)  # noqa: SLF001  (what `run` binds the other addresses with)

    assert bound == []
    assert "192.0.2.1" in str(warned.call_args.args[1])
