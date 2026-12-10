"""Where the map puts a state's dot (shapesById, mainCentroid, CENTRE and FALLBACK in site/index.html), run in Node
with the vendored d3 and topology: every state resolves to one shape, the largest where a code names several, and its
dot's anchor lies inside that shape, so a new topology cannot put a dot in the sea again (Australia, 10 Dec 2026)."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "site/assets"


def anchors() -> list[dict]:
    source = (ROOT / "site/index.html").read_text()

    def function(name: str) -> str:
        start = source.index(f"    function {name}(")
        return source[start : source.index("\n    }\n", start) + len("\n    }\n")]

    tables = "\n".join(line for line in source.splitlines() if line.startswith(("    var FALLBACK =", "    var CENTRE =")))
    states = [{"id": j["id"], "m49": j["m49"]} for j in json.loads((ROOT / "data/aisi.json").read_text())["jurisdictions"]
              if j["kind"] != "supranational"]
    script = f"""
const d3 = require({json.dumps(str(ASSETS / "d3.v7.8.5.min.js"))});
const topojson = require({json.dumps(str(ASSETS / "topojson-client.v3.1.0.min.js"))});
const world = JSON.parse(require("fs").readFileSync({json.dumps(str(ASSETS / "world-50m.v2.0.2.json"))}, "utf8"));
{tables}
{function("shapesById")}
{function("mainCentroid")}
const feats = topojson.feature(world, world.objects.countries).features.filter(f => f.id !== "010"), byId = shapesById(feats);
console.log(JSON.stringify({json.dumps(states)}.map(j => {{
  const f = byId[j.m49], same = feats.filter(g => g.id === j.m49), at = CENTRE[j.m49] || (f ? mainCentroid(f) : FALLBACK[j.m49]);
  return {{ id: j.id, shape: !!f, largest: !f || same.every(g => d3.geoArea(g) <= d3.geoArea(f)), parts: same.length,
    area: f ? d3.geoArea(f) : 0, at: at || null, inside: !!(f && at && d3.geoContains(f, at)), fallback: !!FALLBACK[j.m49],
    off: f && at ? Math.min(...(f.geometry.type === "MultiPolygon" ? f.geometry.coordinates : [f.geometry.coordinates])
      .map(c => d3.geoDistance(at, d3.geoCentroid({{ type: "Polygon", coordinates: c }})))) : null }};
}})));
"""
    result = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)
    return json.loads(result.stdout)


def test_every_state_dot_anchors_inside_its_own_shape():
    got = anchors()
    assert len(got) > 150
    au = next(a for a in got if a["id"] == "AU")
    assert au["parts"] > 1 and au["inside"], au  # the case that started this: 036 also names Ashmore and Cartier
    assert [a["id"] for a in got if not a["largest"]] == []
    assert [a["id"] for a in got if not a["shape"] and not a["fallback"]] == []
    # A shape with no area at this scale (a microstate drawn as a point) cannot contain its anchor: its centroid is itself.
    assert [(a["id"], a["at"]) for a in got if a["shape"] and a["area"] > 1e-9 and not a["inside"]] == []
    # ... so such an anchor must be one of its parts (within about 1 km; an atoll state's parts are all points).
    assert [(a["id"], a["at"]) for a in got if a["shape"] and a["area"] <= 1e-9 and not (a["off"] is not None and a["off"] < 2e-4)] == []
