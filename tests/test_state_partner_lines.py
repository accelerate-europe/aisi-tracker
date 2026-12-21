"""A state page's partner chips (owner, 21 Dec 2026): every partner is a chip, a single one too, that opens its lines; a counterpart
named in full stands once above the lines it shares. A body whose how is generic shows its name with its qualifier and sources."""

import json
import subprocess
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"

STUBS = """
function el(tag, cls, text) { const n = { tag, className: cls || "", children: [], dataset: {}, classList: { add() {} },
  setAttribute() {}, appendChild(c) { this.children.push(c); return c; }, get textContent() { return (text || "") + this.children.map(c => c.textContent).join(""); } }; return n; }
const document = { createTextNode: t => ({ textContent: t }) };
const prose = t => t, citeTarget = n => n, cite = ids => ({ textContent: "[" + ids.join(",") + "]" });
const qualified = (v, qs) => { const b = el("span", "qualified"); b.appendChild(typeof v === "string" ? document.createTextNode(v) : v); qs.filter(Boolean).forEach(q => b.appendChild(document.createTextNode(" · " + q))); return b; };
const PARTNER_GROUPS = { domestic: "Domestic partners" };
"""


def render(items):
    page = PAGE.read_text()
    source = page[page.index("  // A body whose how is generic has no line of its own"):page.index("  function statePartners(")]
    script = STUBS + source + f"""
const nodes = partnerGroup("domestic", {json.dumps(items)}, cite);
console.log(JSON.stringify([nodes[1].children.map(c => c.textContent)].concat(nodes[2].children.map(line => line.children.map(p => p.textContent)))));"""
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def test_a_single_partner_is_a_chip_that_opens_its_line():
    line = {"text": "Runs tests.", "mark": "Signed 1 Jul 2026", "cited": ["s1"]}
    assert render([{"name": "CEA", "lines": [line]}]) == [["CEA"], ["CEA", "Runs tests. · Signed 1 Jul 2026[s1]"]]


def test_a_generic_body_keeps_its_qualifier_and_sources():
    got = render([{"name": "Mila", "full": "Mila, national AI institute", "lines": [], "mark": "planned", "cited": ["s2"]}])
    assert got == [["Mila"], ["Mila, national AI institute · planned[s2]"]]


def test_a_counterpart_is_named_once_for_the_lines_it_shares():
    lines = [{"with": who, "text": text, "cited": ["s"]} for who, text in (("Government of Japan", "One."), ("Government of Japan", "Two."), ("Ministry", "Three."))]
    assert render([{"name": "Japan", "lines": lines}]) == [["Japan"], ["Government of Japan", "One.[s]", "Two.[s]", "Ministry", "Three.[s]"]]
