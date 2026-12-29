"""Archive and restore across both kinds of item, including data from 0.2.0."""

from datetime import datetime
from pathlib import Path
from unittest import mock

import pytest
from canopy_artifacts.contract.refusals import Code, Refused

from louvre.core import accounts, db, files
from louvre.core.archive import Collection, Selection, listed
from louvre.core.boards import Boards, Framed
from louvre.core.store import Store
from tests.conftest import MakeAgent, person


def test_a_board_keeps_its_frames_and_never_archives_them(agent: MakeAgent, conn: db.Connection) -> None:
    worker = agent()
    page = str(worker.publish(title="Plums", content_type="text/html", content="Fruit")["artifact_id"])
    rows = [[Framed(page, "Phone", 390, 844)]]
    boards = Boards(worker)
    board = str(boards.publish(title="Market", rows=rows, origin={"study": "fruit"})["board_id"])
    before = boards.find(board)
    picked = Selection(board_ids=[board])
    with pytest.raises(Refused) as error:
        picked.change(agent(), archived=True)
    assert error.value.code == Code.OUT_OF_SCOPE

    receipt = picked.change(worker, archived=True)
    assert boards.find(board) is None
    assert boards.listed() == []
    assert worker.read(page)["content"] == "Fruit"
    with pytest.raises(Refused) as error:
        boards.publish(title="Replaced", rows=rows, board_id=board)
    assert error.value.code == Code.NOT_FOUND
    assert listed(agent(), Collection.BOARDS) == []
    [entry] = listed(worker, Collection.BOARDS, origin={"study": "fruit"})
    assert entry["archived_at"] == receipt["archived_at"]
    assert entry["frames"] == 1
    assert entry["archived_by"] == {
        "kind": "agent",
        "id": worker.scope.author.id,
        "on_behalf_of": worker.scope.account_id,
        "display_name": worker.scope.author.display_name,
    }
    owner = Store(conn, accounts.person_scope(person(conn, "sam")))
    restored = picked.change(owner, archived=False)
    assert boards.find(board) == before
    assert listed(worker, Collection.BOARDS) == []
    row = conn.execute("SELECT restored_by, restored_at FROM boards WHERE id = %s", (board,)).fetchone()
    assert row
    assert row["restored_by"]["id"] == owner.scope.author.id
    assert row["restored_at"] == datetime.fromisoformat(str(restored["restored_at"]))


def test_a_mixed_selection_is_atomic_and_can_undo_either_action(agent: MakeAgent) -> None:
    worker = agent()
    page = str(worker.publish(title="Gold", content_type="text/html", content="Gold")["artifact_id"])
    rows = [[Framed(page, "Phone", 390, 844)]]
    boards = Boards(worker)
    board = str(boards.publish(title="Metals", rows=rows)["board_id"])
    other = str(Boards(agent()).publish(title="Other", rows=rows)["board_id"])
    with pytest.raises(Refused) as failure:
        Selection(artifact_ids=[page], board_ids=[board, other]).change(worker, archived=True)
    assert failure.value.code == Code.OUT_OF_SCOPE
    assert len(boards.listed()) == 2
    assert worker.read(page)["content"] == "Gold"

    picked = Selection(artifact_ids=[page, page], board_ids=[board])
    first = picked.change(worker, archived=True)
    assert first["artifact_ids"] == [page]
    when = datetime.fromisoformat(str(first["archived_at"]))
    restored = Selection(artifact_ids=[page], board_ids=[board], archived_at=when).change(worker, archived=False)
    back = Selection(
        artifact_ids=[page],
        board_ids=[board],
        restored_at=datetime.fromisoformat(str(restored["restored_at"])),
    )
    back.change(worker, archived=True)
    with pytest.raises(Refused) as stale:
        Selection(artifact_ids=[page], board_ids=[board], archived_at=when).change(worker, archived=False)
    assert stale.value.code == Code.NOT_FOUND
    assert boards.find(board) is None
    assert listed(worker, Collection.ARTIFACTS)
    picked.change(worker, archived=False)
    with pytest.raises(Refused) as stale:
        back.change(worker, archived=True)
    assert stale.value.code == Code.NOT_FOUND
    assert boards.find(board)
    assert worker.read(page)["content"] == "Gold"


def test_migrate_release_files_and_boards_then_use_the_old_queries_again(conn: db.Connection) -> None:
    png = (Path(__file__).parents[2] / "fixtures" / "images" / "rgb.png").read_bytes()
    with conn.transaction(force_rollback=True):
        conn.execute("CREATE SCHEMA release")
        conn.execute("SET LOCAL search_path TO release")
        release = [m for m in db.migrations() if m[0] <= 14]
        with mock.patch.object(db, "migrations", autospec=True, return_value=release):
            db.migrate(conn)
        sam = person(conn, "sam")
        conn.execute(
            "INSERT INTO artifacts (id, namespace, title, origin, latest_version, owner_id, created_at, updated_at,"
            " deleted_at) VALUES ('a_old', 'studio', 'Sun', '{}', 1, %s, now(), now(), now())",
            (sam.id,),
        )
        conn.execute(
            "INSERT INTO versions (artifact_id, n, content_type, sha256, content, text, created_at, files_key)"
            " VALUES ('a_old', 1, 'text/html', 'hash', '<img src=sky.png>', '', now(), 'first')",
        )
        files.insert(conn, "a_old", 1, [files.File("sky.png", files.Type.PNG, png)])
        conn.execute(
            """INSERT INTO boards (id, namespace, title, origin, frames, owner_id, created_at, updated_at)
            VALUES ('b_old', 'studio', 'Summer', '{}',
              '[{"artifact_id":"a_old","id":"f1","label":"Small","x":0,"y":0,"width":390,"height":844}]',
              %s, now(), now())""",
            (sam.id,),
        )

        db.migrate(conn)
        owner = Store(conn, accounts.person_scope(sam))
        [entry] = listed(owner, Collection.ARTIFACTS)
        assert entry["archived_by"] == {"id": sam.id, "display_name": "Sam", "kind": "person", "on_behalf_of": None}
        assert files.served(conn, "a_old", 1, "first", "sky.png") is None
        owner.restore_artifact("a_old")
        assert files.served(conn, "a_old", 1, "first", "sky.png") == (files.Type.PNG, png)
        board = Selection(board_ids=["b_old"])
        board.change(owner, archived=True)

        # Roll back the application. The old writer uses read_at, and it knows nothing of deleted_at on boards.
        with mock.patch.object(db, "migrations", autospec=True, return_value=release):
            assert db.migrate(conn) == []
        conn.execute(
            "INSERT INTO reads (account_id, artifact_id, version, seq, read_at) VALUES (%s,'a_old',1,0,now())",
            (sam.id,),
        )
        assert conn.execute("SELECT read_at FROM reads").fetchall() == [{"read_at": None}]
        assert conn.execute("SELECT * FROM boards").fetchall() == []
        assert conn.execute("UPDATE boards SET title = 'Changed' WHERE id = 'b_old'").rowcount == 0
        assert db.migrate(conn) == []
        board.change(owner, archived=False)
        found = Boards(owner).find("b_old")
        assert found
        assert found.title == "Summer"
        assert found.frames[0].artifact_id == "a_old"
        assert files.served(conn, "a_old", 1, "first", "sky.png") == (files.Type.PNG, png)


def test_writes_by_a_rolled_back_server_replace_the_writer_and_invalidate_undo(
    agent: MakeAgent,
    conn: db.Connection,
) -> None:
    worker = agent()
    page = str(worker.publish(title="Skies", content_type="text/html", content="Clouds")["artifact_id"])
    picked = Selection(artifact_ids=[page])
    picked.change(worker, archived=True)
    owner = Store(conn, accounts.person_scope(person(conn, "sam")))
    restore = Selection.model_validate(picked.change(owner, archived=False))

    # A 0.2.0 owner can only set or clear deleted_at. They cannot identify a new transition to newer readers.
    conn.execute("UPDATE artifacts SET deleted_at = now() WHERE id = %s", (page,))
    conn.execute("UPDATE artifacts SET deleted_at = NULL WHERE id = %s", (page,))
    with pytest.raises(Refused) as stale:
        restore.change(owner, archived=True)
    assert stale.value.code == Code.NOT_FOUND

    picked.change(worker, archived=True)
    conn.execute("UPDATE artifacts SET deleted_at = NULL WHERE id = %s", (page,))
    conn.execute("UPDATE artifacts SET deleted_at = now() WHERE id = %s", (page,))
    [entry] = listed(owner, Collection.ARTIFACTS)
    assert entry["archived_by"] == {
        "kind": "person",
        "id": owner.scope.account_id,
        "display_name": "Sam",
        "on_behalf_of": None,
    }
    row = conn.execute("SELECT restored_by FROM artifacts WHERE id = %s", (page,)).fetchone()
    assert row
    assert row["restored_by"] == entry["archived_by"]
