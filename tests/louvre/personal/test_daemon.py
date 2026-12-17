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
