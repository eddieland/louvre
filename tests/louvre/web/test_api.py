"""The web UI's API: what a person reads and writes, held to who they are."""

import json
from hashlib import sha256
from pathlib import Path
from typing import Final
from unittest import mock

import pytest
from canopy_artifacts.contract.text import Anchor
from fastapi.testclient import TestClient

from louvre.core import accounts, db, files, patches, store
from louvre.core.boards import Boards, Framed
from louvre.core.db import Connection
from louvre.core.decisions import Decisions, Option
from louvre.core.files import File, Type
from louvre.core.presence import Activity, Presence
from louvre.web import app, ui
from louvre.web.app import FILE_POLICY, WATCH, artifact_policy
from louvre.web.site import Site
from tests.conftest import BASE_URL, WRITES, MakeAgent, MakeWeb, lock_held, sign_in

#: The query that lists the demo's namespace, which a list leaves out unless it names it.
DEMO: Final = {"namespace": "demo"}
#: A report, and the passage a thread is on.
REPORT: Final = "<h1>Report</h1><p>We will retry the fraud check twice before declining.</p>"


@pytest.fixture
def published(agent: MakeAgent) -> str:
    """An artifact Sam's agent published in canopy/sam."""
    return str(agent().publish(title="Report", content_type="text/html", content=REPORT)["artifact_id"])


def test_the_session_says_who_is_signed_in_and_how_to_sign_in(web: MakeWeb) -> None:
    client = web()
    assert client.get("/api/session").json() == {
        "account": None,
        "configured": True,
        "demo": False,
        "personal": False,
        "sign_in": {"github": True, "dev": True, "pair": False},
        "site": {"name": "", "banner": [], "footer": [], "sign_in": [], "tokens": []},
        "source": "https://github.com/eddieland/louvre",
        "about": True,
    }

    sign_in(client, "ana", "Ana Ruiz")

    assert client.get("/api/session").json()["account"] == {"id": "dev:ana", "login": "ana", "name": "Ana Ruiz"}


def test_the_session_says_what_the_deployment_s_owner_says_on_its_pages(web: MakeWeb) -> None:
    client = web(site=Site(name="Acme Louvre", banner="Internal to **Acme**.", tokens="[Conventions](/wiki)"))

    said = client.get("/api/session").json()["site"]

    assert said == {
        "name": "Acme Louvre",
        "banner": [[{"text": "Internal to "}, {"text": "Acme", "strong": True}, {"text": "."}]],
        "footer": [],
        "sign_in": [],
        "tokens": [[{"text": "Conventions", "href": "/wiki"}]],
    }
    # Without a database too: the pages say it while they say what is missing.
    assert web(database_url=None, site=Site(name="Acme Louvre")).get("/api/session").json()["site"]["name"] == (
        "Acme Louvre"
    )


def test_the_session_gives_no_source_when_the_deployment_turns_the_link_off(web: MakeWeb) -> None:
    assert web(source_link=False).get("/api/session").json()["source"] == ""


def test_the_session_says_whether_the_deployment_has_an_about_page(web: MakeWeb) -> None:
    assert web().get("/api/session").json()["about"] is True
    assert web(about_page=False).get("/api/session").json()["about"] is False


def test_without_a_database_the_session_says_so_and_the_rest_is_unavailable(web: MakeWeb) -> None:
    client = web(database_url=None)

    assert client.get("/api/session").json()["configured"] is False
    response = client.get("/api/artifacts")
    assert response.status_code == 503
    assert response.json()["code"] == "not_configured"


def test_reading_needs_a_sign_in_when_the_demo_is_off(web: MakeWeb, published: str) -> None:
    client = web()

    assert client.get("/api/artifacts").status_code == 401
    assert client.get(f"/api/artifacts/{published}").json()["code"] == "unauthenticated"
    assert client.get(f"/content/{published}/1").status_code == 401


def test_a_signed_in_person_reads_every_namespace(web: MakeWeb, published: str) -> None:
    client = web()
    sign_in(client, "ana")

    listed = client.get("/api/artifacts").json()["artifacts"]
    detail = client.get(f"/api/artifacts/{published}").json()

    assert [a["id"] for a in listed] == [published]
    assert listed[0]["open_threads"] == 0
    assert detail["artifact"]["namespace"] == "canopy/sam"
    assert [v["n"] for v in detail["versions"]] == [1]
    assert detail["owned"] is False


def test_an_artifact_says_which_version_its_reader_had_read_and_to_nobody_else(web: MakeWeb, published: str) -> None:
    ana, raj, nobody = web(), web(), web(demo=True)
    sign_in(ana, "ana")
    sign_in(raj, "raj")
    path = f"/api/artifacts/{published}"
    assert ana.get(path).json()["read_version"] is None

    ana.post(f"{path}/read", json={"version": 1, "through": 0}, headers=WRITES)

    assert ana.get(path).json()["read_version"] == 1
    assert raj.get(path).json()["read_version"] is None
    demo = nobody.get("/api/artifacts", params=DEMO).json()["artifacts"][0]["id"]
    assert nobody.get(f"/api/artifacts/{demo}").json()["read_version"] is None


def test_a_thread_is_started_replied_to_resolved_and_edited(web: MakeWeb, published: str) -> None:
    client = web()
    sign_in(client, "ana", "Ana Ruiz")

    made = client.post(
        f"/api/artifacts/{published}/threads",
        json={"anchor": {"exact": "retry the fraud check twice", "prefix": "We will "}, "body": "Why twice?"},
        headers=WRITES,
    )
    thread = made.json()["thread_id"]
    replied = client.post(f"/api/threads/{thread}/replies", json={"body": "And how long?"}, headers=WRITES)
    comment = replied.json()["comment_id"]
    client.patch(f"/api/comments/{comment}", json={"body": "And how long between?"}, headers=WRITES)
    client.post(f"/api/threads/{thread}/resolve", json={"resolved": True}, headers=WRITES)

    [listed] = client.get(f"/api/artifacts/{published}/threads").json()["threads"]
    assert made.status_code == replied.status_code == 201
    assert listed["state"] == "resolved"
    assert listed["anchor_status"] == "found"
    assert [c["body"] for c in listed["comments"]] == ["Why twice?", "And how long between?"]
    assert listed["comments"][0]["author"]["display_name"] == "Ana Ruiz"
    assert listed["comments"][0]["via"] == "web"
    # Its newest comment is Ana's, which no agent has read.
    assert listed["receipt"] == {"seen_at": None, "working_at": None, "done_at": None, "left": None}

    assert client.delete(f"/api/comments/{comment}", headers=WRITES).status_code == 200
    [after] = client.get(f"/api/artifacts/{published}/threads").json()["threads"]
    assert after["comments"][1]["deleted_at"] is not None


def test_a_thread_where_its_reader_stands_keeps_how_sure_the_reading_was(web: MakeWeb, agent: MakeAgent) -> None:
    pole = {"type": "Feature", "properties": {"name": "P-101"}, "geometry": {"type": "Point", "coordinates": [0, 0]}}
    content = json.dumps(pole)
    artifact = agent().publish(title="Pole", content_type="application/geo+json", content=content)["artifact_id"]
    client = web()
    sign_in(client, "ana", "Ana Ruiz")
    here = {"kind": "point", "id": "", "coordinates": [-9.137, 38.711], "accuracy": 8.4}

    made = client.post(f"/api/artifacts/{artifact}/threads", json={"place": here, "body": "Out."}, headers=WRITES)
    unsure = client.post(
        f"/api/artifacts/{artifact}/threads",
        json={"place": {**here, "accuracy": -1}, "body": "?"},
        headers=WRITES,
    )

    assert made.status_code == 201
    [thread] = client.get(f"/api/artifacts/{artifact}/threads").json()["threads"]
    assert thread["anchor"]["exact"] == "38.71100° N, 9.13700° W, within 9 m"
    assert thread["place"]["accuracy"] == 9
    assert (unsure.status_code, unsure.json()["code"]) == (422, "invalid")


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"anchor": {"exact": "three times"}, "body": "?"}, 409, "anchor_not_found"),
        ({"body": "  "}, 422, "invalid"),
        ({"body": "x", "extra": 1}, 422, "invalid"),
        ({"anchor": {"exact": "twice", "prefix": "p" * 33}, "body": "x"}, 422, "invalid"),
    ],
)
def test_a_refused_write_says_why(
    web: MakeWeb,
    published: str,
    body: dict[str, object],
    status: int,
    code: str,
) -> None:
    client = web()
    sign_in(client, "ana")

    response = client.post(f"/api/artifacts/{published}/threads", json=body, headers=WRITES)

    assert response.status_code == status
    assert response.json()["code"] == code
    assert response.json()["message"]


def test_another_persons_comment_is_theirs(web: MakeWeb, published: str) -> None:
    ana, raj = web(), web()
    sign_in(ana, "ana")
    sign_in(raj, "raj")
    made = ana.post(f"/api/artifacts/{published}/threads", json={"body": "Mine."}, headers=WRITES).json()

    response = raj.patch(f"/api/comments/{made['comment_id']}", json={"body": "Not."}, headers=WRITES)

    assert response.status_code == 403
    assert response.json()["code"] == "out_of_scope"


def test_a_write_without_the_header_is_forbidden(web: MakeWeb, published: str) -> None:
    client = web()
    sign_in(client, "ana")

    response = client.post(f"/api/artifacts/{published}/threads", json={"body": "From another site?"})

    assert response.status_code == 403
    assert client.post("/auth/dev", json={"login": "raj"}).status_code == 403


def test_the_demo_is_read_without_signing_in_but_not_written(web: MakeWeb) -> None:
    client = web(demo=True)

    first = client.get("/api/artifacts", params=DEMO).json()
    rest = client.get("/api/artifacts", params={**DEMO, "cursor": first["next_cursor"]}).json()
    listed = first["artifacts"] + rest["artifacts"]
    artifact = listed[-1]["id"]
    response = client.post(f"/api/artifacts/{artifact}/threads", json={"body": "Hi."}, headers=WRITES)

    assert {a["namespace"] for a in listed} == {"demo"}
    assert len(listed) == 56
    assert rest["next_cursor"] is None
    assert response.status_code == 403
    assert response.json()["code"] == "read_only"


def test_a_list_leaves_the_demo_out_unless_it_names_its_namespace(web: MakeWeb, published: str) -> None:
    reader, ana = web(demo=True), web(demo=True)
    sign_in(ana, "ana")

    assert reader.get("/api/artifacts").json()["artifacts"] == []
    assert [a["id"] for a in ana.get("/api/artifacts").json()["artifacts"]] == [published]
    assert {a["namespace"] for a in ana.get("/api/artifacts", params=DEMO).json()["artifacts"]} == {"demo"}
    assert reader.get("/api/boards").json() == {"boards": []}
    assert ana.get("/api/boards").json() == {"boards": []}
    assert [b["id"] for b in ana.get("/api/boards", params=DEMO).json()["boards"]] == [
        "design-study",
        "canopy-style",
        "canopy-structure",
    ]


def test_a_list_is_filtered_by_origin(web: MakeWeb, agent: MakeAgent) -> None:
    """A list holds the artifacts whose origin holds every pair asked for, and a pair's key may hold any character."""
    sam = agent()
    for title, origin in [
        ("Plan", {"canopy.ticket": "PAY-142", "canopy.repo": "payments"}),
        ("Review", {"canopy.ticket": "PAY-142", "canopy.repo": "payments"}),
        ("Other", {"canopy.ticket": "PAY-151", "canopy.repo": "payments"}),
        ("Odd", {"a=b": "c"}),
    ]:
        sam.publish(title=title, content_type="text/markdown", content="# Hi", origin=origin)
    client = web()
    sign_in(client, "ana")

    def titles(origin: dict[str, str]) -> list[str]:
        listed = client.get("/api/artifacts", params={"origin": json.dumps(origin)}).json()["artifacts"]
        return [a["title"] for a in listed]

    assert titles({"canopy.ticket": "PAY-142"}) == ["Review", "Plan"]
    assert titles({"canopy.repo": "payments", "canopy.ticket": "PAY-151"}) == ["Other"]
    assert titles({"a=b": "c"}) == ["Odd"]
    assert titles({"canopy.ticket": "PAY-999"}) == []
    assert titles({}) == ["Odd", "Other", "Review", "Plan"]
    for bad in ["PAY-142", '["PAY-142"]', '{"canopy.ticket": 142}']:
        response = client.get("/api/artifacts", params={"origin": bad})
        assert response.status_code == 422
        assert response.json()["code"] == "invalid"


def test_the_origins_artifacts_carry_are_offered_as_filters_the_most_used_first(web: MakeWeb, agent: MakeAgent) -> None:
    """Each pair the artifacts carry, with how many carry it, the most first; Louvre interprets no key."""
    sam = agent()
    for title, origin in [
        ("Plan", {"repo": "eddieland/louvre"}),
        ("Review", {"repo": "eddieland/louvre", "canopy.ticket": "PAY-142"}),
        ("Other", {"repo": "eddieland/canopy"}),
        ("Bare", dict[str, str]()),
    ]:
        sam.publish(title=title, content_type="text/markdown", content="# Hi", origin=origin)
    client = web()
    sign_in(client, "ana")

    assert client.get("/api/origins").json() == {
        "origins": [
            {"key": "repo", "value": "eddieland/louvre", "artifacts": 2},
            {"key": "canopy.ticket", "value": "PAY-142", "artifacts": 1},
            {"key": "repo", "value": "eddieland/canopy", "artifacts": 1},
        ],
    }
    assert client.get("/api/origins", params={"namespace": "elsewhere"}).json() == {"origins": []}


def test_a_list_is_searched_by_words_and_names_whom_an_agent_writes_for(
    web: MakeWeb,
    agent: MakeAgent,
    published: str,
) -> None:
    """A search lists what holds its words, beside an origin, and leaves the demo out unless its namespace is named."""
    agent().comment(published, Anchor.of("retry the fraud check twice"), "Twice keeps declines down.")
    client = web(demo=True)
    sign_in(client, "ana")

    [found] = client.get("/api/artifacts", params={"q": "twice"}).json()["artifacts"]
    in_demo = client.get("/api/artifacts", params={"q": "checkout", **DEMO}).json()["artifacts"]

    assert found["id"] == published
    [comment] = found["found"]["comments"]
    assert comment["author"]["on_behalf_of_name"] == "Sam Okafor"
    assert [r for r in comment["body"] if r.get("hit")] == [{"text": "Twice", "hit": True}]
    assert client.get("/api/artifacts", params={"q": "checkout"}).json()["artifacts"] == []
    assert in_demo
    assert all(a["namespace"] == "demo" for a in in_demo)
    assert client.get("/api/artifacts", params={"q": "twice", "origin": '{"canopy.ticket": "X"}'}).json() == {
        "artifacts": [],
        "next_cursor": None,
    }
    assert "found" not in client.get("/api/artifacts").json()["artifacts"][0]
    too_many = client.get("/api/artifacts", params={"q": "a b c d e f g h i"})
    assert (too_many.status_code, too_many.json()["code"]) == (422, "invalid")


def test_the_demos_report_has_a_thread_gone_from_its_second_version(web: MakeWeb) -> None:
    client = web(demo=True)
    listed = client.get("/api/artifacts", params=DEMO).json()["artifacts"]
    report = next(a for a in listed if a["title"].startswith("Checkout latency"))["id"]

    threads = client.get(f"/api/artifacts/{report}/threads").json()["threads"]
    first = client.get(f"/api/artifacts/{report}/threads", params={"version": 1}).json()["threads"]

    assert [t["anchor_status"] for t in threads].count("passage_gone") == 1
    assert "passage_gone" not in [t["anchor_status"] for t in first]
    agents = [c["author"] for t in threads for c in t["comments"] if c["author"]["kind"] == "agent"]
    assert agents
    assert {a["on_behalf_of_name"] for a in agents} == {"Sam Okafor"}


def test_the_demos_report_compares_its_versions(web: MakeWeb) -> None:
    client = web(demo=True)
    listed = client.get("/api/artifacts", params=DEMO).json()["artifacts"]
    report = next(a for a in listed if a["title"].startswith("Checkout latency"))["id"]

    compared = client.get(f"/api/artifacts/{report}/compare", params={"base": 1}).json()

    assert (compared["base"], compared["head"]) == (1, 2)
    assert [(c["kind"], c["removed"], c["added"]) for c in compared["changes"]] == [
        ("added", "", "The figure is from its status panel, psp.latency, for 14 to 21 October."),
        ("removed", "A day's work.", ""),
        ("changed", "60 s", "five minutes"),
    ]
    outcomes = [t["outcome"] for t in compared["threads"]]
    assert outcomes.count("passage_gone") == 1
    assert None in outcomes


@pytest.mark.parametrize(
    ("params", "status", "code"),
    [({}, 422, "invalid"), ({"base": 2}, 422, "invalid"), ({"base": 1, "head": 3}, 404, "not_found")],
)
def test_a_comparison_that_cannot_be_made_says_why(
    web: MakeWeb,
    params: dict[str, int],
    status: int,
    code: str,
) -> None:
    client = web(demo=True)
    listed = client.get("/api/artifacts", params=DEMO).json()["artifacts"]
    report = next(a for a in listed if a["title"].startswith("Checkout latency"))["id"]

    response = client.get(f"/api/artifacts/{report}/compare", params=params)

    assert (response.status_code, response.json()["code"]) == (status, code)


def test_the_demos_boards_are_listed_and_shown_with_their_frames(web: MakeWeb) -> None:
    client = web(demo=True)

    listed = client.get("/api/boards", params=DEMO).json()["boards"]
    shown = client.get("/api/boards/design-study").json()

    assert listed == [
        {
            "id": "design-study",
            "title": "Design study, 2026-10-23",
            "namespace": "demo",
            "origin": {},
            "owned": False,
            "frames": 6,
            "open_threads": 2,
        },
        {
            "id": "canopy-style",
            "title": "canopy's style study, 2026-10-08",
            "namespace": "demo",
            "origin": {},
            "owned": False,
            "frames": 9,
            "open_threads": 2,
        },
        {
            "id": "canopy-structure",
            "title": "canopy's structure study, 2026-10-19",
            "namespace": "demo",
            "origin": {},
            "owned": False,
            "frames": 40,
            "open_threads": 2,
        },
    ]
    assert shown["board"]["title"] == "Design study, 2026-10-23"
    assert [f["id"] for f in shown["frames"]][:2] == ["gallery-laptop", "gallery-phone"]
    assert shown["frames"][0]["artifact"]["title"] == "Direction: Gallery"


def test_a_board_an_agent_published_is_listed_and_shown_to_its_namespace_s_readers(
    web: MakeWeb,
    agent: MakeAgent,
) -> None:
    sam = agent()
    page = sam.publish(title="Direction a", content_type="text/html", content="<h1>A</h1>")["artifact_id"]
    made = Boards(sam).publish(
        title="Study",
        rows=[[Framed(str(page), "Laptop, 1440", 1440, 900), Framed(str(page), "Phone, 390", 390, 844)]],
        origin={"canopy.ticket": "PAY-142"},
    )
    board = str(made["board_id"])
    ana, outsider = web(demo=True), web(demo=True)
    sign_in(ana, "ana")

    listed = ana.get("/api/boards").json()["boards"]
    shown = ana.get(f"/api/boards/{board}").json()
    refused = outsider.get(f"/api/boards/{board}")

    assert made["url"] == f"{BASE_URL}/b/{board}"
    assert listed == [
        {
            "id": board,
            "title": "Study",
            "namespace": "canopy/sam",
            "origin": {"canopy.ticket": "PAY-142"},
            "owned": False,
            "frames": 2,
            "open_threads": 0,
        },
    ]
    assert [(f["id"], f["x"], f["width"], f["artifact"]["id"]) for f in shown["frames"]] == [
        ("f1", 0, 1440, page),
        ("f2", 1600, 390, page),
    ]
    assert outsider.get("/api/boards").json() == {"boards": []}
    assert (refused.status_code, refused.json()["code"]) == (403, "out_of_scope")


def test_there_are_no_boards_without_the_demo(web: MakeWeb) -> None:
    client = web()
    sign_in(client, "ana")

    assert client.get("/api/boards").json() == {"boards": []}
    response = client.get("/api/boards/design-study")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


def test_only_its_owner_archives_an_artifact_and_restores_it(web: MakeWeb, published: str) -> None:
    ana, sam = web(), web()
    sign_in(ana, "ana")
    sign_in(sam, "sam", "Sam Okafor")

    assert ana.delete(f"/api/artifacts/{published}", headers=WRITES).status_code == 403
    assert sam.get(f"/api/artifacts/{published}").json()["owned"] is True
    assert sam.delete(f"/api/artifacts/{published}", headers=WRITES).status_code == 200
    assert ana.get(f"/api/artifacts/{published}").status_code == 404
    assert ana.get("/api/archived").json() == {"artifacts": [], "boards": []}
    [archived] = sam.get("/api/archived").json()["artifacts"]
    assert archived["id"] == published

    assert ana.post(f"/api/artifacts/{published}/restore", headers=WRITES).status_code == 404
    assert sam.post(f"/api/artifacts/{published}/restore").status_code == 403
    assert sam.post(f"/api/artifacts/{published}/restore", headers=WRITES).status_code == 200
    assert ana.get(f"/api/artifacts/{published}").status_code == 200
    assert sam.get("/api/archived").json() == {"artifacts": [], "boards": []}


def test_tokens_are_minted_listed_and_revoked(web: MakeWeb, conn: Connection) -> None:
    client = web()
    sign_in(client, "ana")

    minted = client.post(
        "/api/tokens",
        json={"name": "canopy worker", "namespace": "canopy/ana", "scopes": ["read", "publish"]},
        headers=WRITES,
    ).json()
    listed = client.get("/api/tokens").json()["tokens"]
    revoked = client.delete(f"/api/tokens/{minted['token']['id']}", headers=WRITES)

    assert minted["secret"].startswith(accounts.TOKEN_PREFIX)
    assert [t["id"] for t in listed] == [minted["token"]["id"]]
    assert listed[0]["scopes"] == ["publish", "read"]
    assert "secret" not in listed[0]
    assert revoked.status_code == 200
    assert accounts.token_scope(conn, minted["secret"]) is None
    assert client.delete(f"/api/tokens/{minted['token']['id']}", headers=WRITES).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"name": "agent", "namespace": "Not A Namespace", "scopes": ["read"]},
        {"name": "agent", "namespace": "canopy/ana", "scopes": []},
        {"name": "agent", "namespace": "canopy/ana", "scopes": ["admin"]},
    ],
)
def test_a_token_that_cannot_be_used_is_not_minted(web: MakeWeb, body: dict[str, object]) -> None:
    client = web()
    sign_in(client, "ana")

    response = client.post("/api/tokens", json=body, headers=WRITES)

    assert response.status_code == 422
    assert response.json()["code"] == "invalid"


def test_tokens_need_a_sign_in(web: MakeWeb) -> None:
    assert web().get("/api/tokens").status_code == 401


def test_a_versions_page_is_sandboxed_with_the_bridge_at_its_end(web: MakeWeb, published: str) -> None:
    client = web()
    sign_in(client, "ana")

    with mock.patch.object(ui, "bridge", autospec=True, return_value="window.bridged = '</script>'"):
        response = client.get(f"/content/{published}/1")

    assert response.status_code == 200
    assert response.headers["content-security-policy"] == artifact_policy(BASE_URL)
    assert "allow-same-origin" not in artifact_policy(BASE_URL)
    assert response.text.startswith(f"<script>{WATCH}</script>{REPORT}")
    assert response.text.endswith("<script>window.bridged = '<\\/script>'</script>\n")
    assert client.get(f"/content/{published}/2").status_code == 404


def test_a_markdown_version_is_shown_in_the_house_style(web: MakeWeb, agent: MakeAgent) -> None:
    made = agent().publish(title="Notes", content_type="text/markdown", content="# Notes\n\n<b>not markup</b>")
    client = web()
    sign_in(client, "ana")

    page = client.get(f"/content/{made['artifact_id']}/1").text

    assert '<body class="louvre">' in page
    assert "&lt;b&gt;not markup&lt;/b&gt;" in page


def test_the_house_style_is_public(web: MakeWeb) -> None:
    client = web()

    assert client.get("/api/style").json()["version"] == "louvre-1"
    assert client.get("/api/style", params={"kind": "plan"}).json()["kind"] == "plan"
    assert client.get("/api/style", params={"kind": "essay"}).status_code == 422


def test_an_unknown_api_route_is_json_not_the_ui(web: MakeWeb) -> None:
    response = web().get("/api/nope")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"


def test_an_artifacts_page_reads_which_agents_are_at_work_on_it(web: MakeWeb, agent: MakeAgent, published: str) -> None:
    Presence(agent()).say(published, Activity.REVISING, note="Retrying once")
    client = web()
    sign_in(client, "ana", "Ana Ruiz")

    [present] = client.get(f"/api/artifacts/{published}/presence").json()["present"]
    missing = client.get("/api/artifacts/a_missing/presence")

    assert (present["author"]["display_name"], present["author"]["on_behalf_of_name"]) == (
        "canopy worker",
        "Sam Okafor",
    )
    assert (present["activity"], present["note"]) == ("revising", "Retrying once")
    assert missing.status_code == 404
    assert web().get(f"/api/artifacts/{published}/presence").status_code == 401


def test_a_person_answers_an_agents_decision_on_the_web(web: MakeWeb, agent: MakeAgent, published: str) -> None:
    asked = Decisions(agent()).ask(
        published,
        "Retry twice, or once?",
        (Option("Twice", anchor=Anchor.of("retry the fraud check twice")), Option("Once")),
        asked=["ana"],
    )
    decision = asked["decision_id"]
    client = web()
    sign_in(client, "ana", "Ana Ruiz")

    [shown] = client.get(f"/api/artifacts/{published}/decisions").json()["decisions"]
    before = client.get("/api/decisions").json()
    unheaded = client.post(f"/api/decisions/{decision}/answer", json={"choices": ["o2"]})
    answered = client.post(
        f"/api/decisions/{decision}/answer",
        json={"choices": ["o2"], "note": "Once."},
        headers=WRITES,
    )
    after = client.get("/api/decisions", params={"state": "open"}).json()
    [listed] = client.get("/api/artifacts").json()["artifacts"]
    refused = client.post(f"/api/decisions/{decision}/close", json={"outcome": "o2"}, headers=WRITES)

    assert shown["question"] == "Retry twice, or once?"
    assert shown["author"]["on_behalf_of_name"] == "Sam Okafor"
    assert (shown["awaits_me"], before["awaiting"]) == (True, 1)
    assert unheaded.status_code == 403
    assert answered.status_code == 200
    assert after["awaiting"] == 0
    assert after["decisions"][0]["mine"] == {"choices": ["o2"], "note": "Once."}
    assert (listed["open_decisions"], listed["awaiting"]) == (1, 0)
    assert (refused.status_code, refused.json()["code"]) == (403, "out_of_scope")


def test_the_person_an_agent_asked_for_closes_its_decision_on_the_web(
    web: MakeWeb,
    agent: MakeAgent,
    published: str,
) -> None:
    decision = Decisions(agent()).ask(published, "Ship it?", (Option("Yes"), Option("No")))["decision_id"]
    client = web()
    sign_in(client, "sam", "Sam Okafor")

    closed = client.post(f"/api/decisions/{decision}/close", json={"outcome": "o1", "note": "Shipped."}, headers=WRITES)
    late = client.post(f"/api/decisions/{decision}/answer", json={"choices": ["o2"]}, headers=WRITES)
    bad = client.post(f"/api/decisions/{decision}/answer", json={"choices": []}, headers=WRITES)

    assert closed.json() == {"state": "closed", "seq": closed.json()["seq"]}
    assert (late.status_code, late.json()["code"]) == (409, "closed")
    assert (bad.status_code, bad.json()["code"]) == (422, "invalid")
    assert client.get("/api/decisions", params={"state": "closed"}).json()["decisions"][0]["outcome"] == "o1"


def test_a_version_with_files_is_served_beside_them_under_a_policy_for_them_alone(
    web: MakeWeb,
    agent: MakeAgent,
) -> None:
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    page = '<h1>Chart</h1><img src="chart.svg" alt="A chart">'
    store = agent()
    made = store.publish(
        title="Chart",
        content_type="text/html",
        content=page,
        files=[File("chart.svg", Type.SVG, svg)],
    )
    artifact = str(made["artifact_id"])
    key = store.files_key(artifact, 1)
    here = f"/content/{artifact}/1/{key}/"
    reader = web()
    sign_in(reader, "ana")

    moved = reader.get(f"/content/{artifact}/1", follow_redirects=False)
    shown = reader.get(here)
    policy = shown.headers["content-security-policy"]
    drawn = web().get(f"{here}chart.svg")

    assert moved.status_code == 307
    assert moved.headers["location"] == here
    assert shown.status_code == 200
    # The watch and the bridge go with the built UI, which this test's run may not have.
    assert shown.text.removeprefix(f"<script>{WATCH}</script>").startswith(page)
    assert policy == artifact_policy(BASE_URL, here)
    assert f"img-src data: blob: {BASE_URL}{here};" in policy
    assert f"connect-src {BASE_URL}/kit/ {BASE_URL}{here};" in policy
    assert "allow-same-origin" not in policy
    assert web().get(here).status_code == 401
    assert reader.get(f"/content/{artifact}/1/not-its-key/").status_code == 404
    # A file needs no session, as a sandboxed page's request for it carries none, but it needs the version's key.
    assert drawn.status_code == 200
    assert drawn.content == svg
    assert drawn.headers["content-type"] == "image/svg+xml"
    assert drawn.headers["content-security-policy"] == FILE_POLICY
    assert drawn.headers["access-control-allow-origin"] == "*"
    assert drawn.headers["cache-control"] == "private, no-cache"
    assert web().get(f"/content/{artifact}/1/not-its-key/chart.svg").status_code == 404
    assert web().get(f"{here}other.svg").status_code == 404
    store.delete_artifact(artifact)
    assert reader.get(here).status_code == 404
    hidden = web().get(f"{here}chart.svg")
    assert hidden.status_code == 404
    assert hidden.headers["cache-control"] == "private, no-cache"
    store.restore_artifact(artifact)
    assert web().get(f"{here}chart.svg").content == svg


def test_a_version_without_files_is_served_where_it_was(web: MakeWeb, agent: MakeAgent) -> None:
    made = agent().publish(title="Plain", content_type="text/html", content="<h1>Plain</h1>")
    reader = web()
    sign_in(reader, "ana")

    shown = reader.get(f"/content/{made['artifact_id']}/1", follow_redirects=False)

    assert shown.status_code == 200
    assert shown.headers["content-security-policy"] == artifact_policy(BASE_URL)


def test_a_page_and_its_file_revalidate_whole_responses_on_get_and_head(web: MakeWeb, agent: MakeAgent) -> None:
    worker = agent()
    made = worker.publish(
        title="Report",
        content_type="text/html",
        content=REPORT,
        files=[File("x", Type.TEXT, b"abc")],
    )
    root = f"/content/{made['artifact_id']}/1"
    client = web()
    sign_in(client, "ana")
    moved = client.head(root, headers={"If-None-Match": "*"}, follow_redirects=False)
    assert moved.status_code == 307
    here = moved.headers["location"]

    for url in (here, here + "x"):
        first = client.get(url)
        tag = first.headers["etag"]
        assert tag.startswith('"')
        assert tag.endswith('"')
        assert first.headers["cache-control"] == "private, no-cache"
        head = client.head(url)
        assert head.content == b""
        assert head.headers == first.headers
        assert head.headers["content-length"] == str(len(first.content))
        # Neither route serves byte ranges. Preconditions still apply before an ignored Range.
        part = client.get(url, headers={"Range": "bytes=1-2", "If-Range": tag})
        assert (part.status_code, part.content) == (200, first.content)
        assert "content-range" not in part.headers
        for match in (tag, "*", f"W/{tag}", f'"one,two",  W/{tag} , "old"'):
            for method in ("GET", "HEAD"):
                fresh = client.request(method, url, headers={"If-None-Match": match, "Range": "bytes=1-2"})
                assert (fresh.status_code, fresh.content) == (304, b"")
                assert "content-length" not in fresh.headers
                for header in (
                    "etag",
                    "cache-control",
                    "content-security-policy",
                    "referrer-policy",
                    "x-content-type-options",
                    "access-control-allow-origin",
                ):
                    assert fresh.headers.get(header) == first.headers.get(header)
        repeated = client.get(url, headers=[("If-None-Match", '"older"'), ("If-None-Match", tag)])
        assert repeated.status_code == 304
        for stale in ('"older", W/"different"', tag.strip('"'), f"prefix{tag}", f"{tag}suffix", '"*"'):
            full = client.get(url, headers={"If-None-Match": stale})
            assert (full.status_code, full.content) == (200, first.content)


def test_access_and_archive_are_checked_before_any_tag(web: MakeWeb, agent: MakeAgent) -> None:
    worker = agent()
    made = worker.publish(title="Report", content_type="text/html", content=REPORT)
    artifact = str(made["artifact_id"])
    worker.publish(
        title="Report",
        content_type="text/html",
        content=REPORT,
        artifact_id=artifact,
        files=[File("x", Type.TEXT, b"abc")],
    )
    reader, signed_out, demo = web(), web(), web(demo=True)
    sign_in(reader, "ana")
    plain = f"/content/{artifact}/1"
    root = f"/content/{artifact}/2"
    keyed = reader.get(root, follow_redirects=False).headers["location"]
    urls = [plain, keyed, keyed + "x"]
    tags = {url: reader.get(url).headers["etag"] for url in urls}

    def refused(client: TestClient, url: str, tag: str, status: int) -> None:
        missing = client.get(url, follow_redirects=False)
        assert missing.status_code == status
        for match in (tag, "*"):
            for method in ("GET", "HEAD"):
                response = client.request(method, url, headers={"If-None-Match": match}, follow_redirects=False)
                assert response.status_code == status
                assert response.content == (missing.content if method == "GET" else b"")
                assert "etag" not in response.headers

    refused(signed_out, keyed, tags[keyed], 401)
    refused(demo, plain, tags[plain], 403)
    refused(reader, f"{root}/wrong/", tags[keyed], 404)
    refused(signed_out, f"{root}/wrong/x", tags[keyed + "x"], 404)
    refused(reader, keyed + "missing", tags[keyed + "x"], 404)
    refused(reader, f"/content/{artifact}/3", tags[plain], 404)
    worker.delete_artifact(artifact)
    refused(reader, root, tags[keyed], 404)
    for url in urls:
        refused(reader, url, tags[url], 404)
    worker.restore_artifact(artifact)
    for url in urls:
        assert reader.get(url, headers={"If-None-Match": tags[url]}).status_code == 304


def test_a_shared_blob_has_no_shared_or_predictable_tag(web: MakeWeb, agent: MakeAgent, conn: Connection) -> None:
    worker = agent()
    reader = web()
    sign_in(reader, "ana")
    shared = b"same bytes"
    items = [File(path, Type.TEXT, shared) for path in ("x", "y")]

    def publish(artifact: str | None = None) -> str:
        made = worker.publish(title="R", content_type="text/html", content=REPORT, artifact_id=artifact, files=items)
        return reader.get(f"/content/{made['artifact_id']}/{made['version']}", follow_redirects=False).headers[
            "location"
        ]

    first = publish()
    other = publish()
    later = publish(first.split("/")[2])
    urls = [first, other, later, first + "x", first + "y", other + "x", later + "x"]
    tags = [reader.get(url).headers["etag"] for url in urls]
    assert len(set(tags)) == len(urls)
    assert all(sha256(shared).hexdigest() not in tag for tag in tags)
    guest = web()
    file = first + "x"
    tag = reader.get(file).headers["etag"]
    assert guest.get(file, headers={"If-None-Match": tag}).status_code == 304
    for guessed in (f'"{sha256(shared).hexdigest()}"', tag):
        assert guest.get(other + "x", headers={"If-None-Match": guessed}).status_code == 200
    # Same resource and bytes on a server with a different private key.
    conn.execute("UPDATE content_tags SET secret = DEFAULT")
    assert web().get(file, headers={"If-None-Match": tag}).status_code == 200


def test_a_page_tag_covers_the_policy_bridge_and_rendered_title(web: MakeWeb, agent: MakeAgent) -> None:
    worker = agent()
    made = worker.publish(title="Before", content_type="text/markdown", content="# Notes")
    artifact = str(made["artifact_id"])
    url = f"/content/{artifact}/1"
    reader = web()
    sign_in(reader, "ana")
    before = reader.get(url)
    check = {"If-None-Match": before.headers["etag"]}
    with mock.patch.object(app, "artifact_policy", autospec=True, return_value="sandbox"):
        changed = reader.get(url, headers=check)
        assert (changed.status_code, changed.content) == (200, before.content)
        assert changed.headers["content-security-policy"] == "sandbox"
        assert changed.headers["etag"] != before.headers["etag"]
    with mock.patch.object(ui, "bridge", autospec=True, return_value="/* changed */"):
        assert reader.get(url, headers=check).status_code == 200
    assert reader.get(url, headers=check).status_code == 304
    worker.publish(title="After", content_type="text/html", content=REPORT, artifact_id=artifact)
    renamed = reader.get(url, headers=check)
    assert renamed.status_code == 200
    assert "<title>After</title>" in renamed.text


def test_revalidating_a_page_and_ten_pictures_reads_no_bodies(web: MakeWeb, agent: MakeAgent) -> None:
    jpeg = (Path(__file__).parents[2] / "fixtures" / "images" / "baseline.jpg").read_bytes()
    pictures = [File(f"img{i}.jpg", Type.JPEG, jpeg) for i in range(10)]
    content = "".join(f'<img src="{image.path}">' for image in pictures)
    made = agent().publish(title="Pictures", content_type="text/html", content=content, files=pictures)
    root = f"/content/{made['artifact_id']}/1"
    reader = web()
    sign_in(reader, "sam")
    redirect = reader.get(root, follow_redirects=False)
    page = redirect.headers["location"]
    urls = [page, *(page + picture.path for picture in pictures)]
    first = {url: reader.get(url) for url in urls}
    assert sum(len(r.content) for r in first.values()) == len(first[page].content) + 10 * len(jpeg)

    with (
        mock.patch.object(store.Store, "page", autospec=True) as render,
        mock.patch.object(files, "lookup", autospec=True, side_effect=files.lookup) as load,
    ):
        again = [reader.get(root, follow_redirects=False)]
        again.extend(reader.get(url, headers={"If-None-Match": r.headers["etag"]}) for url, r in first.items())
    assert [r.status_code for r in again] == [307, *([304] * 11)]
    assert sum(len(r.content) for r in again) == 0
    render.assert_not_called()
    assert [call.kwargs["body"] for call in load.call_args_list] == [False] * 10


def test_the_inbox_needs_a_sign_in(web: MakeWeb) -> None:
    client = web()

    assert client.get("/api/inbox").status_code == 401
    assert client.post("/api/inbox/read", headers=WRITES).status_code == 401


def test_a_reply_reaches_the_inbox_and_reading_the_page_clears_it(
    web: MakeWeb,
    agent: MakeAgent,
    published: str,
) -> None:
    client = web()
    sign_in(client, "ana", "Ana Ruiz")
    made = client.post(f"/api/artifacts/{published}/threads", json={"body": "Ready?"}, headers=WRITES).json()
    seen = client.get(f"/api/artifacts/{published}/threads").json()
    client.post(f"/api/artifacts/{published}/read", json={"version": 1, "through": seen["through"]}, headers=WRITES)
    assert client.get("/api/inbox").json() == {"entries": []}

    agent().reply(made["thread_id"], "Yes.")

    [entry] = client.get("/api/inbox").json()["entries"]
    assert entry["artifact"]["id"] == published
    assert entry["news"][0]["author"]["on_behalf_of_name"] == "Sam Okafor"
    shown = client.get(f"/api/artifacts/{published}/threads").json()
    assert [t["unread"] for t in shown["threads"]] == [True]
    assert shown["through"] > seen["through"]

    read = client.post(
        f"/api/artifacts/{published}/read",
        json={"version": 1, "through": shown["through"]},
        headers=WRITES,
    )

    assert read.json() == {"artifact_id": published}
    assert client.get("/api/inbox").json() == {"entries": []}
    assert [t["unread"] for t in client.get(f"/api/artifacts/{published}/threads").json()["threads"]] == [False]


def test_reading_everything_clears_the_inbox(web: MakeWeb, agent: MakeAgent, published: str) -> None:
    client = web()
    sign_in(client, "ana")
    made = client.post(f"/api/artifacts/{published}/threads", json={"body": "Ready?"}, headers=WRITES).json()
    agent().reply(made["thread_id"], "Yes.")
    assert len(client.get("/api/inbox").json()["entries"]) == 1

    assert client.post("/api/inbox/read", headers=WRITES).json() == {"artifacts": 1}

    assert client.get("/api/inbox").json() == {"entries": []}


def test_reading_an_artifact_is_refused_where_it_cannot_be_read(web: MakeWeb, published: str) -> None:
    client = web()
    sign_in(client, "ana")
    body = {"version": 1, "through": 0}

    assert client.post("/api/artifacts/a_missing/read", json=body, headers=WRITES).status_code == 404
    assert client.post(f"/api/artifacts/{published}/read", json=body).status_code == 403
    assert (
        client.post(f"/api/artifacts/{published}/read", json={"version": 0, "through": 0}, headers=WRITES).json()[
            "code"
        ]
        == "invalid"
    )


def test_a_reader_of_the_demo_has_no_news(web: MakeWeb) -> None:
    client = web(demo=True)
    listed = client.get("/api/artifacts", params={"namespace": "demo"}).json()["artifacts"]

    shown = client.get(f"/api/artifacts/{listed[0]['id']}/threads").json()

    assert shown["through"] is None
    assert {t["unread"] for t in shown["threads"]} <= {False}


def test_a_write_kept_waiting_past_its_limit_is_answered_busy(web: MakeWeb, published: str, database_url: str) -> None:
    client = web()
    sign_in(client, "ana")

    with lock_held(database_url, store.WRITE_LOCK), mock.patch.object(db, "LOCK_TIMEOUT", "100ms"):
        response = client.post(f"/api/artifacts/{published}/threads", json={"body": "Hi."}, headers=WRITES)

    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
    assert response.json() == {"code": "busy", "message": db.BUSY_MESSAGE}


def test_a_reader_records_what_a_page_threw_once_and_sees_whether_its_agent_was_told(
    web: MakeWeb,
    agent: MakeAgent,
) -> None:
    """The page posts what the bridge reported; a reader who is nobody records nothing."""
    made = agent().publish(title="Latency", content_type="text/html", content="<script>draw()</script>")
    client = web()
    error = {"kind": "error", "message": "draw is not defined", "where": "line 1:9"}
    path = f"/api/artifacts/{made['artifact_id']}/versions/1/errors"

    anonymous = client.post(path, json=error, headers=WRITES)
    sign_in(client, "ana")
    first = client.post(path, json=error, headers=WRITES)
    again = client.post(path, json=error, headers=WRITES)
    bad = client.post(path, json={**error, "kind": "warning"}, headers=WRITES)
    listed = client.get(path).json()

    assert anonymous.status_code == 401
    assert (first.json(), again.json()) == ({"recorded": True}, {"recorded": False})
    assert bad.status_code == 422
    assert [(e["message"], e["told_at"]) for e in listed["errors"]] == [("draw is not defined", None)]


def test_a_person_sends_their_edits_and_the_page_reads_them_back(
    web: MakeWeb,
    agent: MakeAgent,
    published: str,
) -> None:
    client = web()
    on = {"tag": "h1", "index": 0, "id": "", "classes": [], "label": None}
    op = {"op": "hide", "target": {**on, "quote": {"exact": "Report", "prefix": "", "suffix": "We will retry"}}}
    given = {"version": 1, "note": "Not needed.", "ops": [op]}
    url = f"/api/artifacts/{published}/edits"

    assert client.post(url, json=given, headers=WRITES).status_code == 401
    sign_in(client, "ana", "Ana Ruiz")
    assert client.post(url, json=given).status_code == 403
    assert client.post(url, json={**given, "ops": []}, headers=WRITES).status_code == 422
    assert client.post(url, json={**given, "note": "a\x00"}, headers=WRITES).status_code == 422
    # Half an emoji, as JavaScript cuts one and writes it: an escape.
    escaped = {**WRITES, "content-type": "application/json"}
    assert client.post(url, content=json.dumps({**given, "note": "a \ud83d"}), headers=escaped).status_code == 422
    assert client.post(url, json={**given, "version": 9}, headers=WRITES).status_code == 404
    cut = {"op": "hide", "target": {**on, "quote": {"exact": "Report", "prefix": "", "suffix": "We will retry\ud83d"}}}
    sent = client.post(url, content=json.dumps({**given, "ops": [cut]}), headers=escaped)

    assert sent.status_code == 201
    thread, edit = sent.json()["thread"], sent.json()["edit"]
    assert client.get(f"/api/artifacts/{published}/threads").json()["threads"] == [thread]
    assert thread["comments"][0]["body"] == 'Not needed.\n\nEdited on the page:\n- Hid "Report" (h1)'
    assert client.get(url).json() == {"edits": [edit]}
    assert {k: v for k, v in edit.items() if k != "created_at"} == {
        "thread_id": thread["id"],
        "version": 1,
        "note": "Not needed.",
        "ops": [op],
    }
    # Its agent sees it, and the person's receipt says so.
    patches.read(agent(), published)
    [seen] = client.get(f"/api/artifacts/{published}/threads").json()["threads"]
    assert seen["receipt"]["seen_at"] is not None


def test_edits_sent_again_under_their_key_are_kept_once(web: MakeWeb, published: str) -> None:
    ana, bo = web(), web()
    sign_in(ana, "ana", "Ana Ruiz")
    sign_in(bo, "bo", "Bo Chen")
    quote = {"exact": "Report", "prefix": "", "suffix": ""}
    target = {"tag": "h1", "index": 0, "id": "", "classes": [], "label": None, "quote": quote}
    given: dict[str, object] = {"version": 1, "note": "", "ops": [{"op": "hide", "target": target}], "key": "3f2c-a"}
    url = f"/api/artifacts/{published}/edits"

    first = ana.post(url, json=given, headers=WRITES)
    again = ana.post(url, json=given, headers=WRITES)

    assert (first.status_code, again.status_code) == (201, 201)
    assert again.json()["edit"] == first.json()["edit"]
    assert again.json()["thread"]["id"] == first.json()["thread"]["id"]
    assert len(ana.get(url).json()["edits"]) == 1
    # Another press of Send, another person's under the same key, and one with none are each a patch of their own.
    for client, body in ((ana, given | {"key": "3f2c-b"}), (bo, given), (ana, given | {"key": None})):
        assert client.post(url, json=body, headers=WRITES).status_code == 201
    assert len({e["thread_id"] for e in ana.get(url).json()["edits"]}) == 4
    for bad in ("", "a b", "a" * 65, "a/b", "a\n"):
        assert ana.post(url, json=given | {"key": bad}, headers=WRITES).status_code == 422


def test_only_the_owner_gets_a_way_back_and_the_old_link_keeps_its_identity(
    web: MakeWeb,
    agent: MakeAgent,
    published: str,
) -> None:
    owner, reader = web(), web()
    sign_in(owner, "sam", "Sam Okafor")
    sign_in(reader, "ana")
    url = f"/api/artifacts/{published}"
    previous = owner.get(url).json()
    assert owner.post(f"{url}/archive").status_code == 403
    assert owner.post(f"{url}/archive", headers=WRITES).json() == {"artifact_id": published}

    assert owner.get(url).status_code == 404
    assert owner.get(f"/content/{published}/1").status_code == 404
    opt_in = f"{url}?include_archived=true"
    for client in (reader, web(demo=True)):
        assert client.get(opt_in).status_code == 404
        assert client.get(opt_in).json()["code"] == "not_found"
        assert "Report" not in client.get(opt_in).text
    assert web().get(opt_in).status_code == 401
    notice = owner.get(opt_in).json()
    assert set(notice) == {"archived", "watch"}
    assert notice["archived"]["archived_by"]["display_name"] == "Sam Okafor"
    assert notice["archived"]["archived_at"].endswith("Z")
    assert owner.get("/api/artifacts?namespace=canopy/sam&q=fraud").json()["artifacts"] == []

    # Titles are labels. The newer artifact and every link keep their ids.
    second = agent().publish(title="Report", content_type="text/html", content="Other")["artifact_id"]
    assert owner.post(f"{url}/restore", headers=WRITES).status_code == 200
    assert owner.get(url).json() == previous
    both = owner.get("/api/artifacts?namespace=canopy/sam").json()["artifacts"]
    assert [entry["id"] for entry in both] == [second, published]


def test_a_selection_and_its_undo_are_atomic_and_a_stale_undo_leaves_a_later_archive_alone(
    web: MakeWeb,
    agent: MakeAgent,
    published: str,
) -> None:
    owner, reader = web(), web()
    sign_in(owner, "sam")
    sign_in(reader, "ana")
    worker = agent()
    other = str(worker.publish(title="Other", content_type="text/html", content=REPORT)["artifact_id"])
    body = {"artifact_ids": [published, other]}
    path = "/api/artifacts/archive"
    assert owner.post(path, json=body).status_code == 403
    refused = reader.post(path, json=body, headers=WRITES)
    assert refused.status_code == 403
    assert refused.json()["message"].startswith("No artifacts changed.")
    assert owner.post(path, json={"artifact_ids": []}, headers=WRITES).status_code == 422
    assert owner.post(path, json={"artifact_ids": [published, "missing"]}, headers=WRITES).status_code == 404
    assert owner.get("/api/archived").json()["artifacts"] == []
    receipt = owner.post(path, json=body, headers=WRITES).json()
    assert owner.get("/api/artifacts").json()["artifacts"] == []
    undo = "/api/artifacts/restore"
    hidden = reader.post(undo, json=receipt, headers=WRITES)
    missing = reader.post(undo, json={**receipt, "artifact_ids": ["a_missing"]}, headers=WRITES)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()
    hidden = reader.post(f"/api/artifacts/{published}/restore", headers=WRITES)
    missing = reader.post("/api/artifacts/a_missing/restore", headers=WRITES)
    assert hidden.status_code == missing.status_code == 404
    assert hidden.json() == missing.json()
    assert owner.post(undo, json=receipt, headers=WRITES).status_code == 200
    assert owner.get("/api/archived").json()["artifacts"] == []
    receipt = owner.post(path, json=body, headers=WRITES).json()
    worker.restore_artifact(other)
    worker.delete_artifact(other)
    assert owner.post(undo, json=receipt, headers=WRITES).status_code == 404
    assert owner.get("/api/artifacts").json()["artifacts"] == []
    [latest, earlier] = owner.get("/api/archived").json()["artifacts"]
    assert latest["archived_by"]["kind"] == "agent"
    assert earlier["archived_by"]["kind"] == "person"


def test_half_a_board_disappears_and_returns_in_place_with_the_whole_review(web: MakeWeb, agent: MakeAgent) -> None:
    worker = agent()
    pages = [
        str(worker.publish(title=title, content_type="text/html", content=REPORT)["artifact_id"])
        for title in ("First", "Second", "Third", "Fourth")
    ]
    tiles = [Framed(page, f"Study {n}", 390, 844) for n, page in enumerate(pages)]
    board = Boards(worker).publish(title="Study", rows=[tiles[:2], tiles[2:]])["board_id"]
    first = pages[0]
    thread = worker.comment(first, Anchor.of("twice"), "Why?")["thread_id"]
    worker.reply(str(thread), "For safety.")
    decision = Decisions(worker).ask(first, "Which?", [Option("One"), Option("Two")], asked=["sam"])
    owner = web()
    sign_in(owner, "sam")
    answer = {"choices": ["o2"], "note": "Twice."}
    assert owner.post(f"/api/decisions/{decision['decision_id']}/answer", json=answer, headers=WRITES).is_success
    url = f"/api/boards/{board}"
    links = [url, f"/api/artifacts/{first}/threads", f"/api/artifacts/{first}/decisions"]
    before = [owner.get(link).json() for link in links]
    picked = {"artifact_ids": pages[::2]}
    assert owner.post("/api/artifacts/archive", json=picked, headers=WRITES).is_success
    assert owner.get(url).json()["frames"] == before[0]["frames"][1::2]
    assert owner.get("/api/boards").json()["boards"][0]["frames"] == 2
    assert owner.get("/api/decisions").json()["decisions"] == []
    assert owner.post("/api/artifacts/restore", json=picked, headers=WRITES).is_success
    assert [owner.get(link).json() for link in links] == before


def test_archived_board_links_only_tell_the_owner_and_restore_preserves_the_layout(
    agent: MakeAgent,
    web: MakeWeb,
    published: str,
) -> None:
    worker = agent()
    rows = [[Framed(published, "Cover", 390, 844)]]
    board = Boards(worker).publish(title="Book", rows=rows)["board_id"]
    url = f"/api/boards/{board}"
    owner, reader, stranger = web(), web(), web(demo=True)
    sign_in(owner, "sam", "Sam")
    sign_in(reader, "ana")
    original = owner.get(url).json()
    assert original["board"]["owned"] is True
    assert reader.get(url).json()["board"]["owned"] is False
    assert owner.post(f"{url}/archive").status_code == 403
    assert reader.post(f"{url}/archive", headers=WRITES).status_code == 403
    received = owner.post(f"{url}/archive", headers=WRITES).json()
    assert received["archived_by"]["display_name"] == "Sam"
    assert reader.get(f"/api/artifacts/{published}").is_success
    assert owner.get("/api/boards").json() == {"boards": []}
    assert owner.get(url).status_code == 404
    assert owner.get(f"{url}/watch", params={"since": original["watch"]}).status_code == 404
    for visitor in (reader, stranger):
        hidden = visitor.get(f"{url}?include_archived=true")
        missing = visitor.get("/api/boards/b_missing?include_archived=true")
        assert hidden.status_code == missing.status_code == 404
        assert hidden.json()["message"].replace(str(board), "b_missing") == missing.json()["message"]
    assert reader.get("/api/archived").json()["boards"] == []
    assert reader.post(f"{url}/restore", headers=WRITES).status_code == 404
    [entry] = owner.get("/api/archived").json()["boards"]
    assert entry["archived_at"] == received["archived_at"]
    assert entry["archived_by"] == received["archived_by"]
    assert owner.get(f"{url}?include_archived=true").json() == {"archived": entry, "watch": None}
    assert owner.post(f"{url}/restore", headers=WRITES).is_success
    assert owner.get(url).json() == original


def test_one_receipt_for_pages_and_boards_and_individual_times_for_a_later_selection(
    agent: MakeAgent,
    web: MakeWeb,
) -> None:
    worker = agent()
    pages = [
        str(worker.publish(title=title, content="Plum", content_type="text/html")["artifact_id"])
        for title in ("Fruit", "Juice")
    ]
    boards = [
        str(Boards(worker).publish(title="Market", rows=[[Framed(page, "Tile", 390, 844)]])["board_id"])
        for page in pages
    ]
    owner = web()
    sign_in(owner, "sam")
    picked = {"artifact_ids": pages, "board_ids": boards}
    assert owner.post("/api/archive", json=picked).status_code == 403
    assert owner.post("/api/archive", json={}, headers=WRITES).status_code == 422
    malformed = {**picked, "board_ids": ["b_\x00"]}
    assert owner.post("/api/archive", json=malformed, headers=WRITES).status_code == 422
    first = owner.post("/api/archive", json=picked, headers=WRITES).json()
    assert owner.get("/api/artifacts?q=plum").json()["artifacts"] == []
    assert owner.get("/api/boards").json()["boards"] == []
    assert owner.post("/api/restore", json=first).status_code == 403
    restored = owner.post("/api/restore", json=first, headers=WRITES).json()
    assert restored["restored_by"]["id"] == "dev:sam"
    assert restored["restored_at"] > first["archived_at"]
    assert len(owner.get("/api/artifacts?q=plum").json()["artifacts"]) == 2
    assert len(owner.get("/api/boards").json()["boards"]) == 2

    assert owner.post("/api/archive", json=restored, headers=WRITES).is_success
    worker.restore_artifact(pages[0])
    worker.delete_artifact(pages[0])
    assert owner.post("/api/restore", json=first, headers=WRITES).status_code == 404
    visible = owner.get("/api/archived").json()
    times = {item["id"]: item["archived_at"] for items in visible.values() for item in items}
    assert len(times) == 4
    assert len(set(times.values())) == 2
    given = {**picked, "archived_times": times}
    assert owner.post("/api/restore", json={**given, "archived_times": {}}, headers=WRITES).status_code == 422
    stale = {**given, "archived_times": {**times, pages[0]: first["archived_at"]}}
    assert owner.post("/api/restore", json=stale, headers=WRITES).status_code == 404
    assert owner.get("/api/archived").json() == visible
    assert owner.post("/api/restore", json=given, headers=WRITES).is_success
    assert owner.post("/api/archive", json=restored, headers=WRITES).status_code == 404
    assert owner.get("/api/archived").json() == {"boards": [], "artifacts": []}


def test_restoring_just_the_board_leaves_the_owner_a_way_back(web: MakeWeb, agent: MakeAgent, published: str) -> None:
    board = Boards(agent()).publish(title="Spring", rows=[[Framed(published, "Phone", 390, 844)]])["board_id"]
    owner, reader = web(), web()
    sign_in(owner, "sam")
    sign_in(reader, "ana")
    both = {"artifact_ids": [published], "board_ids": [board]}
    assert owner.post("/api/archive", json=both, headers=WRITES).is_success
    assert owner.post(f"/api/boards/{board}/restore", headers=WRITES).is_success
    [entry] = owner.get("/api/boards").json()["boards"]
    assert (entry["id"], entry["frames"], entry["open_threads"]) == (board, 0, 0)
    assert reader.get("/api/boards").json()["boards"] == []
    assert owner.post(f"/api/artifacts/{published}/restore", headers=WRITES).is_success
    assert reader.get("/api/boards").json()["boards"][0]["frames"] == 1
