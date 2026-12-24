"""Holds: which agents were given a comment, and until when it is theirs to answer (REQUIREMENTS U15, U18).

An agent that is given a thread, by whichever call reads it, holds it for `HELD_FOR`. Until then `feedback_pending`
(louvre.core.pending) gives it to nobody else, unless a person writes more in it, and says when to ask again; after,
unanswered, it gives it to the next session that asks. So a comment never waits on an agent that is no longer there.

Two sessions of one agent look the same: they share a token, a client sends nothing that tells one from the next, and
MCP has no sessions since its version of 2026-07-28 (D010). So a hold is safe without telling them apart. A call that
only reads, or waits, never lengthens it, as it may be the next session's, looking around: that one would keep the
hold of the one that died. Two things do, as they are an agent at work: saying so, with `presence_set`, for as long as
it names, and doing it, a version published or a comment written, for `HELD_FOR` more (`keep`). The next session may do
those on the same page too, so none lasts past `MOST_HELD` from when the thread was given. The price is that an agent
that works for longer and says nothing may find another at it as well, which is better than nobody.

Only what an agent is given from now on is held: a thread read before holds were kept has none, and is offered to
nobody until a person writes in it again. All that reads or writes holds is here.
"""

from collections.abc import Collection, Sequence
from datetime import timedelta
from typing import Final

from louvre.core.store import Row, Store

#: How long a thread is held from when it is given, and from when its agent last did something on its artifact.
HELD_FOR: Final = timedelta(minutes=2)
#: The longest a thread is held from when it is given, whatever its agent says: as long as it may name.
MOST_HELD: Final = timedelta(minutes=15)

#: Until when the thread `t` is held, by whoever holds it longest, in SQL: NULL for one no agent was given.
UNTIL: Final = "(SELECT max(h.until) FROM holds h WHERE h.thread_id = t.id)"
#: Until when the agent `%(author)s` said it is at work on the artifact of the thread `t`, in SQL; NULL if it did not.
_NAMED: Final = (
    "(SELECT p.expires_at FROM presence p WHERE p.artifact_id = t.artifact_id AND p.author_id = %(author)s"
    " AND p.activity IN ('revising', 'replying'))"
)


def give(store: Store, thread_ids: Collection[str], afresh: Collection[str]) -> None:
    """Have the scope's agent hold the threads `thread_ids` its call read, `afresh` those named, though it did before.

    For `HELD_FOR`, or for as long as it has said it is at work there: an agent may say so in the same breath. Afresh
    are those with words new to agents, and those `feedback_pending` gives it. Any other it has held before it does not
    hold again for reading it again, or one looking on and on would keep it from everyone; nor one no agent has held,
    read before holds were kept.
    """
    author = store.scope.author
    store.connection.execute(
        "INSERT INTO holds AS h (thread_id, author_id, display_name, given_at, until)"  # noqa: S608  (constant SQL; values are bound)
        " SELECT t.id, %(author)s, %(name)s, now(),"
        f" least(now() + %(most)s, greatest(now() + %(held_for)s, {_NAMED})) FROM threads t"
        f" WHERE t.id = ANY(%(ids)s) AND (t.id = ANY(%(afresh)s) OR {UNTIL} IS NOT NULL AND NOT EXISTS (SELECT 1"
        " FROM holds h WHERE h.thread_id = t.id AND h.author_id = %(author)s)) ORDER BY t.id"
        " ON CONFLICT (thread_id, author_id) DO UPDATE SET display_name = excluded.display_name,"
        " given_at = excluded.given_at, until = greatest(h.until, excluded.until)",
        {
            "author": author.id,
            "name": author.display_name,
            "held_for": HELD_FOR,
            "most": MOST_HELD,
            "ids": list(thread_ids),
            "afresh": list(afresh),
        },
    )


def keep(store: Store, artifact_ids: Collection[str], lasting: timedelta) -> None:
    """Have the scope's agent hold what it was lately given on `artifact_ids` for `lasting` from now, and no longer.

    Longer only while it says it is revising or replying there, for as long as it named; for no time, once it says it
    is done, it lets go of it. None of it is held past `MOST_HELD` from when it was given.
    """
    who = {"author": store.scope.author.id, "most": MOST_HELD}
    # Locked in one order, so two calls by one agent never wait on each other in turn.
    held = store.connection.execute(
        "SELECT h.thread_id FROM holds h JOIN threads t ON t.id = h.thread_id WHERE h.author_id = %(author)s"
        " AND h.given_at > now() - %(most)s AND t.artifact_id = ANY(%(ids)s) ORDER BY h.thread_id"
        " FOR NO KEY UPDATE OF h",
        who | {"ids": sorted(artifact_ids)},
    ).fetchall()
    if held:
        store.connection.execute(
            f"UPDATE holds h SET until = least(h.given_at + %(most)s, greatest(now() + %(lasting)s, {_NAMED}))"  # noqa: S608  (constant SQL; values are bound)
            " FROM threads t WHERE t.id = h.thread_id AND h.author_id = %(author)s AND h.thread_id = ANY(%(threads)s)",
            who | {"lasting": lasting, "threads": [str(h["thread_id"]) for h in held]},
        )


def of(store: Store, thread_ids: Collection[str]) -> Sequence[Row]:
    """List who was given each of `thread_ids`, whoever holds it longest first, in the caller's transaction.

    Returns:
        A row a thread and an agent: `thread_id`, `display_name`, `given_at`, `until`, and `seconds`, how many are
        left until then.
    """
    return store.connection.execute(
        "SELECT thread_id, display_name, given_at, until, ceil(extract(epoch FROM until - now()))::int AS seconds"
        " FROM holds WHERE thread_id = ANY(%s) ORDER BY until DESC, author_id",
        (list(thread_ids),),
    ).fetchall()
