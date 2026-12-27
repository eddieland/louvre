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
def archive_report() -> None:
    """Inspect archived artifacts, references and unreferenced file bytes. Read only, across all namespaces."""
    from louvre.core import db  # noqa: PLC0415  (only this command needs the report)
    from louvre.core.archive_report import inspect_archive  # noqa: PLC0415

    with db.connect(_database_url()) as conn:
        report = inspect_archive(conn)
    console = Console(highlight=False, markup=False, soft_wrap=True)
    console.print("Archive report · read only · all namespaces · UTC")
    for item in report.entries:
        console.print(
            f"{item.id}  {item.namespace}  {item.title!r}  archived {item.since.astimezone(UTC):%Y-%m-%d %H:%M:%S}",
        )
        console.print(
            f"  {_count(item.versions, 'version')} ({item.content_bytes:,} source bytes),"
            f" {_count(item.boards, 'board')}"
            f" ({_count(item.frames, 'frame')}), {_count(item.decisions, 'decision')}"
            f" ({_count(item.answers, 'answer')}),"
            f" {_count(item.threads, 'thread')} ({_count(item.comments, 'comment')}),"
            f" {_count(item.files, 'file')} ({_count(item.blobs, 'distinct blob')}, {item.file_bytes:,} bytes)",
        )
    for board, target in report.dangling:
        console.print(f"Missing artifact {target} still named by board {board}.")
    for blob in report.blobs:
        reach = "still active" if blob.active else "unreferenced since unknown"
        if blob.since is not None:
            reach = f"archive only since {blob.since.astimezone(UTC):%Y-%m-%d %H:%M:%S}"
        console.print(f"{blob.sha256}  {blob.size:,} bytes  {reach}")
        console.print(f"  {blob.archived} archived and {blob.active} active paths  {' '.join(blob.artifacts)}")
    content = sum(item.content_bytes for item in report.entries)
    only = sum(b.size for b in report.blobs if b.archived and not b.active)
    shared = sum(b.size for b in report.blobs if b.active)
    orphaned = [b for b in report.blobs if not b.artifacts]
    console.print(
        f"{_count(len(report.entries), 'archived artifact')}, {content:,} source bytes. "
        f"File bytes counted once per hash: {only:,} archive only, {shared:,} shared with active versions,"
        f" {sum(b.size for b in orphaned):,} in {_count(len(orphaned), 'unreferenced blob')}.",
    )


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
