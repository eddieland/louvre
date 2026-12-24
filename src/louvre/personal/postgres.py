"""The Postgres a personal instance runs for itself, so its owner installs none (D007).

Louvre downloads one pinned build of Postgres for the machine, from Maven Central, where the embedded-postgres
project (github.com/zonkyio/embedded-postgres-binaries) publishes them, and holds the download to a hash written here:
what runs is the build this source names, or nothing. It is unpacked under the instance's directory, touches no
Postgres the machine already has, and listens on a socket in a directory only the owner may enter, never on a port, so
it needs no password and no other user or program on the network reaches it.

The daemon starts it before the web app and stops it after (louvre.personal.daemon).
"""

import hashlib
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from typing import Final

from psycopg import conninfo

from louvre.personal.home import Home, PersonalError

#: The build's version: Postgres 17, as the tests run against (CI's `postgres:17`).
VERSION: Final = "17.12.0"
#: Where the builds are published.
REPOSITORY: Final = "https://repo1.maven.org/maven2/io/zonky/test/postgres"
#: The database's superuser, and the database Louvre's tables are in: the one `initdb` makes.
USER: Final = "louvre"
DATABASE: Final = "postgres"
#: The longest path a socket may have, on the systems Louvre runs on, less room for the socket's own name.
MAX_SOCKET_DIRECTORY: Final = 85
#: How much of a download is read at a time.
CHUNK: Final = 1 << 16
#: How long after a download fails it is tried once more, in seconds: the repository has answered 404 for a build it
#: served a moment later.
RETRY_AFTER: Final = 2.0


@dataclass(frozen=True)
class Build:
    """A published build of Postgres for one kind of machine."""

    #: The artifact's platform, as the repository names it, such as `linux-amd64`.
    platform: str
    #: The sha256 of its jar, which the download must match.
    sha256: str

    @property
    def url(self) -> str:
        """Where its jar is."""
        name = f"embedded-postgres-binaries-{self.platform}"
        return f"{REPOSITORY}/{name}/{VERSION}/{name}-{VERSION}.jar"


#: The build for each system and processor Louvre runs on, as `sys.platform` and `platform.machine()` name them.
BUILDS: Final[Mapping[tuple[str, str], Build]] = {
    ("linux", "x86_64"): Build("linux-amd64", "7a8951dc117490f2d4161600836c8b1055306aff86e0a472aad55457651e5cbd"),
    ("linux", "aarch64"): Build("linux-arm64v8", "b1b880df7027b711852b6fb64d8ceb4d149e1d02bc5fc7665b6af881c64d0fdc"),
    ("darwin", "x86_64"): Build("darwin-amd64", "aa639f96ffc1358a6191364835d93a8739289cee01d95ff1eab54ffe365625a8"),
    ("darwin", "arm64"): Build("darwin-arm64v8", "31fcf0b329fa909e050c1bc615bdb0fd6180add1043c2612f5acd5a086449c0b"),
}

#: Tells whoever is watching how far a download has come: the bytes read so far, and how many there are, if known.
type Progress = Callable[[int, int | None], None]


@dataclass(frozen=True)
class Server:
    """A personal instance's Postgres: the build's programs, and the database's files, socket, and log."""

    #: The directory holding `initdb`, `pg_ctl`, and `postgres`.
    programs: Path
    data: Path
    run: Path
    log: Path

    @property
    def url(self) -> str:
        """How Louvre connects to it: through its socket."""
        return conninfo.make_conninfo(host=str(self.run), dbname=DATABASE, user=USER)

    @property
    def initialized(self) -> bool:
        """Whether the database's files have been made."""
        return (self.data / "PG_VERSION").is_file()

    def initialize(self) -> bool:
        """Make the database's files, unless they are made already.

        UTF-8, sorted by code point by Postgres itself, so it reads no locale of the machine's and a database's order
        never changes under it when the system is upgraded.

        Returns:
            Whether they were made now.

        Raises:
            PersonalError: Postgres cannot run here; the message says why.
        """
        if self.initialized:
            return False
        if os.geteuid() == 0:
            raise PersonalError("Postgres does not run as root: run this as yourself, without sudo")
        if len(str(self.run)) > MAX_SOCKET_DIRECTORY:
            raise PersonalError(f"{self.run} is too long a path for a socket: set LOUVRE_HOME to a shorter one")
        self._do(
            "initdb",
            ["-D", str(self.data), "-U", USER, "-E", "UTF8", "--auth=trust"],
            ["--no-locale", "--locale-provider=builtin", "--builtin-locale=C.UTF-8"],
        )
        # The settings are in a file of Louvre's own, written at each start, so they follow the directory if it moves.
        with (self.data / "postgresql.conf").open("a", encoding="utf-8") as conf:
            conf.write("\ninclude_if_exists = 'louvre.conf'\n")
        return True

    def running(self) -> bool:
        """Say whether the server is up.

        Returns:
            True when a server runs on the database's files.
        """
        if not self.initialized:
            return False
        return self._run("pg_ctl", ["-D", str(self.data), "status"]).returncode == 0

    def start(self) -> None:
        """Start the server, unless it runs already, and wait until it takes connections.

        Raises:
            PersonalError: It did not start; the message says where its log is.
        """
        self.initialize()
        if self.running():
            return
        self.run.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.log.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        settings = {
            # No port: the socket is the only way in, and its directory is the owner's alone.
            "listen_addresses": "",
            "unix_socket_directories": str(self.run),
            "unix_socket_permissions": "0700",
            # One person's agents, on a machine that does other work.
            "max_connections": "50",
            "shared_buffers": "64MB",
        }
        text = "".join(f"{name} = '{value.replace("'", "''")}'\n" for name, value in settings.items())
        (self.data / "louvre.conf").write_text(text, encoding="utf-8")
        self._do("pg_ctl", ["-D", str(self.data), "-l", str(self.log), "-w", "-t", "60", "start"])

    def stop(self) -> None:
        """Stop the server, if it runs, ending its connections first."""
        if self.running():
            self._run("pg_ctl", ["-D", str(self.data), "-m", "fast", "-w", "-t", "60", "stop"])

    def _do(self, program: str, *arguments: Sequence[str]) -> None:
        done = self._run(program, [argument for group in arguments for argument in group])
        if done.returncode != 0:
            said = (done.stderr or done.stdout).strip().splitlines()
            why = said[-1] if said else f"exit status {done.returncode}"
            raise PersonalError(f"{program} failed: {why} (Postgres's log is {self.log})")

    def _run(self, program: str, arguments: Sequence[str]) -> subprocess.CompletedProcess[str]:
        # The build's own program, by its full path; the machine's locale is not Postgres's to read.
        return subprocess.run(  # noqa: S603
            [str(self.programs / program), *arguments],
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
            # pg_ctl hands its descriptors to the server it starts; with a pipe of ours among them, reading the
            # pipe to its end would wait for the server to stop.
            stdin=subprocess.DEVNULL,
        )


def server(home: Home) -> Server:
    """Describe the Postgres of the instance at `home`, whose build may not be downloaded yet.

    Returns:
        The server.
    """
    return Server(programs=_unpacked(home) / "bin", data=home.data, run=home.run, log=home.postgres_log)


def build_for(system: str | None = None, machine: str | None = None) -> Build:
    """Find the build for a machine, this one unless named.

    Returns:
        The build.

    Raises:
        PersonalError: No build is pinned for it; the message says what to do instead.
    """
    system = sys.platform if system is None else system
    machine = platform.machine() if machine is None else machine
    known = {"amd64": "x86_64", "arm64": "arm64" if system == "darwin" else "aarch64"}
    found = BUILDS.get((system, known.get(machine.lower(), machine.lower())))
    # The builds are linked against glibc; musl's loader runs none of them.
    if found is None or (system == "linux" and platform.libc_ver()[0] != "glibc"):
        raise PersonalError(
            f"louvre has no Postgres for this machine ({system}, {machine}):"
            " pass --database-url with a Postgres of your own",
        )
    return found


def ensure(home: Home, build: Build | None = None, progress: Progress | None = None) -> bool:
    """Download and unpack the machine's build of Postgres, unless it is unpacked already.

    Returns:
        Whether it was downloaded now.

    Raises:
        PersonalError: The download failed, or is not the build this source names.
    """
    target = _unpacked(home)
    if (target / "bin" / "postgres").is_file():
        return False
    build = build or build_for()
    home.postgres.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home.postgres, prefix=".download-") as scratch:
        jar = Path(scratch) / "postgres.jar"
        _download(build, jar, progress)
        unpacked = Path(scratch) / "unpacked"
        _unpack(jar, unpacked)
        # Renamed into place whole, so a download interrupted never leaves half a build to run.
        shutil.rmtree(target, ignore_errors=True)
        unpacked.rename(target)
    return True


def _unpacked(home: Home) -> Path:
    return home.postgres / VERSION


def _download(build: Build, to: Path, progress: Progress | None) -> None:
    try:
        try:
            found = _fetch(build.url, to, progress)
        except (OSError, HTTPException):
            time.sleep(RETRY_AFTER)
            found = _fetch(build.url, to, progress)
    except (OSError, HTTPException) as e:
        raise PersonalError(
            f"could not download Postgres from {build.url}, tried twice: {e}. Run this again in a moment. If this"
            " machine cannot reach Maven Central, pass --database-url with a Postgres of your own",
        ) from None
    if found != build.sha256:
        raise PersonalError(
            f"the Postgres downloaded from {build.url} is not the build louvre pins"
            f" (sha256 {found}, expected {build.sha256}): nothing was installed",
        )


def _fetch(url: str, to: Path, progress: Progress | None) -> str:
    """Download a file whole.

    Returns:
        Its sha256.

    Raises:
        OSError: It could not be had, or its connection closed before its end, which `read` does not say.
    """
    digest = hashlib.sha256()
    # An https URL built from constants in this module.
    with urllib.request.urlopen(url, timeout=60) as response, to.open("wb") as out:  # noqa: S310
        length = response.headers.get("Content-Length")
        total = int(length) if length and length.isdigit() else None
        done = 0
        while chunk := response.read(CHUNK):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if progress is not None:
                progress(done, total)
    if total is not None and done < total:
        raise OSError(f"it ended after {done} of {total} bytes")
    return digest.hexdigest()


def _unpack(jar: Path, to: Path) -> None:
    """Unpack the build's one archive, a `.txz` inside the jar, keeping every file inside `to`."""
    with zipfile.ZipFile(jar) as outer:
        archive = next(name for name in outer.namelist() if name.endswith(".txz"))
        with outer.open(archive) as packed, tarfile.open(fileobj=packed, mode="r|xz") as inner:
            inner.extractall(to, filter="data")
