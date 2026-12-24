"""Play the rounds on this checkout, and say what they cost: `make rounds`, over a built `ui/`.

`uv run python -m scripts.rounds --kind board --steps` plays one kind, and says what each round was made of.

Each kind of page at each size is played on a personal instance of its own, on a new database beside the one
LOUVRE_TEST_DATABASE_URL names, dropped after. PLAYWRIGHT_CHROMIUM_EXECUTABLE names a Chromium of the machine's.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from collections.abc import Collection, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from itertools import product
from pathlib import Path
from typing import Any, Final

import click
import psycopg
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright
from psycopg import conninfo, sql

from scripts.rounds.agent import Client
from scripts.rounds.kinds import LOGIN, PLAYS, Kind, Play
from scripts.rounds.person import NeverCameError, Person, Round, Size

#: The kinds docs/roadmap/README.md's first table is of: the fifteen rounds measured from the start.
FIFTEEN: Final = (Kind.REPORT, Kind.DESIGN, Kind.MAP)
#: How many are played at once: more, and they would wait on the machine rather than on Louvre.
AT_ONCE: Final = 4
#: Each size's browser.
CONTEXT: Final[dict[Size, dict[str, Any]]] = {
    Size.LAPTOP: {"viewport": {"width": 1440, "height": 900}},
    Size.PHONE: {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True},
}


@dataclass(frozen=True)
class Played:
    """The rounds of one kind at one size."""

    kind: Kind
    size: Size
    rounds: Sequence[Round]
    #: What ended them early, or went wrong on the agent's side.
    errors: Sequence[str]


@click.command()
@click.option(
    "--kind",
    "kinds",
    type=click.Choice(Kind, case_sensitive=False),
    multiple=True,
    help="Only this kind. Repeat for more.",
)
@click.option(
    "--size",
    "sizes",
    type=click.Choice(Size, case_sensitive=False),
    multiple=True,
    help="Only this size. [default: both]",
)
@click.option("--steps", is_flag=True, help="Every step of every round too.")
@click.option("--out", type=click.Path(dir_okay=False, path_type=Path), help="Write it all here too, as JSON.")
def main(kinds: tuple[Kind, ...], sizes: tuple[Size, ...], out: Path | None, *, steps: bool) -> None:
    """Play a review's rounds on this checkout, and say what they cost a person.

    Raises:
        click.UsageError: No Postgres is named.
    """
    if not (database := os.environ.get("LOUVRE_TEST_DATABASE_URL")):
        raise click.UsageError("set LOUVRE_TEST_DATABASE_URL to a Postgres to make databases on (docs/DEPLOY.md)")
    plays = [(database, kind, size) for size, kind in product(sizes or tuple(Size), kinds or tuple(Kind))]
    with ProcessPoolExecutor(AT_ONCE) as pool:
        played = list(pool.map(_play, *zip(*plays, strict=True)))
    for one in played:
        click.echo(f"{one.size:7} {one.kind:7} {_sums(one.rounds)}")
        for r in one.rounds if steps else ():
            click.echo(f"    {r.name}: {r.clicks} clicks, {r.secs:.1f} s: {'; '.join(r.steps)}")
        for error in one.errors:
            click.echo(f"    WENT WRONG: {error}")
    for size in Size:
        for what, among in (("the fifteen", FIFTEEN), ("the rest", set(Kind) - set(FIFTEEN))):
            if rounds := [r for p in played if p.size is size and p.kind in among for r in p.rounds]:
                click.echo(f"{size:7} {what}: {_sums(rounds)}")
    if out:
        out.write_text(json.dumps([asdict(p) for p in played], indent=1), encoding="utf-8")
    if any(p.errors for p in played):
        sys.exit(1)


def _sums(rounds: Collection[Round]) -> str:
    n = max(len(rounds), 1)
    return (
        f"{len(rounds):2} rounds: {sum(r.secs for r in rounds) / n:5.1f} s and"
        f" {sum(r.clicks for r in rounds) / n:3.1f} clicks a round, waited {sum(r.wait for r in rounds):4.1f} s,"
        f" at most {max((r.longest for r in rounds), default=0):3.1f}, jumped {sum(r.jumps for r in rounds)},"
        f" lost {sum(r.lost for r in rounds)}"
    )


def _play(database: str, kind: Kind, size: Size) -> Played:
    """Play one kind at one size, to its end or to what ends it early, which costs no other play its numbers.

    Returns:
        The rounds played.
    """
    rounds: list[Round] = []
    errors: list[str] = []
    try:
        with _instance(database, f"rounds_{kind}_{size}_{os.getpid()}") as url, sync_playwright() as playwright:
            executable = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE") or None
            browser = playwright.chromium.launch(executable_path=executable)
            page = browser.new_context(color_scheme="dark", **CONTEXT[size]).new_page()
            page.set_default_timeout(9000)
            me = Person(page, size)
            rounds = me.rounds
            play = Play(me, Client(url, _token(url)), url)
            try:
                PLAYS[kind](play)
            finally:
                for agent in play.agents:
                    agent.stop()
                    errors += agent.errors
                browser.close()
    except (BrowserError, psycopg.Error, RuntimeError, OSError, LookupError, StopIteration) as e:
        errors.append(f"{type(e).__name__}: {e}"[:700])
    return Played(kind, size, rounds, errors)


@contextmanager
def _instance(database: str, name: str) -> Iterator[str]:
    """Run this checkout's Louvre as a personal instance on a new database.

    Yields:
        Its URL.
    """
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    drop = sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
    with psycopg.connect(database, autocommit=True) as conn:
        conn.execute(drop)
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        environ = {
            **os.environ,
            "DATABASE_URL": conninfo.make_conninfo(database, dbname=name),
            "LOUVRE_BASE_URL": url,
            "LOUVRE_OWNER": LOGIN,
            # A round waits on Louvre alone, not on another site's street tiles.
            "LOUVRE_STREETS": "",
        }
        serve = [sys.executable, "-m", "louvre", "serve", "--port", str(port)]
        server = subprocess.Popen(  # noqa: S603  (this interpreter, and constants)
            serve,
            env=environ,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            _answers(url)
            yield url
        finally:
            server.terminate()
            server.wait()
            conn.execute(drop)


def _answers(url: str) -> None:
    """Wait until the instance answers.

    Raises:
        NeverCameError: It did not, in half a minute.
    """
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            _ask(f"{url}/api/artifacts")
        except OSError:
            time.sleep(0.1)
        else:
            return
    raise NeverCameError("an answer from the instance")


def _token(url: str) -> str:
    """Mint the agent's token, as the instance's owner.

    Returns:
        It.
    """
    wanted = {"name": "reviewer", "namespace": LOGIN, "scopes": ["read", "publish", "comment"]}
    return _ask(f"{url}/api/tokens", wanted)["secret"]


def _ask(url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    request = urllib.request.Request(  # noqa: S310  (the instance's own address)
        url,
        None if body is None else json.dumps(body).encode(),
        {"X-Louvre": "1", "Content-Type": "application/json"},
    )
    # Past any proxy of the machine's: the instance is on it.
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as response:
        return json.load(response)


if __name__ == "__main__":
    main()
