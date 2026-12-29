"""The `louvre` console script: the root command, which every subcommand is added to."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import click
from rich.console import Console

from louvre import DISTRIBUTION
from louvre.cli import personal

if TYPE_CHECKING:
    from louvre.core.archive_report import Archived, Blob, Board, Entry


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
    """Inspect archived artifacts, boards and file references. Read only, across all namespaces."""
    from louvre.core import db  # noqa: PLC0415  (only this command needs the report)
    from louvre.core.archive_report import inspect_archive  # noqa: PLC0415

    with db.connect(_database_url()) as conn:
        report = inspect_archive(conn)
    console = Console(highlight=False, markup=False, soft_wrap=True)
    console.print("Archive report · read only · all namespaces · UTC")
    for board in report.boards:
        _board(console, board)
    for item in report.entries:
        _artifact(console, item)
    for board_id, target in report.dangling:
        console.print(f"Missing artifact {target} still named by board {board_id}.")
    for blob in report.blobs:
        _blob(console, blob)
    content = sum(item.content_bytes for item in report.entries)
    only = sum(b.size for b in report.blobs if b.archived and not b.active)
    shared = sum(b.size for b in report.blobs if b.active)
    orphaned = [b for b in report.blobs if not b.artifacts]
    console.print(
        f"{_count(len(report.boards), 'archived board')},"
        f" {_count(len(report.entries), 'archived artifact')}, {content:,} source bytes. "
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
    help="Preview what has been archived for more than this many days.",
)
def purge(days: int) -> None:
    """Preview a cleanup across all namespaces. Read only. Nothing is removed.

    Even an archived board still refers to its frames. Set aside any artifact a board names or with
    open threads or decisions. Count only the file bytes used by the remaining candidates alone.
    """
    from louvre.core import db  # noqa: PLC0415  (as above)
    from louvre.core.purge import plan  # noqa: PLC0415

    before = _cutoff(days)
    with db.connect(_database_url()) as conn:
        preview = plan(conn, before)
    console = Console(highlight=False, markup=False, soft_wrap=True)
    console.print("Cleanup preview · read only · all namespaces · UTC")
    console.print(f"Archived before {before.isoformat()} (over {_count(days, 'day')} ago).")
    if preview.boards or preview.artifacts:
        console.print("Candidates")
    for board in preview.boards:
        _board(console, board)
    for item in preview.artifacts:
        _artifact(console, item)
    if preview.blocked:
        console.print("Retained because a board refers to them or a review is open")
        for item in preview.blocked:
            _artifact(console, item)
    if preview.exclusive:
        console.print("Files named only by candidates")
        for blob in preview.exclusive:
            _blob(console, blob)
    if preview.shared:
        console.print("Files retained")
        for blob in preview.shared:
            _blob(console, blob)

    layout = sum(b.layout_bytes for b in preview.boards)
    content = sum(a.content_bytes for a in preview.artifacts)
    files = sum(b.size for b in preview.exclusive)
    console.print(
        f"{_count(len(preview.boards), 'board')} and {_count(len(preview.artifacts), 'artifact')} could be removed."
        f" {_count(len(preview.blocked), 'artifact')} blocked.",
    )
    console.print(
        f"Estimated savings of {layout + content + files:,} logical bytes"
        f" ({layout:,} layout, {content:,} source, {files:,} file bytes counted once per hash).",
    )
    console.print(f"{sum(b.size for b in preview.shared):,} shared file bytes retained.")
    console.print("Nothing was removed.")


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


def _cutoff(days: int) -> datetime:
    """Work in whole days of 24 hours.

    Returns:
        The instant before which the preview considers an archive.

    Raises:
        click.BadParameter: The cutoff precedes the earliest date.
    """
    try:
        return datetime.now(UTC) - timedelta(days=days)
    except OverflowError:
        raise click.BadParameter("too many days", param_hint="--older-than") from None


def _heading(console: Console, kind: str, item: "Archived") -> None:
    owner = repr(item.owner_id) if item.owner_id else "unknown"
    author = repr(item.archived_by) if item.archived_by else "unknown"
    console.print(f"{kind} {item.id}  {item.namespace!r}  {item.title!r}  owner {owner}")
    console.print(f"  Archived {item.since.astimezone(UTC).isoformat()} by {author}")


def _board(console: Console, board: "Board") -> None:
    _heading(console, "Board", board)
    console.print(f"  {_count(sum(board.targets.values()), 'frame')}, {board.layout_bytes:,} layout bytes")
    for target, n in board.targets.items():
        console.print(f"  {_count(n, 'frame')} on {target}")


def _artifact(console: Console, item: "Entry") -> None:
    _heading(console, "Artifact", item)
    console.print(
        f"  {_count(item.versions, 'version')} ({item.content_bytes:,} source bytes),"
        f" {_count(item.decisions, 'decision')} ({item.open_decisions} open, {_count(item.answers, 'answer')})",
    )
    console.print(
        f"  {_count(item.threads, 'thread')} ({item.open_threads} open, {_count(item.comments, 'comment')}),"
        f" {_count(item.files, 'file')} ({_count(item.blobs, 'distinct blob')}, {item.file_bytes:,} bytes)",
    )
    for board_id, n in item.references.items():
        console.print(f"  Named by {_count(n, 'frame')} on board {board_id}")


def _blob(console: Console, blob: "Blob") -> None:
    reach = "still active" if blob.active else "unreferenced"
    if blob.since is not None:
        reach = f"archive only since {blob.since.astimezone(UTC):%Y-%m-%d %H:%M:%S}"
    console.print(f"{blob.sha256}  {blob.size:,} bytes  {reach}")
    console.print(f"  {blob.archived} archived and {blob.active} active paths  {' '.join(blob.artifacts)}")


def _count(n: int, one: str) -> str:
    return f"{n} {one}" if n == 1 else f"{n} {one}s"
