"""The `louvre` console script: the root command, which every subcommand is added to."""

from datetime import UTC, datetime, timedelta

import click
from rich.console import Console
from rich.markup import escape

from louvre import DISTRIBUTION
from louvre.cli import personal


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name=DISTRIBUTION, message="%(prog)s %(version)s")
def cli() -> None:
    """Run louvre's commands."""


@cli.command()
@click.option("--host", default="127.0.0.1", show_default=True, help="The address to listen on.")
@click.option("--port", default=8000, show_default=True, help="The port to listen on.")
def serve(host: str, port: int) -> None:
    """Serve the web app, as the preview deployment does."""
    # Imported here: only this command needs the web app and its server.
    from louvre.web import serving  # noqa: PLC0415
    from louvre.web.app import create  # noqa: PLC0415

    serving.run(create(), host=host, port=port)


@cli.command()
def migrate() -> None:
    """Apply the database's migrations: the database DATABASE_URL names."""
    from louvre.core import db  # noqa: PLC0415  (only the commands that need the database import it)

    with db.connect(_database_url()) as conn:
        applied = db.migrate(conn)
    click.echo(f"applied {', '.join(applied)}" if applied else "the database is up to date")


@cli.command()
def demo() -> None:
    """Publish the demo's artifacts, unless they are published already."""
    from louvre.core import db  # noqa: PLC0415  (as above)
    from louvre.core import demo as demo_  # noqa: PLC0415

    with db.connect(_database_url()) as conn:
        db.migrate(conn)
        published = demo_.seed(conn)
    click.echo(f"published the demo in {demo_.NAMESPACE}" if published else "the demo is published already")


@cli.command()
@click.option(
    "--older-than",
    "days",
    type=click.IntRange(min=0),
    default=30,
    show_default=True,
    help="Purge only what was archived at least this many days ago.",
)
@click.option("--yes", is_flag=True, help="Purge it: without this, only say what would be purged.")
def purge(days: int, *, yes: bool) -> None:
    """Purge artifacts their owners archived, for good, with the bytes no other file names.

    Without --yes, it only says what it would purge. What it purges cannot be restored.
    """
    from louvre.core import db  # noqa: PLC0415  (as above)
    from louvre.core import purge as purge_  # noqa: PLC0415

    before = datetime.now(UTC) - timedelta(days=days)
    with db.connect(_database_url()) as conn:
        found = (purge_.purge if yes else purge_.plan)(conn, before)
    console = Console(highlight=False)
    for artifact in found.artifacts:
        console.print(
            f"  {escape(artifact.namespace)}  {escape(artifact.title)}  [dim]{artifact.id},"
            f" archived {artifact.archived_at:%Y-%m-%d}[/]",
            soft_wrap=True,
        )
    what = (
        f"{_count(len(found.artifacts), 'archived artifact')} and {_count(found.blobs, 'file')} ({found.size:,} bytes)"
    )
    if yes:
        console.print(f"Purged {what}.", soft_wrap=True)
    else:
        console.print(
            f"Would purge {what}, archived over {_count(days, 'day')} ago. Run again with --yes to purge.",
            soft_wrap=True,
        )


for command in (
    personal.up,
    personal.down,
    personal.status,
    personal.open_,
    personal.pending,
    personal.pair,
    personal.daemon,
):
    cli.add_command(command)


def main() -> None:
    """Run the CLI as the `louvre` program, exiting with its status."""
    cli(prog_name="louvre")


def _database_url() -> str:
    from louvre.core import db  # noqa: PLC0415  (as above)

    try:
        return db.database_url()
    except db.NotConfiguredError as e:
        raise click.ClickException(str(e)) from None


def _count(n: int, one: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"
