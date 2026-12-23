"""Activity-line rendering and content checks, without a browser or a site build."""

import copy
from collections import Counter
import json
from pathlib import Path
import subprocess

import pytest
from bs4 import BeautifulSoup

from content.test_activity_line import FAMILY, RULE_CASES, activity_expectation, check_activity_lines
from scripts import check_page, published

ROOT = Path(__file__).resolve().parents[1]
SHORTS = dict(zip(
    ("model_testing", "evaluation_methods", "research", "standards_guidance", "regulatory_enforcement",
     "regulatory_support", "risk_monitoring", "foresight", "policy_advice", "incident_response",
     "international_cooperation", "convening", "capacity_building", "talent", "adoption",
     "public_access_continuity", "certification", "sandbox"),
    ("model testing", "evaluation methods", "research", "standards", "enforcement", "regulator support",
     "risk monitoring", "foresight", "policy advice", "incident response", "international cooperation",
     "convening", "capacity building", "talent", "adoption", "public-sector access", "certification", "sandboxes"),
    strict=True,
))

# Records the record's DOM construction.
DOM = r"""
function el(tag, cls, text) {
  return {tag, className:cls||'', dataset:{}, attrs:{}, children:text == null ? [] : [{text}],
    setAttribute(k,v){this.attrs[k]=v;},
    appendChild(n){if(n.parent)n.parent.children.splice(n.parent.children.indexOf(n),1);this.children.push(n);n.parent=this;return n;},
    querySelector(selector){const want=/^\[data-authority="(.+)"\]$/.exec(selector)[1]; // the one selector the renderer uses here
      for(const n of this.children){if(!n.tag)continue;if(n.dataset.authority===want)return n;const found=n.querySelector(selector);if(found)return found;}return null;},
    get parentNode(){return this.parent;},
    get firstChild(){return this.children[0];},
    get childNodes(){return this.children;},
    get firstElementChild(){return this.children.find(n=>n.tag);},
    remove(){this.parent.children.splice(this.parent.children.indexOf(this),1);},
    get classList(){return {add: c => {this.className += ' '+c;}};}};
}
const document={createTextNode:text=>({text})};
function esc(x){return String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');}
function html(n){if('text' in n)return esc(n.text);return '<'+n.tag+
  (n.className?' class="'+esc(n.className)+'"':'')+(n.id?' id="'+esc(n.id)+'"':'')+
  Object.entries(n.attrs).map(([k,v])=>' '+k+'="'+esc(v)+'"').join('')+
  Object.entries(n.dataset).map(([k,v])=>' data-'+k.replace(/[A-Z]/g,c=>'-'+c.toLowerCase())+'="'+esc(v)+'"').join('')+
  '>'+n.children.map(html).join('')+'</'+n.tag+'>';}
function cite(ids){const n=el('span','cites');[...new Set(ids)].forEach((id,i)=>{
  const a=el('a','cn',String(i+1));a.dataset.sourceId=id;n.appendChild(a);});return n;}
function bodyClaims(j,id){return (j.claims||[]).filter(c=>c.kind==='function'&&c.body_id===id&&!c.lead);}
function coverageEntries(){return [];}
function claimBlock(c){const n=el('span','claim det',c.text||'Role sentence.');n.dataset.claimId=c.id;n.appendChild(cite(c.source_ids));return n;}
function rereadLine(){return null;}
function fmtDate(s){return s;}
function separated(parts){const n=el('span');parts.forEach(p=>n.appendChild(typeof p==='string'?{text:p}:p));return n;}
function statusSince(j){return j.status+' '+j.status_since;}
function statusConfidence(){return 'Medium confidence';}
function intervalQualifier(t){return {text:t};}
function statusAct(j){return (j.display||{}).advisory?'On an advisory recommendation':null;}
function fieldCitations(j, fields){return fields[0]==='text'?(j.citations||{}).text||[]:j.status_sources||[];}
function statusSources(j){return j.status_sources||[];}
const GLOSSARY={}; // no abbreviation explained yet
function term(label){return el('abbr','g',label);}
const STATE_PAGES=true; // a state's page
function noted(){} // the status note under the Status row has its own checks
const LABEL={established:'Established',planned:'Planned',proposed:'Proposed',exploring:'Exploring',none_identified:'None identified'};
"""


def render_records(data):
    source = (ROOT / "site/index.html").read_text()
    from page_helpers import currency_helpers

    words = currency_helpers(source) + source[source.index("  var ACTIVITY_WORDS ="):source.index("  // Status definitions, short:")]
    helpers = source[source.index("  function qualified("):source.index("  // A None identified state's finding")]
    helpers += source[source.index("  function originalNote("):source.index("  // Institute name, linked to its official website")]
    join = next(line for line in source.splitlines() if line.startswith("  function andJoin("))
    join += "\n" + next(line for line in source.splitlines() if line.startswith("  function closestBodyInSummary("))
    join += "\n" + next(line for line in source.splitlines() if line.startswith("  function reasonForSummary("))
    helpers += source[source.index("  function bodyLink("):source.index("  function partnerEntry(")]
    bodies = source[source.index("  var ROLE_ORDER ="):source.index("  // Research notes in one muted block.")]
    qualifiers = source.index("  function statusQualifiers(")
    helpers += source[qualifiers:source.index("\n  }\n", qualifiers) + 5]
    start = source.index("      var gap = j.status_since ? inst.display.intervals.status_since", source.index("  function instituteCard("))
    status = source[start:source.index("\n      };", start)]  # the Status step's two statements
    reasons = source.index("  var CLOSEST_REASON =")
    words += source[reasons:source.index("  // One evidence renderer", reasons)]
    script = DOM + words + helpers + join + bodies + "\nconst data=" + json.dumps(data) + ";\n" + """
const m=data.dataset,I=Object.fromEntries(data.institutes.map(i=>[i.id,i]));
const records=data.jurisdictions.map(j=>{
 const inst=I[j.institute_id],card=el('article','card'+(inst?'':' mini'));card.id='c-'+j.id.toLowerCase();card.dataset.j=j.id;
 if(inst){
  function row(label,value,ids){const r=el('div','row'),v=el('div','v');r.dataset.row=label;
   v.appendChild(typeof value==='string'?{text:value}:value);
   if(ids&&ids.length)v.appendChild(cite(ids));r.appendChild(v);card.appendChild(r);return v;}
""" + status + """
 }else{nonIdentifiedBodies(j,cite,m).forEach(g=>card.appendChild(g));}
 return html(card);
});console.log(records.join(''));
"""
    result = subprocess.run(["node", "-"], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


def fixture(case, count=1, status=None):
    j = {"id": "XX", "status": status or "none_identified", "claims": [], "europe_scope": True}
    data = {"dataset": {"vocabularies": {"function": {c: {"short": s} for c, s in SHORTS.items()}}}, "jurisdictions": [j], "institutes": []}
    claims = [{"id": f"claim-{code}", "kind": "function", "code": code, "basis": "activity", "source_ids": [code, "shared"], "body_id": "body"}
              for code in list(SHORTS)[:count]]
    for c in claims:
        c["citations"] = {"text": c["source_ids"]}
    rows = [{"code": c["code"], "claim_ids": [c["id"]]} for c in claims]
    if case.startswith("closest"):
        j["claims"] = claims
        j["closest_body"] = {"body_id": "body", "name": "Body", "stage": "planned", "display": {"source_links": ["name-source"]}}
        if case == "closest with activity":
            j["closest_body"]["active_in"] = rows
        else:
            claims[0]["basis"] = "mandate"
    elif case == "institute":
        j.update(institute_id="institute", status=status or "established",
                 status_since="2026-01-01", status_confidence="medium", status_sources=["status-source"])
        inst = {"id": "institute", "claims": claims, "functions": [{**r, "value": "activity"} for r in rows],
                "display": {"operating": {"items": []}, "intervals": {"status_since": "Announced 1 Jan 2025, 365 days earlier"}}}
        data["institutes"] = [inst]
    else:
        j.pop("claims")
    return data


@pytest.mark.parametrize("case", RULE_CASES)
def test_each_rule_case_renders_and_is_checked(case):
    data = fixture(case)
    html = render_records(data)
    assert activity_expectation(data["jurisdictions"][0], next(iter(data["institutes"]), None), data["dataset"]["vocabularies"]["function"])[0] == case
    assert FAMILY["activity line"](html, data, case) == []
    assert check_page.check_citation_ends(BeautifulSoup(html, "html.parser")) == []
    if case != "closest with activity":
        assert "activity-line" not in html


@pytest.mark.parametrize("count, work", [(1, "model testing"), (2, "model testing; evaluation methods"),
    (3, "model testing; evaluation methods; research"), (4, "model testing; evaluation methods; research and 1 more"),
    (5, "model testing; evaluation methods; research and 2 more")])
def test_lists_use_vocabulary_order_and_cite_all_activity_claims(count, work):
    data = fixture("closest with activity", count)
    data["jurisdictions"][0]["closest_body"]["active_in"].reverse()
    html = render_records(data)
    assert "Active in " + work + "." in html
    assert check_activity_lines(html, data) == []
    line = BeautifulSoup(html, "html.parser").select_one(".activity-line")
    assert len(line.select('[data-source-id="shared"]')) == 1
    assert len(line.select(".cn")) == count + 1


@pytest.mark.parametrize("status", ["established", "planned", "proposed", "exploring", "none_identified"])
def test_institutes_have_no_line_and_reject_an_added_line(status):
    # Includes established without published work and planned with activity.
    data = fixture("institute", status=status)
    html = render_records(data)
    soup = BeautifulSoup(html, "html.parser")
    assert soup.select(".activity-line") == []
    assert check_activity_lines(html, data) == []
    line = soup.new_tag("span", attrs={"class": "small qualifiers activity-line"})
    line.string = "Not yet established. Active in model testing."
    soup.select_one('.row[data-row="Status"] .v').append(line)
    assert check_activity_lines(str(soup), data) == ["XX: expected 0 activity lines, found 1"]


def test_legacy_closest_body_ignores_activity():
    data = fixture("closest with activity")
    data["jurisdictions"][0].pop("claims")
    assert "activity-line" not in render_records(data)


@pytest.mark.parametrize("before, after", [
    ("Not designated.", "Established."), ("activity-line", "lost-line"),
    ('data-source-id="shared"', 'data-source-id="wrong"'), ("small qualifiers", "qualifiers"),
    ("body-group closest", "body-group other"),
])
def test_content_check_rejects_wrong_words_missing_line_citations_and_placement(before, after):
    data = fixture("closest with activity")
    assert check_activity_lines(render_records(data).replace(before, after), data)


def test_content_check_rejects_extra_lines_and_wrong_body_or_stage_order():
    data = fixture("closest with activity")
    html = render_records(data)
    assert check_activity_lines(html.replace('data-body-id="body"', 'data-body-id="other"'), data)
    assert check_activity_lines(html.replace("It is planned;", "It is proposed;"), data)
    soup = BeautifulSoup(html, "html.parser")
    line = soup.select_one(".activity-line")
    line.insert_after(copy.copy(line))
    assert check_activity_lines(str(soup), data)
    # Positive HTML must fail when the same body's claim is mandate-only, expired or about another body.
    for change in ({"basis": "mandate"}, {"expired": True}, {"body_id": "other"}):
        changed = copy.deepcopy(data)
        changed["jurisdictions"][0]["claims"][0].update(change)
        assert check_activity_lines(html, changed)


def test_todays_data_and_all_rendered_records_follow_the_rule():
    authored = json.loads((ROOT / "data/aisi.json").read_text())
    by_hand = {j["id"] for j in authored["jurisdictions"] if "summary" in j}  # a summary written by hand has no generated line
    data = published.publish(authored)
    # Every record's line against the rule on the current data; which records have a line changes with the data,
    # so it is not pinned here (the content step checks the built page the same way).
    html = render_records(data)
    assert check_activity_lines(html, data, by_hand=by_hand) == []
    assert check_page.check_citation_ends(BeautifulSoup(html, "html.parser")) == []


def test_closest_stage_order_is_accepted_by_the_state_pages_check():
    data = fixture("closest with activity")
    record, = data["jurisdictions"]
    record["claims"][0]["text"] = "It tests models."
    soup = BeautifulSoup(render_records(data), "html.parser")

    def faults():
        return check_page.body_item_faults(soup.select_one(".body-group.closest li"), record["closest_body"], record, None, "closest", False, Counter())
    assert faults() == []
    # The stage cannot drift back below the role while an activity line is shown.
    stage = soup.select_one(".det")
    stage.parent.append(stage.extract())
    assert any("reads ['It tests models.', 'It is planned; we found nothing showing that it has been set up.']" in e for e in faults())
