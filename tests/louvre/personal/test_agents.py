import json
from pathlib import Path
from typing import Final
from unittest import mock

import pytest

from louvre.personal import agents
from louvre.personal.agents import Agent, Connected
from louvre.personal.home import PersonalError

URL: Final = "http://127.0.0.1:8437"
SECRET: Final = "lvt_secret"  # noqa: S105  (a test's)
MCP: Final = f"{URL}/mcp"
HEADER: Final = f"Authorization: Bearer {SECRET}"
#: The MCP server as OpenCode 1's configuration names it, and as 2's does.
SERVER: Final = {
    "type": "remote",
    "url": f"{URL}/mcp",
    "enabled": True,
    "headers": {"Authorization": f"Bearer {SECRET}"},
}
SERVER_2: Final = {"type": "remote", "url": f"{URL}/mcp", "headers": {"Authorization": f"Bearer {SECRET}"}}
#: Where `louvre` is, on the tests' PATH.
LOUVRE: Final = "/opt/uv/bin/louvre"
#: A PATH with louvre on it, and no agent.
WHICH: Final = {"louvre": LOUVRE}.get
#: OpenCode 1, installed.
OPENCODE_1: Final = {"louvre": LOUVRE, "opencode": "/usr/bin/opencode"}.get


def test_an_agent_is_installed_when_its_program_is_on_path() -> None:
    assert agents.installed({"opencode": "/usr/bin/opencode"}.get) == [Agent.OPENCODE]
    assert agents.installed({"code": "/usr/bin/code", "claude": "/usr/bin/claude"}.get) == [
        Agent.COPILOT,
        Agent.CLAUDE_CODE,
    ]
    assert agents.installed({}.get) == []


def test_louvre_ships_its_artifacts_skill() -> None:
    assert [skill.name for skill in agents.skills()] == ["louvre-artifacts"]


def test_claude_code_gets_the_server_for_every_project_and_the_skill(tmp_path: Path) -> None:
    done = agents.subprocess.CompletedProcess[str]([], 0, "", "")
    with (
        mock.patch.object(agents.subprocess, "run", autospec=True, return_value=done) as run,
        mock.patch.object(agents.Path, "home", autospec=True, return_value=tmp_path),
    ):
        connected = agents.connect(Agent.CLAUDE_CODE, URL, SECRET, which=WHICH)

    assert connected == Connected("MCP server and skill, and session check")
    assert [call.args[0] for call in run.call_args_list] == [
        ["claude", "mcp", "remove", "--scope", "user", "louvre"],
        ["claude", "mcp", "add", "--scope", "user", "--transport", "http", "louvre", MCP, "--header", HEADER],
    ]
    assert (tmp_path / ".claude" / "skills" / "louvre-artifacts" / "SKILL.md").is_file()


def test_a_refusal_of_claude_codes_is_passed_on(tmp_path: Path) -> None:
    refused = agents.subprocess.CompletedProcess[str]([], 1, "", "no such scope\n")
    with (
        mock.patch.object(agents.subprocess, "run", autospec=True, return_value=refused),
        pytest.raises(PersonalError, match="no such scope"),
    ):
        agents.connect(Agent.CLAUDE_CODE, URL, SECRET)


def test_opencode_gets_a_configuration_in_2s_shape_and_its_plugin_when_it_has_none(tmp_path: Path) -> None:
    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        connected = agents.connect(Agent.OPENCODE, URL, SECRET, which=WHICH)

    config = json.loads((tmp_path / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    plugin = (tmp_path / "opencode" / "plugins" / "louvre.js").read_text(encoding="utf-8")
    assert connected == Connected("MCP server and skill, and session check")
    assert config == {"$schema": "https://opencode.ai/config.json", "mcp": {"servers": {"louvre": SERVER_2}}}
    assert f'const command = ["{LOUVRE}", "pending", "--agent", "OpenCode", "--hook", "plain"];' in plugin
    assert 'id: "louvre"' in plugin
    assert "timeout: 10000" in plugin
    assert (tmp_path / "opencode" / "skills" / "louvre-artifacts" / "SKILL.md").is_file()


def test_opencode_1_gets_1s_shape_and_no_plugin(tmp_path: Path) -> None:
    said = agents.subprocess.CompletedProcess[str]([], 0, "1.14.2\n", "")
    with (
        mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}),
        mock.patch.object(agents.subprocess, "run", autospec=True, return_value=said) as run,
    ):
        connected = agents.connect(Agent.OPENCODE, URL, SECRET, which=OPENCODE_1)

    config = json.loads((tmp_path / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    assert run.call_args.args[0] == ["/usr/bin/opencode", "--version"]
    assert connected == Connected("MCP server and skill")
    assert config["mcp"] == {"louvre": SERVER}
    assert not (tmp_path / "opencode" / "plugins").exists()


def test_opencode_2s_shape_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "opencode" / "opencode.json"
    path.parent.mkdir()
    path.write_text('{"mcp": {"servers": {"other": {"type": "local", "command": ["x"]}}}}', "utf-8")

    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        agents.connect(Agent.OPENCODE, URL, SECRET, which=WHICH)

    servers = {"other": {"type": "local", "command": ["x"]}, "louvre": SERVER_2}
    assert json.loads(path.read_text(encoding="utf-8")) == {"mcp": {"servers": servers}}


def test_opencodes_configuration_keeps_what_it_held(tmp_path: Path) -> None:
    path = tmp_path / "opencode" / "opencode.json"
    path.parent.mkdir()
    path.write_text('{"model": "anthropic/claude", "mcp": {"other": {"type": "local", "command": ["x"]}}}', "utf-8")

    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        agents.connect(Agent.OPENCODE, URL, "lvt_old", which=WHICH)
        agents.connect(Agent.OPENCODE, URL, SECRET, which=WHICH)

    assert json.loads(path.read_text(encoding="utf-8")) == {
        "model": "anthropic/claude",
        "mcp": {"other": {"type": "local", "command": ["x"]}, "louvre": SERVER},
    }


def test_with_claude_code_too_opencode_reads_its_skills(tmp_path: Path) -> None:
    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        connected = agents.connect(Agent.OPENCODE, URL, SECRET, [Agent.CLAUDE_CODE], which=WHICH)

    assert connected == Connected("MCP server, and Claude Code's skills, and session check")
    assert not (tmp_path / "opencode" / "skills").exists()


@pytest.mark.parametrize(
    ("name", "text"),
    [("opencode.jsonc", '{\n  // mine\n  "model": "x"\n}\n'), ("opencode.json", "{ not json"), ("opencode.json", "[]")],
)
def test_a_configuration_louvre_cannot_rewrite_is_left_alone(tmp_path: Path, name: str, text: str) -> None:
    path = tmp_path / "opencode" / name
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")

    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        connected = agents.connect(Agent.OPENCODE, URL, SECRET, [Agent.CLAUDE_CODE], which=WHICH)

    assert path.read_text(encoding="utf-8") == text
    assert connected.done == "not changed"
    assert str(path) in connected.left
    assert json.loads(connected.left.partition(":\n")[2]) == {"mcp": {"servers": {"louvre": SERVER_2}}}


def test_claude_codes_session_check_replaces_the_one_an_earlier_run_added(tmp_path: Path) -> None:
    settings = tmp_path / ".claude" / "settings.json"
    settings.parent.mkdir()
    theirs = {"hooks": [{"type": "command", "command": "echo hi"}]}
    settings.write_text(json.dumps({"model": "opus", "hooks": {"SessionStart": [theirs]}}), "utf-8")
    done = agents.subprocess.CompletedProcess[str]([], 0, "", "")
    with (
        mock.patch.object(agents.subprocess, "run", autospec=True, return_value=done),
        mock.patch.object(agents.Path, "home", autospec=True, return_value=tmp_path),
    ):
        agents.connect(Agent.CLAUDE_CODE, URL, SECRET, which=WHICH)
        agents.connect(Agent.CLAUDE_CODE, URL, SECRET, which=WHICH)

    ours = {"type": "command", "command": f"{LOUVRE} pending --agent 'Claude Code' --hook plain", "timeout": 10}
    assert json.loads(settings.read_text(encoding="utf-8")) == {
        "model": "opus",
        "hooks": {"SessionStart": [theirs, {"hooks": [ours]}]},
    }


def test_copilot_gets_the_server_in_its_cli_and_vs_code_its_instructions_and_its_session_check(
    tmp_path: Path,
) -> None:
    copilot, config = tmp_path / "copilot", tmp_path / "config"
    which = {"louvre": LOUVRE, "copilot": "/usr/bin/copilot", "code": "/usr/bin/code"}.get
    with (
        mock.patch.dict(agents.os.environ, {"COPILOT_HOME": str(copilot), "XDG_CONFIG_HOME": str(config)}),
        mock.patch.object(agents.sys, "platform", "linux"),
    ):
        connected = agents.connect(Agent.COPILOT, URL, SECRET, which=which)

    bearer = {"Authorization": f"Bearer {SECRET}"}
    assert connected == Connected(
        "MCP server in its CLI's and VS Code's configuration, skill, instructions, and session check",
    )
    assert json.loads((copilot / "mcp-config.json").read_text(encoding="utf-8")) == {
        "mcpServers": {"louvre": {"type": "http", "url": MCP, "headers": bearer, "tools": ["*"]}},
    }
    assert json.loads((config / "Code" / "User" / "mcp.json").read_text(encoding="utf-8")) == {
        "servers": {"louvre": {"type": "http", "url": MCP, "headers": bearer}},
    }
    assert json.loads((copilot / "hooks" / "louvre.json").read_text(encoding="utf-8")) == {
        "version": 1,
        "hooks": {
            "sessionStart": [
                {"type": "command", "command": f"{LOUVRE} pending --agent Copilot --hook copilot", "timeoutSec": 10},
            ],
        },
    }
    assert "feedback_pending" in (copilot / "instructions" / "louvre.instructions.md").read_text(encoding="utf-8")
    assert (copilot / "skills" / "louvre-artifacts" / "SKILL.md").is_file()


def test_vs_codes_configuration_with_comments_is_left_alone(tmp_path: Path) -> None:
    mcp = tmp_path / "config" / "Code" / "User" / "mcp.json"
    mcp.parent.mkdir(parents=True)
    mcp.write_text('{\n  // mine\n  "servers": {}\n}\n', encoding="utf-8")
    with (
        mock.patch.dict(
            agents.os.environ,
            {"COPILOT_HOME": str(tmp_path / "copilot"), "XDG_CONFIG_HOME": str(tmp_path / "config")},
        ),
        mock.patch.object(agents.sys, "platform", "linux"),
    ):
        connected = agents.connect(Agent.COPILOT, URL, SECRET, which={"code": "/usr/bin/code"}.get)

    assert connected.done.startswith("no MCP server, ")
    assert str(mcp) in connected.left


def test_a_hook_of_the_persons_own_that_mentions_louvre_is_kept(tmp_path: Path) -> None:
    settings = tmp_path / ".claude" / "settings.json"
    settings.parent.mkdir()
    theirs = {"hooks": [{"type": "command", "command": "echo 'louvre pending --agent x'"}]}
    settings.write_text(json.dumps({"hooks": {"SessionStart": [theirs]}}), "utf-8")
    done = agents.subprocess.CompletedProcess[str]([], 0, "", "")
    with (
        mock.patch.object(agents.subprocess, "run", autospec=True, return_value=done),
        mock.patch.object(agents.Path, "home", autospec=True, return_value=tmp_path),
    ):
        agents.connect(Agent.CLAUDE_CODE, URL, SECRET, which={}.get)

    starts = json.loads(settings.read_text(encoding="utf-8"))["hooks"]["SessionStart"]
    assert starts[0] == theirs
    assert starts[1]["hooks"][0]["command"].endswith("-m louvre pending --agent 'Claude Code' --hook plain")
