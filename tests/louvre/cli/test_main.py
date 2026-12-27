import os
from unittest import mock

from click.testing import CliRunner
from fastapi import FastAPI

from louvre import version
from louvre.cli.main import cli
from louvre.core import accounts
from louvre.core.db import Connection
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


def test_purge_says_what_it_would_purge_until_told_yes(
    runner: CliRunner,
    database_url: str,
    agent: MakeAgent,
    conn: Connection,
) -> None:
    artifact = str(agent().publish(title="Old notes", content_type="text/markdown", content="# Old")["artifact_id"])
    Store(conn, accounts.person_scope(person(conn, "sam"))).delete_artifact(artifact)
    conn.execute("UPDATE artifacts SET deleted_at = now() - interval '40 days' WHERE id = %s", (artifact,))

    with mock.patch.dict(os.environ, {"DATABASE_URL": database_url}):
        planned = runner.invoke(cli, ["purge"], prog_name="louvre")
        younger = runner.invoke(cli, ["purge", "--older-than", "60", "--yes"], prog_name="louvre")
        purged = runner.invoke(cli, ["purge", "--yes"], prog_name="louvre")

    assert planned.exit_code == 0
    assert "Old notes" in planned.stdout
    assert "Would purge 1 archived artifact and 0 files (0 bytes), archived over 30 days ago." in planned.stdout
    assert younger.stdout == "Purged 0 archived artifacts and 0 files (0 bytes).\n"
    assert purged.stdout.endswith("Purged 1 archived artifact and 0 files (0 bytes).\n")
    assert conn.execute("SELECT count(*) AS n FROM artifacts").fetchone() == {"n": 0}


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
