"""A personal instance's web app: its owner's with no sign-in, and at this machine's own address alone."""

from typing import Final

from louvre.core.accounts import Account
from louvre.web.settings import Settings
from tests.conftest import WRITES, MakeAgent, MakeWeb

OWNER: Final = Account("local:ana", "ana", "Ana Diaz")
#: The address a personal instance is reached at.
LOCAL: Final = {"Host": "127.0.0.1:8437"}


def test_the_owner_is_named_by_the_environment() -> None:
    assert Settings.from_environ({}).owner is None
    assert Settings.from_environ({"LOUVRE_OWNER": "Ana"}).owner == Account("local:ana", "ana", "Ana")
    assert Settings.from_environ({"LOUVRE_OWNER": "ana", "LOUVRE_OWNER_NAME": "Ana Diaz"}).owner == OWNER


def test_every_request_to_a_personal_instance_is_its_owners(web: MakeWeb, agent: MakeAgent) -> None:
    published = agent().publish(title="Report", content_type="text/markdown", content="# Findings")
    client = web(owner=OWNER, dev_sign_in=False)

    session = client.get("/api/session", headers=LOCAL)
    listed = client.get("/api/artifacts", headers=LOCAL)
    minted = client.post(
        "/api/tokens",
        json={"name": "Claude Code", "namespace": "ana", "scopes": ["read", "publish"]},
        headers=LOCAL | WRITES,
    )

    assert session.json()["account"] == {"id": "local:ana", "login": "ana", "name": "Ana Diaz"}
    assert session.json()["personal"] is True
    assert [found["id"] for found in listed.json()["artifacts"]] == [published["artifact_id"]]
    assert minted.status_code == 201, minted.text


def test_a_personal_instance_answers_only_at_this_machines_own_address(web: MakeWeb) -> None:
    client = web(owner=OWNER)

    by_another_name = client.get("/api/session")
    by_localhost = client.get("/api/session", headers={"Host": "localhost:8437"})
    by_ipv6 = client.get("/healthz", headers={"Host": "[::1]:8437"})

    assert by_another_name.status_code == 403
    assert by_another_name.json()["code"] == "forbidden"
    assert (by_localhost.status_code, by_ipv6.status_code) == (200, 200)


def test_a_deployment_with_no_owner_answers_at_any_address(web: MakeWeb) -> None:
    client = web()

    session = client.get("/api/session").json()

    assert (session["account"], session["personal"]) == (None, False)
