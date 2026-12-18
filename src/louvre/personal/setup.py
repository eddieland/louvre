"""What `louvre up` does, as steps a command line shows one by one: configure, fetch Postgres, start, connect agents.

Every step can be run again: `louvre up` on an instance that is up keeps its data and its tokens, restarts the daemon
on the code now installed, and connects whichever agents have been installed since. That makes it the upgrade too.
"""

import json
import socket
import time
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from louvre.core import accounts, db
from louvre.core.accounts import Account
from louvre.core.store import Permission
from louvre.personal import agents, postgres, service
from louvre.personal import home as home_
from louvre.personal.agents import Agent
from louvre.personal.home import Config, Home, PersonalError

#: How long the daemon may take to answer after it is started, in seconds: Postgres's first start is in it.
START_DEADLINE: Final = 90.0
#: How many of the log's last lines a failed start shows.
LOG_TAIL: Final = 12

#: Says what a step is doing now, for a spinner to show.
type Say = Callable[[str], None]


@dataclass(frozen=True)
class Options:
    """What the person asked of `louvre up`; None for what they left as it is, or as it defaults."""

    port: int | None = None
    database_url: str | None = None
    namespace: str | None = None
    demo: bool | None = None
    #: Whether to connect the agents installed on this machine.
    agents: bool = True


@dataclass(frozen=True)
class Step:
    """One thing `louvre up` does."""

    #: What it sets up, as a noun: `Postgres`.
    title: str
    #: Does it, saying what it is at as it goes, and returns what it did in a few words.
    run: Callable[[Say], str]


class Up:
    """A run of `louvre up`: the steps, and what each learns for the ones after it."""

    def __init__(self, home: Home, options: Options, kind: service.Kind | None = None) -> None:
        """Set up the instance at `home` as `options` ask, kept running as `kind`, or as this machine can."""
        self.home = home
        self.options = options
        self.kind = service.detect() if kind is None else kind
        #: The configuration, once the first step has settled it.
        self.config: Config | None = None
        #: The version the daemon answered with.
        self.version = ""
        #: What is left for the person to do by hand, by what it concerns.
        self.left: dict[str, str] = {}
        #: The agents connected.
        self.connected: list[Agent] = []

    def steps(self) -> Sequence[Step]:
        """List the steps, in order: each relies on those before it.

        Returns:
            The steps.
        """
        found = agents.installed() if self.options.agents else []
        return [
            Step("Configuration", self._configure),
            *([] if self._external() else [Step("Postgres", self._postgres)]),
            Step("Service", self._service),
            Step("Louvre", self._wait),
            *(Step(agent.value, self._connector(agent, found)) for agent in found),
        ]

    def settled(self) -> Config:
        """Return the configuration the first step settled.

        Returns:
            The configuration.
        """
        assert self.config is not None  # noqa: S101  (steps run in order)
        return self.config

    def database_url(self) -> str:
        """Find the instance's database: the one configured, or the one Louvre runs.

        Returns:
            Its URL.
        """
        return self.settled().database_url or postgres.server(self.home).url

    def _external(self) -> bool:
        before = self.home.load()
        return bool(self.options.database_url or (before is not None and before.database_url))

    def _configure(self, _say: Say) -> str:
        before = self.home.load()
        login, name = home_.owner()
        config = before or Config(login=login, name=name, namespace=login)
        asked = {
            "port": self.options.port,
            "database_url": self.options.database_url,
            "namespace": self.options.namespace,
            "demo": self.options.demo,
        }
        config = config.model_copy(update={key: value for key, value in asked.items() if value is not None})
        if not accounts.NAMESPACE.match(config.namespace):
            raise PersonalError("a namespace is lowercase letters, digits, and . _ - /, such as canopy/you")
        self.home.prepare()
        self.home.save(config)
        self.config = config
        return str(self.home.root)

    def _postgres(self, say: Say) -> str:
        def progress(done: int, total: int | None) -> None:
            of = "" if total is None else f" of {total / 1e6:.0f}"
            say(f"Downloading Postgres {postgres.VERSION}: {done / 1e6:.0f}{of} MB")

        say(f"Fetching Postgres {postgres.VERSION}")
        downloaded = postgres.ensure(self.home, progress=progress)
        say("Making the database")
        made = postgres.server(self.home).initialize()
        version = postgres.VERSION.rpartition(".")[0]
        return (
            f"{version}, " + ("downloaded, " if downloaded else "") + ("a new database" if made else "your data kept")
        )

    def _service(self, say: Say) -> str:
        config = self.settled()
        say("Stopping the daemon that runs")
        service.stop(self.home, self.kind)
        if not _free(config.port):
            raise PersonalError(f"port {config.port} is taken by another program: pass --port with a free one")
        say("Starting the daemon")
        service.start(self.home, self.kind)
        return self.kind.described

    def _wait(self, say: Say) -> str:
        config = self.settled()
        say(f"Waiting for {config.url}")
        deadline = time.monotonic() + START_DEADLINE
        while (version := health(config)) is None:
            if time.monotonic() > deadline:
                raise PersonalError(f"louvre did not answer at {config.url}.\n{_log_tail(self.home)}")
            time.sleep(0.2)
        self.version = version
        # Migrated here, not at the first page: what is wrong with the database is said now, by this command.
        with db.connect(self.database_url()) as conn:
            db.migrate(conn)
        return f"{version}, at {config.url}"

    def _connector(self, agent: Agent, found: Sequence[Agent]) -> Callable[[Say], str]:
        def connect(say: Say) -> str:
            config = self.settled()
            say(f"Minting {agent.value}'s token")
            secret = self._token(agent)
            say(f"Configuring {agent.value}")
            done = agents.connect(agent, config.url, secret, [other for other in found if other is not agent])
            if done.left:
                self.left[agent.value] = done.left
            else:
                self.connected.append(agent)
            return f"{done.done}, publishing in {config.namespace}"

        return connect

    def _token(self, agent: Agent) -> str:
        # The token minted for `agent` on an earlier run, if it still works; otherwise a new one.
        config = self.settled()
        tokens = self.home.tokens()
        with db.connect(self.database_url()) as conn:
            kept = tokens.get(agent.value)
            scope = None if kept is None else accounts.token_scope(conn, kept)
            if kept is not None and scope is not None and scope.home == config.namespace:
                return kept
            owner = accounts.upsert_account(conn, Account(f"local:{config.login}", config.login, config.name))
            _, secret = accounts.mint(conn, owner, agent.value, config.namespace, {p.value for p in Permission})
        self.home.save_tokens({**tokens, agent.value: secret})
        return secret


@dataclass(frozen=True)
class Status:
    """How a personal instance is, as `louvre status` shows it."""

    config: Config | None
    kind: service.Kind
    #: Whether the daemon's service runs.
    running: bool
    #: The version that answered at the instance's address, or None when nothing did.
    version: str | None
    #: The agents a token was minted for.
    agents: Sequence[str]


def status(home: Home, kind: service.Kind | None = None) -> Status:
    """Look at the instance at `home`.

    Returns:
        How it is.
    """
    kind = service.detect() if kind is None else kind
    config = home.load()
    return Status(
        config=config,
        kind=kind,
        running=service.running(home, kind),
        version=None if config is None else health(config),
        agents=sorted(home.tokens()),
    )


def health(config: Config) -> str | None:
    """Ask the instance's address whether Louvre is there.

    Returns:
        Its version, or None when nothing answered as Louvre.
    """
    try:
        # The instance's own address, on this machine.
        with urllib.request.urlopen(f"{config.url}/healthz", timeout=2) as response:  # noqa: S310
            answer = json.loads(response.read())
    except (OSError, ValueError):
        return None
    return str(answer["version"]) if isinstance(answer, dict) and answer.get("status") == "ok" else None


def _free(port: int) -> bool:
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def _log_tail(home: Home) -> str:
    try:
        lines = home.log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_TAIL:]
    except OSError:
        lines = list[str]()
    return "\n".join([f"The end of {home.log}:", *lines]) if lines else f"Its log, {home.log}, is empty."
