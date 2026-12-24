import json
import os
import webbrowser
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final
from unittest import mock

from click.testing import CliRunner

from louvre.cli.main import cli
from louvre.core.db import Connection
from louvre.personal import pickup, service, setup
from louvre.personal.agents import Agent, Connected
from louvre.personal.home import Config, Home, PersonalError
from louvre.personal.service import Kind

#: What connecting an agent answers, unless a test says otherwise.
CONNECTED: Final = Connected("MCP server and skill")


@contextmanager
def machine(
    home: Home,
    *found: Agent,
    connected: Connected = CONNECTED,
    answers: str | None = "1.2.3",
    refuses: str = "",
) -> Iterator[None]:
    """A machine whose personal instance is at `home`, with the agents `found`.

    Its daemon answers as `answers` once started, unless its service manager `refuses` to start it.
    """
    with (
        mock.patch.dict(os.environ, {"LOUVRE_HOME": str(home.root)}),
        mock.patch.object(service, "detect", autospec=True, return_value=Kind.PROCESS),
        mock.patch.object(service, "start", autospec=True, side_effect=PersonalError(refuses) if refuses else None),
        mock.patch.object(service, "stop", autospec=True, return_value=True),
        mock.patch.object(service, "running", autospec=True, return_value=True),
        mock.patch.object(setup, "health", autospec=True, return_value=answers),
        mock.patch.object(setup.agents, "installed", autospec=True, return_value=[*found]),
        mock.patch.object(setup.agents, "connect", autospec=True, return_value=connected),
    ):
        yield


def test_up_says_each_step_and_where_louvre_is(
    runner: CliRunner,
    personal_home: Home,
    database_url: str,
    conn: Connection,
) -> None:
    with machine(personal_home, Agent.CLAUDE_CODE):
        result = runner.invoke(cli, ["up", "--port", "9111", "--database-url", database_url], prog_name="louvre")

    assert result.exit_code == 0, result.output
    lines = [line.strip() for line in result.stdout.splitlines()]
    assert f"✓ Configuration   {personal_home.root}" in lines
    assert "✓ Service         background process, until this machine restarts" in lines
    assert "✓ Louvre          1.2.3, at http://127.0.0.1:9111" in lines
    assert any(line.startswith("✓ Claude Code     MCP server and skill, publishing in ") for line in lines)
    assert "Louvre is running" in result.stdout
    assert "Restart your agent, then ask it to publish a page to Louvre." in lines
    assert "Postgres" not in result.stdout


def test_up_shows_what_is_left_to_do_by_hand(
    runner: CliRunner,
    personal_home: Home,
    database_url: str,
    conn: Connection,
) -> None:
    left = Connected("not changed", 'Add this to it:\n{"mcp": {}}')
    with machine(personal_home, Agent.OPENCODE, connected=left):
        result = runner.invoke(cli, ["up", "--port", "9112", "--database-url", database_url], prog_name="louvre")

    assert result.exit_code == 0, result.output
    assert 'OpenCode: Add this to it:\n  {"mcp": {}}' in result.stdout
    assert "Restart your agent" not in result.stdout


def test_up_says_when_no_agent_is_installed(
    runner: CliRunner,
    personal_home: Home,
    database_url: str,
    conn: Connection,
) -> None:
    with machine(personal_home):
        result = runner.invoke(cli, ["up", "--port", "9113", "--database-url", database_url], prog_name="louvre")

    assert result.exit_code == 0, result.output
    assert "no OpenCode, Copilot, or Claude Code on PATH" in result.stdout
    assert "none connected" in result.stdout


def test_up_stops_at_the_step_that_fails_and_says_why(runner: CliRunner, personal_home: Home) -> None:
    with machine(personal_home, refuses="`systemctl --user enable` failed: no bus"):
        result = runner.invoke(cli, ["up", "--port", "9114", "--database-url", "host=/x"], prog_name="louvre")

    assert result.exit_code == 1
    assert "✗ Service         `systemctl --user enable` failed: no bus" in result.stdout
    assert "Louvre is running" not in result.stdout


def test_status_shows_an_instance_that_answers(runner: CliRunner, personal_home: Home) -> None:
    personal_home.save(Config(login="ana", name="Ana", namespace="ana"))
    personal_home.save_tokens({"Claude Code": "lvt_x"})

    with machine(personal_home):
        result = runner.invoke(cli, ["status"], prog_name="louvre")

    assert result.exit_code == 0, result.output
    said = {
        key: value.strip() for key, _, value in (line.strip().partition("  ") for line in result.stdout.splitlines())
    }
    assert said["Louvre"] == "up, 1.2.3"
    assert said["Address"] == "http://127.0.0.1:8437"
    assert said["Service"] == "process, running"
    assert said["Database"] == "louvre's own Postgres"
    assert said["Agents"] == "Claude Code"


def test_status_fails_where_nothing_is_set_up_or_nothing_answers(runner: CliRunner, personal_home: Home) -> None:
    with machine(personal_home, answers=None):
        nothing = runner.invoke(cli, ["status"], prog_name="louvre")
        personal_home.save(Config(login="ana", name="Ana", namespace="ana"))
        silent = runner.invoke(cli, ["status"], prog_name="louvre")

    assert nothing.exit_code == 1
    assert "run louvre up" in nothing.stdout
    assert silent.exit_code == 1
    assert "not answering" in silent.stdout


def test_down_stops_the_service_and_says_the_data_is_kept(runner: CliRunner, personal_home: Home) -> None:
    with machine(personal_home):
        result = runner.invoke(cli, ["down"], prog_name="louvre")

    assert result.exit_code == 0, result.output
    assert f"✓ Stopped  your data is kept in {personal_home.root}" in result.stdout


def test_open_opens_the_instances_address(runner: CliRunner, personal_home: Home) -> None:
    personal_home.save(Config(login="ana", name="Ana", namespace="ana", port=9115))

    with machine(personal_home), mock.patch.object(webbrowser, "open", autospec=True) as opened:
        result = runner.invoke(cli, ["open"], prog_name="louvre")

    assert result.stdout == "http://127.0.0.1:9115\n"
    opened.assert_called_once_with("http://127.0.0.1:9115")


def test_open_and_the_daemon_need_an_instance_set_up(runner: CliRunner, personal_home: Home) -> None:
    with machine(personal_home):
        opened = runner.invoke(cli, ["open"], prog_name="louvre")
        daemon = runner.invoke(cli, ["daemon"], prog_name="louvre")

    assert (opened.exit_code, daemon.exit_code) == (1, 1)
    assert "run `louvre up`" in opened.stderr
    assert "run `louvre up`" in daemon.stderr


def test_pending_says_what_waits_and_nothing_when_nothing_does(runner: CliRunner, personal_home: Home) -> None:
    personal_home.save(Config(port=9111, login="eddie", name="Eddie", namespace="eddie"))
    personal_home.save_tokens({"OpenCode": "lv_o"})
    waiting = {
        "threads": [
            {"thread_id": "t", "artifact_id": "a", "artifact_title": "Plan", "comments": [{"name": "E", "body": "Hm"}]},
        ],
        "since": 1,
        "decisions_since": 0,
    }
    with (
        mock.patch.dict(os.environ, {"LOUVRE_HOME": str(personal_home.root)}),
        mock.patch.object(pickup, "ask", autospec=True, side_effect=[waiting, {"threads": [], "decisions": []}]) as ask,
    ):
        said = runner.invoke(cli, ["pending", "--origin", "repo=eddieland/louvre"], prog_name="louvre")
        nothing = runner.invoke(cli, ["pending"], prog_name="louvre")

    assert said.exit_code == 0, said.output
    assert said.stdout.startswith("Louvre: people left 1 comment that waits for an agent.\n")
    assert ask.call_args_list[0].args == (pickup.Reach("http://127.0.0.1:9111", "lv_o"), {"repo": "eddieland/louvre"})
    assert (nothing.exit_code, nothing.stdout) == (0, "")


def test_pending_refuses_an_origin_that_is_no_pair(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["pending", "--origin", "repo"], prog_name="louvre")

    assert result.exit_code == 2
    assert "'repo' is not KEY=VALUE" in result.stderr


def test_pending_as_a_hook_never_fails_a_session_and_speaks_copilots_json(
    runner: CliRunner,
    personal_home: Home,
) -> None:
    waiting = {"threads": [{"artifact_id": "a", "comments": [{"name": "E", "body": "Hm"}]}]}
    with (
        mock.patch.dict(os.environ, {"LOUVRE_HOME": str(personal_home.root)}),
        mock.patch.object(pickup, "reach", autospec=True, return_value=pickup.Reach("http://x", "lv")),
        mock.patch.object(pickup, "ask", autospec=True, side_effect=[waiting, {}, PersonalError("did not answer")]),
    ):
        said = runner.invoke(cli, ["pending", "--hook", "copilot"], prog_name="louvre")
        nothing = runner.invoke(cli, ["pending", "--hook", "copilot"], prog_name="louvre")
        down = runner.invoke(cli, ["pending", "--hook", "plain"], prog_name="louvre")

    assert said.exit_code == 0, said.output
    assert json.loads(said.stdout)["additionalContext"].startswith("Louvre: people left 1 comment")
    assert (nothing.exit_code, nothing.stdout) == (0, "{}\n")
    assert (down.exit_code, down.stdout, down.stderr) == (0, "", "louvre pending: did not answer\n")


def test_pair_prints_a_link_and_its_code_and_revoke_signs_out(runner: CliRunner, personal_home: Home) -> None:
    personal_home.save(Config(port=9111, login="eddie", name="Eddie", namespace="eddie", listen=("100.64.0.7",)))
    link = "http://100.64.0.7:9111/pair?code=abc"
    with (
        mock.patch.dict(os.environ, {"LOUVRE_HOME": str(personal_home.root)}),
        mock.patch.object(setup, "start_pairing", autospec=True, return_value=[link]),
        mock.patch.object(setup, "unpair", autospec=True, return_value=2),
    ):
        paired = runner.invoke(cli, ["pair"], prog_name="louvre")
        revoked = runner.invoke(cli, ["pair", "--revoke"], prog_name="louvre")

    assert paired.exit_code == 0, paired.output
    assert link in paired.stdout
    assert "█" in paired.stdout
    assert "Signed out 2 browsers" in revoked.stdout


def test_up_refuses_listen_with_local_only(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["up", "--listen", "100.64.0.7", "--local-only"], prog_name="louvre")

    assert result.exit_code == 2
    assert "opposite" in result.stderr
