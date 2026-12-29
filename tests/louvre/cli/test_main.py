import os
from datetime import UTC, datetime
from unittest import mock

from click.testing import CliRunner
from fastapi import FastAPI
from syrupy.assertion import SnapshotAssertion

from louvre import version
from louvre.cli import main
from louvre.cli.main import cli
from louvre.core import accounts, store
from louvre.core.archive import Selection
from louvre.core.boards import Boards, Framed
from louvre.core.db import Connection
from louvre.core.files import File, Type
from louvre.core.store import Store
from louvre.web import serving
from tests.conftest import MakeAgent, person


def test_version_prints_the_installed_version(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["--version"], prog_name="louvre")

    assert result.exit_code == 0
    assert result.stdout == f"louvre {version()}\n"


def test_help_names_the_program(runner: CliRunner) -> None:
    result = runner.invoke(cli, ["-h"], prog_name="louvre")

    assert result.exit_code == 0
    assert result.stdout.startswith("Usage: louvre [OPTIONS] COMMAND [ARGS]...")


def test_serve_runs_the_web_app(runner: CliRunner) -> None:
    with mock.patch.object(serving, "run", autospec=True) as run:
        result = runner.invoke(cli, ["serve", "--port", "9001"], prog_name="louvre")

    assert result.exit_code == 0
    (app,), options = run.call_args
    assert isinstance(app, FastAPI)
    assert options == {"host": "127.0.0.1", "port": 9001}


def test_migrate_and_demo_need_a_database(runner: CliRunner) -> None:
    with mock.patch.dict(os.environ, {"DATABASE_URL": "", "POSTGRES_URL": ""}):
        result = runner.invoke(cli, ["migrate"], prog_name="louvre")

    assert result.exit_code == 1
    assert "set DATABASE_URL or POSTGRES_URL" in result.stderr


def test_demo_publishes_once(runner: CliRunner, database_url: str, conn: Connection) -> None:
    with mock.patch.dict(os.environ, {"DATABASE_URL": database_url}):
        first = runner.invoke(cli, ["demo"], prog_name="louvre")
        again = runner.invoke(cli, ["demo"], prog_name="louvre")
        migrated = runner.invoke(cli, ["migrate"], prog_name="louvre")

    assert first.stdout == "published the demo in demo\n"
    assert again.stdout == "the demo is published already\n"
    assert migrated.stdout == "the database is up to date\n"
    row = conn.execute("SELECT count(*) AS n FROM artifacts WHERE namespace = 'demo'").fetchone()
    assert row == {"n": 56}


def test_cleanup_has_only_a_read_only_preview(
    runner: CliRunner,
    database_url: str,
    agent: MakeAgent,
    conn: Connection,
    snapshot: SnapshotAssertion,
) -> None:
    worker = agent()
    ink = File("ink.txt", Type.TEXT, b"ink")
    paper = File("paper.txt", Type.TEXT, b"paper")
    # The file references sort by id, so give the two artifacts stable ids for the snapshot.
    with mock.patch.object(store, "_id", autospec=True, side_effect=["a_old", "a_kept"]):
        old = str(
            worker.publish(title="Old notes", content_type="text/html", content="É", files=[ink, paper])["artifact_id"],
        )
        kept = str(worker.publish(title="Keep", content_type="text/html", content="II", files=[ink])["artifact_id"])
    board = str(Boards(worker).publish(title="Study", rows=[[Framed(kept, "Phone", 390, 844)]])["board_id"])
    sam = Store(conn, accounts.person_scope(person(conn, "sam")))
    Selection(artifact_ids=[old, kept], board_ids=[board]).change(sam, archived=True)
    conn.execute("UPDATE artifacts SET deleted_at = '2000-01-01T00:00:00Z'")
    conn.execute("UPDATE board_records SET deleted_at = '2000-01-01T00:00:00Z'")
    with (
        mock.patch.dict(os.environ, {"DATABASE_URL": database_url, "PGOPTIONS": "-c default_transaction_read_only=on"}),
        mock.patch.object(main, "datetime", autospec=True) as clock,
    ):
        clock.now.return_value = datetime(2000, 2, 10, tzinfo=UTC)
        planned = runner.invoke(cli, ["purge"])
        older = runner.invoke(cli, ["purge", "--older-than", "60"])
        for switch in ("--yes", "--apply", "--force"):
            assert runner.invoke(cli, ["purge", switch]).exit_code == 2
        for invalid in ("-1", "999999999999"):
            assert runner.invoke(cli, ["purge", "--older-than", invalid]).exit_code == 2

    assert planned.exit_code == 0, planned.exception
    assert planned.stdout.rstrip().replace(board, "b_study") == snapshot
    assert older.exit_code == 0, older.exception
    assert "Old notes" not in older.stdout
    assert "0 boards and 0 artifacts" in older.stdout
    assert "0 logical bytes" in older.stdout
    sam.restore_artifact(old)
    sam.restore_artifact(kept)
    assert worker.read(old)["content"] == "É"
    assert conn.execute("SELECT count(*) AS n FROM files").fetchone() == {"n": 3}
    assert conn.execute("SELECT count(*) AS n FROM board_records WHERE deleted_at IS NOT NULL").fetchone() == {"n": 1}


def test_the_archive_report_needs_only_read_access_and_has_no_apply_switch(
    runner: CliRunner,
    database_url: str,
    agent: MakeAgent,
    conn: Connection,
) -> None:
    worker = agent()
    made = str(worker.publish(title="A note", content_type="text/html", content="é")["artifact_id"])
    worker.delete_artifact(made)
    conn.execute("INSERT INTO blobs (sha256, data) VALUES (%s, %s)", ("d" * 64, b"stray"))
    with mock.patch.dict(
        os.environ,
        {"DATABASE_URL": database_url, "PGOPTIONS": "-c default_transaction_read_only=on"},
    ):
        result = runner.invoke(cli, ["archive-report"])
        refused = runner.invoke(cli, ["archive-report", "--yes"])

    assert result.exit_code == 0, result.exception
    assert made in result.stdout
    assert "1 archived artifact, 2 source bytes" in result.stdout
    assert "read only" in result.stdout
    assert "unreferenced" in result.stdout
    assert "since unknown" not in result.stdout
    assert refused.exit_code == 2
    worker.restore_artifact(made)
    assert worker.read(made)["content"] == "é"
