"""Page-only currency formatting, with the ISO logic and source quotations intact."""

import json
import subprocess
from pathlib import Path

import pytest

from scripts.display import funding_label


PAGE = Path(__file__).resolve().parents[1] / "site/index.html"


def run_node(script):
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("qualifier,expected", [
    (None, "~EUR 630 (USD 1.25k)"),
    ("exact", "~EUR 630 (USD 1.25k)"),
    ("about", "about EUR 630 (USD 1.25k)"),
    ("at_most", "up to EUR 630 (USD 1.25k)"),
    ("at_least", "at least EUR 620 (USD 1.25k)"),
    ("nearly", "nearly EUR 630 (USD 1.25k)"),
    ("more_than", "more than EUR 620 (USD 1.25k)"),
    ("less_than", "less than EUR 630 (USD 1.25k)"),
])
def test_converted_amount_keeps_one_hedge_and_an_unmarked_native_figure(qualifier, expected):
    source = PAGE.read_text()
    helpers = source[source.index("  var RATED ="):source.index("  function publishedFunding(")]
    helpers += source[source.index("  function money("):source.index("\n", source.index("  function money("))]
    record = {"currency": "USD", "amount": 1250, "amount_qualifier": qualifier}
    native = funding_label(record, annual=False)[0]
    run_node("const assert=require('node:assert/strict');\n" + helpers + f"""
useRates([{{currency:'USD',eur_per_unit:0.5}}]);
assert.equal(shownAmount({json.dumps(record)}, {json.dumps(native)}), {json.dumps(expected)});
""")


def test_render_boundary_keeps_conversion_native_detection_and_download_text_iso():
    source = PAGE.read_text()
    helpers = source[source.index("  function fieldCitations("):source.index("  // Citations follow the last word;")]
    run_node("""
const assert=require('node:assert/strict');
function el(tag,cls,text){return {tag,className:cls||'',text:text||'',dataset:{},children:[],
  appendChild(n){this.children.push(n);return n;}};}
const document={createTextNode:text=>el('text','',text)};
const nonbreakingDates=t=>t, confTerms=t=>t, separated=parts=>{const s=el('span'); parts.forEach((p,i)=>{ if (i) s.appendChild(el('text','','; ')); s.appendChild(typeof p==='string'?el('text','',p):p); }); return s;};
const cite=()=>el('span','cites');
const words=n=>n.text+n.children.map(words).join('');
""" + helpers + """
useRates([{currency:'USD',eur_per_unit:0.5}]);
const record={id:'budget',amount:10000000,currency:'USD',description:'US$10m for tests',display:{value:'USD 10m',qualifiers:['a year'],cell_qualifiers:[],native_value:'USD 10m'}};
const before=JSON.stringify(record);
assert.equal(publishedFunding(record),'USD 10m for tests');
assert.equal(shownAmount(record,record.display.value),'~EUR 5.0m (USD 10m)');
const shownInst={display:{budget_not_compared:null,budget_lead:null}}, oneOffInst={display:{budget_not_compared:'one_off',budget_lead:'No yearly figure'}};
assert.equal(budgetText(record,shownInst),'~EUR 5.0m (USD 10m); a year');
assert.equal(words(budgetValue(record,oneOffInst)),'No yearly figure ~€5.0m (US$10m)');  // a one-off sum is never a year's budget: it follows beneath (dataset.method one-off-amounts)
assert.equal(words(budgetValue({...record,display:{...record.display,cell_qualifiers:['supplementary budget','FY2025']}},oneOffInst)),'No yearly figure ~€5.0m (US$10m); supplementary budget; FY2025');  // the source's term and year follow the sum (owner, 13 Dec 2026)
assert.equal(budgetText(record,oneOffInst),'No yearly figure: ~EUR 5.0m (USD 10m); a year');  // the text copy keeps the sum
assert.equal(converted(record,'~EUR 5.0m (USD 10m)'),false);
assert.equal(words(budgetValue(record,shownInst)),'~€5.0m (US$10m)');  // a cell never repeats its unit (display.cell_qualifiers)
const inst={display:{related_funding_ids:['budget'],funding_records:{budget:record}}};
assert.equal(words(relatedFunding(inst,cite)),'~€5.0m: US$10m for tests');
assert.equal(JSON.stringify(record),before);
for (const [description,shown] of [
  ['USD 10m for tests','US$10m for tests'],
  ['"USD 10m" for tests','"USD 10m" for tests'],
  ['“USD 10m” for tests','“USD 10m” for tests'],
  ['"USD 10m" plus USD 1m for tests','"USD 10m" plus US$1m for tests']
]) {
  record.description=description;
  assert.equal(publishedFunding(record),description);
  assert.equal(words(relatedFunding(inst,cite)),'~€5.0m: '+shown);
}
delete record.description;
assert.equal(words(relatedFunding(inst,cite)),'~€5.0m: US$10m');
record.description='Supports tests';
assert.equal(words(relatedFunding(inst,cite)),'~€5.0m (US$10m): Supports tests');
// A stated qualifier is written once, before the euro figure (rule currency-rounding); wording that opens otherwise keeps every word.
const hedged={id:'hedged',amount:10000000,currency:'USD',amount_qualifier:'nearly',description:'Nearly US$10m proposed for tests',display:{value:'nearly USD 10m',qualifiers:[],cell_qualifiers:[],native_value:'nearly USD 10m'}};
const hedgedInst={display:{related_funding_ids:['hedged'],funding_records:{hedged}}};
assert.equal(words(relatedFunding(hedgedInst,cite)),'nearly €5.0m: US$10m proposed for tests');
hedged.description='A proposal of nearly USD 10m for tests';
assert.equal(words(relatedFunding(hedgedInst,cite)),'nearly €5.0m: A proposal of nearly US$10m for tests');
hedged.description='Up to USD 10m for tests';
assert.equal(words(relatedFunding(hedgedInst,cite)),'nearly €5.0m: Up to US$10m for tests');
record.display.value='~EUR 5.0m (USD 10m)';
assert.equal(shownAmount(record,record.display.value),record.display.value);
assert.equal(words(budgetValue(record,shownInst)),'~€5.0m (US$10m)');  // a cell never repeats its unit (display.cell_qualifiers)
""")
