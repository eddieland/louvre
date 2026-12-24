"""Presence: which agents are at work on an artifact now, and at what (REQUIREMENTS U14).

An agent is present on an artifact from its own calls, without saying so: each tool call that names the artifact, by
its id or by a thread or a decision on it, keeps the agent present there for `NOTED_FOR`, as `here`, so an agent
written against canopy's contract alone shows where it works. One that says more calls `presence_set`: it is
reading, revising, or replying in a thread, with a line of note, for as long as it names; its calls keep it present
meanwhile, and the call that does what it said, a version published or a comment written, brings it back to `here`,
as an assistant's "is thinking" clears when it answers; the note it gave revising stays, on the version it published.
Saying it is done ends its presence at once, though a wait of its still open says so again.

A reader wants to see an agent's work at the comment they wrote, so Louvre keeps which threads it is `at_work` on: the
one it names, replying or revising; or, where it says only that it is revising, those it holds and nobody has answered
as it says so (louvre.core.holds). That is what Louvre saw it be given, so nothing more is asked of it, and a comment it
has not read is never shown as worked on. One it is given later joins them once it says so again.

An agent that crashes says nothing. What it said stands until its time runs out, but once none of its calls on the
artifact has come for `QUIET_AFTER` it is `quiet`: a page then says when it was last heard from there, not that it is
at work. Its calls on other artifacts, or on none, do not count: they may be another session's, whose calls would keep
one that died at work here. A wait whose client has gone is over at once, or in `WAIT_GRACE` where clients are known to
cut a call and make it again (`Presence.waited`), and until then its end is its own, which no other call moves.

Nothing outlives its expiry: a read leaves out a presence past it, and the next call writes over it afresh, so no page
says an agent is working after it has stopped. Every time is the database's, so every instance of the app agrees on
what has expired. A presence is the moment's, never a record: it is in no feed and no inbox, and it is not kept past
the next call. A call is noted at most once in `NOTED_EVERY` on each artifact, so an agent reading a page's threads
over and over writes almost nothing.
"""

from collections.abc import Iterable, Sequence
from datetime import timedelta
from enum import StrEnum
from typing import Final

from canopy_artifacts.contract.refusals import Code, Refused

from louvre.core import holds
from louvre.core.store import Permission, Row, Store, Via, bounded, iso

#: How long a call keeps its agent present on the artifacts it names.
NOTED_FOR: Final = timedelta(minutes=2)
#: How often a call is noted at most, on each artifact: a presence is seen to the nearest of these.
NOTED_EVERY: Final = timedelta(seconds=15)
#: How long an agent stays present waiting past its wait's end, so the page does not blink between two waits.
WAIT_GRACE: Final = timedelta(seconds=15)
#: How long an activity an agent says lasts, unless it names another, and the least and the most it may name.
SAID_FOR: Final = timedelta(minutes=5)
LEAST_FOR: Final = timedelta(seconds=10)
MOST_FOR: Final = timedelta(minutes=15)
#: How long after an agent's last call what it said it is doing is no longer taken as news. Writing a page whole, an
#: agent makes no call for a while: a real one took 19 seconds over 11 kB. As a call is noted only so often, this may
#: come up to `NOTED_EVERY` sooner.
QUIET_AFTER: Final = timedelta(seconds=90)
#: Whether the presence `p` is quiet, in SQL, `%(quiet)s` being `QUIET_AFTER`. An agent waiting is not: its call is
#: still open.
IS_QUIET: Final = "(p.activity NOT IN ('here', 'waiting') AND p.seen_at <= now() - %(quiet)s)"
#: The most characters of an activity's note: a line.
MAX_NOTE: Final = 140


class Activity(StrEnum):
    """What an agent present on an artifact is doing there."""

    #: Present from its calls, saying nothing more.
    HERE = "here"
    #: Reading the artifact, or its threads.
    READING = "reading"
    #: Writing a new version of it.
    REVISING = "revising"
    #: Writing a reply in one of its threads.
    REPLYING = "replying"
    #: Waiting for a person's comment or answer, in a call that returns when one comes (louvre.core.wait).
    WAITING = "waiting"


#: What an agent says that keeps what it was given its own (louvre.core.holds): not reading, which one that has just
#: come does too.
_AT_WORK: Final = frozenset({Activity.REVISING, Activity.REPLYING})


def noted(store: Store, completes: Activity | None = None) -> None:
    """Note that an agent's call, through `store`, named the artifacts it found, each by its id or a record's on it.

    An activity the agent said that has expired, or that `completes` names, as a publish completes revising, is
    `here` again. One that `completes` revising or replying also keeps what the agent was given on those artifacts its
    own a while more (louvre.core.holds). A call by a person, on the web, notes nothing: only agents are present.
    """
    author = store.scope.author
    if store.scope.via != Via.MCP or author.kind != "agent" or author.on_behalf_of is None or not store.named:
        return
    # Once the call did what was said, or the presence expired, it starts again as here; so does one whose wait is over,
    # and which does something else than wait again.
    again = (
        "(p.expires_at <= now() OR p.activity = %(completes)s"
        " OR p.activity = %(waiting)s AND p.expires_at <= now() + %(grace)s)"
    )
    with store.writing():
        if completes == Activity.REVISING:
            # What it said it was changing is the version's note: the round's summary, as the versions list says it.
            store.connection.execute(
                "UPDATE versions v SET note = p.note FROM presence p JOIN artifacts a ON a.id = p.artifact_id"
                " WHERE p.author_id = %(author)s AND p.activity = %(revising)s AND p.expires_at > now()"
                " AND p.note <> '' AND a.id = ANY(%(ids)s) AND v.artifact_id = a.id AND v.n = a.latest_version"
                " AND v.note = ''",
                {"author": author.id, "revising": Activity.REVISING.value, "ids": sorted(store.named)},
            )
        store.connection.execute(
            "INSERT INTO presence AS p (artifact_id, author_id, display_name, on_behalf_of, activity, note,"  # noqa: S608  (constant SQL; values are bound)
            " thread_id, since, seen_at, expires_at)"
            " SELECT a.id, %(author)s, %(name)s, %(for)s, %(here)s, '', NULL, now(), now(), now() + %(noted_for)s"
            " FROM artifacts a WHERE a.id = ANY(%(ids)s) AND a.deleted_at IS NULL"
            # In one order, so two calls by one agent on the same artifacts never wait on each other in turn.
            " ORDER BY a.id"
            " ON CONFLICT (artifact_id, author_id) DO UPDATE SET"
            f" activity = CASE WHEN {again} THEN %(here)s ELSE p.activity END,"
            f" note = CASE WHEN {again} THEN '' ELSE p.note END,"
            f" thread_id = CASE WHEN {again} THEN NULL ELSE p.thread_id END,"
            f" since = CASE WHEN {again} THEN now() ELSE p.since END,"
            " display_name = excluded.display_name, seen_at = now(),"
            # The time it named was for what it has now done; and a wait's end is the wait's, for it to find (`waited`).
            f" expires_at = CASE WHEN {again} THEN now() + %(noted_for)s"
            " WHEN p.activity = %(waiting)s THEN p.expires_at"
            " ELSE greatest(p.expires_at, now() + %(noted_for)s) END"
            # Written once in a while, or whenever it would expire sooner than the call keeps it.
            f" WHERE p.seen_at <= now() - %(every)s OR {again}"
            " OR p.activity <> %(waiting)s AND p.expires_at < now() + %(noted_for)s - %(every)s",
            {
                "author": author.id,
                "name": author.display_name,
                "for": author.on_behalf_of,
                "here": Activity.HERE.value,
                "waiting": Activity.WAITING.value,
                "noted_for": NOTED_FOR,
                "every": NOTED_EVERY,
                "grace": WAIT_GRACE,
                "ids": sorted(store.named),
                "completes": None if completes is None else completes.value,
            },
        )
        if completes in _AT_WORK:
            holds.keep(store, store.named, holds.HELD_FOR)


class Presence:
    """The agents present on the artifacts a store's scope reaches, held to that scope as its other records are."""

    def __init__(self, store: Store) -> None:
        """Serve presence through `store`, held to its scope."""
        self._store = store

    def say(
        self,
        artifact_id: str,
        activity: Activity | None,
        *,
        note: str = "",
        thread_id: str | None = None,
        lasting: timedelta = SAID_FOR,
    ) -> dict[str, object]:
        """Say what the scope's agent is doing on an artifact, for `lasting`; None for nothing, as it leaves.

        One revising or replying keeps what it was given there its own as long, and one leaving lets go of it
        (louvre.core.holds).

        Returns:
            The artifact's id, the activity, `done` for none, and while present, its note, its thread, and when it
            expires.

        Raises:
            Refused: `read_only` for a scope that is no agent's; `out_of_scope` for one that may not read, or an
                artifact outside it; `not_found` for no such artifact, or a thread not on it; `too_long` for a note
                over its bound; `invalid` for a thread with an activity but replying or revising, replying with none,
                or a time outside the bounds.
        """
        store = self._store
        author = store.scope.author
        if author.kind != "agent" or author.on_behalf_of is None:
            raise Refused(Code.READ_ONLY, "only an agent is present on an artifact")
        store.require(Permission.READ, Code.OUT_OF_SCOPE)
        bounded("note", note, MAX_NOTE)
        if activity == Activity.REPLYING and thread_id is None:
            raise Refused(Code.INVALID, "replying names the thread it is in")
        if thread_id is not None and activity not in _AT_WORK:
            raise Refused(Code.INVALID, "only replying, or revising, names a thread")
        if not LEAST_FOR <= lasting <= MOST_FOR:
            raise Refused(Code.INVALID, f"an activity lasts {LEAST_FOR.seconds} to {MOST_FOR.seconds} seconds")
        with store.writing():
            store.artifact_row(artifact_id)
            if (
                thread_id is not None
                and not store.connection.execute(
                    "SELECT 1 FROM threads WHERE id = %s AND artifact_id = %s",
                    (thread_id, artifact_id),
                ).fetchone()
            ):
                raise Refused(Code.NOT_FOUND, f"no thread {thread_id!r} on {artifact_id}")
            if activity is None:
                store.connection.execute(
                    "DELETE FROM presence WHERE artifact_id = %s AND author_id = %s",
                    (artifact_id, author.id),
                )
                holds.keep(store, {artifact_id}, timedelta(0))
                return {"artifact_id": artifact_id, "activity": "done"}
            # The same activity, said again while it lasts, keeps the time it started, and the threads it is on.
            again = (
                "p.expires_at > now() AND p.activity = excluded.activity"
                " AND p.thread_id IS NOT DISTINCT FROM excluded.thread_id"
            )
            row = store.connection.execute(
                "INSERT INTO presence AS p (artifact_id, author_id, display_name, on_behalf_of, activity, note,"  # noqa: S608  (constant SQL; values are bound)
                " thread_id, threads, since, said_at, seen_at, expires_at)"
                " VALUES (%(artifact)s, %(author)s, %(name)s, %(for)s, %(activity)s, %(note)s, %(thread)s,"
                " array_remove(ARRAY[%(thread)s::text], NULL), now(), now(), now(), now() + %(lasting)s)"
                " ON CONFLICT (artifact_id, author_id) DO UPDATE SET"
                f" since = CASE WHEN {again} THEN p.since ELSE now() END,"
                f" threads = CASE WHEN {again} THEN p.threads ELSE excluded.threads END,"
                " activity = excluded.activity, note = excluded.note, thread_id = excluded.thread_id,"
                " display_name = excluded.display_name, said_at = now(), seen_at = now(),"
                " expires_at = excluded.expires_at RETURNING expires_at",
                {
                    "artifact": artifact_id,
                    "author": author.id,
                    "name": author.display_name,
                    "for": author.on_behalf_of,
                    "activity": activity.value,
                    "note": note,
                    "thread": thread_id,
                    "lasting": lasting,
                },
            ).fetchone()
            if activity in _AT_WORK:
                holds.keep(store, {artifact_id}, holds.HELD_FOR)
            if activity == Activity.REVISING and thread_id is None:
                store.connection.execute(
                    "UPDATE presence SET threads = ARRAY(SELECT unnest(threads) UNION SELECT unnest(%s::text[]))"
                    " WHERE artifact_id = %s AND author_id = %s",
                    (holds.unanswered(store, artifact_id), artifact_id, author.id),
                )
        assert row is not None  # noqa: S101  (an upsert returns its row)
        return {
            "artifact_id": artifact_id,
            "activity": activity.value,
            "note": note,
            "thread_id": thread_id,
            "expires_at": iso(row["expires_at"]),
        }

    def present(self, artifact_id: str) -> list[dict[str, object]]:
        """List the agents present on an artifact, the longest at their activity first.

        Returns:
            Each agent, as a comment's author is named, with the person it works for named too; its activity, note,
            and thread; the `threads` it is at work on (`at_work`), the one a person wrote in last at the end; since
            when it has been at it; when it last called, and whether it has been `quiet` since; and when it is gone
            unless it calls again.

        Raises:
            Refused: `out_of_scope` for a scope that may not read, or an artifact outside it; `not_found` for none.
        """
        store = self._store
        with store.reading():
            store.artifact_row(artifact_id)
            rows = store.connection.execute(
                f"SELECT p.*, a.display_name AS on_behalf_of_name, {IS_QUIET} AS quiet FROM presence p"  # noqa: S608  (constant SQL; values are bound)
                " JOIN accounts a ON a.id = p.on_behalf_of"
                " WHERE p.artifact_id = %(artifact)s AND p.expires_at > now() ORDER BY p.since, p.author_id",
                {"artifact": artifact_id, "quiet": QUIET_AFTER},
            ).fetchall()
            working = at_work(store, artifact_id, rows)
        return [
            _present_json(row, [str(w["thread_id"]) for w in working if w["author_id"] == row["author_id"]])
            for row in rows
        ]

    def is_present(self, artifact_id: str) -> bool:
        """Say whether the scope's agent is present on an artifact now, whatever it is doing.

        Returns:
            True when it is.
        """
        with self._store.reading():
            row = self._store.connection.execute(
                "SELECT 1 FROM presence WHERE artifact_id = %s AND author_id = %s AND expires_at > now()",
                (artifact_id, self._store.scope.author.id),
            ).fetchone()
        return row is not None

    def waited(self, artifact_id: str, until: str, *, lasting: timedelta = timedelta(0)) -> None:
        """End the scope's agent's waiting, once `lasting` has passed, if it is the one `say` gave `until` as its end.

        One that is waiting afresh has another end, and goes on.
        """
        store = self._store
        with store.writing():
            store.artifact_row(artifact_id)
            store.connection.execute(
                "UPDATE presence SET expires_at = least(expires_at, now() + %s) WHERE artifact_id = %s"
                " AND author_id = %s AND activity = %s AND date_trunc('milliseconds', expires_at) = %s::timestamptz",
                (lasting, artifact_id, store.scope.author.id, Activity.WAITING.value, until),
            )


def at_work(store: Store, artifact_id: str, present: Iterable[Row] | None = None) -> Sequence[Row]:
    """List the threads on an artifact that an agent present there is at work on, in the caller's transaction.

    One it named stays while it is at it; any other, while what it was given there is unanswered. Where the caller has
    read who is `present`, each with its `activity`, it is not read again for nobody at work.

    Returns:
        A row a thread and an agent, the thread a person wrote in last at the end of each agent's: `author_id`,
        `thread_id`, and `since` when it has been at it; whether it had `read` what a person last wrote there before it
        said so; and whether it has gone `quiet`, so may be at it no longer.
    """
    if present is not None and not any(p["activity"] in _AT_WORK for p in present):
        return []
    return store.connection.execute(
        # Each thread's comments are read once, however many agents are at work on it.
        "WITH p AS (SELECT * FROM presence WHERE artifact_id = %(artifact)s AND expires_at > now()"  # noqa: S608  (constant SQL; values are bound)
        " AND activity IN ('revising', 'replying')),"
        # The thread it named is the one, whoever wrote the row: a process from before `threads` was kept leaves it be.
        " on_it AS (SELECT p.*, unnest(CASE WHEN p.thread_id IS NULL THEN p.threads ELSE ARRAY[p.thread_id] END) AS id"
        " FROM p),"
        " c AS (SELECT c.thread_id, c.created_at, w.kind, max(c.created_at) FILTER (WHERE w.kind = 'agent')"
        " OVER (PARTITION BY c.thread_id) AS answered_at FROM comments c JOIN authors w ON w.id = c.author_id"
        " WHERE c.thread_id IN (SELECT id FROM on_it) AND c.deleted_at IS NULL),"
        " said AS (SELECT thread_id, max(created_at) AS person_at,"
        " min(created_at) FILTER (WHERE created_at > coalesce(answered_at, '-infinity')) AS asked_at"
        " FROM c WHERE kind = 'person' GROUP BY thread_id)"
        f" SELECT p.author_id, t.id AS thread_id, p.since, {IS_QUIET} AS quiet,"
        # One it has not read may be named all the same, told of it some other way: `least` passes over a NULL.
        " coalesce(said.person_at <= least(p.said_at, t.seen_at, h.given_at), false) AS read"
        " FROM on_it p JOIN threads t ON t.id = p.id LEFT JOIN said ON said.thread_id = t.id"
        " LEFT JOIN holds h ON h.thread_id = t.id AND h.author_id = p.author_id"
        " WHERE p.thread_id IS NOT NULL OR t.state = 'open' AND said.asked_at <= p.said_at"
        " AND said.asked_at <= h.given_at"
        " ORDER BY p.author_id, said.person_at, t.id",
        {"artifact": artifact_id, "quiet": QUIET_AFTER},
    ).fetchall()


def _present_json(row: Row, threads: Sequence[str]) -> dict[str, object]:
    return {
        "author": {
            "id": row["author_id"],
            "display_name": row["display_name"],
            "kind": "agent",
            "on_behalf_of": row["on_behalf_of"],
            "on_behalf_of_name": row["on_behalf_of_name"],
        },
        "activity": row["activity"],
        "note": row["note"],
        "thread_id": row["thread_id"],
        "threads": threads,
        "quiet": row["quiet"],
        "since": iso(row["since"]),
        "seen_at": iso(row["seen_at"]),
        "expires_at": iso(row["expires_at"]),
    }
