"""The daemon as a service of its owner's: started when they log in, restarted if it dies, with no root.

On macOS it is a launchd agent, on Linux a systemd user service, each a small file in the user's own configuration
that names one command, `python -m louvre daemon`. Where neither is to be had (a container, WSL without systemd) it is
a process started in the background, which runs until the machine restarts and `louvre up` starts again.
"""

import os
import plistlib
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Final, assert_never

from louvre.personal import home as home_
from louvre.personal.home import Home, PersonalError

#: The launchd agent's label, and its file's name.
LABEL: Final = "io.github.eddieland.louvre"
#: The systemd unit's name.
UNIT: Final = "louvre.service"
#: Runs its arguments as a command in a session of its own, and exits without waiting for it.
_DETACH: Final = "import os, sys; os.fork() and os._exit(0); os.setsid(); os.execv(sys.argv[1], sys.argv[1:])"
#: How long a service may take to stop, in seconds.
STOP_DEADLINE: Final = 30.0


class Kind(StrEnum):
    """How the daemon is kept running on this machine."""

    LAUNCHD = "launchd"
    SYSTEMD = "systemd"
    PROCESS = "process"

    @property
    def described(self) -> str:
        """What it is, in a few words, for the person reading `louvre up`."""
        match self:
            case Kind.LAUNCHD:
                return "launchd agent, started at login"
            case Kind.SYSTEMD:
                return "systemd user service, started at login"
            case Kind.PROCESS:
                return "background process, until this machine restarts"
            case _:
                assert_never(self)


def detect() -> Kind:
    """Find how this machine keeps a user's service running.

    Returns:
        The kind.
    """
    if sys.platform == "darwin" and shutil.which("launchctl"):
        return Kind.LAUNCHD
    # A user's systemd answers only where one runs for them: not in a container, nor over a bare `su`.
    if shutil.which("systemctl") and _run(["systemctl", "--user", "show-environment"]).returncode == 0:
        return Kind.SYSTEMD
    return Kind.PROCESS


def command() -> list[str]:
    """Name the daemon's command, by this Python's own path, so it needs no PATH.

    Returns:
        The command and its arguments.
    """
    return [sys.executable, "-m", "louvre", "daemon"]


def start(home: Home, kind: Kind, argv: Sequence[str] | None = None) -> None:
    """Install the service and start it, stopping the one that runs first: `louvre up` again is an upgrade.

    Raises:
        PersonalError: The machine's service manager refused it.
    """
    argv = command() if argv is None else argv
    stop(home, kind)
    home.prepare()
    match kind:
        case Kind.LAUNCHD:
            path = launchd_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(launchd_plist(home, argv))
            _must(["launchctl", "bootstrap", _launchd_domain(), str(path)])
        case Kind.SYSTEMD:
            path = systemd_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(systemd_unit(home, argv), encoding="utf-8")
            _must(["systemctl", "--user", "daemon-reload"])
            _must(["systemctl", "--user", "enable", "--now", UNIT])
        case Kind.PROCESS:
            with home.log.open("ab") as log:
                # Through a process that forks and exits, so the daemon is no child of this one: it outlives the
                # terminal `louvre up` ran in, in a session of its own, and is nobody's to wait for when it ends.
                subprocess.run(  # noqa: S603  (this Python, by its own path)
                    [sys.executable, "-c", _DETACH, *argv],
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    env={**os.environ, home_.ENV: str(home.root)},
                    check=True,
                )
        case _:
            assert_never(kind)


def stop(home: Home, kind: Kind) -> bool:
    """Stop the service and take its file away, so it does not start again at login. The data stays.

    Returns:
        Whether it was running.

    Raises:
        PersonalError: It did not stop in time.
    """
    was = running(home, kind)
    match kind:
        case Kind.LAUNCHD:
            _run(["launchctl", "bootout", f"{_launchd_domain()}/{LABEL}"])
            launchd_file().unlink(missing_ok=True)
        case Kind.SYSTEMD:
            if systemd_file().exists():
                _run(["systemctl", "--user", "disable", "--now", UNIT])
                systemd_file().unlink()
                _run(["systemctl", "--user", "daemon-reload"])
        case Kind.PROCESS:
            pid = _pid(home)
            if pid is not None:
                os.kill(pid, signal.SIGTERM)
        case _:
            assert_never(kind)
    # launchd's bootout returns before the agent is gone, and a signal before the process is.
    deadline = time.monotonic() + STOP_DEADLINE
    while running(home, kind):
        if time.monotonic() > deadline:
            raise PersonalError(f"louvre's daemon did not stop within {STOP_DEADLINE:.0f} seconds: see {home.log}")
        time.sleep(0.1)
    return was


def running(home: Home, kind: Kind) -> bool:
    """Say whether the service runs.

    Returns:
        True when it does.
    """
    match kind:
        case Kind.LAUNCHD:
            return _run(["launchctl", "print", f"{_launchd_domain()}/{LABEL}"]).returncode == 0
        case Kind.SYSTEMD:
            return _run(["systemctl", "--user", "is-active", "--quiet", UNIT]).returncode == 0
        case Kind.PROCESS:
            return _pid(home) is not None
        case _:
            assert_never(kind)


def launchd_file() -> Path:
    """Find where the launchd agent's file goes.

    Returns:
        Its path.
    """
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def launchd_plist(home: Home, argv: Sequence[str]) -> bytes:
    """Write the launchd agent: run at login, kept alive, its output in the instance's log.

    Returns:
        The property list.
    """
    return plistlib.dumps(
        {
            "Label": LABEL,
            "ProgramArguments": [*argv],
            "EnvironmentVariables": {home_.ENV: str(home.root)},
            "RunAtLoad": True,
            "KeepAlive": True,
            "ProcessType": "Background",
            "StandardOutPath": str(home.log),
            "StandardErrorPath": str(home.log),
        },
    )


def systemd_file() -> Path:
    """Find where the systemd user unit goes.

    Returns:
        Its path.
    """
    config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(config) / "systemd" / "user" / UNIT


def systemd_unit(home: Home, argv: Sequence[str]) -> str:
    """Write the systemd user unit: started at login, restarted if it fails, its output in the instance's log.

    Returns:
        The unit file.
    """
    return (
        "[Unit]\n"
        "Description=Louvre, a personal instance\n"
        "Documentation=https://github.com/eddieland/louvre\n"
        "\n"
        "[Service]\n"
        f"ExecStart={' '.join(_systemd_quoted(argument, command=True) for argument in argv)}\n"
        f"Environment={_systemd_quoted(f'{home_.ENV}={home.root}')}\n"
        "Restart=on-failure\n"
        "RestartSec=2\n"
        f"StandardOutput=append:{home.log}\n"
        f"StandardError=append:{home.log}\n"
        "\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


def _systemd_quoted(argument: str, *, command: bool = False) -> str:
    escaped = argument.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    # Only a command line expands `$`.
    return f'"{escaped.replace("$", "$$") if command else escaped}"'


def _launchd_domain() -> str:
    return f"gui/{os.getuid()}"


def _pid(home: Home) -> int | None:
    # The daemon's process id, from its file, if that process still runs.
    try:
        pid = int(home.pid_file.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        return None
    return pid


def _must(argv: Sequence[str]) -> None:
    done = _run(argv)
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip() or f"exit status {done.returncode}"
        raise PersonalError(f"`{' '.join(argv)}` failed: {said}")


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    # The machine's own service manager, found on PATH as a person's shell finds it.
    return subprocess.run([*argv], capture_output=True, text=True, check=False)  # noqa: S603
