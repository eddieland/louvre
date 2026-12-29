"""Put artifacts and boards away or bring them back together (M25).

A board owns its layout, never its artifacts. Change exactly the rows named, in one transaction. Lock artifacts
first, then boards, each in id order, even when callers supplied overlapping selections in opposite orders.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import TYPE_CHECKING, Final, assert_never

from canopy_artifacts.contract.refusals import Code, Refused
from psycopg.sql import SQL, Identifier
from pydantic import AwareDatetime, BaseModel, ConfigDict

from louvre.core.db import MIGRATE_LOCK

if TYPE_CHECKING:
    from louvre.core.store import Row, Store

#: Replies share this transaction lock. Archive takes it exclusively, keyed by the artifact's id.
LOCK: Final = MIGRATE_LOCK + 2


class Collection(StrEnum):
    """The two tables whose rows can be archived."""

    ARTIFACTS = "artifacts"
    BOARDS = "board_records"


class Selection(BaseModel):
    """A selection from the shelf, the archive, or an Undo receipt. Times guard against a later change."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    artifact_ids: Sequence[str] = ()
    board_ids: Sequence[str] = ()
    #: One instant for an Undo, or a time per item selected in Archived.
    archived_at: AwareDatetime | None = None
    restored_at: AwareDatetime | None = None
    archived_times: Mapping[str, AwareDatetime] | None = None
    #: Allow a receipt to be sent back unchanged. The writer always comes from the authenticated scope.
    archived_by: Mapping[str, str | None] | None = None
    restored_by: Mapping[str, str | None] | None = None

    def change(self, store: "Store", *, archived: bool) -> dict[str, object]:
        """Archive or restore the whole selection and wake its watchers once it commits.

        Returns:
            The ids and exact UTC time to send back to undo this change.

        Raises:
            Refused: For an empty, stale, incomplete or unauthorized selection.
        """
        token = store.archive_token(writing=True)
        pages, boards = sorted(set(self.artifact_ids)), sorted(set(self.board_ids))
        self._validate(pages, boards, archived=archived)
        with store.writing():
            rows = []
            for table, ids in ((Collection.ARTIFACTS, pages), (Collection.BOARDS, boards)):
                if ids:
                    rows.extend(_locked(store, table, ids, token, archived=archived))
            self._check(store, rows, token, archived=archived)
            if pages:
                # Take the exclusive side of reply's lock in key order before the first change or seq lock.
                store.connection.execute(
                    "SELECT pg_advisory_xact_lock(%s, k) FROM (SELECT DISTINCT hashtext(id) AS k"
                    " FROM unnest(%s::text[]) id ORDER BY k) locks",
                    (LOCK, pages),
                )
            at = _instant(rows)
            writer = asdict(store.scope.author)
            author = json.dumps(writer)
            if boards:
                store.connection.execute(
                    "UPDATE board_records SET deleted_at = %s, archived_by = %s WHERE id = ANY(%s)"
                    if archived
                    else "UPDATE board_records SET deleted_at = NULL, archived_by = NULL,"
                    " restored_at = %s, restored_by = %s WHERE id = ANY(%s)",
                    (at, author, boards),
                )
            if pages:
                _change_artifacts(store, pages, at, author, archived=archived)
            store.named.update(pages, boards)
        return {
            "artifact_ids": pages,
            "board_ids": boards,
            "archived_at": _utc(at) if archived else None,
            "restored_at": None if archived else _utc(at),
            "archived_by" if archived else "restored_by": writer,
        }

    def _validate(self, pages: list[str], boards: list[str], *, archived: bool) -> None:
        if not pages and not boards:
            raise Refused(Code.INVALID, "Select at least one artifact or board.")
        if any("\x00" in item for item in (*pages, *boards)):
            raise Refused(Code.INVALID, "Invalid artifact or board id.")
        if (archived and (self.archived_at is not None or self.archived_times is not None)) or (
            not archived and self.restored_at is not None
        ):
            raise Refused(Code.INVALID, "This receipt is for the other action.")
        if self.archived_at is not None and self.archived_times is not None:
            raise Refused(Code.INVALID, "Use one receipt or the individual archive times.")
        if self.archived_times is not None and set(self.archived_times) != set(pages).union(boards):
            raise Refused(Code.INVALID, "Include the archive time of each selected item.")

    def _check(self, store: "Store", rows: Sequence["Row"], token: str | None, *, archived: bool) -> None:
        label = "items" if self.board_ids else "artifacts"
        stale = f"No {label} changed. A selected item is missing or has changed."
        for row in rows:
            expected = self.restored_at if archived else self.archived_at
            if self.archived_times is not None:
                expected = self.archived_times[str(row["id"])]
            if expected is not None and row["restored_at" if archived else "deleted_at"] != expected:
                raise Refused(Code.NOT_FOUND, stale)
            if token is not None and row["creator_token_id"] is None:
                raise Refused(
                    Code.OUT_OF_SCOPE,
                    f"No {label} changed. No publishing token was recorded. The owner can archive it.",
                )
            if row["owner_id"] != store.scope.account_id or (token is not None and row["creator_token_id"] != token):
                raise Refused(
                    Code.OUT_OF_SCOPE,
                    f"No {label} changed. Only the owner or publishing token may archive it.",
                )


def listed(
    store: "Store",
    table: Collection,
    *,
    item_id: str | None = None,
    origin: Mapping[str, str] | None = None,
) -> list[dict[str, object]]:
    """Read only this owner's or creator token's archive, newest first.

    Returns:
        The entries, optionally for just one saved link. A stranger's archive looks like a missing link.
    """
    token = store.archive_token()
    match table:
        case Collection.ARTIFACTS:
            detail = SQL("a.latest_version")
        case Collection.BOARDS:
            detail = SQL("jsonb_array_length(a.frames) AS frames")
        case _:
            assert_never(table)
    with store.reading():
        rows = store.connection.execute(
            SQL(
                "SELECT a.id, a.namespace, a.title, a.origin, {}, a.deleted_at,"
                " coalesce(a.archived_by, jsonb_build_object('id', c.id, 'display_name', c.display_name,"
                " 'kind', 'person', 'on_behalf_of', NULL)) AS archived_by"
                " FROM {} a JOIN accounts c ON c.id = a.owner_id"
                " WHERE a.owner_id = %(owner)s AND a.deleted_at IS NOT NULL"
                " AND (%(token)s::text IS NULL OR a.creator_token_id = %(token)s)"
                " AND (%(id)s::text IS NULL OR a.id = %(id)s) AND a.origin @> %(filter)s::jsonb"
                " AND (%(all)s OR a.namespace = ANY(%(namespaces)s)) ORDER BY a.deleted_at DESC, a.n DESC",
            ).format(detail, Identifier(table.value)),
            {
                "owner": store.scope.account_id,
                "token": token,
                "id": item_id,
                "filter": json.dumps(dict(origin or {})),
                **store.reach(),
            },
        ).fetchall()
    for row in rows:
        row["archived_at"] = _utc(row.pop("deleted_at"))
    return rows


def _locked(
    store: "Store",
    table: Collection,
    ids: Sequence[str],
    token: str | None,
    *,
    archived: bool,
) -> list["Row"]:
    # Postgres checks the state again after waiting. Filter hidden rows before distinguishing ownership failures.
    rows = store.connection.execute(
        SQL(
            "SELECT id, owner_id, creator_token_id, deleted_at, restored_at FROM {}"
            " WHERE id = ANY(%(ids)s) AND (deleted_at IS NULL) = %(archived)s"
            " AND (%(all)s OR namespace = ANY(%(namespaces)s))"
            " AND (%(archived)s OR (owner_id = %(owner)s"
            " AND (%(token)s::text IS NULL OR creator_token_id = %(token)s))) ORDER BY id FOR NO KEY UPDATE",
        ).format(Identifier(table.value)),
        {"ids": ids, "archived": archived, "owner": store.scope.account_id, "token": token} | store.reach(),
    ).fetchall()
    if len(rows) != len(ids):
        raise Refused(Code.NOT_FOUND, "No items changed. A selected item is missing or has changed.")
    return rows


def _instant(rows: Iterable["Row"]) -> datetime:
    # Even when the clock steps back, an old receipt must never match a new transition.
    at = datetime.now(UTC)
    for row in rows:
        for previous in (row["deleted_at"], row["restored_at"]):
            if isinstance(previous, datetime) and previous >= at:
                at = previous + timedelta(microseconds=1)
    return at


def _utc(at: datetime) -> str:
    return at.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _change_artifacts(store: "Store", ids: Sequence[str], at: datetime, author: str, *, archived: bool) -> None:
    if archived:
        store.connection.execute(
            "UPDATE artifacts SET deleted_at = %s, archived_by = %s WHERE id = ANY(%s)",
            (at, author, ids),
        )
    else:
        # All the rows are locked. Reserve one place per feed in commit order, keeping each event's own seq.
        store.lock_sequence()
        store.connection.execute(
            "UPDATE artifacts SET deleted_at = NULL, archived_by = NULL, restored_at = %s, restored_by = %s,"
            " comments_returned = (SELECT nextval('changes_seq_seq')),"
            " decisions_returned = (SELECT nextval('decision_events_seq_seq')) WHERE id = ANY(%s)",
            (at, author, ids),
        )
