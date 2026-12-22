"""The demo: a few artifacts in the `demo` namespace, with threads on them, to show Louvre with nothing published yet.

Its people are accounts of their own, `demo:LOGIN`, whom nobody signs in as, and its agent writes for one of them, as
a token's would. Each part of it is published once: a part whose artifact the demo namespace holds already is left as
it is, so a database seeded before a part was added gets that part alone. Two processes seeding at once take a lock,
so one publishes and the other finds it there.

Its agent asks three decisions: which of the report's fixes ships first, open and waiting on Ana; whether the release
notes ship, decided; and which street pole a crew fixes first, each option a pole on the map, waiting on Ana. Each is
asked once too, after the artifact it is asked on, so a database seeded before one was added gets that one alone.

The street poles' map has a second version, as an agent's survey revised after a walk: a pole moved to where it
stands, one taken down, and one found. It is published wherever the map has only its first (roadmap M13).

The design study the operator picked Louvre's look from (docs/ui-explorations/2026-10-23-directions) is its first
board: each direction at a laptop's size and a phone's, side by side, a row a direction (roadmap M3).

canopy's two design studies (canopy/, from canopy's docs/ui-explorations by scripts/canopy_studies.py) are its agent's
work too, each a board of its own: the style study's nine looks a row a round, and the structure study's screens a row
a direction, after a row of the app as it was, its screenshots beside their pages.
"""

import json
import re
from collections.abc import Mapping, Sequence
from importlib.resources import files
from typing import Final

from canopy_artifacts.contract.text import Anchor

from louvre.core import explorations, style
from louvre.core.accounts import Account, person_scope, upsert_account
from louvre.core.boards import GAP, Board, Frame
from louvre.core.db import MIGRATE_LOCK, Connection, limited
from louvre.core.decisions import Decisions, Option
from louvre.core.files import File, Type
from louvre.core.geodata import Pick, PlaceKind
from louvre.core.store import Author, Permission, Scope, Store, Via

#: The namespace the demo publishes in.
NAMESPACE: Final = "demo"
#: The demo's people, by login.
PEOPLE: Final = {
    "ana": Account("demo:ana", "ana", "Ana Ruiz"),
    "sam": Account("demo:sam", "sam", "Sam Okafor"),
    "raj": Account("demo:raj", "raj", "Raj Patel"),
}
#: The agent's questions, as each is asked once.
_FIXES: Final = "Which fix ships first?"
_SHIP: Final = "Ship these notes with Thursday's release?"
_CREW: Final = "Which pole does tonight's crew fix first?"
#: The lock seeding takes: neither the migrations' nor the store's writes', which seeding itself takes.
SEED_LOCK: Final = MIGRATE_LOCK + 2
#: The design study the board shows, and its directions, by file name, with the title each is published under.
STUDY: Final = "2026-10-23-directions"
DIRECTIONS: Final = {"gallery": "Direction: Gallery", "studio": "Direction: Studio", "margins": "Direction: Margins"}
#: The origin the study's artifacts carry; each adds `direction`, its file's name.
STUDY_ORIGIN: Final = {"canopy.ticket": "LOUVRE-M1"}
#: The screens each direction is shown at on the board, left to right: a name, a label, a width and a height in CSS
#: pixels.
SCREENS: Final = (("laptop", "Laptop, 1440", 1440, 900), ("phone", "Phone, 390", 390, 844))
#: The demo's one board: the design study, a row a direction, its laptop beside its phone: a shape a phone's screen
#: and a laptop's both fit at a readable size.
BOARD: Final = Board(
    id="design-study",
    title="Design study, 2026-10-23",
    namespace=NAMESPACE,
    frames=tuple(
        Frame(
            id=f"{name}-{screen}",
            label=label,
            origin={**STUDY_ORIGIN, "direction": name},
            x=column * (SCREENS[0][2] + GAP),
            y=row * (SCREENS[0][3] + GAP),
            width=width,
            height=height,
        )
        for row, name in enumerate(DIRECTIONS)
        for column, (screen, label, width, height) in enumerate(SCREENS)
    ),
)
#: canopy's studies, by their directory in canopy/, and the origin each one's artifacts carry; each adds `page`, its
#: file's name.
CANOPY_STYLE: Final = "2026-10-08-style"
CANOPY_STYLE_ORIGIN: Final = {"canopy.repo": "canopy", "study": CANOPY_STYLE}
CANOPY_STRUCTURE: Final = "2026-10-19-structure"
CANOPY_STRUCTURE_ORIGIN: Final = {"canopy.repo": "canopy", "study": CANOPY_STRUCTURE}
#: A frame of a canopy study's board: a page, its id the page's name, or a frame's id and the page it shows, for a
#: page a board shows twice.
type CanopyFrame = str | tuple[str, str]
#: The style study's pages, a row a round: each drew the same Attention screen.
CANOPY_STYLE_ROWS: Final[Sequence[Sequence[CanopyFrame]]] = (
    ("0-today-instrument-panel", "a-terminal-ledger", "b-field-notes", "c-control-room", "d-calm-inbox"),
    ("e-ops-inbox-dark", "e-ops-inbox-light", "f-ledger-inbox-dark", "f-ledger-inbox-light"),
)
#: The structure study's pages: the app as it was, a row a direction of round three with its brief first, the
#: comparison, then round four, Mailroom, as drawn and in canopy's own tokens. Its first three screens as drawn are
#: Mailroom's in round three.
CANOPY_STRUCTURE_ROWS: Final[Sequence[Sequence[CanopyFrame]]] = (
    ("today", "today-attention", "today-ticket", "today-run", "today-review", "today-memory"),
    *((d, f"{d}-inbox", f"{d}-ticket", f"{d}-run") for d in ("d1", "d2", "d3", "d4")),
    ("compare",),
    (
        "r4",
        ("r4-inbox", "d2-inbox"),
        ("r4-ticket", "d2-ticket"),
        ("r4-run", "d2-run"),
        *(f"r4-{screen}" for screen in ("pr", "review", "memory", "chores", "clear")),
    ),
    tuple(f"r4-today-{screen}" for screen in ("inbox", "ticket", "run", "pr", "review", "memory", "chores", "clear")),
)


def _canopy_board(board_id: str, title: str, origin: Mapping[str, str], rows: Sequence[Sequence[CanopyFrame]]) -> Board:
    """Lay a canopy study's pages out a row at a time, each at a laptop's size, as every one of them was drawn.

    Returns:
        The board.
    """
    _, label, width, height = SCREENS[0]
    return Board(
        id=board_id,
        title=title,
        namespace=NAMESPACE,
        frames=tuple(
            Frame(
                id=frame_id,
                label=label,
                origin={**origin, "page": page},
                x=column * (width + GAP),
                y=row * (height + GAP),
                width=width,
                height=height,
            )
            for row, frames in enumerate(rows)
            for column, (frame_id, page) in enumerate(_frame(f) for f in frames)
        ),
    )


def _frame(frame: CanopyFrame) -> tuple[str, str]:
    return (frame, frame) if isinstance(frame, str) else frame


CANOPY_STYLE_BOARD: Final = _canopy_board(
    "canopy-style",
    "canopy's style study, 2026-10-08",
    CANOPY_STYLE_ORIGIN,
    CANOPY_STYLE_ROWS,
)
CANOPY_STRUCTURE_BOARD: Final = _canopy_board(
    "canopy-structure",
    "canopy's structure study, 2026-10-19",
    CANOPY_STRUCTURE_ORIGIN,
    CANOPY_STRUCTURE_ROWS,
)
#: The demo's boards, in the order the catalogue lists them.
BOARDS: Final = (BOARD, CANOPY_STYLE_BOARD, CANOPY_STRUCTURE_BOARD)
#: Where the demo's pages are kept.
_FILES: Final = files("louvre.core.demo")
#: A study page's links to Google's fonts, which an artifact's policy refuses: it loads nothing from the network.
_FONT_LINK: Final = re.compile(r"\s*<link[^>]*fonts\.(?:googleapis|gstatic)\.com[^>]*>", re.IGNORECASE)
#: A page's title, which a canopy study's artifact is published under.
_TITLE: Final = re.compile(r"<title>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def seed(conn: Connection, *, base_url: str = "") -> bool:
    """Publish the demo, unless it is published already, in one transaction holding the seeding's lock.

    Returns:
        Whether it was published now.
    """
    with conn.transaction():
        limited(conn)
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (SEED_LOCK,))
        for account in PEOPLE.values():
            upsert_account(conn, account)
        agent = Store(conn, _agent_scope(), base_url=base_url)
        people = {login: Store(conn, person_scope(account)) for login, account in PEOPLE.items()}
        # Each part by an origin pair its artifacts carry, oldest first, so the newest shows first in the list.
        parts = (
            (CANOPY_STYLE_ORIGIN, _canopy_style),
            (CANOPY_STRUCTURE_ORIGIN, _canopy_structure),
            (STUDY_ORIGIN, _study),
            ({"canopy.ticket": "PAY-142"}, _checkout),
            ({"canopy.ticket": "REL-2026.11"}, _release_notes),
            ({"canopy.report": "weekly"}, _weekly),
            ({"canopy.ticket": "PAY-151"}, _quote_cache),
            ({"canopy.ticket": "PAY-160"}, _vault_migration),
            ({"canopy.ticket": "PAY-163"}, _declines_map),
            ({"canopy.ticket": "OPS-88"}, _poles),
        )
        missing = [
            part for marker, part in parts if not agent.overview(origin=marker, namespace=NAMESPACE)["artifacts"]
        ]
        for part in missing:
            part(agent, people)
        revised = _revise_poles(agent)
        asked = _decisions(agent, people)
    return bool(missing) or revised or asked


def _agent_scope() -> Scope:
    sam = PEOPLE["sam"]
    return Scope(
        author=Author(f"agent:{sam.id}:canopy worker", "canopy worker", "agent", sam.id),
        via=Via.MCP,
        namespaces=frozenset({NAMESPACE}),
        home=NAMESPACE,
        permissions=frozenset(Permission),
        account_id=sam.id,
    )


def _study(agent: Store, people: dict[str, Store]) -> None:
    """The design study's three directions, the board's frames, with a thread on each of two."""
    made: dict[str, str] = {}
    for name, title in DIRECTIONS.items():
        page = explorations.find(STUDY, name)
        if page is None:
            continue
        published = agent.publish(
            title=title,
            content_type="text/html",
            content=_FONT_LINK.sub("", page.path.read_text(encoding="utf-8")),
            origin={**STUDY_ORIGIN, "direction": name},
        )
        made[name] = str(published["artifact_id"])
    if "gallery" in made:
        people["ana"].comment(
            made["gallery"],
            Anchor.of("This report traces where the time goes"),
            "The serif reads well at a phone's width too. This is the one I keep coming back to.",
        )
    if "studio" in made:
        people["raj"].comment(made["studio"], None, "Good for triage, but too much chrome for reading a report.")


def _canopy_style(agent: Store, people: dict[str, Store]) -> None:
    """The style study canopy began with, with a thread on where it began and one on the look it picked."""
    made = _canopy_study(agent, CANOPY_STYLE, CANOPY_STYLE_ORIGIN, CANOPY_STYLE_ROWS)
    people["raj"].comment(
        made["0-today-instrument-panel"],
        None,
        "This one feels disconnected: a lab instrument, a name about trees, and a job that is mostly reading.",
    )
    people["ana"].comment(
        made["e-ops-inbox-dark"],
        None,
        "The control room softened by the calm inbox. This is the one; the keyboard shortcuts can go.",
    )


def _canopy_structure(agent: Store, people: dict[str, Store]) -> None:
    """The structure study canopy went on to, with a thread on each of the two directions it kept."""
    made = _canopy_study(agent, CANOPY_STRUCTURE, CANOPY_STRUCTURE_ORIGIN, CANOPY_STRUCTURE_ROWS)
    people["raj"].comment(made["d1"], None, "A maybe: much cleaner than today's app, so the amount was the problem.")
    people["sam"].comment(made["d2"], None, "Keep. Mailroom, as drawn, goes forward.")


def _canopy_study(
    agent: Store,
    study: str,
    origin: Mapping[str, str],
    rows: Sequence[Sequence[CanopyFrame]],
) -> dict[str, str]:
    """Publish each page of a canopy study its board shows, once, in its order, a screenshot beside the page it shows.

    Returns:
        Each page's artifact, by its name.
    """
    folder = _FILES / "canopy" / study
    made: dict[str, str] = {}
    for page in dict.fromkeys(_frame(f)[1] for frames in rows for f in frames):
        content = _FONT_LINK.sub("", (folder / f"{page}.html").read_text(encoding="utf-8"))
        title = match.group(1).strip() if (match := _TITLE.search(content)) else page
        shot = folder / f"{page}.png"
        published = agent.publish(
            title=f"{title} (canopy's {study.rsplit('-', maxsplit=1)[-1]} study)",
            content_type="text/html",
            content=content,
            origin={**origin, "page": page},
            files=[File(shot.name, Type.PNG, shot.read_bytes())] if shot.is_file() else (),
        )
        made[page] = str(published["artifact_id"])
    return made


def _checkout(agent: Store, people: dict[str, Store]) -> None:
    """The report, in two versions: the second rewords a passage a thread is on, so that thread is gone from it.

    The second also adds a sentence and drops a few words, as a revision answering its threads would, so comparing the
    two shows each kind of change.
    """
    first = (_FILES / "checkout-latency.html").read_text(encoding="utf-8")
    title = "Checkout latency: what we found and what to change"
    made = agent.publish(
        title=title,
        content_type="text/html",
        content=first,
        origin={"canopy.ticket": "PAY-142", "canopy.repo": "payments"},
    )
    artifact = str(made["artifact_id"])
    ana, sam, raj = people["ana"], people["sam"], people["raj"]

    cache = ana.comment(
        artifact,
        Anchor.of("cache the quote per cart for 60 s", "Warm the pool at deploy, and "),
        "Is 60 s long enough? Most carts sit for minutes before they pay.",
    )
    agent.reply(
        str(cache["thread_id"]),
        "Fair: the median cart pays after 3 minutes. I'll make it five, in the next version.",
    )

    provider = sam.comment(
        artifact,
        Anchor.of("The payment provider's own p95 held at 180 ms throughout"),
        "Which dashboard is this from? I'd like to link it in the incident review.",
    )
    agent.reply(str(provider["thread_id"]), "The provider's status panel, psp.latency, for 14 to 21 October.")

    fraud = ana.comment(
        artifact,
        Anchor.of("Move the fraud check back to submit time"),
        "Has the risk team signed off on this?",
    )
    sam.reply(str(fraud["thread_id"]), "Yes, on Friday. They asked us to watch declines at submit for a week.")
    sam.resolve(str(fraud["thread_id"]), resolved=True)

    raj.comment(artifact, None, "Clear write-up. Can this go into Thursday's incident review as it is?")

    # The second answers the threads: the cache's time, where the provider's figure is from; and drops an estimate.
    second = (
        first.replace("cache the quote per cart for 60 s", "cache the quote per cart for five minutes")
        .replace(
            "the provider is not the cause.",
            "the provider is not the cause. The figure is from its status panel, psp.latency, for 14 to 21 October.",
        )
        .replace("Alone, brings p95 under 700 ms. A day's work.", "Alone, brings p95 under 700 ms.")
    )
    assert second.count("five minutes") == second.count("psp.latency") == 1  # noqa: S101  (the page as written)
    agent.publish(title=title, content_type="text/html", content=second, artifact_id=artifact)
    agent.resolve(str(cache["thread_id"]), resolved=True)


def _decisions(agent: Store, people: Mapping[str, Store]) -> bool:
    """Ask the agent's questions that it has not asked yet.

    Which of the report's fixes ships first, whether the notes ship, and which street pole a crew fixes first. Each
    option of the first is on its step of the report, and each of the last on its pole on the map. The second it
    closed once both people asked had answered.

    Returns:
        Whether it asked any.
    """
    asker = Decisions(agent)
    listed = asker.listed()["decisions"]
    had = (
        {(d["artifact_id"], d["question"]) for d in listed if isinstance(d, dict)}
        if isinstance(listed, list)
        else set()
    )
    report = _newest(agent, {"canopy.ticket": "PAY-142"})
    notes = _newest(agent, {"canopy.ticket": "REL-2026.11"})
    poles = _newest(agent, {"canopy.ticket": "OPS-88"})
    asking = [(report, _FIXES), (notes, _SHIP), (poles, _CREW)]
    wanted = [(artifact, q) for artifact, q in asking if artifact is not None and (artifact, q) not in had]
    if (report, _FIXES) in wanted and report is not None:
        fixes = asker.ask(
            report,
            _FIXES,
            (
                Option(
                    "Batch the tax quote",
                    "Alone, brings p95 under 700 ms.",
                    Anchor.of("Batch the tax quote into one call per cart"),
                ),
                Option(
                    "Warm the pool and cache the quote",
                    "Removes the cold start; the cache key needs the promotion's version.",
                    Anchor.of("Warm the pool at deploy"),
                ),
                Option(
                    "Move the fraud check",
                    "Back to submit time, where it ran before the release.",
                    Anchor.of("Move the fraud check back to submit time"),
                ),
            ),
            asked=["ana", "raj"],
        )
        decision = str(fixes["decision_id"])
        Decisions(people["raj"]).answer(decision, ["o1"], "It is most of the regression on its own.")
        Decisions(people["sam"]).answer(decision, ["o1"])
    if (notes, _SHIP) in wanted and notes is not None:
        ship = asker.ask(
            notes,
            _SHIP,
            (Option("Ship them as they are"), Option("Hold them for the search fix")),
            asked=["ana", "raj"],
        )
        decision = str(ship["decision_id"])
        Decisions(people["ana"]).answer(decision, ["o1"], "The known issue says what to do meanwhile.")
        Decisions(people["raj"]).answer(decision, ["o1"])
        asker.close(decision, "o1", "Shipping Thursday; the search fix goes in the next notes.")
    if (poles, _CREW) in wanted and poles is not None:
        crew = asker.ask(
            poles,
            _CREW,
            (
                Option("P-113, the leaning pole", "Over the bus lane on Rua do Ouro.", place=_pole("P-113")),
                Option("P-104, Rua Augusta", "Dark since 19 October, at a crossing.", place=_pole("P-104")),
                Option("P-117, Rua da Prata", "Dark, on a quiet stretch.", place=_pole("P-117")),
            ),
            asked=["ana", "raj"],
        )
        Decisions(people["raj"]).answer(str(crew["decision_id"]), ["o1"], "The bus lane first: it could fall on a bus.")
    return bool(wanted)


def _pole(name: str) -> Pick:
    """Name a street pole on the demo's map, by its label, as a place.

    Returns:
        The place.
    """
    return Pick(PlaceKind.FEATURE, name)


def _newest(agent: Store, origin: dict[str, str]) -> str | None:
    found = agent.overview(origin=origin, namespace=NAMESPACE)["artifacts"]
    return str(found[0]["id"]) if isinstance(found, list) and found and isinstance(found[0], dict) else None


def _release_notes(agent: Store, people: dict[str, Store]) -> None:
    """A Markdown draft, shown in the house style."""
    made = agent.publish(
        title="Release notes, 2026.11 (draft)",
        content_type="text/markdown",
        content=(_FILES / "release-notes.md").read_text(encoding="utf-8"),
        origin={"canopy.ticket": "REL-2026.11"},
    )
    artifact = str(made["artifact_id"])
    raj = people["raj"]
    raj.comment(
        artifact,
        Anchor.of("Signing out on one device no longer signs you out everywhere."),
        "Say why: people will read this as a security change.",
    )


def _weekly(agent: Store, people: dict[str, Store]) -> None:
    """A report an agent wrote in the house style, from `style_get`."""
    made = agent.publish(
        title="Payments, week 43",
        content_type="text/html",
        content=_styled("weekly-metrics.html.tmpl"),
        origin={"canopy.report": "weekly"},
    )
    people["ana"].comment(
        str(made["artifact_id"]),
        Anchor.of("Declines at submit rose from 1.1% to 1.4%"),
        "Within what risk expected. Let's keep this line in next week's too.",
    )


def _quote_cache(agent: Store, people: dict[str, Store]) -> None:
    """A decision in the house style: options side by side, one recommended, a thread answered on its cost."""
    made = agent.publish(
        title="Where should checkout cache tax quotes?",
        content_type="text/html",
        content=_styled("quote-cache.html.tmpl"),
        origin={"canopy.ticket": "PAY-151", "canopy.repo": "payments"},
    )
    artifact = str(made["artifact_id"])
    node = people["raj"].comment(
        artifact,
        Anchor.of("One small node is enough"),
        "We already run a Redis for sessions. Could quotes share it?",
    )
    agent.reply(
        str(node["thread_id"]),
        "They could, but a full cache evicts, and sessions would go with it. I'd keep them apart: the node is small.",
    )
    people["ana"].comment(artifact, None, "Redis, agreed. Ship it behind the flag.")


def _vault_migration(agent: Store, people: dict[str, Store]) -> None:
    """A plan in the house style: steps with their status, a risk, and a question a reader answers."""
    made = agent.publish(
        title="Stored cards move to the new provider by 15 December",
        content_type="text/html",
        content=_styled("vault-migration.html.tmpl"),
        origin={"canopy.ticket": "PAY-160", "canopy.repo": "payments"},
    )
    artifact = str(made["artifact_id"])
    people["sam"].comment(
        artifact,
        Anchor.of("Backfill the 1.2 million stored cards."),
        "The new provider rate-limits imports to 50 cards a second. Does the plan allow for that?",
    )
    people["ana"].comment(
        artifact,
        Anchor.of("Does finance need a reconciliation report for each step, or only at the end?"),
        "For each step: we close the month on the 3rd, and the backfill will straddle it.",
    )


def _declines_map(agent: Store, people: dict[str, Store]) -> None:
    """A map in the house style, drawn by the map kit: two markets marked, and a thread on one."""
    made = agent.publish(
        title="Declines at submit are over 2% only in São Paulo and Mexico City",
        content_type="text/html",
        content=_styled("declines-map.html.tmpl"),
        origin={"canopy.ticket": "PAY-163", "canopy.repo": "payments"},
    )
    people["raj"].comment(
        str(made["artifact_id"]),
        Anchor.of("we send 3-D Secure up front on charges over R$\N{NO-BREAK SPACE}200"),
        "Up front adds a step for every customer over R$ 200. Could we only do it for the issuers that ask?",
    )


def _poles(agent: Store, people: dict[str, Store]) -> None:
    """GeoJSON that Louvre draws as a map: street poles, three needing a crew, and a thread on one pole's words."""
    made = agent.publish(
        title="Three Baixa street poles need a crew",
        content_type="application/geo+json",
        content=(_FILES / "baixa-poles.geojson").read_text(encoding="utf-8"),
        origin={"canopy.ticket": "OPS-88", "canopy.repo": "street-ops"},
    )
    people["raj"].comment(
        str(made["artifact_id"]),
        Anchor.of("Leaning about 8 degrees toward the road after a delivery truck hit it."),
        "This one first: it is over the bus lane. Can the crew go tonight?",
    )


def _revise_poles(agent: Store) -> bool:
    """Publish the street poles' second version, unless it has one: the survey revised after a walk down the streets.

    P-104 was mapped at the wrong corner and moves to where it stands; P-120 was taken down in September; and P-122, on
    Rua da Prata, was missing.

    Returns:
        Whether it published it.
    """
    found = agent.overview(origin={"canopy.ticket": "OPS-88"}, namespace=NAMESPACE)["artifacts"]
    if not isinstance(found, list) or not found or not isinstance(found[0], dict) or found[0]["latest_version"] != 1:
        return False
    data = json.loads((_FILES / "baixa-poles.geojson").read_text(encoding="utf-8"))
    features = [f for f in data["features"] if f["properties"]["name"] != "P-120"]
    for feature in features:
        if feature["properties"]["name"] == "P-104":
            feature["geometry"]["coordinates"] = [-9.13796, 38.71087]
            feature["properties"]["note"] += " Mapped at the wrong corner at first; it stands at the crossing."
    features.append(
        {
            "type": "Feature",
            "properties": {
                "name": "P-122",
                "street": "Rua da Prata",
                "status": "working",
                "lamp": "LED 60 W",
                "inspected": "2026-10-26",
            },
            "geometry": {"type": "Point", "coordinates": [-9.1381, 38.71408]},
        },
    )
    agent.publish(
        title=str(found[0]["title"]),
        content_type="application/geo+json",
        content=json.dumps({**data, "features": features}, ensure_ascii=False, indent=2),
        artifact_id=str(found[0]["id"]),
    )
    return True


def _styled(name: str) -> str:
    """Read one of the demo's pages, with the house style inlined where it says `{css}`.

    Returns:
        The page.
    """
    return (_FILES / name).read_text(encoding="utf-8").replace("{css}", style.CSS.rstrip())
