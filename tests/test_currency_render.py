"""Page-only currency formatting, with the ISO logic and source quotations intact."""

import subprocess
from pathlib import Path


PAGE = Path(__file__).resolve().parents[1] / "site/index.html"


def run_node(script):
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_render_boundary_keeps_conversion_native_detection_and_download_text_iso():
    source = PAGE.read_text()
    helpers = source[source.index("  function fieldCitations("):source.index("  // Citations follow the last word;")]
    run_node("""
const assert=require('node:assert/strict');
function el(tag,cls,text){return {tag,className:cls||'',text:text||'',dataset:{},children:[],
  appendChild(n){this.children.push(n);return n;}};}
const document={createTextNode:text=>el('text','',text)};
const nonbreakingDates=t=>t, confTerms=t=>t, separated=parts=>el('span','',parts.join('; '));
const cite=()=>el('span','cites');
const words=n=>n.text+n.children.map(words).join('');
""" + helpers + """
useRates([{currency:'USD',eur_per_unit:0.5}]);
const record={id:'budget',amount:10000000,currency:'USD',description:'US$10m for tests',display:{value:'USD 10m',qualifiers:['a year'],native_value:'USD 10m'}};
const before=JSON.stringify(record);
assert.equal(publishedFunding(record),'USD 10m for tests');
assert.equal(shownAmount(record,record.display.value),'~EUR 5.0m (USD 10m)');
assert.equal(budgetText(record),'~EUR 5.0m (USD 10m); a year');
assert.equal(converted(record,'~EUR 5.0m (USD 10m)'),false);
assert.equal(words(budgetValue(record)),'~€5.0m (US$10m) a year');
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
record.display.value='~EUR 5.0m (USD 10m)';
assert.equal(shownAmount(record,record.display.value),record.display.value);
assert.equal(words(budgetValue(record)),'~€5.0m (US$10m) a year');
""")
