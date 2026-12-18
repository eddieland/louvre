"""Connecting the agents on this machine to a personal instance: its MCP server, and the skills that go with it.

Claude Code is told through its own command, `claude mcp add`, for every project of the user's. OpenCode has no such
command for a server with a header, so its configuration file is edited: only when it is plain JSON, which can be
read and written back whole; one with comments is left alone, and the person is shown what to add.

A skill is copied where the agent reads it. OpenCode also reads Claude Code's skills, so with both installed the skill
goes to Claude Code's directory alone, and neither agent meets it twice.
"""

import json
import os
import shutil
import subprocess
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, assert_never

from louvre.personal.home import PersonalError

#: The name the MCP server goes by in each agent's configuration.
SERVER: Final = "louvre"
#: Finds a program on PATH, as `shutil.which` does.
type Which = Callable[[str], str | None]

#: This file is louvre/personal/agents.py; bundled files sit beside the top-level package, as the built UI does.
_PACKAGE: Final = Path(__file__).resolve().parent.parent
_SKILLS: Final = (_PACKAGE / "_data" / "skills", _PACKAGE.parent.parent / "skills")


class Agent(StrEnum):
    """An agent `louvre up` knows how to connect, by the name its token and its comments carry."""

    CLAUDE_CODE = "Claude Code"
    OPENCODE = "OpenCode"

    @property
    def program(self) -> str:
        """The program it is run as."""
        match self:
            case Agent.CLAUDE_CODE:
                return "claude"
            case Agent.OPENCODE:
                return "opencode"
            case _:
                assert_never(self)


@dataclass(frozen=True)
class Connected:
    """What connecting an agent did."""

    #: What was set up, in a few words.
    done: str
    #: What is left for the person to do by hand, with what to paste; empty when nothing is.
    left: str = ""


def installed(which: Which = shutil.which) -> list[Agent]:
    """Find the agents installed on this machine.

    Returns:
        Those whose program is on PATH.
    """
    return [agent for agent in Agent if which(agent.program)]


def connect(agent: Agent, url: str, secret: str, others: Collection[Agent] = ()) -> Connected:
    """Give `agent` the MCP server at `url`, with the token `secret`, and Louvre's skills.

    `others` are the other agents being connected, which decides where OpenCode's skills go.

    Returns:
        What was done, and what is left to do by hand.

    Raises:
        PersonalError: The agent refused its configuration.
    """
    match agent:
        case Agent.CLAUDE_CODE:
            _claude_code(url, secret)
            skills = install_skills(Path.home() / ".claude" / "skills")
            return Connected(_done(skills))
        case Agent.OPENCODE:
            # OpenCode reads ~/.claude/skills too: a copy of its own there as well would be the skill twice.
            shared = Agent.CLAUDE_CODE in others
            skills = [] if shared else install_skills(opencode_directory() / "skills")
            left = _opencode(opencode_directory(), url, secret)
            if left:
                return Connected("skills only" if skills else "not changed", left)
            return Connected(_done(skills, shared=shared))
        case _:
            assert_never(agent)


def install_skills(directory: Path) -> list[str]:
    """Copy each skill Louvre ships into `directory`, over the copy an earlier version left.

    Returns:
        The names of the skills copied.
    """
    names: list[str] = []
    for skill in skills():
        shutil.copytree(skill, directory / skill.name, dirs_exist_ok=True)
        names.append(skill.name)
    return names


def skills() -> Iterator[Path]:
    """Find the skills this installation ships: bundled in a wheel, or in `skills/` in a checkout.

    Yields:
        Each skill's directory.
    """
    root = next((candidate for candidate in _SKILLS if candidate.is_dir()), None)
    if root is not None:
        yield from sorted(path.parent for path in root.glob("*/SKILL.md"))


def opencode_directory() -> Path:
    """Find OpenCode's configuration directory.

    Returns:
        Its path.
    """
    config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config) / "opencode"


def opencode_server(url: str, secret: str) -> dict[str, object]:
    """Describe the MCP server as OpenCode's configuration names one.

    Returns:
        The entry that goes under `mcp.louvre`.
    """
    return {"type": "remote", "url": f"{url}/mcp", "enabled": True, "headers": {"Authorization": f"Bearer {secret}"}}


def _done(skills: Collection[str], *, shared: bool = False) -> str:
    if shared:
        return "MCP server, and Claude Code's skills"
    return "MCP server and skill" + ("s" if len(skills) > 1 else "") if skills else "MCP server"


def _claude_code(url: str, secret: str) -> None:
    program = Agent.CLAUDE_CODE.program
    # Removed first, so an earlier run's server, with a token since replaced, is not in the way of this one.
    subprocess.run(  # noqa: S603  (the user's own Claude Code, found on PATH)
        [program, "mcp", "remove", "--scope", "user", SERVER],
        capture_output=True,
        check=False,
    )
    header = f"Authorization: Bearer {secret}"
    added = subprocess.run(  # noqa: S603  (as above)
        [program, "mcp", "add", "--scope", "user", "--transport", "http", SERVER, f"{url}/mcp", "--header", header],
        capture_output=True,
        text=True,
        check=False,
    )
    if added.returncode != 0:
        said = (added.stderr or added.stdout).strip() or f"exit status {added.returncode}"
        raise PersonalError(f"`claude mcp add` failed: {said}")


def _opencode(directory: Path, url: str, secret: str) -> str:
    """Add the server to OpenCode's configuration, if it is a file Louvre can rewrite whole.

    Returns:
        Empty when it was added; otherwise what the person must add themselves, and where.
    """
    path = directory / "opencode.json"
    commented = directory / "opencode.jsonc"
    entry = opencode_server(url, secret)
    config: dict[str, object] | None = {"$schema": "https://opencode.ai/config.json"}
    if commented.exists():
        path, config = commented, None
    elif path.exists():
        config = _read_json(path)
    servers = None if config is None else config.setdefault("mcp", {})
    if config is None or not isinstance(servers, dict):
        snippet = json.dumps({"mcp": {SERVER: entry}}, indent=2)
        return f"{path} has comments or is not plain JSON, so it was left as it is. Add this to it:\n{snippet}"
    servers[SERVER] = entry
    directory.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    # It holds a token now.
    path.chmod(0o600)
    return ""


def _read_json(path: Path) -> dict[str, object] | None:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None
