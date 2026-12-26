"""Owner, 16 Dec 2026 (item 34): names led by an abbreviation, short dates and amounts with their unit never break inside."""

import json
import subprocess
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "site" / "index.html"


def runs(text):
    page = PAGE.read_text()
    source = page[page.index("  var MONTHS = "):page.index("  function glueTerms(")]
    script = source + f"\nconsole.log(JSON.stringify(({json.dumps(text)}).match(GLUE) || []));"
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def test_glued_runs_follow_the_form_of_the_words():
    assert runs("Role under the AI Act") == ["AI Act"]
    assert runs("Work with the EU AI Office") == ["EU AI Office"]
    assert runs("MY-AISafe was set up; MY-AI Standards") == ["MY-AISafe", "MY-AI Standards"]  # joined by a hyphen: one word
    assert runs("EU-US Trade and Technology Council") == ["EU-US Trade"]
    assert runs("the EU-US AI Office") == ["EU-US AI Office"]
    assert runs("eine KI-Marktüberwachung und KI-Sicherheitsthemen") == []
    assert runs("Established 31 Aug 2026, announced in Nov 2026") == ["31 Aug 2026", "Nov 2026"]
    assert runs("A budget of €12 million and 120 staff") == ["€12 million", "120 staff"]
    assert runs("GBP 66 m a year") == ["GBP 66 m"]
    assert runs("between €10–20 million") == ["€10–20 million"]
    # a range is never cut: the run takes it whole, or starts nowhere inside it (review, item 34)
    assert runs("on 25–26 Nov 2026") == ["25–26 Nov 2026"]
    assert runs("from Nov 2026–2027") == ["Nov 2026–2027"]
    assert runs("2025–26 staff") == ["2025–26 staff"]


def test_ordinary_words_and_lone_abbreviations_stay_free():
    assert runs("The institute tests models in May.") == []
    assert [r for r in runs("AI models and the BSI. Then") if " " in r] == []


def test_runs_are_glued_before_marks_split_the_text():
    """A glossary mark or a year range made first would split "AI Act" or "€10–20 million" across nodes (review, item 34)."""
    page = PAGE.read_text()
    enhance = next(line for line in page.splitlines() if line.startswith("  function enhance("))
    assert enhance.index("glueTerms(") < enhance.index("glossify(") < enhance.index("glueYears(")


def test_split_text_stays_one_item_in_a_flex_parent():
    """A fold's summary is a flex row: a held phrase or glossary mark split from its text would become its own item, and the
    row's gap would open inside "13 more AI Act bodies" (state pages, 16 Dec 2026). Elsewhere the pieces go in as they are."""
    page = PAGE.read_text()
    start = page.index("  function replaceText(")
    source = page[start:page.index("\n  }\n", start) + 4]
    script = source + """
function node(display) { var p = { display: display, kids: [], replaceChild: function (x, old) { p.kids.push(x); } }; return { parentNode: p }; }
var document = { createElement: function (tag) { var s = { tag: tag, kids: [], appendChild: function (x) { s.kids.push(x); } }; return s; } };
function getComputedStyle(p) { return { display: p.display }; }
var out = {};
["flex", "inline-flex", "grid", "block", "inline"].forEach(function (d) { var n = node(d), frag = { frag: true }; replaceText(n, frag); out[d] = n.parentNode.kids[0].frag ? "pieces" : n.parentNode.kids[0].tag; });
console.log(JSON.stringify(out));"""
    got = json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)
    assert got == {"flex": "span", "inline-flex": "span", "grid": "span", "block": "pieces", "inline": "pieces"}
