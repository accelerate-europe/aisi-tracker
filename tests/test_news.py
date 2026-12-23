"""News acceptance: fixed next-data expectations and small independent rule examples."""

import copy
import csv
import json
import re
from pathlib import Path
import subprocess

import pytest
from bs4 import BeautifulSoup
from jsonschema import Draft202012Validator

from scripts import agent_files, build, check_page, display, method_checks, reader_text, shared_claims
from scripts.references import authored_schema
from scripts.published import publish


ROOT = Path(__file__).resolve().parents[1]
STATUS_KINDS = ("commitment", "proposed", "designated", "launched", "first_output", "exploration_started", "withdrawn", "closed")


def union(*groups):
    return list(dict.fromkeys(s for group in groups for s in group))


def collect(data, *, limit=10):
    return display.recent_developments(data["jurisdictions"], union, data["institutes"], data["dataset"].get("shared_claims", []), limit=limit)


@pytest.fixture(scope="module")
def next_data():
    return publish(json.loads((ROOT / "data/aisi.json").read_text()), rereads={})


def sample():
    return {"dataset": {"as_of": "2026-11-17"}, "sources": [], "changelog": [],
            "jurisdictions": [{"id": "GB", "name": "United Kingdom", "timeline": []}],
            "institutes": [{"id": "gb-test", "jurisdiction_id": "GB", "name": "Full institute name", "short_name": "UK Test", "funding": [], "agreements": []}]}


def event(identity="status", day="2026-10-01", kind="designated", **extra):
    return {"id": identity, "date": day, "event": kind, "short": "Institute designated.", "description": "Institute designated. More detail.", "source_ids": [], **extra}


def budget(identity="budget", **extra):
    return {"id": identity, "decision_date": "2026-10-01", "amount": 120_000_000, "currency": "GBP", "commitment": "announced", "coverage": "component", "kind": "multi_year", "description": "A budget.", "source_ids": [], **extra}


def agreement(identity="agreement", **extra):
    return {"id": identity, "date": "2026-10-01", "state": "signed", "participation": "institute_party", "counterparty": "Developer", "source_ids": [], **extra}


def test_news_status_milestones_unchanged():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(kind, f"2026-10-{n:02d}", kind) for n, kind in enumerate(STATUS_KINDS, 1)]
    assert {g["events"][0] for g in collect(data)} == set(STATUS_KINDS)
    assert {r["news_kind"] for r in build.event_rows(data)} == {"status"}


def test_news_rename_and_mandate_change():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event("rename", kind="named", short="New institute name adopted."), event("mandate", "2026-10-02", "mandate_changed", short="Institute mandate extended.")]
    assert [g["texts"] for g in collect(data)] == [["Institute mandate extended."], ["New institute name adopted."]]
    assert {r["news_kind"] for r in build.event_rows(data)} == {"mandate_or_name"}
    data["jurisdictions"][0]["timeline"][0]["short"] = ""
    assert collect(data)[1]["texts"] == ["Institute designated."]


@pytest.mark.parametrize("commitment", ["announced", "adopted", "proposed", "not_applicable"])
@pytest.mark.parametrize("coverage", ["whole_institute", "component", "not_institute_specific"])
@pytest.mark.parametrize("day", ["2026-10-01", None])
def test_news_budget_rule(commitment, coverage, day):
    data = sample()
    data["institutes"][0]["funding"] = [budget(commitment=commitment, coverage=coverage, decision_date=day)]
    groups = collect(data)
    selected = day and commitment in {"announced", "adopted"} and coverage in {"whole_institute", "component"}
    assert len(groups) == (1 if selected else 0)
    if selected:
        assert groups[0]["texts"] == [f"Budget {commitment}: GBP 120m."]
        assert groups[0]["events"] == []
    # Missing date and a null date both exclude the budget.
    del data["institutes"][0]["funding"][0]["decision_date"]
    assert collect(data) == []


def test_news_budget_keeps_card_amount_qualifiers_and_native_currency():
    data = sample()
    data["institutes"][0]["funding"] = [budget(amount_qualifier="at_least")]
    assert collect(data)[0]["texts"] == ["Budget announced: at least GBP 120m."]
    data["institutes"][0]["funding"][0].update(amount=125_000_000, amount_qualifier="about")
    assert collect(data)[0]["texts"] == ["Budget announced: about GBP 125m."]  # the stated amount at three figures


@pytest.mark.parametrize("state", ["signed", "announced", "pledged"])
def test_news_agreement_rule(state):
    data = sample()
    data["institutes"][0]["agreements"] = [agreement(state=state, participation="recipient" if state == "pledged" else "institute_party")]
    expected = "Pledge announced by Developer." if state == "pledged" else f"Agreement {state} with Developer."
    assert collect(data)[0]["texts"] == [expected]
    data["institutes"][0]["agreements"][0].pop("date")
    assert collect(data) == []


@pytest.mark.parametrize("state", ["signed", "announced"])
def test_news_named_implementer_single_and_pair(state):
    data = paired_sample()
    for institute in data["institutes"]:
        institute["agreements"][0]["state"] = state
    verb = {"signed": "agree on", "announced": "announce"}[state]
    expected = f"The two governments {verb} cooperation that includes their institutes."
    assert [g["texts"] for g in collect(data)] == [[expected]] * 2
    # Institute array order does not change registered party order or row order.
    data["institutes"].reverse()
    assert [g["texts"] for g in collect(data)] == [[expected]] * 2
    data["dataset"]["shared_claims"] = []
    assert [g["texts"] for g in collect(data)] == [
        [f"The government and British counterparty {verb} cooperation that includes the institute."],
        [f"The government and Canadian counterparty {verb} cooperation that includes the institute."]]
    for institute in data["institutes"]:
        institute["agreements"][0].pop("date")
    assert collect(data) == []


def test_news_grouping_and_ids():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event("z-status")]
    before = collect(data)[0]
    data["institutes"][0]["funding"] = [budget("a-budget")]
    data["institutes"][0]["agreements"] = [agreement("b-agreement")]
    group, = collect(data)
    assert group["order"] == "z-status"
    assert agent_files.feed_news_id(group) == agent_files.feed_news_id(before)
    assert group["events"] == ["z-status"]
    assert group["texts"] == ["Institute designated.", "Budget announced: GBP 120m.", "Agreement signed with Developer."]
    assert group["items"] == ["timeline:GB:z-status", "funding:gb-test:a-budget", "agreements:gb-test:b-agreement"]
    for day in ("2026-10", "2026"):
        data["jurisdictions"][0]["timeline"][0]["date"] = day
        data["institutes"][0]["funding"][0]["decision_date"] = day
        data["institutes"][0]["agreements"][0]["date"] = day
        groups = collect(data)
        # Scoping feed identities must not change the bare-record tie-break.
        assert [g["order"] for g in groups] == ["funding:gb-test:a-budget", "agreements:gb-test:b-agreement", "z-status"]
        assert [agent_files.feed_news_id(g).split("/")[-1] for g in groups] == ["funding:gb-test:a-budget", "agreements:gb-test:b-agreement", "z-status"]
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(str(n), f"2026-10-{n:02d}") for n in range(1, 13)]
    data["jurisdictions"].append({"id": "CA", "name": "Canada", "timeline": [event("canada", "2026-10-12")]})
    groups = collect(data)
    assert len(groups) == 10
    assert [(g["jurisdiction"], g["date"]) for g in groups[:2]] == [("CA", "2026-10-12"), ("GB", "2026-10-12")]
    assert groups[-1]["date"] == "2026-10-04"
    data["jurisdictions"].reverse()
    for jurisdiction in data["jurisdictions"]:
        jurisdiction["timeline"].reverse()
    assert collect(data) == groups


@pytest.mark.parametrize("day", ["2026-10", "2026"])
def test_partial_date_feed_ids_distinguish_origins_and_owners(day):
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event("shared", day)]
    timeline_id = agent_files.feed_news_id(collect(data)[0])
    assert timeline_id == f"tag:aisi.accelerate-europe.org,2026:news/GB/{day}/shared"
    data["institutes"].append({"id": "gb-other", "jurisdiction_id": "GB", "name": "Other institute", "short_name": "UK Other"})
    for institute in data["institutes"]:
        institute["funding"] = [budget("shared", decision_date=day, display={"native_value": "GBP 120m"})]
        institute["agreements"] = [agreement("shared", date=day)]
    with_news(data)
    groups = data["dataset"]["display"]["developments"]
    assert [g["items"] for g in groups] == [
        ["agreements:gb-other:shared"], ["agreements:gb-test:shared"],
        ["funding:gb-other:shared"], ["funding:gb-test:shared"], ["timeline:GB:shared"],
    ]
    expected_ids = {
        f"tag:aisi.accelerate-europe.org,2026:news/GB/{day}/{identity}"
        for identity in ("agreements:gb-other:shared", "agreements:gb-test:shared", "funding:gb-other:shared", "funding:gb-test:shared", "shared")
    }
    ids = [e["id"] for e in agent_files.feed_entries(data) if e["kind"] == "news"]
    assert len(ids) == len(set(ids)) == 5
    assert set(ids) == expected_ids
    timeline, = (g for g in groups if g["events"])
    assert timeline["order"] == "shared"
    assert agent_files.feed_news_id(timeline) == timeline_id
    assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []
    data["institutes"].reverse()
    assert collect(data) == groups


def events_csv(data, tmp_path):
    """Exercise the export rows and declared columns without invoking a site build."""
    path = tmp_path / "data" / "events.csv"
    path.parent.mkdir(exist_ok=True)
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=build.EMPTY_COLUMNS["events"])
        writer.writeheader()
        writer.writerows(build.event_rows(data))
    with path.open(newline="") as stream:
        reader = csv.DictReader(stream)
        return reader.fieldnames, list(reader)


NEWS_COLUMNS = ["date", "jurisdiction", "institute", "news_kind", "headline", "source_urls", "id"]


def test_news_table_matches_published_items_and_feed(next_data):
    tables = build.tables(next_data)
    rows = tables["news"]
    groups = next_data["dataset"]["display"]["developments"]
    events = {row["id"]: row for row in tables["events"]}
    feed = [entry for entry in agent_files.feed_entries(next_data) if entry["kind"] == "news"]
    by_feed_id = {entry["id"]: entry for entry in feed}
    sources = {source["id"]: source["url"] for source in next_data["sources"]}
    schema = json.loads((ROOT / "schema/aisi.schema.json").read_text())["$defs"]["news_export"]
    validator = Draft202012Validator(schema)

    assert rows and [row["id"] for row in rows] == [identity for group in groups for identity in group["items"]]
    assert {agent_files.feed_news_id(group) for group in groups} == set(by_feed_id)
    offset = 0
    for group in groups:
        group_rows = rows[offset:offset + len(group["items"])]
        offset += len(group_rows)
        entry = by_feed_id[agent_files.feed_news_id(group)]
        assert " ".join(row["headline"] for row in group_rows) == entry["summary"]
        assert [row["source_urls"] for row in group_rows] == [
            "; ".join(sources[sid] for sid in ids) for ids in group["line_source_ids"]
        ]
    # The feed reverses same-date state ties; the CSV keeps the published collector order.
    assert [agent_files.feed_day(group["date"]) for group in groups] == [entry["updated"] for entry in feed]
    for row in rows:
        assert list(row) == NEWS_COLUMNS
        validator.validate(row)
        event = events[row["id"]]
        assert all(row[field] == event[field] for field in ("date", "jurisdiction", "institute", "news_kind"))


@pytest.mark.parametrize("authored", [False, True])
def test_news_table_pair_has_one_row_per_state(authored):
    data = paired_sample()
    for institute in data["institutes"]:
        if institute["id"] == "ca-test":
            institute["name"] = "Canadian institute"
        if authored:
            institute["agreements"][0]["news"] = "The governments agree to cooperate."
    with_news(data)
    rows = build.news_rows(data, build.event_rows(data))
    expected = "The governments agree to cooperate." if authored else "The two governments agree on cooperation that includes their institutes."
    assert [(row["jurisdiction"], row["institute"], row["id"], row["headline"]) for row in rows] == [
        ("Canada", "Canadian institute", "agreements:ca-test:mirror", expected),
        ("United Kingdom", "Full institute name", "agreements:gb-test:agreement", expected),
    ]


def test_news_table_same_day_items_keep_their_lines_and_sources():
    data = sample()
    data["sources"] = [{"id": sid, "url": f"https://example.org/{sid}"} for sid in ("a", "b", "c")]
    data["jurisdictions"][0].update(institute_id="gb-test", timeline=[
        event("z-status", news="The government designates the institute.", source_ids=["a"], citations={"news": ["a"]}),
    ])
    data["institutes"][0]["funding"] = [budget("a-budget", source_ids=["c", "b"], citations={"amount": ["c", "b"]})]
    with_news(data)
    assert len(data["dataset"]["display"]["developments"]) == 1
    rows = build.news_rows(data, build.event_rows(data))
    assert [(row["id"], row["headline"], row["source_urls"]) for row in rows] == [
        ("timeline:GB:z-status", "The government designates the institute.", "https://example.org/a"),
        ("funding:gb-test:a-budget", "Budget announced: GBP 120m.", "https://example.org/c; https://example.org/b"),
    ]
    assert [row["institute"] for row in rows] == ["Full institute name"] * 2


@pytest.mark.parametrize("day", ["2026", "2026-10", "2026-10-01"])
def test_news_table_keeps_date_precision_and_empty_institute(day):
    data = sample()
    data["institutes"] = []
    data["jurisdictions"][0]["timeline"] = [event(day=day)]
    with_news(data)
    row, = build.news_rows(data, build.event_rows(data))
    assert row == dict(zip(NEWS_COLUMNS, [day, "United Kingdom", "", "status", "Institute designated.", "", "timeline:GB:status"], strict=True))


def test_news_items_field(next_data, tmp_path):
    _, rows = events_csv(next_data, tmp_path)
    by_id = {r["id"]: r for r in rows}
    for group in collect(next_data, limit=None):
        assert len(group["items"]) == len(group["texts"])
        assert len(group["pairs"]) == len(group["texts"])
        assert len(group["line_source_ids"]) == len(group["texts"])
        assert union(*group["line_source_ids"]) == group["source_ids"] == group["citations"]["display"]
        assert all(identity in by_id for identity in group["items"])
        assert group["events"] == [by_id[identity]["origin_id"].split(":", 1)[1] for identity in group["items"] if by_id[identity]["origin_kind"] == "timeline"]
        assert all(by_id[identity]["jurisdiction_id"] == group["jurisdiction"] and by_id[identity]["date"] == group["date"] for identity in group["items"])
    schema = json.loads((ROOT / "schema/aisi.schema.json").read_text())
    validator = Draft202012Validator(schema)
    validator.validate(next_data)
    legacy = copy.deepcopy(next_data)
    for group in legacy["dataset"]["display"]["developments"]:
        del group["items"]
        del group["pairs"]
        del group["line_source_ids"]
    validator.validate(legacy)  # additive, optional fields


def test_events_news_kind_column(next_data, tmp_path):
    columns, rows = events_csv(next_data, tmp_path)
    assert "news_kind" in columns
    expected = {}
    selected_items = display.news_selection(next_data)
    for row in rows:
        record = next_data
        for component in row["source_pointer"].strip("/").split("/"):
            record = record[int(component)] if isinstance(record, list) else record[component]
        kind = ""
        if row["origin_kind"] == "timeline":
            kind = "status" if record["event"] in STATUS_KINDS else "mandate_or_name" if record["event"] in {"named", "mandate_changed"} else "parliament_step" if record["event"] == "parliament_step" else ""
        elif row["origin_kind"] == "agreements":
            kind = "agreement"
        elif row["origin_kind"] == "funding" and record["commitment"] in {"announced", "adopted"} and record["coverage"] in {"whole_institute", "component"}:
            kind = "budget" if row["id"] in selected_items else ""  # a budget folded into its act's status line
        expected[row["id"]] = kind
        assert row["news_kind"] == kind
    selected = {identity for identity, kind in expected.items() if kind}
    assert {identity for g in collect(next_data, limit=None) for identity in g["items"]} == selected
    schema = json.loads((ROOT / "schema/aisi.schema.json").read_text())
    fields = build.table_schema(rows, build.table_descriptions(schema, "events"))["fields"]
    field = next(field for field in fields if field["name"] == "news_kind")
    assert field["type"] == "string" and "newest ten" in field["description"]


def test_a_parliament_step_is_news_and_leaves_the_status_alone():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event("step", "2026-12-10", "parliament_step", short="House adopts a budget amendment funding an institute.")]
    group, = collect(data)
    assert group["texts"] == ["House adopts a budget amendment funding an institute."]
    assert group["line_kinds"] == ["parliament_step"]  # the page ends this line with "status unchanged"
    assert {r["news_kind"] for r in build.event_rows(data)} == {"parliament_step"}


def test_news_exclusions():
    data = sample()
    data["institutes"][0].update(people=[{"id": "head", "name": "New head", "role": "Director", "since": "2026-10-01", "source_ids": []}], outputs=[{"lineage": "report", "date": "2026-10-02", "title": "New report", "source_ids": []}])
    data["dataset"]["network_milestones"] = [{"id": "network", "date": "2026-10-03", "type": "founding", "description": "Network founded.", "source_ids": []}]
    data["jurisdictions"][0]["memberships"] = [{"body": "Network", "since": "2026-10-04", "source_ids": []}]
    assert collect(data) == []
    assert all(row["news_kind"] == "" for row in build.event_rows(data))
    data["jurisdictions"][0]["timeline"] = [event("first", "2026-10-02", "first_output", short="First known work of UK Test.",
                                                       description='First known work of UK Test: "New report".')]
    assert collect(data)[0]["events"] == ["first"]
    assert collect(data)[0]["texts"] == ['First known work of UK Test: "New report".']  # the description, never the short


def news_html(data, *, latest=None, citation_order=None):
    """Execute the actual News rendering and helpers, with a small DOM and no browser."""
    from page_helpers import currency_helpers

    orders = check_page.source_orders(data)
    payload = {"groups": data["dataset"]["display"]["developments"], "orders": orders, "latest": latest, "citation_order": citation_order,
               "jurisdictions": [{"id": j["id"], "name": j["name"]} for j in data["jurisdictions"]],
               "sources": [{k: s[k] for k in ("id", "url", "title", "title_en", "publisher") if k in s} for s in data.get("sources", [])]}
    source = (ROOT / "site/index.html").read_text()
    helpers = source[source.index("  var MON ="):source.index("  function saveText(")]
    helpers += source[source.index("  function sepGap("):source.index("  // A state record's sources, numbered")]
    helpers += source[source.index("  function fieldCitations("):source.index("  // The Status row value")]
    helpers += source[source.index("  function citations("):source.index("  // None-identified entries")]
    helpers += next(line for line in source.splitlines() if line.startswith("  function andJoin("))
    helpers += source[source.index("  function developmentItem("):source.index("  function instituteFields(")]
    helpers += currency_helpers(source)
    rendering = source[source.index("    var newsPairs ="):source.index('    updateFold("development-list", "developments-more")')]
    if latest is not None:
        rendering = 'list.appendChild(developmentItem(payload.latest, citations(S, payload.citation_order || SOURCE_ORDERS[payload.latest.jurisdiction]), null, null, true));'
    script = r'''
function el(tag, cls, text) {
  return {tag, tagName:tag.toUpperCase(), className:cls||'', dataset:{}, attrs:{}, children:text == null ? [] : [{text}],
    setAttribute(k,v){this.attrs[k]=v;}, appendChild(n){this.children.push(n);return n;},
    get childNodes(){return this.children;},
    set textContent(text){this.children=[{text}];},
    get classList(){return {add:c=>{this.className+=' '+c;}};}};
}
const document={createTextNode:text=>({text}),createDocumentFragment:()=>el('#fragment')};
function esc(x){return String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');}
function html(n){if('text' in n)return esc(n.text);if(n.tag==='#fragment')return n.children.map(html).join('');
  return '<'+n.tag+(n.className?' class="'+esc(n.className)+'"':'')+(n.hidden?' hidden':'')+(n.href?' href="'+esc(n.href)+'"':'')+(n.lang?' lang="'+esc(n.lang)+'"':'')+
  Object.entries(n.attrs).map(([k,v])=>' '+k+'="'+esc(v)+'"').join('')+
  Object.entries(n.dataset).map(([k,v])=>' data-'+k.replace(/[A-Z]/g,c=>'-'+c.toLowerCase())+'="'+esc(v)+'"').join('')+
  '>'+n.children.map(html).join('')+'</'+n.tag+'>';}
const payload=JSON.parse(require('fs').readFileSync(0,'utf8'));
const m={display:{developments:payload.groups}}, J=Object.fromEntries(payload.jurisdictions.map(j=>[j.id,j]));
const S=Object.fromEntries(payload.sources.map(s=>[s.id,s])), SOURCE_ORDERS=payload.orders, SOURCE_INDEX=S;
const list=el('ul');list.setAttribute('id','development-list');
function $(id){if(id!=='development-list')throw new Error(id);return list;}
function sourceOrder(j){return SOURCE_ORDERS[j.id];}
const I={};
function sourceHref(s){return s.url;}
function linkedHost(s){return new URL(sourceHref(s)).host;}
''' + helpers + rendering + "\nconsole.log(html(list));"
    result = subprocess.run(["node", "-e", script], input=json.dumps(payload), text=True, capture_output=True, check=True)
    return result.stdout + '<a id="news-download" download="news.csv" href="data/news.csv"></a>'


def page_entries(data):
    soup = BeautifulSoup(news_html(data), "html.parser")
    for cites in soup.select(".cites"):
        cites.decompose()
    return [tuple(row.select_one(selector).get_text() for selector in (".development-date", ".development-name", ".development-text")) for row in soup.select(".development-row")]


def test_news_gate_independent_oracle(monkeypatch):
    def check(data, markup=None):
        return check_page.check_news(BeautifulSoup(markup or news_html(data), "html.parser"), data)

    data = paired_sample()
    data["sources"] = [{"id": "fixture-source", "url": "https://example.org/agreement", "title": "Synthetic agreement", "publisher": "Test publisher"}]
    for jurisdiction, institute in zip(data["jurisdictions"], data["institutes"], strict=True):
        jurisdiction["institute_id"] = institute["id"]
        agreement, = institute["agreements"]
        agreement["source_ids"] = ["fixture-source"]
        agreement["citations"] = {"date": ["fixture-source"]}
    with_news(data)
    assert check(data) == []
    # Even a matching page and corrupted collector output must fail the oracle.
    for field, value in (("texts", ["Wrong sentence."]), ("order", "wrong-id"), ("events", ["not-a-timeline-event"]), ("items", ["funding:wrong-id"]), ("pairs", [None]), ("pairs", []), ("line_source_ids", [[]])):
        broken = copy.deepcopy(data)
        broken["dataset"]["display"]["developments"][0][field] = value
        assert any("published identities" in e for e in check(broken)), field
    original = news_html(data)
    for mutation in ("state", "date", "sentence", "row-class"):
        soup = BeautifulSoup(original, "html.parser")
        row = soup.select_one(".development-row")
        if mutation == "state":
            row["data-j"] = "XX"
        elif mutation == "date":
            row.select_one(".development-date")["data-date"] = "1900-01-01"
        elif mutation == "sentence":
            row.select_one(".development-text").string = "Wrong fixture sentence."
        else:
            row["class"].append("earlier")
        assert check(data, str(soup)), mutation
    broken = copy.deepcopy(data)
    monkeypatch.setattr(display, "news_matches", lambda rule, record: False)
    broken["dataset"]["display"]["developments"] = collect(broken)
    assert any("published identities" in e for e in check(broken))


def paired_sample():
    data = sample()
    data["jurisdictions"].append({"id": "CA", "name": "Canada", "timeline": []})
    data["institutes"][0]["agreements"] = [agreement(counterparty="Canadian counterparty", participation="named_implementer")]
    data["institutes"].append({"id": "ca-test", "jurisdiction_id": "CA", "name": "Canadian institute", "short_name": "CA Test", "agreements": [agreement("mirror", counterparty="British counterparty", participation="named_implementer")]})
    data["dataset"]["shared_claims"] = [{"id": "uk-canada", "kind": "agreement", "targets": [
        ["institutes", {"id": "gb-test"}, "agreements", {"id": "agreement"}],
        ["institutes", {"id": "ca-test"}, "agreements", {"id": "mirror"}],
    ]}]
    return data


def with_news(data, *, limit=10):
    data["dataset"]["display"] = {"developments": collect(data, limit=limit)}
    return data


def test_news_currency_prose_keeps_quoted_titles_and_iso_data():
    data = sample()
    sentence = 'EUR 10m for "Report on USD 20m" and CAD 1m for tests.'
    data["institutes"][0]["funding"] = [budget(news=sentence)]
    with_news(data)
    html = news_html(data)
    soup = BeautifulSoup(html, "html.parser")
    assert soup.select_one(".development-text").get_text() == '€10m for "Report on USD 20m" and C$1m for tests.'
    assert soup.select_one(".development-text .source-title").get_text() == '"Report on USD 20m"'
    assert data["dataset"]["display"]["developments"][0]["texts"] == [sentence]
    assert check_page.check_news(soup, data) == []
    assert check_page.check_page_currencies("<main>" + html + "</main>") == []


def test_page_pair_once_both_states_in_registration_order():
    data = with_news(paired_sample())
    groups = data["dataset"]["display"]["developments"]
    assert [g["jurisdiction"] for g in groups] == ["CA", "GB"]
    assert [g["pairs"] for g in groups] == [[{"id": "uk-canada", "states": ["GB", "CA"], "names": ["United Kingdom", "Canada"]}]] * 2
    assert page_entries(data) == [("1 Oct 2026", "United Kingdom and Canada", "The two governments agree on cooperation that includes their institutes.")]
    assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []
    # Registration order, not institute, jurisdiction or alphabetical order.
    data["dataset"]["shared_claims"][0]["targets"].reverse()
    data["institutes"].reverse()
    assert page_entries(with_news(data)) == [("1 Oct 2026", "Canada and United Kingdom", "The two governments agree on cooperation that includes their institutes.")]


def test_page_pair_counts_as_one_of_ten_and_keeps_cutoff_mirror():
    data = paired_sample()
    data["jurisdictions"][0]["timeline"] = [event(f"status-{n}", f"2026-10-{n:02d}") for n in range(2, 11)]
    # At the cutoff: CA (pair, tenth), DE (eleventh), GB (pair mirror).
    data["jurisdictions"].append({"id": "DE", "name": "Germany", "timeline": [event("excluded")]})
    with_news(data)
    groups = data["dataset"]["display"]["developments"]
    assert len(groups) == 11
    assert [g["jurisdiction"] for g in groups[-2:]] == ["CA", "GB"]
    entries = page_entries(data)
    assert len(entries) == 10
    assert entries[-1] == ("1 Oct 2026", "United Kingdom and Canada", "The two governments agree on cooperation that includes their institutes.")
    assert all("Germany" not in states for _, states, _ in entries)
    assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []
    feed = [e for e in agent_files.feed_entries(data) if e["kind"] == "news"]
    assert len(feed) == 11
    assert {e["id"].rsplit("news/", 1)[-1] for e in feed if "includes their institutes" in e["summary"]} == {"CA/2026-10-01", "GB/2026-10-01"}
    # The page also caps an unlimited audit collection, independently of the producer.
    assert page_entries(with_news(data, limit=None)) == entries


def test_page_skips_only_duplicate_line_and_keeps_other_news_in_its_item():
    data = paired_sample()
    data["sources"] = [{"id": sid, "url": f"https://example.org/{sid}", "title": sid, "publisher": "Test publisher"}
                       for sid in ("status-source", "gb-agreement-source", "ca-agreement-source")]
    data["jurisdictions"][0]["timeline"] = [event(source_ids=["status-source"], citations={"short": ["status-source"]})]
    for jurisdiction, institute in zip(data["jurisdictions"], data["institutes"], strict=True):
        jurisdiction["institute_id"] = institute["id"]
        sid = jurisdiction["id"].lower() + "-agreement-source"
        institute["agreements"][0].update(source_ids=[sid], citations={"state": [sid]})
    with_news(data)
    assert page_entries(data) == [
        ("1 Oct 2026", "United Kingdom and Canada", "The two governments agree on cooperation that includes their institutes."),
        ("1 Oct 2026", "United Kingdom", "Institute designated."),
    ]
    soup = BeautifulSoup(news_html(data), "html.parser")
    rows = soup.select(".development-row")
    assert [[a["data-source-id"] for a in row.select(".cn")] for row in rows] == [["ca-agreement-source"], ["status-source"]]
    assert check_page.check_news(soup, data) == []
    # Both download and feed keep the sources of every line in the per-state item.
    groups = {g["jurisdiction"]: g for g in data["dataset"]["display"]["developments"]}
    assert groups["GB"]["line_source_ids"] == [["status-source"], ["gb-agreement-source"]]
    assert groups["GB"]["source_ids"] == groups["GB"]["citations"]["display"] == ["status-source", "gb-agreement-source"]
    assert groups["CA"]["source_ids"] == groups["CA"]["citations"]["display"] == ["ca-agreement-source"]
    feed = {e["id"]: e for e in agent_files.feed_entries(data) if e["kind"] == "news"}
    for group in groups.values():
        content = BeautifulSoup(feed[agent_files.feed_news_id(group)]["content"], "html.parser")
        assert [a["href"] for a in content.select("a")] == [f"https://example.org/{sid}" for sid in group["source_ids"]]
    # A page matching bad per-line metadata must still fail the canonical oracle.
    groups["GB"]["line_source_ids"][0] = groups["GB"]["source_ids"]
    errors = check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data)
    assert any("published identities" in error for error in errors)
    assert any("citations differ" in error for error in errors)


def test_page_legacy_news_without_line_sources_keeps_group_citations():
    data = sample()
    data["sources"] = [{"id": "status-source", "url": "https://example.org/status", "title": "Status", "publisher": "Test publisher"}]
    data["jurisdictions"][0]["timeline"] = [event(source_ids=["status-source"], citations={"short": ["status-source"]})]
    with_news(data)
    original = news_html(data)
    for group in data["dataset"]["display"]["developments"]:
        del group["line_source_ids"]
    assert news_html(data) == original


def test_latest_matches_news_with_each_callers_citation_order():
    data = sample()
    data["sources"] = [{"id": sid, "url": f"https://example.org/{sid}", "title": sid, "publisher": "Test publisher"} for sid in ("status-source", "other-source")]
    data["jurisdictions"][0]["timeline"] = [event(source_ids=["status-source"], citations={"short": ["status-source"]})]
    with_news(data)
    group, = data["dataset"]["display"]["developments"]
    entry, = check_page.expected_news_page(check_page.expected_news_groups(data))
    news = BeautifulSoup(news_html(data), "html.parser").select_one(".development-row")
    latest = BeautifulSoup(news_html(data, latest=group, citation_order=["other-source", "status-source"]), "html.parser").select_one(".development-row")
    assert news.select_one(".cn").get_text() == "1"
    assert latest.select_one(".cn").get_text() == "2"
    assert check_page.latest_news_errors(latest, news, group, entry) == []
    latest.select_one(".development-date").string = "1\u00a0Oct   2026"
    assert check_page.latest_news_errors(latest, news, group, entry) == []


def latest_pair_items():
    data = paired_sample()
    data["jurisdictions"][0]["timeline"] = [event()]
    with_news(data)
    group = next(g for g in data["dataset"]["display"]["developments"] if g["jurisdiction"] == "GB")
    entry = next(g for g in check_page.expected_news_page(check_page.expected_news_groups(data)) if g["jurisdiction"] == "GB")
    news = BeautifulSoup(news_html(data), "html.parser").select_one('.development-row[data-j="GB"]')
    latest = BeautifulSoup(news_html(data, latest=group), "html.parser").select_one(".development-row")
    return latest, news, group, entry


def test_latest_keeps_pair_line_and_names_already_shown_in_earlier_news():
    latest, news, group, entry = latest_pair_items()
    assert latest.select_one(".development-name").get_text() == "United Kingdom and Canada"
    assert news.select_one(".development-name").get_text() == "United Kingdom"
    assert len(group["texts"]) == 2 and len(entry["texts"]) == 1
    assert check_page.latest_news_errors(latest, news, group, entry) == []
    # A missing non-pair line must not be excused as deduplication.
    news.select_one(".development-text > .meta-item").decompose()
    assert check_page.latest_news_errors(latest, news, group, entry)


@pytest.mark.parametrize("mutation", ["old-layout", "reversed", "with-name", "missing-events", "wrong-events", "wrong-state", "wrong-date", "missing-line", "extra-line", "extra-text", "reordered-lines"])
def test_latest_gate_rejects_old_layout_and_mismatched_items(mutation):
    latest, news, group, entry = latest_pair_items()
    if mutation == "old-layout":
        latest = BeautifulSoup('<dd>Institute designated. <span class="qualifiers">1 Oct 2026 · with Canada</span></dd>', "html.parser")
    elif mutation == "reversed":
        latest.append(latest.select_one(".development-label").extract())
    elif mutation == "with-name":
        latest.select_one(".development-name").string = "with Canada"
    elif mutation == "missing-events":
        del latest["data-events"]
    elif mutation == "wrong-events":
        latest["data-events"] = "unrelated"
    elif mutation == "wrong-state":
        latest["data-j"] = "CA"
    elif mutation == "wrong-date":
        latest.select_one(".development-date")["data-date"] = "2026-09-01"
    elif mutation == "missing-line":
        latest.select_one(".development-text > .meta-item").decompose()
    elif mutation == "extra-line":
        latest.select_one(".development-text").append(copy.deepcopy(latest.select_one(".development-text > .meta-item")))
    elif mutation == "extra-text":
        latest.select_one(".development-text").append("Unexpected text.")
    else:
        latest.select_one(".development-text").append(latest.select_one(".development-text > .meta-item").extract())
    assert check_page.latest_news_errors(latest, news, group, entry)


def records_open(monkeypatch):
    """The browser steps of check_latest_news, held still: every state has its dot in the first region, and a click on it opens its record."""
    monkeypatch.setattr(check_page, "hydrated", lambda page, url: None)
    monkeypatch.setattr(check_page, "map_ready", lambda page: None)
    monkeypatch.setattr(check_page, "open_record", lambda page, jid: None)
    monkeypatch.setattr(check_page, "region_map_pool", lambda data, region: data["jurisdictions"] if region == check_page.LIST_REGIONS[0] else [])


def test_latest_gate_cannot_pass_without_a_comparison(monkeypatch):
    from types import SimpleNamespace

    records_open(monkeypatch)
    page = SimpleNamespace(locator=lambda selector: SimpleNamespace(inner_html=lambda: ""), close=lambda: None)
    browser = SimpleNamespace(new_page=lambda **kwargs: page)
    assert check_page.check_latest_news(browser, "https://example.org", sample()) == ["Latest/Developments: no state with a Latest row was compared"]


def test_latest_gate_distinguishes_partial_dates_without_timeline_events(monkeypatch):
    from types import SimpleNamespace

    data = sample()
    data["institutes"][0]["agreements"] = [agreement("a", date="2026", counterparty="Developer A"), agreement("b", date="2026", counterparty="Developer B")]
    with_news(data)
    groups = data["dataset"]["display"]["developments"]
    assert [g["events"] for g in groups] == [[], []]
    group = next(g for g in groups if g["items"] == ["agreements:gb-test:a"])
    data["jurisdictions"][0]["display"] = {"latest_development": group}
    latest = BeautifulSoup(news_html(data, latest=group), "html.parser").select_one(".development-row")
    record = f'<dl class="record-rows"><dt>Latest</dt><dd>{latest}</dd></dl>'
    selectors = {
        "#development-list": SimpleNamespace(inner_html=lambda: news_html(data)),
        "#record": SimpleNamespace(get_attribute=lambda name: "GB", inner_html=lambda: record),
        "#headline": SimpleNamespace(get_attribute=lambda name: check_page.LIST_REGIONS[0]),
    }
    records_open(monkeypatch)
    page = SimpleNamespace(locator=lambda selector: selectors[selector], close=lambda: None)
    browser = SimpleNamespace(new_page=lambda **kwargs: page)
    assert check_page.check_latest_news(browser, "https://example.org", data) == []
    record = '<dl class="record-rows"><dt>Latest</dt><dd>Agreement signed with Developer A. 2026</dd></dl>'
    assert any("Latest lacks the shared Developments item" in error for error in check_page.check_latest_news(browser, "https://example.org", data))


def test_latest_gate_expects_no_row_for_the_status_act_and_one_otherwise(monkeypatch):
    from types import SimpleNamespace

    data = sample()
    state = data["jurisdictions"][0]
    state["timeline"], state["status_since"] = [event()], "2026-10-01"
    with_news(data)
    group, = data["dataset"]["display"]["developments"]
    state["display"] = {"latest_development": group}
    latest = BeautifulSoup(news_html(data, latest=group), "html.parser").select_one(".development-row")
    assert latest.select_one(".development-label").get_text() == latest.select_one(".development-date").get_text()  # the record's own state is not named again
    shown = {"record": f'<dl class="record-rows"><dt>Latest</dt><dd>{latest}</dd></dl>'}
    selectors = {
        "#development-list": SimpleNamespace(inner_html=lambda: news_html(data)),
        "#record": SimpleNamespace(get_attribute=lambda name: "GB", inner_html=lambda: shown["record"]),
        "#headline": SimpleNamespace(get_attribute=lambda name: check_page.LIST_REGIONS[0]),
    }
    records_open(monkeypatch)
    page = SimpleNamespace(locator=lambda selector: selectors[selector], close=lambda: None)
    browser = SimpleNamespace(new_page=lambda **kwargs: page)
    assert check_page.check_latest_news(browser, "https://example.org", data) == ["Latest/Developments GB: Latest repeats the act the status line gives"]
    shown["record"] = ""
    assert check_page.check_latest_news(browser, "https://example.org", data) == ["Latest/Developments: no state with a Latest row was compared"]
    state["timeline"].append(event("later", day="2026-11-01", kind="mandate_changed"))
    with_news(data)
    state["display"] = {"latest_development": data["dataset"]["display"]["developments"][0]}
    assert state["display"]["latest_development"]["events"] == ["later"]
    assert "Latest/Developments GB: a state without an institute record lacks its Latest row" in check_page.check_latest_news(browser, "https://example.org", data)


def test_latest_output_group_renders_and_is_checked_without_a_developments_row(monkeypatch):
    from types import SimpleNamespace

    data = sample()
    data["institutes"][0]["outputs"] = [
        {"lineage": lineage, "date": "2026-10-01", "title": f"Work {lineage}", "attribution": "own_publication", "source_ids": [lineage]}
        for lineage in ("a", "b")
    ]
    data["sources"] = [{"id": sid, "url": f"https://example.org/{sid}", "title": f"Work {sid}"} for sid in ("a", "b")]
    with_news(data)
    group = display.latest_developments(data["jurisdictions"], union, data["institutes"], sources=data["sources"])["GB"]
    data["jurisdictions"][0]["display"] = {"latest_development": group}
    assert data["dataset"]["display"]["developments"] == []
    schema = json.loads((ROOT / "schema/aisi.schema.json").read_text())
    group_schema = schema["properties"]["dataset"]["properties"]["display"]["properties"]["developments"]["items"]
    Draft202012Validator(schema).evolve(schema=group_schema).validate(group)
    latest = BeautifulSoup(news_html(data, latest=group, citation_order=["a", "b"]), "html.parser").select_one(".development-row")
    # Each title links to its work's only source, which then carries no number (principle: Developments).
    assert [(a.get_text(), a["href"]) for a in latest.select("a.source-title")] == [("Work a", "https://example.org/a"), ("Work b", "https://example.org/b")]
    assert latest.select(".cn") == []
    assert check_page.latest_news_errors(latest, None, group, None, data) == []
    record = f'<dl class="record-rows"><dt>Latest</dt><dd>{latest}</dd></dl>'
    selectors = {
        "#development-list": SimpleNamespace(inner_html=lambda: ""),
        "#record": SimpleNamespace(get_attribute=lambda name: "GB", inner_html=lambda: record),
        "#headline": SimpleNamespace(get_attribute=lambda name: check_page.LIST_REGIONS[0]),
    }
    records_open(monkeypatch)
    page = SimpleNamespace(locator=lambda selector: selectors[selector], close=lambda: None)
    browser = SimpleNamespace(new_page=lambda **kwargs: page)
    assert check_page.check_latest_news(browser, "https://example.org", data) == []
    latest.select_one(".development-text > .meta-item").decompose()
    record = f'<dl class="record-rows"><dt>Latest</dt><dd>{latest}</dd></dl>'
    assert any("lines differ" in error for error in check_page.check_latest_news(browser, "https://example.org", data))


def test_page_unregistered_mirror_stays_under_each_state():
    data = paired_sample()
    data["dataset"]["shared_claims"] = []
    with_news(data)
    assert page_entries(data) == [
        ("1 Oct 2026", "Canada", "The government and British counterparty agree on cooperation that includes the institute."),
        ("1 Oct 2026", "United Kingdom", "The government and Canadian counterparty agree on cooperation that includes the institute."),
    ]
    assert [g["pairs"] for g in collect(data)] == [[None], [None]]
    assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []
    # Optional pairs preserves legacy rendering for an unpaired collection.
    for group in data["dataset"]["display"]["developments"]:
        del group["pairs"]
    assert len(page_entries(data)) == 2


def test_news_kinds_follow_method_weight_before_record_ids():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event("z-status"), event("a-name", kind="named", short="New name adopted.")]
    data["institutes"][0]["funding"] = [budget("z-budget")]
    data["institutes"][0]["agreements"] = [agreement("a-agreement")]
    group, = collect(data)
    assert group["order"] == "z-status"
    assert group["texts"] == ["Institute designated.", "New name adopted.", "Budget announced: GBP 120m.", "Agreement signed with Developer."]
    assert group["pairs"] == [None] * 4
    assert [rule["kind"] for rule in display.NEWS_KINDS] == ["status", "mandate_or_name", "budget", "agreement", "parliament_step"]
    # Owner IDs sort as IDs, not as prefixes of a concatenated events-row ID.
    data["institutes"].append({"id": "gb-test-a", "jurisdiction_id": "GB", "name": "Other institute", "short_name": "UK Other", "funding": [budget("a-budget", amount=10_000_000, display={"native_value": "GBP 10m"})]})
    data["institutes"][0]["funding"][0]["display"] = {"native_value": "GBP 120m"}
    with_news(data)
    assert collect(data)[0]["items"] == ["timeline:GB:z-status", "timeline:GB:a-name", "funding:gb-test:z-budget", "funding:gb-test-a:a-budget", "agreements:gb-test:a-agreement"]
    assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []


@pytest.mark.parametrize("field,value", [
    ("id", "wrong-pair"), ("states", ["CA", "GB"]), ("names", ["Canada", "United Kingdom"]),
])
def test_gate_rejects_corrupt_pair_metadata_even_when_page_matches(field, value):
    data = paired_sample()
    with_news(data)
    for group in data["dataset"]["display"]["developments"]:
        group["pairs"][0][field] = value
    errors = check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data)
    assert any("published identities" in error for error in errors)


def test_gate_rejects_duplicate_pair_missing_row_and_incomplete_state_label():
    data = with_news(paired_sample())
    original = news_html(data)
    assert check_page.check_news(BeautifulSoup(original, "html.parser"), data) == []
    for mutation, expected in (("duplicate", "exactly once"), ("missing", "ten entries"), ("name", "both states")):
        soup = BeautifulSoup(original, "html.parser")
        pair = soup.select_one('.development-row[data-pairs="uk-canada"]')
        if mutation == "duplicate":
            pair.insert_after(copy.deepcopy(pair))
        elif mutation == "missing":
            pair.decompose()
        else:
            pair.select_one(".development-name").string = data["jurisdictions"][0]["name"]
        assert any(expected in error for error in check_page.check_news(soup, data))


def test_page_empty_news_and_gate():
    data = with_news(sample())
    assert page_entries(data) == []
    assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []


@pytest.mark.parametrize("origin", ["timeline", "agreements", "funding"])
def test_authored_news_overrides_fallback_with_its_own_citations(origin):
    data = sample()
    data["jurisdictions"][0]["institute_id"] = "gb-test"
    owner = data["jurisdictions"][0] if origin == "timeline" else data["institutes"][0]
    record = {"timeline": event, "agreements": agreement, "funding": budget}[origin]()
    record["display"] = {"native_value": "GBP 120m"}
    owner[origin] = [record]
    before, = collect(data)
    text = "The government announces additional support for the institute to evaluate advanced models over the next four years."
    record.update(news=text, citations={"news": ["news-source"], "description": ["old-source"]})
    data["sources"] = [{"id": sid, "url": f"https://example.org/{sid}", "title": sid, "publisher": "Test"} for sid in ("news-source", "old-source")]
    with_news(data)
    after, = collect(data)
    assert after["texts"] == [text]
    assert after["line_source_ids"] == [["news-source"]]
    assert after["items"] == before["items"]
    assert agent_files.feed_news_id(after) == agent_files.feed_news_id(before)
    assert agent_files.feed_entries(data)[0]["summary"] == text
    assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []
    assert display.check_news_lines(data) == []  # no 12-word cap on news


@pytest.mark.parametrize("origin", ["timeline", "agreements", "funding"])
def test_news_requires_exact_excerpt_and_is_authored_reader_text(dataset, origin):
    data = copy.deepcopy(dataset)
    collection = "jurisdictions" if origin == "timeline" else "institutes"
    record = data[collection][0][origin][0]
    record["news"] = "The institute receives additional support."
    pointer = f"/{collection}/0/{origin}/0/news"
    supports = data["sources"][0]["excerpts"][0]["supports"]
    supports[:] = [p for p in supports if p != pointer]  # the shared fixture binds its own News lines
    errors = method_checks.check_method_rules(data)
    assert f"required claim has no excerpt: {pointer}" in errors
    data["sources"][0]["excerpts"][0]["supports"].append(pointer)
    assert method_checks.check_method_rules(data) == []
    schema = authored_schema(json.loads((ROOT / "schema/aisi.schema.json").read_text()))
    props = schema["properties"][collection]["items"]["properties"]
    node = props[origin]["items"]
    Draft202012Validator(schema).evolve(schema=node).validate(record)
    assert "bound to a quote" in schema["$defs"]["news"]["description"]
    record["news"] = "The institute receives support\u2014and evaluates models."
    assert any(pointer in error and "U+2014" in error for error in reader_text.check_reader_text(data))
    record["news"] = "The institute  receives support."
    assert any(pointer in error and "double spaces" in error for error in reader_text.check_reader_text(data))


@pytest.mark.parametrize("left,right,invalid", [(None, None, False), ("The governments cooperate.", None, True), (None, "The governments cooperate.", True), ("The governments cooperate.", "The governments sign a statement.", True), ("The governments cooperate.", "The governments cooperate.", False)])
def test_paired_news_both_or_neither_and_identical(left, right, invalid):
    data = paired_sample()
    for institute, text in zip(data["institutes"], (left, right), strict=True):
        if text is not None:
            institute["agreements"][0]["news"] = text
    errors = shared_claims.check_shared_claims(data)
    assert any("news must be present on both sides" in error for error in errors) == invalid
    if left is not None and not invalid:
        with_news(data)
        assert page_entries(data) == [("1 Oct 2026", "United Kingdom and Canada", left)]
        assert check_page.check_news(BeautifulSoup(news_html(data), "html.parser"), data) == []


@pytest.mark.parametrize("name", ["United Kingdom", "UK Test"])
def test_generated_news_rejects_its_state_or_institute_name(name):
    data = sample()
    data["institutes"][0]["agreements"] = [agreement(counterparty=name)]
    assert any("generated News line repeats" in error and name in error for error in display.check_news_lines(data))
    data["institutes"][0]["agreements"][0]["news"] = f"The institute adopts the name {name}."
    assert display.check_news_lines(data) == []  # an authored rename is a review point


@pytest.mark.parametrize("kind", ["budget", "agreement"])
def test_generated_name_check_catches_template_regressions(monkeypatch, kind):
    data = paired_sample()
    data["institutes"][0]["funding"] = [budget()]
    name = "Canada" if kind == "agreement" else "UK Test"
    rules = tuple({**rule, "text": lambda *args: f"Support for {name}."} if rule["kind"] == kind else rule for rule in display.NEWS_KINDS)
    monkeypatch.setattr(display, "NEWS_KINDS", rules)
    errors = display.check_news_lines(data)
    assert any("gb-test" in error and "generated News line repeats" in error for error in errors)


@pytest.mark.parametrize("text,glossary,valid", [
    ('First known work of Test: "LLM evaluations using NIST guidance".', {}, True),
    ('LLM evaluations include "LLM evaluations using NIST guidance".', {}, False),
    ("An XYZ initiative begins.", {}, False),
    ("Unrelated words (XYZ) begin an initiative.", {}, False),
    ("The ABC-based programme begins.", {"ABC": "Advanced Benchmarking Centre"}, False),
    ("EuroHPC begins work.", {"HPC": "High Performance Computing"}, False),
    ("Department for Science, Innovation and Technology (DSIT) announces support.", {}, True),
    ("Artificial-Intelligence Safety Institute (AISI) begins work.", {}, True),
    ("Center for Advancing Innovation and Standards for Super Intelligence (CAISSI) is the new name.", {}, True),
    ("AI Safety Institute (AISI) begins work.", {}, True),
    ("The institute joins the ABC programme.", {"ABC": "Advanced Benchmarking Centre"}, True),
    ("The institute joins the ABC programme.", {"ABC": {"GB": "Advanced Benchmarking Centre"}}, True),
    ("The institute joins the ABC programme.", {"ABC": {"CA": "Advanced Benchmarking Centre"}}, False),
    ("Xylophone Yearly Zone (XYZ) joins an XYZ programme.", {}, False),
    ("The institute receives GBP 120m.", {}, True),
    ("The institute receives ZZZ 120m.", {}, False),
    ("The institute joins KRiBSI.", {"KRiBSI": "Korea Research institute for Better Software Institutions"}, True),
    ("The institute joins KRiBSIx.", {"KRiBSI": "Korea Research institute for Better Software Institutions"}, False),
])
def test_news_abbreviation_rule(text, glossary, valid):
    data = sample()
    data["dataset"].update(glossary=glossary, exchange_rates=[{"currency": "GBP"}])
    data["jurisdictions"][0]["timeline"] = [event(news=text)]
    assert (display.check_news_lines(data) == []) == valid


def test_news_checks_historical_lines_and_timeline_fallback():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(str(n), f"2026-10-{n:02d}") for n in range(1, 13)]
    data["jurisdictions"][0]["timeline"][0]["short"] = "IA360 begins."
    assert len(collect(data)) == 10
    assert display.check_news_lines(data) == ["timeline:GB:1: unexplained News abbreviation 'IA360'"]


def test_first_output_news_lines_fit_word_limit(next_data):
    events = [e for j in next_data["jurisdictions"] for e in j.get("timeline", []) if e["event"] == "first_output"]
    assert all(len(e["short"].split()) <= 12 for e in events)  # the short keeps its contract; the News line is the description
    lines = {j["id"]: e["description"] for j in next_data["jurisdictions"] for e in j.get("timeline", []) if e["event"] == "first_output"}
    # One line for each state whose institute has a credited output.
    assert lines and set(lines) == {i["jurisdiction_id"] for i in next_data["institutes"] if any(o.get("credit") for o in i.get("outputs", []))}
    counts = {identity: len(line.split()) for identity, line in lines.items()}
    assert max(counts, key=counts.get) == "EU"
    assert max(counts.values()) <= display.NEWS_MAX_WORDS == 40


@pytest.mark.parametrize("text", ["", " Leading space.", "Two sentences. Another sentence.", "Two\nlines."])
def test_news_is_one_sentence(text):
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(news=text)]
    assert any("one nonblank sentence" in error for error in display.check_news_lines(data))


def test_events_news_column_and_api_records(dataset, tmp_path):
    data = copy.deepcopy(dataset)
    for owner in data["jurisdictions"] + data["institutes"]:
        for origin in ("timeline", "agreements", "funding"):
            for record in owner.get(origin, []):
                record.pop("news", None)  # only the lines this test sets
    supports = data["sources"][0]["excerpts"][0]["supports"]
    supports[:] = [p for p in supports if not p.endswith("/news")]
    for origin in ("timeline", "agreements", "funding"):
        owner = data["jurisdictions"][0] if origin == "timeline" else data["institutes"][0]
        owner[origin][0]["news"] = f"The institute reports a {origin} change."
    data["institutes"][0]["funding"][0]["decision_date"] = "2026-10-01"
    published = publish(data, strict=False, rereads={})
    columns, rows = events_csv(published, tmp_path)
    assert "news" in columns
    assert {row["origin_kind"]: row["news"] for row in rows if row["news"]} == {
        origin: f"The institute reports a {origin} change." for origin in ("timeline", "agreements", "funding")}
    assert all(row["news"] == "" for row in rows if row["origin_kind"] not in ("timeline", "agreements", "funding"))
    fields = build.table_schema(rows, build.table_descriptions(json.loads((ROOT / "schema/aisi.schema.json").read_text()), "events"))["fields"]
    field = next(field for field in fields if field["name"] == "news")
    assert field["type"] == "string" and "empty when absent" in field["description"]
    api = agent_files.api_files(published)
    root = agent_files.api_root(published)
    assert api[f"{root}/jurisdictions/GB.json"]["record"]["timeline"][0]["news"] == data["jurisdictions"][0]["timeline"][0]["news"]
    for origin in ("agreements", "funding"):
        assert api[f"{root}/institutes/gb-test.json"]["record"][origin][0]["news"] == data["institutes"][0][origin][0]["news"]


def test_news_required_for_shown_items_only():
    """Every item the page's Developments list shows needs an authored line; older items keep the template."""
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(str(n), f"2026-10-{n:02d}", news="The institute is designated.") for n in range(1, 12)]
    data["institutes"][0]["agreements"] = [agreement(date="2026-09-01")]
    assert display.check_news_required(data) == []  # the agreement is the twelfth item, past the ten rows
    data["jurisdictions"][0]["timeline"][10] = event("11", "2026-10-11", "first_output")
    assert display.check_news_required(data) == []  # generated from the output list, so no authored line
    data["jurisdictions"][0]["timeline"][5].pop("news")
    assert display.check_news_required(data) == [
        f"timeline:GB:6: shown in Developments without an authored news line bound to a quote; write one ({display.NEWS_RULE})"]
    data["jurisdictions"][0]["timeline"][5]["news"] = "The institute is designated."
    data["institutes"][0]["agreements"][0]["date"] = "2026-10-20"
    assert display.check_news_required(data) == [
        f"agreements:gb-test:agreement: shown in Developments without an authored news line bound to a quote; write one ({display.NEWS_RULE})"]
    data["institutes"][0]["agreements"][0]["date"] = "2026-09-01"
    data["jurisdictions"][0]["timeline"][2]["news"] = " ".join(["word"] * display.NEWS_MAX_WORDS)
    assert display.check_news_required(data) == []  # at the limit
    data["jurisdictions"][0]["timeline"][2]["news"] += " more"
    assert display.check_news_required(data) == [
        f"timeline:GB:3: News line has 41 words, over the limit of 40; shorten it ({display.NEWS_RULE})"]
    data["jurisdictions"][0]["timeline"][2]["date"] = "2026-01-03"  # past the ten rows: not shown, not counted
    assert display.check_news_required(data) == []


def test_news_required_for_each_state_latest_item():
    """Latest needs authored news even past the ten rows, unless generated from outputs."""
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(str(n), f"2026-10-{n:02d}", news="The institute is designated.") for n in range(1, 12)]
    data["jurisdictions"].append({"id": "FR", "name": "France", "timeline": [event("fr-old", "2026-01-05"), event("fr-older", "2025-06-01")]})
    assert display.check_news_required(data) == [
        f"timeline:FR:fr-old: shown in its state's map record as Latest without an authored news line bound to a quote; write one ({display.NEWS_RULE})"]
    data["institutes"].append({"id": "fr-test", "jurisdiction_id": "FR", "name": "Test", "outputs": [
        {"lineage": "work", "date": "2025", "credit": {"date": "2026-01-06"}, "title": "Recent work", "attribution": "own_publication", "source_ids": []},
    ]})
    assert display.check_news_required(data) == []  # Latest is now an output; the older development is not shown.
    data["institutes"].pop()
    data["jurisdictions"][1]["timeline"][0]["news"] = "The institute is designated."
    assert display.check_news_required(data) == []  # the state's older item keeps the template
    data["jurisdictions"][1]["timeline"][0]["event"] = "first_output"
    data["jurisdictions"][1]["timeline"][0].pop("news")
    assert display.check_news_required(data) == []  # generated from the output list, so no authored line


def test_latest_output_lines_need_no_authored_news_but_obey_word_limit():
    data = sample()
    work = {"lineage": "work", "date": "2026-10-01", "title": " ".join(["word"] * 35), "attribution": "own_publication", "source_ids": []}
    data["institutes"][0]["outputs"] = [work]
    assert display.check_news_required(data) == []  # five lead words and a 35-word title
    work["title"] += " more"
    assert display.check_news_required(data) == [
        f"outputs:gb-test:work: News line has 41 words, over the limit of 40; shorten it ({display.NEWS_RULE})"]


def test_news_required_holds_for_the_dataset():
    data = json.loads((ROOT / "data/aisi.json").read_text())
    assert display.check_news_required(data) == []
    doc = (ROOT / display.NEWS_RULE.split("#")[0]).read_text()
    assert doc.count("\n## News lines\n") == 1
    # The worked examples quote current lines; a reworded line updates its example.
    examples = re.findall(r'^- [^:\n]+: "(.+?)" Quotes?: ', doc, re.M)
    records = {(collection, owner["id"], origin, r["id"]): r for collection in ("jurisdictions", "institutes")
               for owner in data[collection] for origin in ("timeline", "funding", "agreements") for r in owner.get(origin, [])}
    bound = {}  # each authored line and the excerpts bound to it
    for source in data["sources"]:
        for excerpt in source.get("excerpts", []):
            for pointer in excerpt.get("supports", []):
                if pointer[-1] == "news" and len(pointer) == 5:
                    line = records[(pointer[0], pointer[1]["id"], pointer[2], pointer[3]["id"])]["news"]
                    bound.setdefault(line, []).append(excerpt["text"])
    assert set(examples) <= set(bound)
    section = doc.split("## News lines")[1]
    worked, pairs = section.split("Examples, with")[1].split("Before and after:")
    for item in re.findall(r'^- [^:\n]+: (".+)$', worked, re.M):
        line, *quotes = re.findall(r'"([^"]+)"', item)
        assert quotes and [q for q in quotes if not any(q in text for text in bound[line])] == [], line
    # Each before-and-after pair ends on a current line; its before line is no longer used.
    afters = re.findall(r'^- [^\n]*Before: "([^"]+)"[^\n]*After: "([^"]+)"$', pairs, re.M)
    assert all(after in bound and before not in bound for before, after in afters)


@pytest.mark.parametrize("state, verb", [("signed", "agree on"), ("announced", "announce")])
def test_news_named_implementer_wording_holds_for_every_record(state, verb):
    """Owner, 1 Dec 2026: no field records the kind of text, so a signed line never says "agreement" (some are statements of
    intent without legal effect); the EU is no government; a developer MOU names the developer."""
    data = paired_sample()
    for institute in data["institutes"]:
        institute["agreements"][0]["state"] = state
    data["jurisdictions"].append({"id": "EU", "name": "European Union", "timeline": []})
    data["institutes"][1]["jurisdiction_id"] = "EU"
    assert [g["texts"] for g in collect(data)] == [[f"Both sides {verb} cooperation that includes their institutes."]] * 2
    data = sample()
    data["institutes"][0]["agreements"] = [agreement(state=state, participation="named_implementer", counterparty="Microsoft",
                                                     counterparty_type="developer")]
    assert collect(data)[0]["texts"] == [f"The government and Microsoft {verb} cooperation that includes the institute."]
    for text in collect(data)[0]["texts"]:
        assert "agreement" not in text and "a text on cooperation" not in text and "Governments " not in text


def test_news_budget_line_opens_with_its_kind():
    """Owner, 1 Dec 2026: "Budget announced: GBP 69m.", never a line opening in lower case ("up to USD 10m for ...")."""
    data = sample()
    data["institutes"][0]["funding"] = [budget(amount_qualifier="at_most", commitment="adopted")]
    text = collect(data)[0]["texts"][0]
    assert text.startswith("Budget adopted: ") and text[0].isupper() and "for the institute" not in text


def test_state_pages_give_agreements_under_partners_only(next_data):
    """Owner, 15 Dec 2026: every agreement stands once under its state's partners and in no Developments line there; every other line stays,
    except the acts the page's Timeline already gives, a whole group or one line of it (owner, 16 and 22 Dec 2026)."""
    lists = display.state_page_lists(next_data)
    for institute in next_data["institutes"]:
        listed = [line["id"] for partners in lists.get(institute["jurisdiction_id"], {}).get("partners", {}).values() for partner in partners for line in partner["lines"]]
        assert sorted(listed) == sorted(a["id"] for a in institute.get("agreements", []))
    drawn = [(g["jurisdiction"], item) for page in lists.values() for g in page["developments"] for item in g["items"]]
    timeline = {j["id"]: {e for step in lists.get(j["id"], {}).get("steps", []) for e in (step["id"], *step["also"])}
                for j in next_data["jurisdictions"] if j["status"] != "none_identified"}
    everything = [(g["jurisdiction"], item) for g in collect(next_data, limit=None) for item in g["items"]
                  if not {item.rpartition(":")[2]} & (told := timeline.get(g["jurisdiction"], set())) and not set(g["events"]) <= told]
    assert drawn and sorted(drawn) == sorted(row for row in everything if not row[1].startswith("agreements:"))
    assert not lists["NL"]["developments"]  # its every act stands in the Timeline (16 Dec 2026)
    for page in lists.values():
        for group in page["developments"]:
            assert len({len(group[key]) for key in display.NEWS_LINES}) == 1


def test_agreement_partners_take_the_state_of_the_registered_pair():
    data = paired_sample()
    gb = data["institutes"][0]
    gb["agreements"][0].update(counterparty_type="government", scope="Joint work.")
    gb["agreements"] += [agreement("older", date="2025-01", counterparty="Canadian institute", counterparty_type="institute", scope="Earlier work."),
                         agreement("undated", date=None, source_ids=["announced", "signed"], citations={"state": ["signed"]}, counterparty="Developer", counterparty_type="developer", scope="Access."),
                         agreement("other", counterparty="A foundation", counterparty_type="other", scope="Research.")]
    groups = display.agreement_partners(gb, {("gb-test", "agreement"): "Canada", ("gb-test", "older"): "Canada"}, {"announced": "2025-01-01", "signed": "2025-03-04"})
    assert [(p["name"], [line["id"] for line in p["lines"]]) for p in groups["countries"]] == [("Canada", ["agreement", "older"])]
    undated = groups["developers"][0]["lines"][0]
    assert (undated["date"], undated["latest"]) == ("", "2025-03-04")  # the date of the source for its state, not of an earlier one
    assert "latest" not in groups["countries"][0]["lines"][0]
    assert groups["countries"][0]["lines"][1]["date"] == "2025-01"  # the page shows the date at the source's precision
    assert groups["others"][0]["name"] == "A foundation"
    # A line names its counterpart where the group's name does not (item 42): the state's body, never a developer twice.
    assert [line["with"] for line in groups["countries"][0]["lines"]] == [gb["agreements"][0]["counterparty"], "Canadian institute"]
    assert groups["developers"][0]["lines"][0]["with"] == "" and groups["others"][0]["lines"][0]["with"] == ""


def test_a_date_that_is_not_the_day_of_the_act_says_so():
    """date_basis: the announcement's day on an agreement, the latest day on a step."""
    lines = display.agreement_partners({"id": "gb", "agreements": [agreement("told", counterparty_type="developer", date_basis="announced")]}, {})["developers"][0]["lines"]
    assert lines[0]["date_basis"] == "announced"
    steps = display.setup_steps({"timeline": [event("a", "2025-03-01", "designated"), event("b", "2026-09-30", "named", date_basis="latest")]}, union)
    assert [s.get("latest") for s in steps] == [None, True]
    late = [event(n, "2026-09-30", kind, date_basis="latest", source_ids=["one"]) for n, kind in (("b", "named"), ("c", "mandate_changed"))]
    assert [(s["id"], s["also"]) for s in display.setup_steps({"timeline": late}, union)] in ([("b", []), ("c", [])], [("c", []), ("b", [])])  # one source, two acts: no shared day
    state = {"id": "XX", "name": "X", "timeline": [event("a", "2026-09-30", "designated"), event("b", "2026-09-30", "named", date_basis="latest")]}
    groups = display.recent_developments([state], union)
    assert sorted((g["events"], g.get("latest")) for g in groups) == [(["a"], None), (["b"], True)]  # no shared day is claimed


def test_setup_steps_run_oldest_first_and_leave_out_outputs_and_related_body_plans():
    state = {"timeline": [event("b", "2025-03-01", "designated"), event("a", "2024", "commitment", short=""),
                          event("c", "2025-03-01", "launched"), event("out", "2024-06", "first_output"), event("rb", "2023", "related_body_planned")]}
    steps = display.setup_steps(state, union)
    assert [(s["id"], s["text"]) for s in steps] == [("a", "Institute designated."), ("b", "Institute designated."), ("c", "Institute designated.")]


def test_an_agreement_line_cites_the_field_it_shows():
    data = paired_sample()
    gb = data["institutes"][0]
    gb["agreements"] = [agreement("scoped", counterparty_type="developer", scope="Access.", news="A line.", citations={"scope": ["s"], "news": ["n"], "date": ["d"]}),
                        agreement("unscoped", date="2025-01", counterparty_type="developer", news="A line.", citations={"news": ["n"], "date": ["d"]})]
    lines = display.agreement_partners(gb, {})["developers"][0]["lines"]
    assert [(line["text"], line["cited"]) for line in lines] == [("Access.", ["s", "d"]), ("A line.", ["n", "d"])]


def test_same_day_steps_sharing_a_source_are_one_step():
    state = {"timeline": [event("work", "2026-08-31", "launched", source_ids=["a"], citations={"short": ["c"]}),
                          event("set", "2026-08-31", "designated", source_ids=["a", "b"], by="Ministries", citations={"short": ["a"]}),
                          event("other", "2026-08-31", "named", source_ids=["z"])]}
    steps = display.setup_steps(state, union)
    assert [(s["id"], s["event"], s["also"]) for s in steps] == [("set", "designated", ["work"]), ("other", "named", [])]
    assert steps[0]["cited"] == ["a", "c"] and "by" not in steps[0]  # the designation leads, though authored second; its line names the actor (items 11, 30)


def test_a_source_that_bridges_two_same_day_steps_makes_them_one():
    state = {"timeline": [event("one", "2026-08-31", "designated", source_ids=["a"]), event("two", "2026-08-31", "designated", source_ids=["b"]),
                          event("bridge", "2026-08-31", "launched", source_ids=["a", "b"])]}
    assert [(s["id"], sorted(s["also"])) for s in display.setup_steps(state, union)] == [("one", ["bridge", "two"])]
    apart = {"timeline": [event("one", "2026-08-31", "designated", source_ids=["a"]), event("two", "2026-08-31", "designated", source_ids=["b"])]}
    assert [s["id"] for s in display.setup_steps(apart, union)] == ["one", "two"]


def test_a_merged_step_keeps_its_leading_events_actor_or_none():
    state = {"timeline": [event("set", "2026-08-31", "designated", source_ids=["a"]), event("work", "2026-08-31", "launched", source_ids=["a"], by="Minister")]}
    (step,) = display.setup_steps(state, union)
    assert step["id"] == "set" and "by" not in step


def test_every_timeline_step_shows_the_status_in_effect_after_it(next_data):
    """Owner, 16 Dec 2026 (item 24): no neutral dots; each step carries the status after it, so the last one is the record's."""
    lists = display.state_page_lists(next_data)
    statuses = set(next_data["dataset"]["status_definitions"])
    for j in next_data["jurisdictions"]:
        steps = lists.get(j["id"], {}).get("steps", [])
        assert all(step["status"] in statuses for step in steps), j["id"]
        if steps and j["timeline"][-1]["id"] in (steps[-1]["id"], *steps[-1]["also"]):
            assert steps[-1]["status"] == j["status"], j["id"]


def test_named_steps_are_labelled_from_the_name_history():
    """Owner, 16 Dec 2026 (item 29): a later name is a rename, a first name before set-up a predecessor, from set-up on the first name."""
    jurisdiction = {"timeline": [
        {"id": "first", "date": "2023-04-24", "event": "named"}, {"id": "set", "date": "2023-11-02", "event": "designated"},
        {"id": "again", "date": "2025-02-14", "event": "named"}]}
    institute = {"names": [{"name": "Task Force", "event": "first"}, {"name": "Institute", "event": "set"}, {"name": "Security Institute", "event": "again"}]}
    assert display.named_kinds(jurisdiction, [institute]) == {"first": "predecessor", "again": "renamed"}  # the designation gives a name too, but keeps its own label
    jurisdiction["timeline"][0]["date"] = "2023-11-02"  # a first name on the set-up day is the institute's own
    assert display.named_kinds(jurisdiction, [institute])["first"] == "first_name"


def test_a_named_event_states_the_name_it_gives(next_data):
    data = copy.deepcopy(next_data)
    assert method_checks.check_named_events(data) == []
    gb = next(j for j in data["jurisdictions"] if j["id"] == "GB")
    rename = next(e for e in gb["timeline"] if e["id"] == "gb-2025-mandate-changed")
    rename["short"] = "Government renames the institute and announces a criminal misuse team."
    assert any("must state the name" in e for e in method_checks.check_named_events(data))
    del next(i for i in data["institutes"] if i["id"] == "gb-aisi")["names"][-1]
    assert any("gives no name" in e for e in method_checks.check_named_events(data))


def test_output_sources_name_only_the_entry_a_source_belongs_to(next_data):
    """Owner, 16 Dec 2026 (item 28): News refers back to a Publications entry through the sources only that entry cites."""
    lists = display.state_page_lists(next_data)
    jp = lists["JP"]["output_sources"]
    assert jp.get("fix-output-jp-entry-29") == "crosswalk-1"
    assert "catalogue-jp-index" not in jp  # the catalogue page is shared by many entries
    listed = {row["lineage"] for row in lists["JP"]["publications"]}
    assert set(jp.values()) <= listed
    # Two institutes of one state citing one source for different listed entries: the source names neither.
    data = copy.deepcopy(next_data)
    first = next(i for i in data["institutes"] if i["id"] == "jp-aisi")
    second = copy.deepcopy(first)
    second["id"] = "jp-second"
    data["institutes"].append(second)
    rows = display.state_page_lists(data)["JP"]["publications"]
    second_lineages = {row["lineage"] for row in rows if row["institute_id"] == "jp-second"}
    assert second_lineages  # the copy's entries are listed too
    assert "fix-output-jp-entry-29" not in display.state_page_lists(data)["JP"].get("output_sources", {})


def test_a_linked_budget_folds_into_its_event_line():
    # One vote adopts the budget and sets the status: the funding record names the event, so one line (owner, 17 Dec 2026).
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(kind="commitment", source_ids=["vote"])]
    data["institutes"][0]["funding"] = [budget(commitment="adopted", source_ids=["vote", "bill"], announced_in="status")]
    (group,) = collect(data)
    assert group["items"] == ["timeline:GB:status"] and group["line_kinds"] == ["status"]
    assert display.check_news_lines(data) == []


def test_an_unlinked_budget_sharing_a_source_stays_a_line_and_is_refused():
    # A shared source is not a shared act: without announced_in nothing folds, and the check names the pair.
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(kind="commitment", source_ids=["vote"])]
    data["institutes"][0]["funding"] = [budget(commitment="adopted", source_ids=["vote"])]
    assert collect(data)[0]["line_kinds"] == ["status", "budget"]
    assert display.check_news_lines(data) == [
        "timeline:GB:status and funding:gb-test:budget: two News lines for GB on 2026-10-01 cite the same source; "
        f"one act is said once ({display.NEWS_RULE})"]
    # No shared source: two acts on one day, two lines, no error.
    data["institutes"][0]["funding"][0]["source_ids"] = ["bill"]
    assert collect(data)[0]["line_kinds"] == ["status", "budget"] and display.check_news_lines(data) == []


def test_a_dangling_or_misdated_announced_in_is_refused():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event(kind="commitment", source_ids=["vote"])]
    data["institutes"][0]["funding"] = [budget(commitment="adopted", source_ids=["vote"], announced_in="missing")]
    assert f"funding:gb-test:budget: announced_in 'missing' names no timeline event of GB ({display.NEWS_RULE})" in display.check_news_lines(data)
    data["institutes"][0]["funding"][0].update(announced_in="status", decision_date="2026-09-30")
    assert any("announced_in 'status' is dated 2026-10-01, the decision_date 2026-09-30" in error
               for error in display.check_news_lines(data))
    # A partial date keeps its own News line, so a link there could never fold: refused even when both dates match.
    data["jurisdictions"][0]["timeline"][0]["date"] = "2026-10"
    data["institutes"][0]["funding"][0]["decision_date"] = "2026-10"
    assert any("announced_in needs a full decision_date" in error for error in display.check_news_lines(data))


def test_two_lines_of_one_act_are_refused():
    data = sample()
    data["institutes"][0]["funding"] = [budget("a", source_ids=["vote"]), budget("b", amount=30_000_000, source_ids=["vote"])]
    assert display.check_news_lines(data) == [
        "funding:gb-test:a and funding:gb-test:b: two News lines for GB on 2026-10-01 cite the same source; one act is said "
        f"once ({display.NEWS_RULE})"]


def test_agreements_with_different_counterparties_are_separate_acts():
    data = sample()
    data["institutes"][0]["agreements"] = [agreement("a", counterparty="Lab A", source_ids=["release"]),
                                           agreement("b", counterparty="Lab B", source_ids=["release"])]
    assert display.check_news_lines(data) == []
    data["institutes"][0]["agreements"][1]["counterparty"] = "Lab A"
    assert any("one act is said once" in error for error in display.check_news_lines(data))


def test_timeline_events_with_different_codes_are_separate_acts():
    data = sample()
    data["jurisdictions"][0]["timeline"] = [event("d", kind="designated", source_ids=["launch"]),
                                            event("l", kind="launched", source_ids=["launch"])]
    assert display.check_news_lines(data) == []
    data["jurisdictions"][0]["timeline"][1]["event"] = "designated"
    assert any("one act is said once" in error for error in display.check_news_lines(data))
