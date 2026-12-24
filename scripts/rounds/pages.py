"""What the agent publishes in the rounds: a report, an ordering screen in two directions, and a map of poles.

Each is drawn from a state, what the rounds have changed of it so far, over how it starts.
"""

from collections.abc import Callable, Mapping
from typing import Any, Final

from scripts.rounds.agent import Client, Makes

#: Where every page says it came from.
ORIGIN: Final = {"repo": "demo/loop"}


def report(client: Client) -> Makes:
    """Make the report: words, a chart, and a table, in Louvre's style.

    Returns:
        What publishes it.
    """
    return _publisher(client, "Checkout is under a second", lambda state: _report(client, state))


def screen(client: Client, direction: str) -> Makes:
    """Make a direction of the ordering screen: A, calm, B, bold, or C, B with less on it.

    Returns:
        What publishes it.
    """
    return _publisher(client, f"Direction {direction}", lambda state: _screen(direction, state))


def poles(client: Client) -> Makes:
    """Make the map of poles.

    Returns:
        What publishes it.
    """

    def make(state: Mapping[str, Any], artifact: str | None) -> str:
        where = {"origin": ORIGIN} if artifact is None else {"artifact_id": artifact}
        return client.call("map_publish", title="Poles to check by the river", data=_poles(state), **where)[
            "artifact_id"
        ]

    return make


def _publisher(client: Client, title: str, draw: Callable[[Mapping[str, Any]], str]) -> Makes:
    def make(state: Mapping[str, Any], artifact: str | None) -> str:
        where = {"origin": ORIGIN} if artifact is None else {"artifact_id": artifact}
        page = draw(state)
        return client.call("artifact_publish", title=title, content_type="text/html", content=page, **where)[
            "artifact_id"
        ]

    return make


def _report(client: Client, state: Mapping[str, Any]) -> str:
    s: dict[str, Any] = {
        "lede": "Checkout got faster this week, and one cache change is why.",
        "p99": "",
        "target": None,
        "eu": "418 ms",
        "next": "We should roll the change out to every region on Monday.",
        "risk": "",
    } | dict(state)
    css = client.call("style_get", kind="report")["css"]
    chart = client.call(
        "style_chart",
        kind="line",
        finding="Checkout fell under a second on Wednesday",
        measure="p95 checkout, by day",
        labels=["Mon", "Tue", "Wed", "Thu", "Fri"],
        series=[
            {"name": "this week", "values": [1210, 1190, 840, 790, 760]},
            {"name": "last week", "values": [1180, 1200, 1220, 1190, 1210]},
        ],
        unit="ms",
        notes=[{"label": "Wed", "text": "The cache change went out on Wednesday."}],
        source="Request logs, week 43",
        **({"target": {"name": "target", "value": s["target"]}} if s["target"] else {}),
    )["figure"]
    risk = f"<p>{s['risk']}</p>" if s["risk"] else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Checkout latency</title>
<style>{css}</style></head><body class="louvre"><main>
<header><p class="l-kicker">Checkout, week 43</p><h1>Checkout is under a second</h1>
<p class="l-lede">{s["lede"]}</p></header>
<p>The p95 of checkout fell from 1.2 seconds to 760 ms.{s["p99"]} Nothing else shipped to checkout this week.</p>{chart}
<h2>How we measured</h2><p>We took every checkout request between Monday and Friday, from the edge to the last byte, \
and dropped the health checks.</p><p>The numbers are p95 unless they say otherwise, and each is over at least ninety \
thousand requests.</p>
<h2>What the lock did</h2><p>Every miss took the same lock, so a burst of misses queued behind one slow read.</p>\
<p>With one lock a shard, a miss waits only on misses for its own shard, and the queue is gone.</p>
<h2>By region</h2><figure><table><thead><tr><th>Region</th><th>Before</th><th>After</th></tr></thead><tbody>
<tr><td>Virginia</td><td>1190 ms</td><td>742 ms</td></tr><tr><td>Frankfurt</td><td>1240 ms</td><td>{s["eu"]}</td></tr>\
<tr><td>Singapore</td><td>1310 ms</td><td>911 ms</td></tr></tbody></table>\
<figcaption>p95 checkout by region, in week 43.</figcaption></figure>
<h2>What we do next</h2><p>{s["next"]}</p>{risk}<p>Then we take the old cache out, which nothing reads once the last \
region is on the new one.</p>
</main></body></html>"""


def _screen(direction: str, state: Mapping[str, Any]) -> str:
    calm = direction == "A"
    s: dict[str, Any] = {
        "head": "Order again in one tap" if calm else "Your usual?",
        "cta": "Reorder" if calm else "Yes, send it",
        "note": "Arrives by 6 pm today",
        "pad": "14px",
    } | dict(state)
    ground, ink, accent = ("#f7f5f0", "#222", "#2d6a4f") if calm else ("#10131a", "#f4f4f4", "#ffb703")
    basket = [
        ("Oat milk", "2 cartons", "5.80"),
        ("Rye bread", "1 loaf", "4.20"),
        ("Tomatoes", "500 g", "3.10"),
        ("Coffee beans", "250 g", "9.50"),
    ]
    items = "".join(f"<li><b>{what}</b><span>{much}</span><i>{price}</i></li>" for what, much, price in basket)
    return f"""<!doctype html><html lang=en><head><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1"><title>Reorder {direction}</title><style>
body{{margin:0;background:{ground};color:{ink};font:16px/1.5 system-ui}}
main{{max-width:640px;margin:auto;padding:32px 20px}}
h1{{font-size:{"28px" if calm else "44px"};line-height:1.1}}
ul{{list-style:none;padding:0}}
li{{display:flex;gap:12px;padding:{s["pad"]} 0;border-bottom:1px solid #8884}}
li span{{opacity:.7}}li i{{margin-left:auto;font-style:normal}}
button{{width:100%;padding:16px;border:0;border-radius:{"8px" if calm else "99px"};background:{accent};\
color:{"#fff" if calm else "#111"};font:600 18px system-ui}}
</style></head><body><main><p>Good morning</p><h1>{s["head"]}</h1><p>{s["note"]}</p><ul>{items}</ul>\
<button type=button>{s["cta"]}</button><p>Change the basket, or pick another day.</p></main></body></html>"""


def _poles(state: Mapping[str, Any]) -> dict[str, Any]:
    s: dict[str, Any] = {
        "alameda": "Leaning",
        "rua": "Good",
        "extra": False,
        "desc": "Three of the poles by the river lean, and one of them carries a feeder.",
    } | dict(state)
    found = [
        ("p1", "Alameda 12", s["alameda"], -9.1370, 38.7075),
        ("p2", "Rua do Ouro 40", s["rua"], -9.1385, 38.7102),
        ("p3", "Cais 3", "Leaning", -9.1340, 38.7068),
        ("p4", "Praca 1", "Good", -9.1365, 38.7110),
        ("p5", "Alfandega 88", "Leaning", -9.1325, 38.7085),
        *([("p6", "Prata 7", "Leaning", -9.1355, 38.7092)] if s["extra"] else []),
    ]
    return {
        "type": "FeatureCollection",
        "louvre": {
            "description": s["desc"],
            "focus": {"property": "state", "equals": ["Leaning"]},
            "key": {"focus": "leaning", "rest": "good"},
        },
        "features": [
            {
                "type": "Feature",
                "id": pole,
                "properties": {"name": name, "state": condition},
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
            }
            for pole, name, condition, lon, lat in found
        ],
    }
