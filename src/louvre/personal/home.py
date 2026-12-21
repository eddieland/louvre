"""Where a personal instance keeps what is its own, and what it is configured with.

Everything is under one directory, `LOUVRE_HOME`, or `louvre` in the user's data directory: the configuration
`louvre up` wrote, the Postgres it downloaded, the database's files and its socket, the logs, and the tokens it minted
for the agents on this machine. Deleting the directory deletes the instance.
"""

import getpass
import os
import pwd
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

#: The variable that names the directory, when it is not the default.
ENV: Final = "LOUVRE_HOME"
#: The port a personal instance serves on, unless told another.
DEFAULT_PORT: Final = 8437

_TOKENS: Final = TypeAdapter(dict[str, str])


class PersonalError(RuntimeError):
    """A personal instance cannot be set up or run as asked; the message says what to do."""


class Config(BaseModel):
    """What `louvre up` settled, which the daemon reads each time it starts."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    #: The port Louvre serves on, on 127.0.0.1.
    port: int = DEFAULT_PORT
    #: The owner's login and name, as their comments show them.
    login: str
    name: str
    #: The namespace the owner's agents publish in.
    namespace: str
    #: A Postgres of the owner's choosing, or None for the one Louvre runs itself.
    database_url: str | None = None
    #: Whether the demo's artifacts are published.
    demo: bool = False
    #: The other addresses it answers at, beside 127.0.0.1, such as the machine's tailnet address (`--listen`).
    listen: tuple[str, ...] = ()

    @property
    def url(self) -> str:
        """Where the instance's pages are, on this machine."""
        return f"http://127.0.0.1:{self.port}"

    @property
    def away(self) -> list[str]:
        """Where its pages are at each other address it answers at."""
        return [f"http://{f'[{a}]' if ':' in a else a}:{self.port}" for a in self.listen]


@dataclass(frozen=True)
class Home:
    """A personal instance's directory."""

    root: Path

    @property
    def config_file(self) -> Path:
        """The configuration `louvre up` wrote."""
        return self.root / "config.json"

    @property
    def tokens_file(self) -> Path:
        """The tokens minted for this machine's agents, by agent: secrets, so readable by the owner alone."""
        return self.root / "tokens.json"

    @property
    def postgres(self) -> Path:
        """Where the Postgres builds Louvre downloaded are unpacked, a directory a version."""
        return self.root / "postgres"

    @property
    def data(self) -> Path:
        """The database's files."""
        return self.root / "data"

    @property
    def run(self) -> Path:
        """Where the database's socket is, and nothing else: only the owner may enter it."""
        return self.root / "run"

    @property
    def log(self) -> Path:
        """What the daemon and its web server say."""
        return self.root / "logs" / "louvre.log"

    @property
    def postgres_log(self) -> Path:
        """What Postgres says."""
        return self.root / "logs" / "postgres.log"

    @property
    def pid_file(self) -> Path:
        """The running daemon's process id."""
        return self.root / "louvre.pid"

    def prepare(self) -> None:
        """Make the directory and those under it, the owner's alone."""
        for path in (self.root, self.run, self.log.parent):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)

    def load(self) -> Config | None:
        """Read the configuration.

        Returns:
            It, or None when `louvre up` has not run here.

        Raises:
            PersonalError: The file is not a configuration.
        """
        if not self.config_file.is_file():
            return None
        try:
            return Config.model_validate_json(self.config_file.read_text(encoding="utf-8"))
        except ValidationError as e:
            raise PersonalError(f"{self.config_file} is not a configuration of louvre's: {e}") from None

    def save(self, config: Config) -> None:
        """Write the configuration."""
        _write_private(self.config_file, config.model_dump_json(indent=2) + "\n")

    def tokens(self) -> dict[str, str]:
        """Read the tokens minted for this machine's agents.

        Returns:
            Each agent's token's secret, by the agent's name; none when the file is missing or unreadable.
        """
        try:
            return _TOKENS.validate_json(self.tokens_file.read_text(encoding="utf-8"))
        except (OSError, ValidationError):
            return {}

    def save_tokens(self, tokens: Mapping[str, str]) -> None:
        """Write the tokens minted for this machine's agents."""
        _write_private(self.tokens_file, _TOKENS.dump_json(dict(tokens), indent=2).decode() + "\n")


def find(environ: Mapping[str, str] | None = None) -> Home:
    """Find the personal instance's directory: `LOUVRE_HOME`, or `louvre` in the user's data directory.

    Returns:
        The home, which may not exist yet.
    """
    env = os.environ if environ is None else environ
    if env.get(ENV):
        return Home(Path(env[ENV]).expanduser().resolve())
    data = Path(env["XDG_DATA_HOME"]) if env.get("XDG_DATA_HOME") else Path.home() / ".local" / "share"
    return Home(data / "louvre")


def owner() -> tuple[str, str]:
    """Name the instance's owner after the user running it.

    Returns:
        Their login, as Louvre spells one, and their name.
    """
    user = getpass.getuser()
    login = re.sub(r"[^a-z0-9]+", "-", user.lower()).strip("-") or "me"
    try:
        full = pwd.getpwnam(user).pw_gecos.split(",")[0].strip()
    except KeyError:
        full = ""
    return login, full or login.title()


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.touch(mode=0o600)
    path.chmod(0o600)
    path.write_text(text, encoding="utf-8")
