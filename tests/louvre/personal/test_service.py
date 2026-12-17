import plistlib
import sys
import time
from pathlib import Path
from typing import Final
from unittest import mock

from louvre.personal import service
from louvre.personal.home import Home
from louvre.personal.service import Kind

#: A daemon's stand-in: writes its process id where the daemon does, then waits to be stopped.
STAND_IN: Final = (
    "import os, pathlib, time;"
    " pathlib.Path(os.environ['LOUVRE_HOME'], 'louvre.pid').write_text(str(os.getpid()));"
    " time.sleep(60)"
)


def test_the_daemons_command_is_this_pythons_own() -> None:
    assert service.command() == [sys.executable, "-m", "louvre", "daemon"]


def test_the_launchd_agent_runs_at_login_and_is_kept_alive(personal_home: Home) -> None:
    agent = plistlib.loads(service.launchd_plist(personal_home, ["/venv/bin/python", "-m", "louvre", "daemon"]))

    assert agent == {
        "Label": "io.github.eddieland.louvre",
        "ProgramArguments": ["/venv/bin/python", "-m", "louvre", "daemon"],
        "EnvironmentVariables": {"LOUVRE_HOME": str(personal_home.root)},
        "RunAtLoad": True,
        "KeepAlive": True,
        "ProcessType": "Background",
        "StandardOutPath": str(personal_home.log),
        "StandardErrorPath": str(personal_home.log),
    }


def test_the_systemd_unit_quotes_a_path_with_a_space_a_percent_or_a_dollar() -> None:
    home = Home(Path("/home/ana/My $Data/100%/louvre"))

    unit = service.systemd_unit(home, ["/opt/my $tools/python", "-m", "louvre", "daemon"])

    assert 'ExecStart="/opt/my $$tools/python" "-m" "louvre" "daemon"\n' in unit
    assert 'Environment="LOUVRE_HOME=/home/ana/My $Data/100%%/louvre"\n' in unit
    assert "Restart=on-failure\n" in unit
    assert "WantedBy=default.target\n" in unit


def test_a_machine_with_no_service_manager_keeps_a_background_process() -> None:
    with (
        mock.patch.object(service.sys, "platform", "linux"),
        mock.patch.object(service.shutil, "which", autospec=True, return_value=None),
    ):
        assert service.detect() is Kind.PROCESS


def test_a_background_process_is_started_and_stopped(personal_home: Home) -> None:
    assert not service.running(personal_home, Kind.PROCESS)

    service.start(personal_home, Kind.PROCESS, [sys.executable, "-c", STAND_IN])
    deadline = time.monotonic() + 15
    while not service.running(personal_home, Kind.PROCESS):
        assert time.monotonic() < deadline, "the stand-in did not start"
        time.sleep(0.02)

    assert service.stop(personal_home, Kind.PROCESS)
    assert not service.running(personal_home, Kind.PROCESS)
    assert not service.stop(personal_home, Kind.PROCESS)


def test_a_systemd_service_is_enabled_and_then_taken_away(personal_home: Home, tmp_path: Path) -> None:
    said: list[list[str]] = []

    def run(argv: list[str]) -> service.subprocess.CompletedProcess[str]:
        said.append(argv)
        # Not active: before it is started, and after it is disabled.
        return service.subprocess.CompletedProcess(argv, 3 if "is-active" in argv else 0, "", "")

    with (
        mock.patch.object(service, "_run", autospec=True, side_effect=run),
        mock.patch.dict(service.os.environ, {"XDG_CONFIG_HOME": str(tmp_path / "config")}),
    ):
        service.start(personal_home, Kind.SYSTEMD, ["/venv/bin/python", "-m", "louvre", "daemon"])
        unit = service.systemd_file()
        installed = unit.read_text(encoding="utf-8")
        service.stop(personal_home, Kind.SYSTEMD)

    assert unit == tmp_path / "config" / "systemd" / "user" / "louvre.service"
    assert 'ExecStart="/venv/bin/python" "-m" "louvre" "daemon"' in installed
    assert not unit.exists()
    assert ["systemctl", "--user", "enable", "--now", "louvre.service"] in said
    assert ["systemctl", "--user", "disable", "--now", "louvre.service"] in said


def test_a_launchd_agent_is_bootstrapped_and_then_booted_out(personal_home: Home, tmp_path: Path) -> None:
    said: list[list[str]] = []

    def run(argv: list[str]) -> service.subprocess.CompletedProcess[str]:
        said.append(argv)
        return service.subprocess.CompletedProcess(argv, 113 if "print" in argv else 0, "", "")

    with (
        mock.patch.object(service, "_run", autospec=True, side_effect=run),
        mock.patch.object(service.Path, "home", autospec=True, return_value=tmp_path),
    ):
        service.start(personal_home, Kind.LAUNCHD, ["/venv/bin/python", "-m", "louvre", "daemon"])
        agent = service.launchd_file()
        installed = plistlib.loads(agent.read_bytes())
        service.stop(personal_home, Kind.LAUNCHD)

    domain = f"gui/{service.os.getuid()}"
    assert agent == tmp_path / "Library" / "LaunchAgents" / "io.github.eddieland.louvre.plist"
    assert installed["ProgramArguments"] == ["/venv/bin/python", "-m", "louvre", "daemon"]
    assert not agent.exists()
    assert ["launchctl", "bootstrap", domain, str(agent)] in said
    assert ["launchctl", "bootout", f"{domain}/io.github.eddieland.louvre"] in said
