"""Connecting this machine's agents to a personal instance: its MCP server, its skills, and a start-of-session check.

Each agent gets the server with a token of its own, Louvre's skill, and, where it runs one as a session starts, an
adapter that runs `louvre pending` (louvre.personal.pickup), so a new session is told on its own what people said that
waits for an agent. Nothing in an adapter is the agent's own logic: it runs the command, and the command calls
`feedback_pending`. Where an agent runs nothing at a session's start, the skill and the server's instructions say to
call `feedback_pending` first.

- **OpenCode**, checked against OpenCode 2: the server in its configuration, in the shape the file already holds (2's
  `mcp.servers`, or 1's `mcp`, which 2 reads too), and for 2 a plugin in its `plugins` directory that puts what
  waits in a session's context at its first request.
- **GitHub Copilot**, in VS Code and in its CLI: the server in each one's MCP configuration, Louvre's instructions in
  `~/.copilot/instructions`, its skill in `~/.copilot/skills`, and a `sessionStart` hook in `~/.copilot/hooks`, which
  both read.
- **Claude Code**: the server through its own command, `claude mcp add`, for every project, its skill, and a
  `SessionStart` hook in its settings.

A configuration file is edited only when it is plain JSON, which can be read and written back whole; one with comments
is left alone, and the person is shown what to add. A skill is copied where the agent reads it. OpenCode also reads
Claude Code's skills, so with both installed the skill goes to Claude Code's directory alone, and neither agent meets
it twice.
"""

import json
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, assert_never

from louvre.personal.home import PersonalError

#: The name the MCP server goes by in each agent's configuration, and its adapters' files.
SERVER: Final = "louvre"
#: Finds a program on PATH, as `shutil.which` does.
type Which = Callable[[str], str | None]
#: Changes a configuration read from a file, in place.
type Change = Callable[[dict[str, object]], None]

#: This file is louvre/personal/agents.py; bundled files sit beside the top-level package, as the built UI does.
_PACKAGE: Final = Path(__file__).resolve().parent.parent
_SKILLS: Final = (_PACKAGE / "_data" / "skills", _PACKAGE.parent.parent / "skills")
#: How long a start-of-session check may take, in seconds, before the agent's session goes on without it.
HOOK_SECONDS: Final = 10
#: What Louvre's instructions to Copilot say, where Copilot reads instructions for every session.
COPILOT_INSTRUCTIONS: Final = """\
---
applyTo: "**"
---

# Louvre

Louvre hosts pages people read and comment on, through its MCP server, `louvre`. People often comment after the
session that published a page has ended. Before you start work on artifacts published to Louvre before, call
`feedback_pending`, with your project's origin if its artifacts carry one, and answer what people said, or say why not,
before other work on those artifacts. People also edit a page itself and send the changes as a patch, in `edits` there
and in `feedback_wait`: apply its `diff`, do the rest from each op's `source`, publish, and resolve the thread. Give
every artifact you publish an origin with a `repo` pair: the repository's `owner/name`, or the directory's name outside
git. The `louvre-artifacts` skill says how to build and publish a page.
"""
#: OpenCode 2's plugin, as a template: at a session's first request, what waits goes into its context, the same text at
#: every request after, so the prompt's cached prefix holds. `__COMMAND__` is the command's argv, as JSON.
OPENCODE_PLUGIN: Final = """\
// Louvre's plugin for OpenCode 2, written by `louvre up`, which writes it again on each run: edits here are lost.
// At a session's first request it runs `louvre pending`, and puts what people said that waits for an agent in the
// session's context. When nothing waits, or Louvre does not answer, it adds nothing.
import { execFile } from "node:child_process";

const command = __COMMAND__;
const said = new Map();

function pending(directory) {
  return new Promise((resolve) => {
    execFile(command[0], command.slice(1), { cwd: directory, timeout: __TIMEOUT__ }, (error, stdout) => {
      resolve(error ? "" : String(stdout).trim());
    });
  });
}

export default {
  id: "louvre",
  async setup(ctx) {
    await ctx.session.hook("context", async (event) => {
      if (!said.has(event.sessionID)) said.set(event.sessionID, pending(ctx.directory));
      const text = await said.get(event.sessionID);
      if (text) event.system.push(text);
    });
  },
};
"""


class Agent(StrEnum):
    """An agent `louvre up` knows how to connect, by the name its token and its comments carry, in the order it does."""

    OPENCODE = "OpenCode"
    COPILOT = "Copilot"
    CLAUDE_CODE = "Claude Code"

    @property
    def programs(self) -> Sequence[str]:
        """The programs it is run as: any one on PATH means it is installed."""
        match self:
            case Agent.OPENCODE:
                return ("opencode",)
            case Agent.COPILOT:
                # Its CLI, and VS Code, whose Copilot agent reads the same instructions and hooks.
                return ("copilot", "code")
            case Agent.CLAUDE_CODE:
                return ("claude",)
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
        Those with a program on PATH.
    """
    return [agent for agent in Agent if any(which(program) for program in agent.programs)]


def connect(
    agent: Agent,
    url: str,
    secret: str,
    others: Collection[Agent] = (),
    which: Which = shutil.which,
) -> Connected:
    """Give `agent` the MCP server at `url`, with the token `secret`, Louvre's skills, and its start-of-session check.

    `others` are the other agents being connected, which decides where OpenCode's skills go; `which` finds programs.

    Returns:
        What was done, and what is left to do by hand.

    Raises:
        PersonalError: The agent refused its configuration.
    """
    match agent:
        case Agent.OPENCODE:
            return _opencode(url, secret, others, which)
        case Agent.COPILOT:
            return _copilot(url, secret, which)
        case Agent.CLAUDE_CODE:
            _claude_code(url, secret)
            skills = install_skills(Path.home() / ".claude" / "skills")
            settings = Path.home() / ".claude" / "settings.json"
            left = _edit_json(settings, _session_start(pending_command(agent, which)), private=False)
            return Connected(_done(skills, check=not left), left)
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


def pending_command(agent: Agent, which: Which = shutil.which, hook: str = "plain") -> list[str]:
    """Spell the command an agent's adapter runs as a session starts: `louvre pending`, as `agent`.

    Returns:
        Its argv: the `louvre` on PATH, by its whole path, since an agent's hooks may run with another PATH.
    """
    found = which("louvre")
    louvre = [found] if found else [sys.executable, "-m", "louvre"]
    return [*louvre, "pending", "--agent", agent.value, "--hook", hook]


def opencode_directory() -> Path:
    """Find OpenCode's configuration directory.

    Returns:
        Its path.
    """
    config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config) / "opencode"


def opencode_server(url: str, secret: str, version: int = 2) -> dict[str, object]:
    """Describe the MCP server as OpenCode's configuration names one, 2's or 1's.

    Returns:
        The entry that goes under `mcp.servers.louvre` for OpenCode 2, or `mcp.louvre` for 1.
    """
    entry: dict[str, object] = {"type": "remote", "url": f"{url}/mcp"}
    if version < 2:  # noqa: PLR2004  (OpenCode's major version)
        entry["enabled"] = True
    return entry | {"headers": _bearer(secret)}


def copilot_directory() -> Path:
    """Find Copilot's directory, which its CLI and VS Code's Copilot agent read: `COPILOT_HOME`, or `~/.copilot`.

    Returns:
        Its path.
    """
    return Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")


def vscode_user_directory() -> Path:
    """Find VS Code's user settings directory, where its user-wide `mcp.json` is.

    Returns:
        Its path.
    """
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Code" / "User"
    config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config) / "Code" / "User"


def _opencode(url: str, secret: str, others: Collection[Agent], which: Which) -> Connected:
    directory = opencode_directory()
    version = _opencode_version(which)
    # OpenCode reads ~/.claude/skills too: a copy of its own there as well would be the skill twice.
    shared = Agent.CLAUDE_CODE in others
    skills = [] if shared else install_skills(directory / "skills")
    path = directory / "opencode.json"
    if (directory / "opencode.jsonc").exists():
        path = directory / "opencode.jsonc"
    left = _edit_json(path, _opencode_mcp(url, secret, version), {"$schema": "https://opencode.ai/config.json"})
    check = version >= 2  # noqa: PLR2004  (OpenCode's major version)
    if check:
        _write(directory / "plugins" / f"{SERVER}.js", _opencode_plugin(pending_command(Agent.OPENCODE, which)))
    if left:
        return Connected("skills only" if skills else "not changed", left)
    return Connected(_done(skills, shared=shared, check=check))


def _opencode_mcp(url: str, secret: str, version: int) -> Change:
    def change(config: dict[str, object]) -> None:
        mcp = config.setdefault("mcp", {})
        if not isinstance(mcp, dict):
            raise _NotPlain
        # A file in OpenCode 2's shape keeps it, and one in 1's, which 2 reads as well, keeps 1's, so OpenCode 1 still
        # reads it; servers listed for neither yet are in the installed OpenCode's. A server of 1's named `servers`
        # has a type.
        servers = mcp.get("servers")
        if isinstance(servers, dict) and "type" not in servers:
            servers[SERVER] = opencode_server(url, secret, 2)
        elif not mcp and version >= 2:  # noqa: PLR2004  (OpenCode's major version)
            mcp["servers"] = {SERVER: opencode_server(url, secret, 2)}
        else:
            mcp[SERVER] = opencode_server(url, secret, 1)

    return change


def _opencode_version(which: Which) -> int:
    """Find the installed OpenCode's major version: 2 when it cannot be told, as it is the one Louvre is written for.

    Returns:
        The version.
    """
    program = which(Agent.OPENCODE.programs[0])
    if program is None:
        return 2
    try:
        said = subprocess.run(  # noqa: S603  (the user's own OpenCode, found on PATH)
            [program, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return 2
    major = said.strip().lstrip("v").partition(".")[0]
    return int(major) if major.isdigit() else 2


def _opencode_plugin(command: Sequence[str]) -> str:
    return OPENCODE_PLUGIN.replace("__COMMAND__", json.dumps(list(command))).replace(
        "__TIMEOUT__",
        str(HOOK_SECONDS * 1000),
    )


def _copilot(url: str, secret: str, which: Which) -> Connected:
    home = copilot_directory()
    lefts: list[str] = []
    done: list[str] = []
    if which("copilot") or home.is_dir():
        server = {"type": "http", "url": f"{url}/mcp", "headers": _bearer(secret), "tools": ["*"]}
        left = _edit_json(home / "mcp-config.json", _server_under("mcpServers", server))
        lefts.append(left)
        done.extend([] if left else ["its CLI's"])
    if which("code"):
        server = {"type": "http", "url": f"{url}/mcp", "headers": _bearer(secret)}
        left = _edit_json(vscode_user_directory() / "mcp.json", _server_under("servers", server))
        lefts.append(left)
        done.extend([] if left else ["VS Code's"])
    install_skills(home / "skills")
    _write(home / "instructions" / f"{SERVER}.instructions.md", COPILOT_INSTRUCTIONS)
    hook = {"type": "command", "command": shlex.join(pending_command(Agent.COPILOT, which, "copilot"))}
    hooks = {"version": 1, "hooks": {"sessionStart": [hook | {"timeoutSec": HOOK_SECONDS}]}}
    _write(home / "hooks" / f"{SERVER}.json", json.dumps(hooks, indent=2) + "\n")
    servers = f"MCP server in {' and '.join(done)} configuration" if done else "no MCP server"
    return Connected(f"{servers}, skill, instructions, and session check", "\n\n".join(x for x in lefts if x))


def _server_under(key: str, server: Mapping[str, object]) -> Change:
    def change(config: dict[str, object]) -> None:
        servers = config.setdefault(key, {})
        if not isinstance(servers, dict):
            raise _NotPlain
        servers[SERVER] = dict(server)

    return change


def _session_start(command: Sequence[str]) -> Change:
    """Add Claude Code's `SessionStart` hook, in place of one an earlier `louvre up` added.

    Returns:
        The change to its settings.
    """
    line = shlex.join(command)

    def change(settings: dict[str, object]) -> None:
        hooks = settings.setdefault("hooks", {})
        starts = hooks.setdefault("SessionStart", []) if isinstance(hooks, dict) else None
        if not isinstance(starts, list):
            raise _NotPlain
        kept = [group for group in starts if not _ours(group)]
        kept.append({"hooks": [{"type": "command", "command": line, "timeout": HOOK_SECONDS}]})
        starts[:] = kept

    return change


def _ours(group: object) -> bool:
    # A hook group `louvre up` added runs `louvre pending` by the program's own name, or `python -m louvre pending`.
    if not isinstance(group, dict):
        return False
    hooks = group.get("hooks")
    return isinstance(hooks, list) and any(
        isinstance(hook, dict) and _runs_pending(str(hook.get("command", ""))) for hook in hooks
    )


def _runs_pending(command: str) -> bool:
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    program = [*argv[:1], *argv[1:3]] if argv[1:2] == ["-m"] else argv[:1]
    louvre = Path(program[0]).name == "louvre" if len(program) == 1 else program[1:] == ["-m", "louvre"]
    return louvre and argv[len(program) : len(program) + 2] == ["pending", "--agent"]


def _done(skills: Collection[str], *, shared: bool = False, check: bool = False) -> str:
    if shared:
        said = "MCP server, and Claude Code's skills"
    else:
        said = "MCP server and skill" + ("s" if len(skills) > 1 else "") if skills else "MCP server"
    return f"{said}, and session check" if check else said


def _claude_code(url: str, secret: str) -> None:
    program = Agent.CLAUDE_CODE.programs[0]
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


class _NotPlain(Exception):  # noqa: N818  (not an error: the file is the person's to edit)
    """A configuration holds what Louvre will not rewrite."""


def _edit_json(path: Path, change: Change, new: Mapping[str, object] | None = None, *, private: bool = True) -> str:
    """Change a JSON configuration file, if it is one Louvre can rewrite whole, keeping what else it holds.

    `new` is what a file made new starts with; a `private` file holds a token, so only its owner may read it.

    Returns:
        Empty when it was changed; otherwise what the person must add themselves, and where.
    """
    config: dict[str, object] | None = dict(new or {})
    if path.suffix == ".jsonc":
        config = None
    elif path.exists():
        config = _read_json(path)
    shown: dict[str, object] = {}
    change(shown)
    if config is not None:
        try:
            change(config)
        except _NotPlain:
            config = None
    if config is None:
        snippet = json.dumps(shown, indent=2)
        return f"{path} has comments or is not plain JSON, so it was left as it is. Add this to it:\n{snippet}"
    _write(path, json.dumps(config, indent=2) + "\n")
    if private:
        path.chmod(0o600)
    return ""


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _bearer(secret: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {secret}"}


def _read_json(path: Path) -> dict[str, object] | None:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None
