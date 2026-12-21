"""What `louvre up` does, as steps a command line shows one by one: configure, fetch Postgres, start, connect agents.

Every step can be run again: `louvre up` on an instance that is up keeps its data and its tokens, restarts the daemon
on the code now installed, and connects whichever agents have been installed since. That makes it the upgrade too.
"""

import ipaddress
import json
import re
import socket
import time
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import psycopg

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

#: A name an address may go by, such as a machine's on a tailnet: letters, digits, hyphens, and dots between.
_HOSTNAME: Final = re.compile(
    r"^(?=.{1,253}$)[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$",
)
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
    #: The other addresses to answer at, beside 127.0.0.1; empty for none; None to keep those it has.
    listen: Sequence[str] | None = None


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
        return database_url(self.home, self.settled())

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
        if self.options.listen is not None:
            config = config.model_copy(update={"listen": tuple(listened(a) for a in self.options.listen)})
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
        for address in ("127.0.0.1", *config.listen):
            if not _free(config.port, address):
                raise PersonalError(
                    f"port {config.port} on {address} is taken, or {address} is not this machine's: pass --port with "
                    "a free one, or --listen with an address of this machine's",
                )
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
            owner_ = accounts.upsert_account(conn, owner(config))
            _, secret = accounts.mint(conn, owner_, agent.value, config.namespace, {p.value for p in Permission})
        self.home.save_tokens({**tokens, agent.value: secret})
        return secret


def database_url(home: Home, config: Config) -> str:
    """Find an instance's database: the one configured, or the one Louvre runs.

    Returns:
        Its URL.
    """
    return config.database_url or postgres.server(home).url


def listened(address: str) -> str:
    """Check an address `--listen` names: one of this machine's, by an IP address or a name, never every one.

    Returns:
        It, as requests will name it: lowercase, an IPv6 address without brackets.

    Raises:
        PersonalError: It is no address, or it is this machine's loopback, which louvre answers at already, or every
            address at once.
    """
    named = address.strip().lower().removeprefix("[").removesuffix("]").removesuffix(".")
    try:
        ips = [ipaddress.ip_address(named)]
    except ValueError:
        if not _HOSTNAME.match(named):
            raise PersonalError(
                f"{address!r} is not an address: give an IP address or a name, such as 100.64.0.7",
            ) from None
        if named == "localhost" or named.endswith(".localhost"):
            raise PersonalError(f"{address} is this machine's own address, which louvre answers at already") from None
        # A name is held to what it stands for now, where it resolves: one of the loopback's, or of every address, is
        # refused as they are.
        ips = _resolved(named)
    else:
        named = str(ips[0])
    for ip in ips:
        if ip.is_unspecified:
            raise PersonalError(
                f"{address} is every address at once: name the one to answer at, such as your tailnet's",
            )
        if ip.is_loopback:
            raise PersonalError(f"{address} is this machine's own address, which louvre answers at already")
    return named


def _resolved(name: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    try:
        found = socket.getaddrinfo(name, None)
    except OSError:
        return []
    # An IPv6 address may carry its zone after a %.
    return [ipaddress.ip_address(str(info[4][0]).partition("%")[0]) for info in found]


def owner(config: Config) -> Account:
    """Name the instance's owner's account, as its daemon and its tokens do.

    Returns:
        It.
    """
    return Account(f"local:{config.login}", config.login, config.name)


def start_pairing(home: Home, config: Config) -> list[str]:
    """Make a pairing link for each address the instance answers at away from its machine: one use, soon expired.

    Returns:
        The links, one an address, all for the one code.

    Raises:
        PersonalError: It answers at no other address, so there is nothing to pair.
    """
    if not config.listen:
        raise PersonalError("louvre answers only on this machine: run `louvre up --listen ADDRESS` first")
    with db.connect(database_url(home, config)) as conn:
        db.migrate(conn)
        code = accounts.start_pairing(conn, accounts.upsert_account(conn, owner(config)).id)
    return [f"{url}/pair?code={code}" for url in config.away]


def unpair(home: Home, config: Config) -> int:
    """Sign out every browser paired with the instance, and void each pairing link not yet used.

    Returns:
        How many browsers were signed out.
    """
    with db.connect(database_url(home, config)) as conn:
        db.migrate(conn)
        return accounts.unpair(conn, owner(config).id)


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
    #: How many browsers are paired with it, away from its machine; None when that could not be read.
    paired: int | None = None


def status(home: Home, kind: service.Kind | None = None) -> Status:
    """Look at the instance at `home`.

    Returns:
        How it is.
    """
    kind = service.detect() if kind is None else kind
    config = home.load()
    version = None if config is None else health(config)
    return Status(
        config=config,
        kind=kind,
        running=service.running(home, kind),
        version=version,
        agents=sorted(home.tokens()),
        paired=None if config is None or not config.listen or version is None else _paired(home, config),
    )


def _paired(home: Home, config: Config) -> int | None:
    try:
        with db.connect(database_url(home, config)) as conn:
            return accounts.paired(conn, owner(config).id)
    except psycopg.Error:
        return None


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


def _free(port: int, address: str = "127.0.0.1") -> bool:
    with socket.socket(socket.AF_INET6 if ":" in address else socket.AF_INET) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((address, port))
        except OSError:
            return False
    return True


def _log_tail(home: Home) -> str:
    try:
        lines = home.log.read_text(encoding="utf-8", errors="replace").splitlines()[-LOG_TAIL:]
    except OSError:
        lines = list[str]()
    return "\n".join([f"The end of {home.log}:", *lines]) if lines else f"Its log, {home.log}, is empty."
