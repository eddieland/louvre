"""A personal instance's commands: `up`, `down`, `status`, `open`, `pending`, and the daemon a service manager runs.

What they print is for a person at a terminal (D006): a line a step, with a spinner while it works, and at the end
where Louvre is and what to do next. Piped or in CI it is the same lines, plain.
"""

import json
import os
import textwrap
import webbrowser
from typing import Final

import click
from rich.console import Console
from rich.markup import escape
from rich.padding import Padding
from rich.panel import Panel
from rich.table import Table

from louvre.personal import home as home_
from louvre.personal.home import DEFAULT_PORT, PersonalError

#: How wide the column of steps' titles is.
TITLE_WIDTH: Final = 15
#: Louvre's accent on a terminal, as on its pages.
ACCENT: Final = "bold magenta"


@click.command()
@click.option(
    "--port",
    type=click.IntRange(1, 65535),
    help=f"The port to serve on, on 127.0.0.1. [default: {DEFAULT_PORT}]",
)
@click.option("--database-url", help="A Postgres of your own, instead of the one louvre runs for itself.")
@click.option("--namespace", help="The namespace your agents publish in. [default: your login]")
@click.option("--demo/--no-demo", default=None, help="Publish the demo's artifacts, to have something to look at.")
@click.option("--agents/--no-agents", default=True, help="Connect OpenCode, Copilot, and Claude Code, where installed.")
@click.option("--open/--no-open", "browser", default=False, help="Open Louvre in the browser once it is up.")
@click.option(
    "--listen",
    multiple=True,
    metavar="ADDRESS",
    help="Answer at this address of the machine's too, such as its Tailscale address, for a phone or another machine: "
    "a browser there is yours once paired (`louvre pair`), an agent by its token. Repeat for more.",
)
@click.option("--local-only", is_flag=True, help="Answer at 127.0.0.1 alone again, forgetting every --listen.")
def up(  # noqa: PLR0917  (click passes a command's options by name)
    port: int | None,
    database_url: str | None,
    namespace: str | None,
    demo: bool | None,  # noqa: FBT001  (a click flag)
    agents: bool,  # noqa: FBT001  (as above)
    browser: bool,  # noqa: FBT001  (as above)
    listen: tuple[str, ...],
    local_only: bool,  # noqa: FBT001  (as above)
) -> None:
    """Run a personal instance of Louvre on this machine, and connect your agents to it.

    Starts Louvre as a service of yours, with a Postgres of its own that needs no install, and gives OpenCode, Copilot,
    and Claude Code its MCP server, its skills, and a check at each session's start for comments that wait.
    Run it again to upgrade, or to connect an agent installed since.
    """
    # Imported here: only these commands need the web app, the database, and the rest a personal instance runs.
    from louvre.personal import setup  # noqa: PLC0415

    console = Console(highlight=False)
    if listen and local_only:
        raise click.UsageError("--listen and --local-only ask for opposite things: give one")
    asked = () if local_only else (listen or None)
    run = setup.Up(home_.find(), setup.Options(port, database_url, namespace, demo, agents, asked))
    console.print()
    console.print(f"  [{ACCENT}]louvre[/]  [dim]a personal instance, on this machine[/]")
    console.print()
    for step in run.steps():
        title = f"{step.title:<{TITLE_WIDTH}}"
        try:
            with console.status(f"{title} [dim]…[/]", spinner="dots") as status:
                done = step.run(lambda saying, s=status, t=title: s.update(f"{t} [dim]{escape(saying)}[/]"))
        except PersonalError as e:
            console.print(f"  [bold red]✗[/] {title} [red]{escape(str(e))}[/]", soft_wrap=True)
            raise click.exceptions.Exit(1) from None
        console.print(f"  [bold green]✓[/] {title} [dim]{escape(done)}[/]", soft_wrap=True)
    config = run.settled()
    if agents and not run.connected and not run.left:
        console.print(f"  [yellow]○[/] {'Agents':<{TITLE_WIDTH}} [dim]no OpenCode, Copilot, or Claude Code on PATH[/]")
    for about, left in run.left.items():
        # As it is, with no padding after each line: it holds what the person pastes into a file.
        console.print()
        console.print(textwrap.indent(f"{about}: {left}", "  "), style="yellow", markup=False, soft_wrap=True)

    facts = Table.grid(padding=(0, 2))
    facts.add_row("[dim]Open[/]", f"[bold cyan][link={config.url}]{config.url}[/link][/]")
    for away in config.away:
        facts.add_row("[dim]Also at[/]", f"{away} [dim]· pair a browser there with louvre pair[/]")
    facts.add_row("[dim]Agents[/]", ", ".join(sorted(run.home.tokens())) or "none connected")
    facts.add_row("[dim]Namespace[/]", config.namespace)
    facts.add_row("[dim]Data[/]", str(run.home.root))
    console.print()
    console.print(
        Padding(Panel(facts, title="[bold green]Louvre is running[/]", title_align="left", expand=False), (0, 2)),
    )
    console.print()
    if run.connected:
        console.print("  Restart your agent, then ask it to [bold]publish a page to Louvre[/].")
    console.print("  [dim]louvre status · louvre open · louvre down · louvre up (again, to upgrade)[/]")
    console.print()
    if browser:
        webbrowser.open(config.url)


@click.command()
def down() -> None:
    """Stop the personal instance, and keep it from starting at login. Its data stays."""
    from louvre.personal import service  # noqa: PLC0415  (as in `up`)

    home = home_.find()
    try:
        was = service.stop(home, service.detect())
    except PersonalError as e:
        raise click.ClickException(str(e)) from None
    console = Console(highlight=False)
    said = "Stopped" if was else "Not running"
    console.print(f"  [bold green]✓[/] {said}  [dim]your data is kept in {home.root}[/]", soft_wrap=True)


@click.command()
def status() -> None:
    """Say how the personal instance is: whether it runs, where, and which agents reach it."""
    from louvre.personal import setup  # noqa: PLC0415  (as in `up`)

    home = home_.find()
    found = setup.status(home)
    console = Console(highlight=False)
    if found.config is None:
        said = f"No personal instance is set up in {home.root}: run [bold]louvre up[/]."
        console.print(f"  [yellow]○[/] {said}", soft_wrap=True)
        raise click.exceptions.Exit(1)
    up_ = found.version is not None
    facts = Table.grid(padding=(0, 2))
    facts.add_row("[dim]Louvre[/]", f"[bold green]up[/], {found.version}" if up_ else "[bold red]not answering[/]")
    facts.add_row("[dim]Address[/]", found.config.url)
    for away in found.config.away:
        facts.add_row("[dim]Also at[/]", away)
    if found.config.listen:
        paired = "unknown" if found.paired is None else _count(found.paired, "browser")
        facts.add_row("[dim]Paired[/]", f"{paired} [dim]· louvre pair --revoke signs them out[/]")
    facts.add_row("[dim]Service[/]", f"{found.kind.value}, {'running' if found.running else 'stopped'}")
    facts.add_row("[dim]Database[/]", "your own Postgres" if found.config.database_url else "louvre's own Postgres")
    facts.add_row("[dim]Agents[/]", ", ".join(found.agents) or "none connected")
    facts.add_row("[dim]Namespace[/]", found.config.namespace)
    facts.add_row("[dim]Data[/]", str(home.root))
    facts.add_row("[dim]Log[/]", str(home.log))
    console.print(Padding(facts, (0, 2)))
    if not up_:
        raise click.exceptions.Exit(1)


@click.command(name="open")
def open_() -> None:
    """Open the personal instance in the browser."""
    config = _configured()
    click.echo(config.url)
    webbrowser.open(config.url)


@click.command()
@click.option("--agent", help="The agent asking, by the name `louvre up` minted its token for. [default: the only one]")
@click.option(
    "--origin",
    "pairs",
    multiple=True,
    metavar="KEY=VALUE",
    help="Only artifacts whose origin holds this pair, such as repo=eddieland/louvre. Repeat for more.",
)
@click.option(
    "--hook",
    type=click.Choice(["plain", "copilot"]),
    help="Run as an agent's start-of-session hook: Louvre not answering is no failure, and copilot prints JSON.",
)
def pending(agent: str | None, pairs: tuple[str, ...], hook: str | None) -> None:
    """Say what people said that waits for an agent: comments and answers left while none was there, or left by one.

    Prints nothing when nothing waits, so an agent can run it as a session starts. It asks as one of your agents, so
    what it finds is seen once it is read: the comments' receipts read Seen, and a second run says only that a session
    has them, until they are left unanswered for a while, and then prints them again. LOUVRE_URL and LOUVRE_TOKEN name
    another instance.
    """
    from louvre.personal import pickup  # noqa: PLC0415  (as in `up`)

    origin: dict[str, str] = {}
    for pair in pairs:
        key, equals, value = pair.partition("=")
        if not equals or not key:
            raise click.BadParameter(f"{pair!r} is not KEY=VALUE", param_hint="--origin")
        origin[key] = value
    try:
        found = pickup.ask(pickup.reach(home_.find(), agent, os.environ), origin)
    except PersonalError as e:
        if hook is None:
            raise click.ClickException(str(e)) from None
        # A session starting is not held up, nor told it failed, by an instance that is down.
        click.echo(f"louvre pending: {e}", err=True)
        found = dict[str, object]()
    text = pickup.said(found)
    if hook == "copilot":
        # Copilot reads a sessionStart hook's JSON on stdout, and only its additionalContext.
        click.echo(json.dumps({"additionalContext": text} if text else {}))
    elif text:
        click.echo(text)


@click.command()
@click.option("--revoke", is_flag=True, help="Sign out every browser paired, and void the links not yet used.")
def pair(*, revoke: bool) -> None:
    """Print a link that pairs one browser, such as your phone's, with Louvre at an address --listen named.

    The link works once, within ten minutes, and that browser is then yours as on this machine. Open it on the phone,
    or scan its QR code.
    """
    import segno  # noqa: PLC0415  (only this command draws a QR code)

    from louvre.personal import setup  # noqa: PLC0415  (as in `up`)

    home = home_.find()
    config = _configured()
    console = Console(highlight=False)
    try:
        if revoke:
            ended = setup.unpair(home, config)
            console.print(f"  [bold green]✓[/] Signed out {_count(ended, 'browser')}, and voided every pairing link.")
            return
        links = setup.start_pairing(home, config)
    except PersonalError as e:
        raise click.ClickException(str(e)) from None
    console.print()
    console.print("  Open this on the browser to pair, within ten minutes. It works once.", soft_wrap=True)
    for link in links:
        console.print(f"  [bold cyan]{escape(link)}[/]", soft_wrap=True)
    console.print()
    segno.make(links[0], error="l").terminal(compact=True)


@click.command(hidden=True)
def daemon() -> None:
    """Run the personal instance in the foreground: what its service runs."""
    from louvre.personal import daemon as daemon_  # noqa: PLC0415  (as in `up`)

    try:
        daemon_.run(home_.find())
    except PersonalError as e:
        raise click.ClickException(str(e)) from None


def _count(n: int, one: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"


def _configured() -> home_.Config:
    home = home_.find()
    try:
        config = home.load()
    except PersonalError as e:
        raise click.ClickException(str(e)) from None
    if config is None:
        raise click.ClickException(f"no personal instance is set up in {home.root}: run `louvre up`")
    return config
