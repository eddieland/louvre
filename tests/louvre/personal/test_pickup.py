"""`louvre pending`'s half: which instance and token it asks with, the call over MCP, and the lines it says."""

import dataclasses
import re
from typing import Final

import pytest

from louvre.core import accounts, receipts
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.store import Store
from louvre.personal import pickup
from louvre.personal.home import Config, Home, PersonalError
from louvre.personal.pickup import Reach
from tests.conftest import person, served, web_settings

#: A configuration of a personal instance's.
CONFIG: Final = Config(port=9111, login="eddie", name="Eddie", namespace="eddie")


def test_the_environment_names_another_instance(personal_home: Home) -> None:
    found = pickup.reach(personal_home, None, {"LOUVRE_URL": "https://louvre.test/", "LOUVRE_TOKEN": "lv_x"})

    assert found == Reach("https://louvre.test", "lv_x")


def test_the_personal_instance_is_asked_as_the_agent_named_or_the_only_one(personal_home: Home) -> None:
    personal_home.save(CONFIG)
    personal_home.save_tokens({"OpenCode": "lv_o"})
    assert pickup.reach(personal_home, None, {}) == Reach("http://127.0.0.1:9111", "lv_o")

    personal_home.save_tokens({"OpenCode": "lv_o", "Claude Code": "lv_c"})
    assert pickup.reach(personal_home, "Claude Code", {}) == Reach("http://127.0.0.1:9111", "lv_c")
    with pytest.raises(PersonalError, match="one of Claude Code, OpenCode"):
        pickup.reach(personal_home, None, {})
    with pytest.raises(PersonalError, match="no token for Copilot"):
        pickup.reach(personal_home, "Copilot", {})


def test_no_instance_says_to_run_up(personal_home: Home) -> None:
    with pytest.raises(PersonalError, match="louvre up"):
        pickup.reach(personal_home, None, {})


def test_nothing_waiting_says_nothing() -> None:
    assert pickup.said({"threads": [], "decisions": [], "more": {"threads": 0, "decisions": 0}}) == ""


def test_what_waits_is_a_line_each_and_where_to_read_it_whole() -> None:
    found = {
        "threads": [
            {
                "thread_id": "t_1",
                "artifact_id": "a_1",
                "artifact_title": "Checkout",
                "passage": "Batch the tax quote.",
                "comments": [{"name": "Ana Lima", "body": "Measured?\nAgainst what?"}],
            },
        ],
        "decisions": [
            {
                "decision_id": "d_1",
                "artifact_id": "a_1",
                "artifact_title": "Checkout",
                "question": "Ship it?",
                "answers": [{"name": "Ana Lima", "choices": ["Wait"], "note": "After the audit."}],
            },
        ],
        "more": {"threads": 0, "decisions": 0},
        "since": 7,
        "decisions_since": 3,
    }

    assert pickup.said(found).splitlines() == [
        "Louvre: people left 1 comment and 1 answer that wait for an agent.",
        '- "Checkout" (a_1, thread t_1): Ana Lima on "Batch the tax quote.": Measured? Against what?',
        '- "Checkout" (a_1, decision d_1): Ana Lima answered "Ship it?": Wait. After the audit.',
        (
            "Read them whole with thread_list or decision_read, and answer before other work on those artifacts; "
            "then feedback_wait with since=7 and decisions_since=3."
        ),
    ]


def test_edits_waiting_say_which_tool_reads_them() -> None:
    comment = {"name": "Ana Lima", "body": 'Edited on the page:\n- Hid "Shard it." (p)'}
    found = {
        "threads": [{"thread_id": "t_1", "artifact_id": "a_1", "artifact_title": "Checkout", "comments": [comment]}],
        "edits": [{"thread_id": "t_1", "artifact_id": "a_1"}, {"thread_id": "t_2", "artifact_id": "a_1"}],
    }

    assert "- some are edits to the page itself, to make in its source: edits_read on a_1." in pickup.said(found)


def test_one_an_agent_left_says_who_and_what_came_since_and_one_held_when_to_ask() -> None:
    left = {
        "thread_id": "t_1",
        "artifact_id": "a_1",
        "artifact_title": "Checkout",
        "comments": [{"name": "Ana Lima", "body": "Measured?"}],
        "read_by": [{"name": "canopy worker", "at": "2026-12-24T14:31:00.000Z"}],
        "versions": [2, 3],
    }

    lines = pickup.said({"threads": [left], "held": [{"thread_id": "t_2", "seconds": 1}]}).splitlines()

    assert lines[1] == (
        '- "Checkout" (a_1, thread t_1): Ana Lima: Measured? (canopy worker read this at 2026-12-24T14:31:00.000Z and '
        "did not answer; version 3 came since and may answer it)"
    )
    assert lines[2] == (
        "- 1 comment is with a session that was given it before. Unless that was you, leave it, and call "
        "feedback_pending again in 1 second for what is still unanswered."
    )


def test_a_long_comment_is_cut_to_a_line() -> None:
    found = {
        "threads": [
            {
                "thread_id": "t",
                "artifact_id": "a",
                "artifact_title": "T",
                "comments": [{"name": "A", "body": "x" * 400}],
            },
        ],
        "more": {"threads": 3},
    }

    lines = pickup.said(found).splitlines()

    assert lines[1].endswith("x…")
    assert len(lines[1]) < pickup.QUOTED + 40
    assert lines[2] == "- and 3 more: call feedback_pending again for them."


def test_an_instance_down_is_said() -> None:
    with pytest.raises(PersonalError, match="did not answer"):
        pickup.ask(Reach("http://127.0.0.1:9", "lv_x"), {})


def test_two_comments_left_while_no_agent_ran_are_found_and_seen(database_url: str, conn: Connection) -> None:
    sam = person(conn, "sam", "Sam Okafor")
    _, secret = accounts.mint(conn, sam, "OpenCode", "sam", {"read", "publish", "comment"})
    scope = accounts.token_scope(conn, secret)
    assert scope is not None
    agent = Store(conn, scope)
    artifacts = [
        str(agent.publish(title=t, content_type="text/markdown", content="# Hi", origin={"repo": "x/y"})["artifact_id"])
        for t in ("Checkout", "Search")
    ]
    ana = Store(conn, accounts.person_scope(person(conn, "ana", "Ana Lima")))
    threads = [str(ana.comment(a, None, "Ship it?")["thread_id"]) for a in artifacts]
    asked = str(Decisions(agent).ask(artifacts[0], "Now?", [Option("Yes"), Option("No")])["decision_id"])
    Decisions(ana).answer(asked, ["o2"])

    with served(dataclasses.replace(web_settings(database_url), base_url="")) as url:
        found = pickup.ask(Reach(url, secret), {"repo": "x/y"})
        again = pickup.ask(Reach(url, secret), {})

    assert [t["thread_id"] for t in found["threads"]] == threads[::-1]  # type: ignore[union-attr]
    assert pickup.said(found).startswith("Louvre: people left 2 comments and 1 answer that wait for an agent.")
    assert all(receipts.of(ana, a)[t]["seen_at"] for a, t in zip(artifacts, threads, strict=True))
    # The next session is told that this one has them, and when to ask again.
    assert re.fullmatch(
        r"Louvre: 2 comments are with a session that was given them before\. Unless that was you, leave them, and call"
        r" feedback_pending again in 1[12]\d seconds for what is still unanswered\.",
        pickup.said(again),
    )
