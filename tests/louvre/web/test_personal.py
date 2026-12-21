"""A personal instance's web app: its owner's with no sign-in at this machine's own address, and paired elsewhere."""

import dataclasses
import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final

from fastapi.testclient import TestClient

from louvre.core import accounts
from louvre.core.accounts import Account
from louvre.core.db import Connection
from louvre.web.app import create
from louvre.web.settings import Settings
from tests.conftest import WRITES, MakeAgent, MakeWeb, web_settings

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


#: A tailnet address the owner named, and the address a request to it comes from.
AWAY: Final = "100.64.0.7"


@contextmanager
def instance(database_url: str, base_url: str) -> Iterator[TestClient]:
    """A personal instance answering at 127.0.0.1 and at `AWAY`, reached at `base_url`.

    Yields:
        A client of it.
    """
    settings = dataclasses.replace(
        web_settings(database_url),
        base_url="",
        owner=OWNER,
        dev_sign_in=False,
        listen=frozenset({AWAY}),
    )
    with TestClient(create(settings), base_url=base_url) as client:
        yield client


def test_away_from_its_machine_a_browser_is_nobodys_until_paired(database_url: str, conn: Connection) -> None:
    with (
        instance(database_url, f"http://{AWAY}:8437") as phone,
        instance(database_url, "http://127.0.0.1:8437") as home,
    ):
        before = phone.get("/api/session").json()
        refused = phone.get("/api/artifacts")
        code = accounts.start_pairing(conn, accounts.upsert_account(conn, OWNER).id)
        paired = phone.post("/auth/pair", json={"code": code}, headers=WRITES)
        again = home.post("/auth/pair", json={"code": code}, headers=WRITES)
        after = phone.get("/api/session").json()
        listed = phone.get("/api/artifacts")

    assert (before["account"], before["sign_in"]["pair"]) == (None, True)
    assert refused.status_code == 401
    assert paired.status_code == 204, paired.text
    assert again.status_code == 403
    assert (after["account"]["id"], after["sign_in"]["pair"]) == ("local:ana", True)
    assert listed.status_code == 200


def test_a_request_to_the_far_address_naming_this_machine_is_refused(database_url: str) -> None:
    with instance(database_url, f"http://{AWAY}:8437") as phone:
        spoofed = phone.get("/api/session", headers={"Host": "127.0.0.1:8437"})

    assert spoofed.status_code == 403


def test_an_address_not_named_is_refused(database_url: str) -> None:
    with instance(database_url, "http://100.64.0.9:8437") as other:
        refused = other.get("/healthz")

    assert refused.status_code == 403
    assert "100.64.0.7" in refused.json()["message"]


def test_an_agent_publishes_from_another_machine_with_its_token(database_url: str, conn: Connection) -> None:
    owner = accounts.upsert_account(conn, OWNER)
    _, secret = accounts.mint(conn, owner, "OpenCode", "ana", {"read", "publish", "comment"})
    call = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {
            "name": "artifact_publish",
            "arguments": {"title": "R", "content_type": "text/markdown", "content": "# R"},
        },
    }
    with instance(database_url, f"http://{AWAY}:8437") as laptop:
        published = laptop.post(
            "/mcp",
            json=call,
            headers={"Authorization": f"Bearer {secret}", "Accept": "application/json, text/event-stream"},
        )

    made = json.loads(published.json()["result"]["content"][0]["text"])
    assert made["url"].startswith(f"http://{AWAY}:8437/a/")
