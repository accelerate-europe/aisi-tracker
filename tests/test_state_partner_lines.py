"""A state page's partner lines (owner, 16 Dec 2026): a group line opens on its bodies' names and keeps their capitals; a body
whose how is generic shows its name with its qualifier (planned) and its sources."""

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
const PARTNER_GROUPS = { domestic: "Domestic partners" }, SHORT_LINE = 40;
"""


def render(items):
    page = PAGE.read_text()
    source = page[page.index("  // A body whose how is generic has no line of its own"):page.index("  function statePartners(")]
    script = STUBS + source + f"""
const nodes = partnerGroup("domestic", {json.dumps(items)}, cite);
console.log(JSON.stringify(nodes.slice(1).flatMap(n => n.children.map(c => c.textContent))));"""
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def test_a_short_group_line_keeps_the_names_capitals():
    line = {"named": True, "text": "Inria and CEA work together.", "cited": ["s1"]}
    assert render([{"name": "Inria", "lines": [line]}]) == ["Inria: Inria and CEA work together.[s1]"]


def test_an_own_short_line_still_starts_lower_case():
    assert render([{"name": "CEA", "lines": [{"text": "Runs tests.", "cited": ["s1"]}]}]) == ["CEA: runs tests.[s1]"]


def test_a_generic_body_keeps_its_qualifier_and_sources():
    got = render([{"name": "Mila", "full": "Mila, national AI institute", "lines": [], "mark": "planned", "cited": ["s2"]}])
    assert got == ["Mila, national AI institute · planned[s2]"]


def test_a_generic_body_with_a_short_agreement_line_keeps_its_qualifier_and_sources():
    item = {"name": "Mila", "full": "Mila, national AI institute", "mark": "planned", "cited": ["s2"], "lines": [{"text": "Signed an MOU.", "cited": ["s3"]}]}
    assert render([item]) == ["Mila, national AI institute · planned[s2]: signed an MOU.[s3]"]
