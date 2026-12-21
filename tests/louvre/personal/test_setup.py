import socket
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from typing import Final
from unittest import mock

import pytest

from louvre import version
from louvre.core import accounts, db
from louvre.personal import setup
from louvre.personal.agents import Agent, Connected
from louvre.personal.home import Config, Home, PersonalError
from louvre.personal.service import Kind
from louvre.personal.setup import Options, Up

VERSION: Final = "1.2.3"
#: What connecting an agent answers, unless a test says otherwise.
CONNECTED: Final = Connected("MCP server")


@contextmanager
def machine(
    *found: Agent,
    answers: str | None = VERSION,
    connected: Connected = CONNECTED,
) -> Iterator[list[tuple[Agent, str, str]]]:
    """A machine with the agents `found` installed, whose daemon answers as `answers` once started.

    Yields:
        Each agent connected, with the address and the token it was given.
    """
    calls: list[tuple[Agent, str, str]] = []

    def connect(agent: Agent, url: str, secret: str, others: Collection[Agent] = ()) -> Connected:
        del others
        calls.append((agent, url, secret))
        return connected

    with (
        mock.patch.object(setup.service, "start", autospec=True),
        mock.patch.object(setup.service, "stop", autospec=True, return_value=False),
        mock.patch.object(setup, "health", autospec=True, return_value=answers),
        mock.patch.object(setup.agents, "installed", autospec=True, return_value=[*found]),
        mock.patch.object(setup.agents, "connect", autospec=True, side_effect=connect),
    ):
        yield calls


def run(up: Up) -> dict[str, str]:
    """Run each step, and return what each said it did, by its title."""
    return {step.title: step.run(lambda _saying: None) for step in up.steps()}


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


def test_up_configures_starts_and_connects_each_agent(
    personal_home: Home,
    database_url: str,
    conn: db.Connection,
) -> None:
    port = free_port()
    up = Up(personal_home, Options(port=port, database_url=database_url, namespace="canopy/me"), Kind.PROCESS)

    with machine(Agent.CLAUDE_CODE, Agent.OPENCODE) as connect:
        said = run(up)

    config = personal_home.load()
    assert config is not None
    assert [*said] == ["Configuration", "Service", "Louvre", "Claude Code", "OpenCode"]
    assert said["Louvre"] == f"{VERSION}, at http://127.0.0.1:{port}"
    assert said["OpenCode"] == "MCP server, publishing in canopy/me"
    assert (config.port, config.namespace, config.database_url) == (port, "canopy/me", database_url)
    assert up.connected == [Agent.CLAUDE_CODE, Agent.OPENCODE]
    tokens = personal_home.tokens()
    assert connect == [(agent, config.url, tokens[agent.value]) for agent in (Agent.CLAUDE_CODE, Agent.OPENCODE)]
    scope = accounts.token_scope(conn, tokens["OpenCode"])
    assert scope is not None
    assert (scope.author.display_name, scope.home, scope.account_id) == (
        "OpenCode",
        "canopy/me",
        f"local:{config.login}",
    )


def test_up_again_keeps_the_configuration_and_each_token_that_works(
    personal_home: Home,
    database_url: str,
    conn: db.Connection,
) -> None:
    port = free_port()
    with machine(Agent.CLAUDE_CODE):
        run(Up(personal_home, Options(port=port, database_url=database_url), Kind.PROCESS))
        first = personal_home.tokens()
        run(Up(personal_home, Options(), Kind.PROCESS))
        again = personal_home.tokens()
        run(Up(personal_home, Options(namespace="elsewhere"), Kind.PROCESS))
        moved = personal_home.tokens()

    config = personal_home.load()
    assert config is not None
    assert (config.port, config.database_url, config.namespace) == (port, database_url, "elsewhere")
    assert again == first
    assert moved != first


def test_up_connects_no_agent_when_asked_not_to(personal_home: Home, database_url: str, conn: db.Connection) -> None:
    up = Up(personal_home, Options(port=free_port(), database_url=database_url, agents=False), Kind.PROCESS)

    with machine(Agent.CLAUDE_CODE) as connect:
        said = run(up)

    assert [*said] == ["Configuration", "Service", "Louvre"]
    assert connect == []


def test_what_an_agent_leaves_to_do_by_hand_is_kept_to_show(
    personal_home: Home,
    database_url: str,
    conn: db.Connection,
) -> None:
    up = Up(personal_home, Options(port=free_port(), database_url=database_url), Kind.PROCESS)

    with machine(Agent.OPENCODE, connected=Connected("not changed", "Add this to opencode.jsonc")):
        run(up)

    assert up.left == {"OpenCode": "Add this to opencode.jsonc"}
    assert up.connected == []


def test_louvres_own_postgres_is_a_step_unless_another_is_named(personal_home: Home) -> None:
    with machine():
        own = [step.title for step in Up(personal_home, Options(), Kind.PROCESS).steps()]
        other = [step.title for step in Up(personal_home, Options(database_url="host=/x"), Kind.PROCESS).steps()]

    assert own == ["Configuration", "Postgres", "Service", "Louvre"]
    assert other == ["Configuration", "Service", "Louvre"]


def test_a_port_another_program_holds_is_refused(personal_home: Home) -> None:
    with socket.socket() as taken, machine():
        taken.bind(("127.0.0.1", 0))
        up = Up(personal_home, Options(port=taken.getsockname()[1], database_url="host=/x"), Kind.PROCESS)

        with pytest.raises(PersonalError, match="--port"):
            run(up)


def test_a_namespace_louvre_cannot_use_is_refused(personal_home: Home) -> None:
    with machine(), pytest.raises(PersonalError, match="namespace"):
        run(Up(personal_home, Options(namespace="Not One"), Kind.PROCESS))


def test_a_daemon_that_never_answers_fails_with_the_end_of_its_log(personal_home: Home) -> None:
    up = Up(personal_home, Options(port=free_port(), database_url="host=/x"), Kind.PROCESS)
    personal_home.prepare()
    personal_home.log.write_text("starting\nPostgres would not start\n", encoding="utf-8")

    with (
        machine(answers=None),
        mock.patch.object(setup, "START_DEADLINE", 0),
        pytest.raises(PersonalError, match="Postgres would not start"),
    ):
        run(up)


def test_status_says_what_is_set_up_and_whether_it_answers(personal_home: Home) -> None:
    with mock.patch.object(setup.service, "running", autospec=True, return_value=False):
        before = setup.status(personal_home, Kind.PROCESS)
        personal_home.save(Config(login="ana", name="Ana", namespace="ana", port=free_port()))
        personal_home.save_tokens({"OpenCode": "lvt_x", "Claude Code": "lvt_y"})
        after = setup.status(personal_home, Kind.PROCESS)

    assert (before.config, before.version, before.agents) == (None, None, [])
    assert after.config is not None
    assert (after.running, after.version, after.agents) == (False, None, ["Claude Code", "OpenCode"])


def test_health_is_the_version_louvre_answers_with(live_app: str) -> None:
    port = int(live_app.rpartition(":")[2])

    assert setup.health(Config(login="ana", name="Ana", namespace="ana", port=port)) == version()


@pytest.mark.parametrize(
    ("given", "listened"),
    [("100.64.0.7", "100.64.0.7"), ("[FD7A::1]", "fd7a::1"), ("Mac.Tail1234.ts.net", "mac.tail1234.ts.net")],
)
def test_an_address_to_listen_at_is_spelled_as_requests_name_it(given: str, listened: str) -> None:
    assert setup.listened(given) == listened


@pytest.mark.parametrize(
    ("given", "said"),
    [
        ("0.0.0.0", "every address"),  # noqa: S104  (refused, as the test says)
        ("::", "every address"),
        ("127.0.0.1", "own address"),
        ("localhost", "own address"),
        ("box.localhost", "own address"),
        ("not an address!", "not an address"),
    ],
)
def test_an_address_louvre_will_not_listen_at_is_refused(given: str, said: str) -> None:
    with pytest.raises(PersonalError, match=said):
        setup.listened(given)


def test_a_name_is_held_to_what_it_resolves_to() -> None:
    loopback = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.1.1", 0))]
    with (
        mock.patch.object(setup.socket, "getaddrinfo", autospec=True, return_value=loopback),
        pytest.raises(PersonalError, match="own address"),
    ):
        setup.listened("mybox")


def test_a_pairing_link_signs_in_one_browser_once_and_revoking_signs_every_one_out(
    personal_home: Home,
    database_url: str,
    conn: db.Connection,
) -> None:
    config = Config(login="ana", name="Ana", namespace="ana", port=9000, database_url=database_url)
    with pytest.raises(PersonalError, match="--listen"):
        setup.start_pairing(personal_home, config)
    away = config.model_copy(update={"listen": ("100.64.0.7",)})

    [link] = setup.start_pairing(personal_home, away)
    code = link.partition("?code=")[2]

    assert link.startswith("http://100.64.0.7:9000/pair?code=")
    assert accounts.pair(conn, code) == "local:ana"
    assert accounts.pair(conn, code) is None
    accounts.start_session(conn, "local:ana")
    assert accounts.paired(conn, "local:ana") == 1
    assert setup.unpair(personal_home, away) == 1
    assert accounts.paired(conn, "local:ana") == 0
