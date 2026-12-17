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
#: The MCP server as OpenCode's configuration names it.
SERVER: Final = {
    "type": "remote",
    "url": f"{URL}/mcp",
    "enabled": True,
    "headers": {"Authorization": f"Bearer {SECRET}"},
}


def test_an_agent_is_installed_when_its_program_is_on_path() -> None:
    assert agents.installed({"opencode": "/usr/bin/opencode"}.get) == [Agent.OPENCODE]
    assert agents.installed({}.get) == []


def test_louvre_ships_its_artifacts_skill() -> None:
    assert [skill.name for skill in agents.skills()] == ["louvre-artifacts"]


def test_claude_code_gets_the_server_for_every_project_and_the_skill(tmp_path: Path) -> None:
    done = agents.subprocess.CompletedProcess[str]([], 0, "", "")
    with (
        mock.patch.object(agents.subprocess, "run", autospec=True, return_value=done) as run,
        mock.patch.object(agents.Path, "home", autospec=True, return_value=tmp_path),
    ):
        connected = agents.connect(Agent.CLAUDE_CODE, URL, SECRET)

    assert connected == Connected("MCP server and skill")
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


def test_opencode_gets_a_configuration_when_it_has_none(tmp_path: Path) -> None:
    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        connected = agents.connect(Agent.OPENCODE, URL, SECRET)

    config = json.loads((tmp_path / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    assert connected == Connected("MCP server and skill")
    assert config == {"$schema": "https://opencode.ai/config.json", "mcp": {"louvre": SERVER}}
    assert (tmp_path / "opencode" / "skills" / "louvre-artifacts" / "SKILL.md").is_file()


def test_opencodes_configuration_keeps_what_it_held(tmp_path: Path) -> None:
    path = tmp_path / "opencode" / "opencode.json"
    path.parent.mkdir()
    path.write_text('{"model": "anthropic/claude", "mcp": {"other": {"type": "local", "command": ["x"]}}}', "utf-8")

    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        agents.connect(Agent.OPENCODE, URL, "lvt_old")
        agents.connect(Agent.OPENCODE, URL, SECRET)

    assert json.loads(path.read_text(encoding="utf-8")) == {
        "model": "anthropic/claude",
        "mcp": {"other": {"type": "local", "command": ["x"]}, "louvre": SERVER},
    }


def test_with_claude_code_too_opencode_reads_its_skills(tmp_path: Path) -> None:
    with mock.patch.dict(agents.os.environ, {"XDG_CONFIG_HOME": str(tmp_path)}):
        connected = agents.connect(Agent.OPENCODE, URL, SECRET, [Agent.CLAUDE_CODE])

    assert connected == Connected("MCP server, and Claude Code's skills")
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
        connected = agents.connect(Agent.OPENCODE, URL, SECRET, [Agent.CLAUDE_CODE])

    assert path.read_text(encoding="utf-8") == text
    assert connected.done == "not changed"
    assert str(path) in connected.left
    assert json.loads(connected.left.partition(":\n")[2]) == {"mcp": {"louvre": SERVER}}
