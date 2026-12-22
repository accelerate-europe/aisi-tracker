"""Compact chart labels, linked names and shared records, without a browser or build."""

import json
import subprocess
from pathlib import Path

from bs4 import BeautifulSoup
import pytest

from scripts import check_page
from scripts.display import funding_label, institute_names
from page_helpers import currency_helpers


PAGE = Path(__file__).resolve().parents[1] / "site/index.html"


def run_node(script):
    result = subprocess.run(["node", "-e", currency_helpers(PAGE.read_text()) + script], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_funding_names_are_plain_page_links_with_reasons_outside_the_link():
    source = PAGE.read_text()
    helper = source[source.index("  function stateHref("):source.index("\n", source.index("  function stateHref("))] + "\n"
    helper += source[source.index("    function fundNamesLine("):source.index("    function otherFundWords(")]
    run_node("""
const assert=require('node:assert/strict');
function el(tag,className,text){return {tag,className,text:text||'',dataset:{},children:[],
  appendChild(n){this.children.push(n);return n;},
  get textContent(){return this.text+this.children.map(n=>n.textContent).join('');}};}
const document={createTextNode:text=>el('#text',null,text)};
const PAGES_LISTED=true, J=Object.fromEntries([['CA','Canada'],['FR','France'],['JP','Japan']].map(([id,name])=>[id,{id,name,page_path:'state/'+id.toLowerCase()+'.html'}]));
const entries=Object.keys(J).map(id=>({institute:{id:id.toLowerCase(),jurisdiction_id:id}}));
""" + helper + """
const missing=fundNamesLine('missing',entries.slice(0,2));
const other=fundNamesLine('other',[{...entries[2],words:'no yearly figure'}]);
assert.equal(missing.textContent,'Not published: Canada, France');
assert.equal(other.textContent,'Not compared: Japan (no yearly figure)');
for(const line of [missing,other]) {
  assert.equal(line.tag,'div'); assert(line.className.includes('inline-links'));
  const names=line.children.filter(n=>n.tag!=='#text');
  for(const name of names) {
    assert.equal(name.tag,'span'); assert.equal(name.className,'fund-name');
    const [link,...reason]=name.children;
    assert.equal(link.tag,'a'); assert.equal(link.href,J[name.dataset.j].page_path);
    assert.equal(link.textContent,J[name.dataset.j].name);
    assert.equal(name.dataset.institute,name.dataset.j.toLowerCase());
    assert(reason.every(n=>n.tag==='#text'));
  }
}
assert.equal(other.children[0].children[1].textContent,' (no yearly figure)');
""")


@pytest.mark.parametrize("font_size", [14, 16, 17.5, 20])
@pytest.mark.parametrize("wrapped", [False, True])
def test_funding_names_measure_line_pitch_instead_of_font_rectangle_gaps(font_size, wrapped):
    pitch = font_size * 1.35
    tops = [100, 100 + pitch] if wrapped else [100]
    following = tops[-1] + pitch
    # Source Sans 3's ascent and descent span 1.424em, larger than normal meta leading.
    assert following - (tops[-1] + font_size * 1.424) < 0
    lines = [{"key": key, "kind": "budget", "fontSize": font_size, "lineHeight": pitch, "lineTops": positions}
             for key, positions in [("fund-missing-line", tops), ("fund-other-line", [following])]]
    assert check_page.funding_name_spacing_errors(lines) == []
    lines[1]["lineTops"] = [tops[-1] + font_size * 1.61]
    assert any("next names line" in e for e in check_page.funding_name_spacing_errors(lines))
    lines[1]["lineTops"] = [tops[-1] + pitch - 1]
    assert any("next names line" in e for e in check_page.funding_name_spacing_errors(lines))


@pytest.mark.parametrize("pitch", [12, 24])
def test_funding_names_reject_compressed_or_excessive_wrapped_leading(pitch):
    line = {"key": "fund-missing-line", "kind": "budget", "fontSize": 14, "lineHeight": 18.9, "lineTops": [100, 100 + pitch]}
    assert any("wrapped names" in e for e in check_page.funding_name_spacing_errors([line]))
    # Each chart has its own names lines; the chart-to-chart gap is not line leading.
    line["lineTops"] = [100]
    assert check_page.funding_name_spacing_errors([line, {**line, "kind": "staff", "lineTops": [700]}]) == []


def test_funding_names_collect_text_tops_without_using_font_rectangle_bottoms():
    run_node("const measure = " + check_page.FUNDING_NAME_LINES_JS + ";\n" + """
const assert=require('node:assert/strict');
const names={className:'fund-missing-line inline-links',closest:()=>({dataset:{kind:'budget'}})};
const boxes=[{top:100,width:40,height:19.936},{top:118.9,width:50,height:19.936}];
for(const box of boxes) Object.defineProperty(box,'bottom',{get(){throw Error('font rectangle bottom is not a line boundary');}});
const document={querySelectorAll:()=>[names],createTreeWalker:()=>({nextNode(){return !this.done&&(this.done=true);}}),
  createRange:()=>({selectNodeContents(){},getClientRects:()=>boxes})};
const NodeFilter={SHOW_TEXT:4};
const getComputedStyle=()=>({fontSize:'14px',lineHeight:'18.9px'});
assert.deepEqual(measure(),[{key:names.className,kind:'budget',fontSize:14,lineHeight:18.9,lineTops:[100,118.9]}]);
""")


def test_funding_coverage_reads_bars_and_plain_names_but_rejects_lost_or_repeated_ids():
    html = '<div id="fund-rows">' + ''.join(
        f'<div class="fund-list" data-kind="{kind}"><button class="fund-row" data-institute="gb"></button>'
        '<div class="fund-missing-line inline-links">Not published: <span class="fund-name" data-institute="ca"><a href="state/ca.html">Canada</a></span></div>'
        '<div class="fund-other"><div class="fund-other-line inline-links">Not compared: <span class="fund-name" data-institute="jp"><a href="state/jp.html">Japan</a> (no yearly figure)</span></div></div>'
        '<details class="fund-detail" data-institute="gb"><summary>Records</summary></details>'
        '<span class="fund-name" data-institute="hidden" hidden></span></div>'
        for kind in ("budget", "staff")) + '</div>'
    soup = BeautifulSoup(html, "html.parser")
    queries = {f'#fund-rows > .fund-list[data-kind={kind}] :is({check_page.FUNDING_ENTRY_SELECTOR})':
               [{"id": n["data-institute"], "visible": not n.has_attr("hidden")} for n in soup.select(f'.fund-list[data-kind={kind}] :is({check_page.FUNDING_ENTRY_SELECTOR})')]
               for kind in ("budget", "staff")}
    script = 'const queries=' + json.dumps(queries) + ';\n' + """
const document={querySelectorAll(selector){return queries[selector].map(n=>({dataset:{institute:n.id},checkVisibility:()=>n.visible}));}};
console.log(JSON.stringify((""" + check_page.FUNDING_COVERAGE_JS + ")()));"
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    coverage = json.loads(result.stdout)
    assert coverage == {"budget": ["gb", "ca", "jp"], "staff": ["gb", "ca", "jp"]}
    data = {"jurisdictions": [{"id": iid, "status": "established"} for iid in ("gb", "ca", "jp")],
            "institutes": [{"id": iid, "jurisdiction_id": iid} for iid in ("gb", "ca", "jp")]}
    assert check_page.funding_coverage_errors(coverage, data) == []
    for ids, missing, extra in [(["gb", "jp"], "'ca': 1", None),
                                (["gb", "ca", "ca", "jp"], None, "'ca': 1"),
                                (["gb", "xx", "jp"], "'ca': 1", "'xx': 1")]:
        errors = check_page.funding_coverage_errors({**coverage, "budget": ids}, data)
        assert len(errors) == 1 and "funding budget" in errors[0]
        assert f"missing {{{missing or ''}}}" in errors[0]
        assert f"extra {{{extra or ''}}}" in errors[0]


def test_chart_scales_share_a_range_with_one_symbol_and_upper_value_unit():
    source = PAGE.read_text()
    helpers = source[source.index("  function shortAmount("):source.index("  // Citations follow the last word;")]
    helpers += source[source.index("    function fundScale("):source.index("    function fundNameOrder(")]
    run_node("const assert=require('node:assert/strict');\n" + helpers + """
for (const [kind,maximum,expected] of [
  ['budget',110000000,'€0–110m a year'], ['budget',10000000,'€0–10m a year'],
  ['budget',1200000000,'€0–1.2bn a year'], ['staff',250,'0–250 people'], ['staff',50,'0–50 people']
]) assert.equal(fundScale(kind,maximum),expected);
""")


def test_funding_headers_render_full_names_before_any_disclosure_opens():
    source = PAGE.read_text()
    names = source[source.index("  var DISPLAY_NAME ="):source.index("  // Originals by layer (Naming")]
    header = source[source.index('        var det = el("details", "more quiet fund-detail"'):source.index('        det.appendChild(el("p", "panel-institute"')]
    authored = json.loads((PAGE.parents[1] / "data/aisi.json").read_text())
    data = {
        "institutes": [{key: i[key] for key in ("id", "name", "jurisdiction_id")} for i in authored["institutes"]],
        "jurisdictions": [{key: j[key] for key in ("id", "name")} for j in authored["jurisdictions"]],
    }
    script = """
const assert=require('node:assert/strict');
function el(tag,className,text){return {tag,className,text,dataset:{},children:[],
  get textContent(){return (this.text||'')+this.children.map(n=>n.textContent).join('');},
  setAttribute(k,v){this[k]=v;},appendChild(n){this.children.push(n);}};}
const FUND_DETAIL={budget:'Budget records',staff:'Staff records'}, kind='budget';
""" + names + "\nconst data=" + json.dumps({key: data[key] for key in ("institutes", "jurisdictions")}) + ";\n"
    script += "const expected=" + json.dumps(check_page.expected_base_names(data)) + ";\n"
    script += "const J=Object.fromEntries(data.jurisdictions.map(j=>[j.id,j])); nameInstitutes(" + json.dumps(institute_names(data)) + ");\n"
    script += "for (const i of data.institutes) { const j=J[i.jurisdiction_id];\n" + header + """
assert.equal(identity.textContent,j.name+', '+expected[i.id]); assert.equal(identity.title,identity.textContent);
assert.equal(det['aria-labelledby'],identity.id);
assert.ok(summary.children.includes(identity)); assert.ok(det.children.includes(summary));
}
"""
    run_node(script)


def test_annual_summary_renders_source_identity_and_amount_and_rate_citations():
    source = PAGE.read_text()
    helpers = source[source.index("  function fieldCitations("):source.index("  // Citations follow the last word;")]
    start = source.index('    var body = el("div", "fund-detail-body");')
    summary = source[start:source.index('    var staffMarked = kind === "staff" && compared ? comparedStaff(i) : null', start)]
    run_node("""
const assert=require('node:assert/strict');
function el(tag,className,text){return {tag,className:className||'',text:text||'',dataset:{},children:[],
  appendChild(n){this.children.push(n);return n;},get lastElementChild(){return this.children.at(-1);}};}
const document={createTextNode:text=>el('text','',text)};
const confTerms=parts=>parts, separated=parts=>el('span','',parts.join(' '));
const citeTarget=box=>box.lastElementChild, fundingCites=ids=>el('span','cites',ids.join(',')), COMPARED_LABEL='In the chart:', comparedLabel=()=>el('span','compared-label',COMPARED_LABEL+' '), kind='budget';
const fu={id:'multi-year',amount:120000000,currency:'USD',
  citations:{amount:['amount-source'],currency:['amount-source']},
  display:{value:'~EUR 27m (USD 30m)',qualifiers:['a year','average over period'],budget_citations:['amount-source','rate-source']}};
""" + helpers + """
useRates([{currency:'USD',citations:{eur_per_unit:['rate-source']}}]);
""" + summary + """
// The compared figure is a mark placed inside its record (owner, 9 Dec 2026), not a block of the body.
const saved=budgetSummary;
assert.equal(body.children.length,0);
assert.equal(saved.className,'fund-budget-summary fund-compared');
assert.deepEqual(saved.dataset,{sourceFundingId:'multi-year'});
assert.equal(budgetFigure.children[0].text,'In the chart: ');
assert.equal(budgetFigure.children[1].text,'~€27m (US$30m)');
assert.equal(units.children.at(-1).text,'amount-source,rate-source');
""")


@pytest.mark.parametrize("period,basis,expected", [
    ("FY2026 enacted", "annual", "FY2026 enacted"),
    ("2026 total", "annual", "2026 total"),
    ("2026-27 to 2029-30", "period_mean", "2026-27 to 2029-30"),
    ("2024-25 to 2028-29", "period_mean", "2024-25 to 2028-29"),
    ("2025/26 Supplementary Estimate", "annual", "2025/26 Supplementary Estimate"),
    ("2025-26 to 2028-29", "allocation_current_year", "2026-27 allocation"),
    ("2025/26 to 2028/29", "allocation_current_year", "2026/27 allocation"),
    ("a year", "annual", "1 Jul 2026 to 30 Jun 2027"),
    ("", "annual", "1 Jul 2026 to 30 Jun 2027"),
])
def test_chart_period_uses_the_cards_and_records_formatter(period, basis, expected):
    source = PAGE.read_text()
    helper = source[source.index("  function annualPeriod("):source.index("  function withPeriod(")]
    helper += source[source.index("    function fundPeriod("):source.index("    function fundExplanation(")]
    record = {"period": period, "annual_basis_code": basis, "commitment": "adopted", "currency": "EUR", "annual_amount": 100,
              "annual_period": {"start": "2026-07-01", "end": "2027-06-30"}}
    record["display"] = {"qualifiers": funding_label(record, annual=True)[1]}
    run_node("const assert = require('node:assert/strict');\nconst fmtDate=d=>({'2026-07-01':'1 Jul 2026','2027-06-30':'30 Jun 2027'}[d]);\n" + helper
             + f"\nassert.equal(fundPeriod({json.dumps(record)}), {json.dumps(expected)});")


@pytest.mark.parametrize("commitment", ["adopted", "announced"])
@pytest.mark.parametrize("bound,value,figure,words", [
    (None, "~EUR 110m (~GBP 90m)", "~EUR 110m", ""),  # a period mean is our estimate in both currencies
    ("about", "about EUR 110m (GBP 90m)", "about EUR 110m", ", about"),
    ("at_least", "at least EUR 110m (GBP 90m)", "EUR 110m+", ", at least"),
    ("at_most", "up to EUR 110m (GBP 90m)", "up to EUR 110m", ", up to"),
    ("nearly", "nearly EUR 110m (GBP 90m)", "nearly EUR 110m", ", nearly"),
    ("more_than", "more than EUR 110m (GBP 90m)", "more than EUR 110m", ", more than"),
    ("less_than", "less than EUR 110m (GBP 90m)", "less than EUR 110m", ", less than"),
])
def test_budget_figure_keeps_bounds_and_full_period_in_accessible_tooltip(commitment, bound, value, figure, words):
    source = PAGE.read_text()
    helper = source[source.index("  function annualPeriod("):source.index("  function withPeriod(")]
    helper += source[source.index("  function term("):source.index("\n", source.index("  function term("))] + "\n"
    helper += source[source.index("    function fundPeriod("):source.index("    var fundItems =")]
    helper += "\n" + source[source.index("  var COMMITMENT_WORDS ="):].split("\n", 1)[0]
    record = {"period": "2026-27 to 2029-30", "annual_basis_code": "period_mean",
              "amount_qualifier": bound, "commitment": commitment,
              "display": {"value": value, "qualifiers": ["a year", "average over period", "2026-27 to 2029-30", commitment]}}
    run_node("""
const assert=require('node:assert/strict');
function el(tag,cls,text){return {tag,cls,text,attrs:{},setAttribute(k,v){this.attrs[k]=v;}};}
""" + helper + f"""
const figure=fundFigure({json.dumps(record)},'budget');
assert.equal(figure.text,{json.dumps(check_page.page_currency(figure))});
assert.equal(figure.tabIndex,0);
assert.equal(figure.attrs['aria-description'],{json.dumps("A year, average over 2026-27 to 2029-30" + words + ", " + commitment + ".")});
""")


@pytest.mark.parametrize("bound,value,words", [
    ("about", "about 240", ", about"), ("at_least", "140+", ", at least"),
    ("at_most", "up to 50", ", up to"), (None, "34", ""),
])
def test_staff_figure_explanation_keeps_date_and_bound(bound, value, words):
    source = PAGE.read_text()
    helper = source[source.index("    function staffBound("):source.index("    function measureBar(")]
    helper += source[source.index("    function fundExplanation("):source.index("    var fundItems =")]
    record = {"as_of": "2026-10-12", "total_qualifier": bound, "display": {"total": value}}
    run_node("""
const assert=require('node:assert/strict');
const fmtDate=date=>{assert.equal(date,'2026-10-12');return '12 Oct 2026';};
const term=(value,description)=>({value,description});
""" + helper + f"""
const figure=fundFigure({json.dumps(record)},'staff');
assert.equal(figure.value,{json.dumps(value)});
assert.equal(figure.description,{json.dumps("Staff (12 Oct 2026)" + words + ".")});
""")
