"""State documents and their root-relative links, without a browser."""

import ast
import hashlib
import html
import importlib
import json
import re
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from scripts import agent_files, display, preview, state_pages
from scripts.wordmark import WORDMARK_HTML


SITE_SOURCE = '''<!doctype html><html><head><title>Tracker</title>
<script id="theme-boot">document.documentElement.setAttribute("data-js", "");</script>
<link rel="preload" href="assets/fonts/example.woff2" as="font" type="font/woff2" crossorigin>
<style>/* Source-only design notes. */
@font-face { src: url(assets/fonts/example.woff2); }
.quoted { src: url("assets/fonts/quoted.woff2"); }
.single { src: url('assets/fonts/single.woff2'); }
.remote { background: url(https://example.org/image.svg); }
</style></head><body><h1>Tracker heading</h1></body></html>'''


def render_record(record, *, state=True, sources=False, peers=None):
    """Run the actual card and state adapter with a small DOM, without Chrome."""
    source = (Path(__file__).parents[1] / "site/index.html").read_text()

    def function(name):
        start = source.index("  function " + name + "(")
        line = source[start:source.index("\n", start)]
        return line if line.endswith("}") else source[start:source.index("\n  }", start) + 4]

    helpers = "\n".join(function(name) for name in (
        "sourceFooter", "correctionUrl", "correctionLink", "instituteCard", "negativeCard", "recordCard", "renderStates", "statusMark", "statusSwatch", "statusDrawing", "svgEl",
        "statePeers", "stateBodyLines", "functionMark", "instituteFields", "selectedRecord", "hostShort", "missing", "statusSince", "qualified",
    ))
    from page_helpers import currency_helpers

    helpers += currency_helpers(source)
    helpers += source[source.index("  var ACTIVITY_WORDS ="):source.index("  var HOW_WORDS =")]
    for prefix in ("  var LABEL =", "  var STATUS_CONF =", "  var FUNCTION_WORDS =", "  var LEGAL_FORM =", "  var BASIS =", "  var HOST =", "  var MISSING =", "  var MISSING_TIP ="):
        helpers += "\n" + next(line for line in source.splitlines() if line.startswith(prefix))
    script = r'''
const payload = JSON.parse(require('fs').readFileSync(0, 'utf8'));
function esc(s) { return String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('"', '&quot;'); }
function el(tag, cls, text) {
  const n = {tag, className:cls || '', dataset:{}, attrs:{}, children:[], parent:null,
    setAttribute(k,v) { this.attrs[k]=v; }, getAttribute(k) { return this.attrs[k] || null; },
    removeAttribute(k) { delete this.attrs[k]; },
    appendChild(c) { c.remove(); c.parent=this; this.children.push(c); return c; },
    append(...nodes) { nodes.forEach(c=>this.appendChild(c)); },
    replaceChildren(...nodes) { this.children.forEach(c=>c.parent=null); this.children=[]; this.append(...nodes); },
    remove() { if(this.parent) { this.parent.children=this.parent.children.filter(c=>c!==this); this.parent=null; } },
    replaceWith(c) { const p=this.parent, i=p.children.indexOf(this); this.remove(); c.remove(); p.children.splice(i,0,c); c.parent=p; },
    insertBefore(c,other) { c.remove(); c.parent=this; this.children.splice(this.children.indexOf(other),0,c); },
    matches(selector) { const [tag,...classes]=selector.split('.'); return (!tag || this.tag===tag) && classes.every(c=>this.classList.contains(c)); },
    querySelector(selector) { return this.children.find(c=>c.matches(selector.replace(':scope > ', ''))) || null; },
    querySelectorAll(selector) { return selector===':scope > .row' ? this.children.filter(c=>c.matches('.row')) : []; },
    get parentNode() { return this.parent; },
    get childNodes() { return this.children; }, get lastElementChild() { return this.children.at(-1); },
    get textContent() { return this.children.map(c=>c.textContent).join(''); },
    set textContent(s) { this.replaceChildren({textContent:String(s), parent:null, remove(){}, get outerHTML(){return esc(this.textContent);}}); },
    get outerHTML() {
      const attrs={...this.attrs}; if(this.className) attrs.class=this.className;
      for(const k of ['id','href','title']) if(this[k]) attrs[k]=this[k];
      for(const [k,v] of Object.entries(this.dataset)) attrs['data-'+k]=v;
      return '<'+tag+Object.entries(attrs).map(([k,v])=>' '+k+'="'+esc(v)+'"').join('')+'>'+this.children.map(c=>c.outerHTML).join('')+'</'+tag+'>';
    },
    get classList() { return {contains:c=>this.className.split(' ').includes(c)}; }
  };
  if(text!=null) n.textContent=text; return n;
}
const document={createElementNS:(_,tag)=>el(tag), createTextNode:s=>{const n=el('span');n.textContent=s;return n;}};
const j={summary:'First sentence. Further detail.', check:{last_checked:'2026-11-25'}, ...payload.record, source_ids:payload.sources?['source']:[]};
const STATE_PAGES=payload.state, SOURCE_ORDERS={}, TRACK={};
const m={as_of:'2026-11-25',repository:'https://example.org/repository',vocabularies:{function:{}}}, S={source:{}};
const window={}, ROOT=el('html'), entries=el('div');
const $=()=>entries, recordSetup=()=>({J:{[j.id]:j},I:{},S,m});
const glossify=()=>{}, glueCitations=()=>{}, instantTips=()=>{}, externalLinks=()=>{};
const findingText=j=>j.summary, firstSentence=s=>s.split('. ')[0]+'.', nonbreakingDates=s=>s;
const recordSources=r=>r?r.source_ids || []:[], citations=()=>()=>el('span'), fieldCitations=()=>[], citeTarget=n=>n;
const nonIdentifiedBodies=()=>[], howWeChecked=()=>null, factClaims=()=>[];
const fmtDate=s=>s, budgetCitations=()=>[], staffCitations=()=>[];
const dated=s=>el('time',null,s), advisory=j=>j.display && j.display.advisory;
const budgetValue=f=>el('span','budget-value',pageCurrency(f.display.value));
const staffValue=s=>s?el('span',null,s.display.total):null;
const foldClose=card=>card.appendChild(el('button','fold-close','Close'));
const stateDownload=()=>el('a','state-dl','JSON'), sourceList=()=>el('ol',null,'Source');
const separated=parts=>{const n=el('span');n.append(...parts.map(p=>typeof p==='string'?document.createTextNode(p):p));return n;};
''' + helpers + r'''
if (payload.peers) { const R={J:Object.fromEntries(payload.peers.jurisdictions.map(j=>[j.id,j])),I:Object.fromEntries(payload.peers.institutes.map(i=>[i.id,i])),m:payload.peers.dataset}; console.log(JSON.stringify({html:statePeers(j,payload.peers.ids,R).outerHTML})); }
else if (STATE_PAGES) { renderStates({}); console.log(JSON.stringify(window.renderState(j.id))); }
else console.log(JSON.stringify({html:recordCard(j,{},S,m,true).outerHTML}));
'''
    record = dict(record, page_path=agent_files.state_page(record["id"]))
    result = subprocess.run(["node", "-e", script], input=json.dumps({"record": record, "state": state, "sources": sources, "peers": peers}), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture
def published_state():
    return {
        "dataset": {
            "version": "2.1.0-dev", "as_of": "2026-11-25",
            "publisher": "Test publisher", "maintainers": [{"name": "Tester"}],
            "license": "CC BY 4.0", "license_note": "Quotations remain with their rights holders.",
            "doi": "10.5281/zenodo.123456",
            "citation": f'<Citation> & Compiled by Test & <Compiler>. {agent_files.PUBLIC_URL} https://doi.org/10.5281/zenodo.123456',
            "definition": "A test definition.", "status_definitions": {"established": "Established definition.", "none_identified": "None identified definition."},
        },
        "jurisdictions": [{
            "id": "GB", "name": 'Synthetic & <State>', "kind": "state",
            "europe_scope": True, "status": "established", "institute_id": "test-institute",
        }],
        "institutes": [{"id": "test-institute", "jurisdiction_id": "GB", "name": 'Synthetic & <Institute>'}],
    }


@pytest.fixture
def rendered_root(published_state):
    citation = html.escape(published_state["dataset"]["citation"])
    return f'''<html data-prerendered><body>
      <header><div class="topbar gutter" id="page-top"><div class="measure">{WORDMARK_HTML}</div></div></header>
      <main><p id="cite" class="cite running-text">{citation}</p></main>
      <footer class="gutter"><div class="measure"><div class="foot-id">{WORDMARK_HTML}<div id="foot">
        <p>Compiled by Tester · Code: MIT · <a href="method.html">Full method</a> · <a href="feed.xml">Follow updates</a></p>
        <p id="licence-note">Quotations remain with their rights holders.</p>
        <a href="#licence-note">Licence note</a><a href="#data">Data</a>
      </div></div></div></footer>
      <template id="page-template"><header><div class="topbar">Unrendered</div></header><footer>Unrendered</footer><p id="cite"></p></template>
    </body></html>'''


@pytest.fixture
def page_parts(monkeypatch, rendered_root):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    from scripts import prerender

    return prerender.state_page_parts(rendered_root)


@pytest.mark.parametrize(("value", "expected"), [
    ("https://example.org/x", "https://example.org/x"),
    ("http://example.org/x", "http://example.org/x"),
    ("mailto:editor@example.org", "mailto:editor@example.org"),
    ("data:image/svg+xml,example", "data:image/svg+xml,example"),
    ("//example.org/x", "//example.org/x"),
    ("/absolute.svg", "/absolute.svg"),
    ("#inside", "#inside"),
    ("#src-elsewhere", "../index.html#src-elsewhere"),
    ("method.html#rule", "../method.html#rule"),
    ("api/v2/jurisdictions/GB.json", "../api/v2/jurisdictions/GB.json"),
    ("assets/image.svg?v=abc", "../assets/image.svg?v=abc"),
])
def test_fix_depth(value, expected):
    soup = BeautifulSoup(state_pages.fix_depth(
        f'<article id="inside"><a href="{value}">Link</a><img src="{value}"></article>'
    ), "html.parser")
    assert soup.a["href"] == expected
    assert soup.img["src"] == expected


@pytest.mark.parametrize("with_institute", [True, False])
def test_state_page_metadata_and_links(published_state, page_parts, with_institute):
    record, = published_state["jurisdictions"]
    status = "Established" if with_institute else "None identified"
    if not with_institute:
        record.pop("institute_id")
        record.update(status="none_identified", europe_scope=False)
        published_state["institutes"] = []
    rendered = render_record(record)
    page = state_pages.render_state_page(published_state, "GB", rendered, SITE_SOURCE, "style.css?v=123", **page_parts)
    soup = BeautifulSoup(page, "html.parser")
    title = 'Synthetic & <State> | AI Security Institutes tracker'
    description = f'Synthetic & <State>: {status}'
    if with_institute:
        description += ', Synthetic & <Institute>'
    description += '. Record from the AI Security Institutes tracker, version 2.1.0-dev, data as of 25 November 2026.'
    assert soup.title.string == title
    for selector in ('meta[name="description"]', 'meta[property="og:description"]', 'meta[name="twitter:description"]'):
        assert soup.select_one(selector)["content"] == description
    canonical = agent_files.PUBLIC_URL + agent_files.state_page("GB")
    assert soup.select_one('link[rel="canonical"]')["href"] == canonical
    assert soup.select_one('meta[property="og:url"]')["content"] == canonical
    assert soup.select_one('meta[property="og:title"]')["content"] == title
    assert soup.select_one('meta[property="og:image:alt"]')["content"] == 'Tracker heading. Test publisher, compiled by Tester.'
    api = "../api/v2/jurisdictions/GB.json"
    assert soup.select_one('link[rel="alternate"][type="application/json"]')["href"] == api
    assert soup.select_one('a[download]')["href"] == api
    back = "../index.html#c-gb" if with_institute else "../index.html#world"
    assert soup.select_one(".navtitle")["href"] == back
    assert soup.find("a", string="See it on the tracker")["href"] == back
    assert soup.find("a", string="Full method")["href"] == "../method.html"
    links = soup.select('section[aria-labelledby="cite-share"] .state-links > a')
    assert [a.get_text() for a in links] == ["Download this record (JSON)", "Suggest a correction", "See it on the tracker", "Full method"]
    assert links[1]["href"] == rendered["correctionHref"]
    heading, = soup.select("h1")
    assert [h.get_text() for h in soup.select("h2")] == [f"Where {record['name']} stands", "The record", "What peers set up", "Cite and share"]
    assert [h.get_text() for h in soup.select("h3")] == ["How they are set up", "What their institutes do"]
    assert heading.get_text() == record["name"]
    assert soup.select_one("article.card")["aria-labelledby"] == heading["id"]
    assert soup.h1.find_next_sibling(class_="smark").get_text() == status
    assert soup.select_one(f".state-heading .smark .sw.st-{record['status']} svg circle")
    wordmark_url = BeautifulSoup(WORDMARK_HTML, "html.parser").a["href"]
    assert [a["href"] for a in soup.select("header .topbar a.wordmark, footer a.wordmark")] == [wordmark_url, wordmark_url]
    assert soup.select_one("header > :first-child").get("class") == ["topbar", "gutter"]
    assert not soup.select("#page-top")
    assert not soup.select("details.card, .top, .state-record-heading, h4.name")
    for node in soup.select("[aria-labelledby], [aria-describedby]"):
        for attribute in ("aria-labelledby", "aria-describedby"):
            for target in node.get(attribute, "").split():
                assert soup.find(id=target), (attribute, target)
    assert soup.select_one('link[rel="preload"]')["href"] == "../assets/fonts/example.woff2"
    assert soup.select_one('link[rel="icon"]')["href"] == "../favicon.svg"
    assert soup.select_one('link[rel="stylesheet"]')["href"] == "style.css?v=123"
    assert soup.select_one(".state-status").get_text() == status
    assert bool(soup.select_one(".state-answer")) is with_institute
    assert soup.select_one("#theme-boot")
    assert soup.select_one('section[aria-labelledby="record"] > .cards > .card')
    assert bool(soup.select_one(".cards.minis")) == (not with_institute)
    assert soup.select_one("#cite").string == state_pages.page_citation(published_state["dataset"], record)
    dataset, cited = published_state["dataset"], soup.select_one("#cite").string
    parts = [dataset["publisher"], record["name"], f"version {dataset['version']}", re.search(r"Compiled by [^.]+", dataset["citation"])[0],
             agent_files.PUBLIC_URL + agent_files.state_page(record["id"]), "https://doi.org/" + dataset["doi"]]
    places = [cited.find(part) for part in parts]
    assert -1 not in places and places == sorted(places), (parts, cited)  # every required part, in citation order
    assert soup.select_one(".state-print").has_attr("hidden")
    assert not soup.select('script[type="application/ld+json"]')
    for tag in soup.select('link[rel="canonical"], meta[property="og:url"], meta[property="og:image"], meta[name="twitter:image"], #cite, .state-address'):
        tag.decompose()
    remainder = str(soup)
    assert agent_files.PUBLIC_URL not in remainder
    assert published_state["dataset"]["doi"] not in remainder


def test_state_footer_is_rendered_root_footer_at_state_depth(published_state, rendered_root, page_parts):
    record, = published_state["jurisdictions"]
    page = BeautifulSoup(state_pages.render_state_page(
        published_state, "GB", render_record(record), SITE_SOURCE, "style.css", **page_parts,
    ), "html.parser")
    root = BeautifulSoup(rendered_root, "html.parser")
    footer = root.select_one("body > footer")
    assert str(page.footer) == state_pages.fix_depth(str(footer))
    assert page.footer.find("a", string="Licence note")["href"] == "#licence-note"
    assert page.footer.find("a", string="Data")["href"] == "../index.html#data"
    assert page.footer.find("a", string="Follow updates")["href"] == "../feed.xml"
    assert page.select_one("main #cite").get_text() == state_pages.page_citation(published_state["dataset"], record)
    marked = BeautifulSoup(preview.mark_html(
        str(page), agent_files.state_page("GB"),
        {"branch": "test", "commit": "a" * 40, "run_url": "https://example.org/run", "built": "2026-11-25T12:00:00Z", "as_of": "2026-11-25", "version": "2.1.0-dev"},
        "editor@example.org", ("../data/page.json", "../data/datapackage.json", "mark"),
    ), "html.parser")
    assert marked.select_one("#cite").get_text() == preview.NOTICE
    assert published_state["dataset"]["citation"] not in marked.get_text()


@pytest.mark.parametrize("data_ext", [True, False])
def test_inherited_fragments_remove_script_only_new_tab_attributes(published_state, page_parts, data_ext):
    record, = published_state["jurisdictions"]
    parts = {}
    for name, fragment in page_parts.items():
        soup = BeautifulSoup(fragment, "html.parser")
        if name == "citation":
            link = soup.new_tag("a", href="https://example.org/citation")
            soup.select_one("#cite").append(link)
        for link in soup.select("a"):
            link["aria-describedby"] = "opens-new-tab"
            link["aria-label"] = "Source, opens in a new tab"
            if data_ext:
                link["data-ext"], link["target"], link["rel"] = "1", "_blank", "noopener"
        if name == "footer":
            soup.select_one("a")["aria-describedby"] = "licence-note opens-new-tab"
        parts[name] = str(soup)
    page = BeautifulSoup(state_pages.render_state_page(
        published_state, "GB", render_record(record), SITE_SOURCE, "style.css", **parts,
    ), "html.parser")
    assert not page.select('[data-ext], [target], [rel="noopener"], [aria-describedby~="opens-new-tab"]')
    assert not page.select('[aria-label$="opens in a new tab"]')
    assert page.select_one("footer a.wordmark")["aria-describedby"] == "licence-note"


@pytest.mark.parametrize(("kind", "europe", "status", "anchor"), [
    ("supranational", False, "none_identified", "c-gb"),
    ("state", True, "none_identified", "c-gb"),
    ("state", False, "none_identified", "world"),
    ("state", False, "established", "c-gb"),
])
def test_back_link_and_page_data_share_card_rule(published_state, page_parts, kind, europe, status, anchor):
    record, = published_state["jurisdictions"]
    record.update(kind=kind, europe_scope=europe, status=status)
    published_state["sources"] = []
    page = json.loads(display.page_data(published_state))["jurisdictions"]
    shown, = page
    assert shown["card"] is (anchor != "world")
    assert shown["page_path"] == agent_files.state_page("GB")
    assert "card" not in record and "page_path" not in record
    soup = BeautifulSoup(state_pages.render_state_page(published_state, "GB", render_record(record), SITE_SOURCE, "style.css", **page_parts), "html.parser")
    assert soup.select_one(".navtitle")["href"] == "../index.html#" + anchor
    assert soup.find("a", string="See it on the tracker")["href"] == "../index.html#" + anchor


def test_state_style_fonts_and_print():
    style = state_pages.state_style(SITE_SOURCE)
    assert 'url(../assets/fonts/example.woff2)' in style
    assert 'url("../assets/fonts/quoted.woff2")' in style
    assert "url('../assets/fonts/single.woff2')" in style
    assert 'url(https://example.org/image.svg)' in style
    assert 'Source-only design notes' not in style
    assert '@media print' in style
    assert 'details::details-content' in style
    assert 'break-inside: avoid' in style


def test_write_state_pages_sizes_and_shared_style(tmp_path, published_state, page_parts):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/aisi.json").write_text(json.dumps(published_state), encoding="utf-8")
    record, = published_state["jurisdictions"]
    rendered = {"GB": render_record(record)}
    report = state_pages.write_state_pages(tmp_path, rendered, SITE_SOURCE, **page_parts)
    style = (tmp_path / state_pages.STYLE).read_bytes()
    path = agent_files.state_page("GB")
    page = (tmp_path / path).read_bytes()
    assert report == {"pages": 1, "bytes": {path: len(page)}, "style_bytes": len(style)}
    soup = BeautifulSoup(page, "html.parser")
    assert soup.select_one('link[rel="stylesheet"]')["href"] == "style.css?v=" + hashlib.sha256(style).hexdigest()[:10]


@pytest.mark.parametrize("status", ["none_identified", "established"])
@pytest.mark.parametrize("sources", [False, True])
def test_card_page_links_and_plain_state_record(published_state, status, sources):
    record, = published_state["jurisdictions"]
    record["status"] = status
    long = BeautifulSoup(render_record(record, state=False, sources=sources)["html"], "html.parser")
    own = BeautifulSoup(render_record(record, sources=sources)["html"], "html.parser")
    assert long.select_one(".card")["id"] == own.select_one(".card")["id"] == "c-gb"
    assert long.select_one(".card")["aria-labelledby"] == ("c-gb-name" if status == "none_identified" else "c-gb-name c-gb-status")
    assert long.select_one("h4.name").get_text() == record["name"]
    path = agent_files.state_page("GB")
    assert len(long.select(f'a[href="{path}"]')) == (1 if status == "none_identified" else 2)
    assert not own.select(f'a[href="{path}"], details.card, .fold-close')
    assert own.select_one("article.card")
    assert not own.select("h4.name, .top, .state-record-heading, [aria-labelledby]")
    assert not own.select("#c-gb-name, #c-gb-status")
    open_links = long.find_all("a", string="Open page")
    assert not own.find_all("a", string="Open page")
    if status == "none_identified":
        assert not open_links
        assert not long.select("summary a")
        after = [a.get_text() for a in long.select(".source-after a")]
        assert "Page for " + record["name"] in after
        assert after[-1] == "Suggest a correction" or "Suggest a correction" not in after  # the correction link stays last (its hit area)
        assert bool(long.select_one("details.srcs .source-after")) == sources
        assert not own.select(".find")  # the open card shows the whole finding once, not its preview
        assert own.select_one("article.card > p").get_text() == "First sentence. Further detail."
        assert long.select_one("details.card > summary > h4.name")
    else:
        assert "Status" in [n.get_text() for n in long.select(".row .k")]
        assert "Status" not in [n.get_text() for n in own.select(".row .k")]
        assert not own.select("a.state-dl")
        open_link, = open_links
        assert open_link["href"] == path
        assert open_link["aria-label"] == "Open page for " + record["name"]
        assert not open_link.has_attr("title") and not open_link.has_attr("data-tip")
        assert open_link.find_next_sibling() is long.select_one(".top > a.state-dl")
        assert long.select_one("h4.name a").get_text() == record["name"]
        assert long.select_one("h4.name a")["href"] == path
        assert long.select_one("h4.name")["title"] == record["name"]


def test_address_rule_controls_paths_depth_style_and_preview(monkeypatch, tmp_path, published_state, page_parts):
    preview = ast.parse((Path(__file__).parents[1] / "scripts/check_preview.py").read_text())
    changed = next(node for node in preview.body if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "CHANGED_FILES" for target in node.targets))

    with monkeypatch.context() as patch:
        patch.setattr(agent_files, "STATE_PAGE", "places/records/{code}.html")
        importlib.reload(state_pages)
        try:
            assert agent_files.state_page("gB") == "places/records/gb.html"
            assert state_pages.DEPTH == "../../"
            assert state_pages.STYLE == "places/records/style.css"
            files = eval(compile(ast.Expression(changed.value), "check_preview.py", "eval"), {"state_page": agent_files.state_page})
            assert "places/records/*.html" in files
            test_write_state_pages_sizes_and_shared_style(tmp_path, published_state, page_parts)
            assert "url(../../assets/fonts/example.woff2)" in state_pages.state_style(SITE_SOURCE)
            page = BeautifulSoup((tmp_path / agent_files.state_page("GB")).read_text(), "html.parser")
            assert page.select_one(".navtitle")["href"] == "../../index.html#c-gb"
            assert page.footer.find("a", string="Full method")["href"] == "../../method.html"
        finally:
            patch.undo()
            importlib.reload(state_pages)


@pytest.mark.parametrize("mode", [None, "all", "none"])
def test_prerender_defaults_to_every_record(monkeypatch, tmp_path, published_state, rendered_root, page_parts, mode):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    from scripts import prerender

    (tmp_path / "data").mkdir()
    (tmp_path / "data/aisi.json").write_text(json.dumps(published_state))
    (tmp_path / "index.html").write_text(SITE_SOURCE)
    captured = []
    inherited = []

    def render(dist, chrome, record_ids):
        captured.append(record_ids)
        return prerender.RenderedPages(rendered_root, 0, {}, 0, [])

    def write(*args, **kwargs):
        inherited.append(kwargs)
        return {"pages": 0, "bytes": {}, "style_bytes": 0}

    monkeypatch.setattr(sys, "argv", ["prerender.py", "--dist", str(tmp_path)] + (["--state-pages", mode] if mode else []))
    monkeypatch.setattr(prerender, "find_chrome", lambda: "fixture-chrome")
    monkeypatch.setattr(prerender, "browser_slot", lambda *a, **k: nullcontext())
    monkeypatch.setattr(prerender, "render_pages", render)
    monkeypatch.setattr(prerender, "split_map", lambda text, dist: text)
    monkeypatch.setattr(prerender, "write_state_pages", write)
    assert prerender.main() == 0
    assert captured == [() if mode == "none" else ("GB",)]
    assert inherited == ([] if mode == "none" else [page_parts])


@pytest.fixture
def peer_data():
    states = [
        {"id": "OWN", "name": "Own state", "status": "planned", "institute_id": "own"},
        {"id": "B", "name": "Beta", "status": "proposed", "europe_scope": True, "institute_id": "beta"},
        {"id": "A", "name": "Alpha", "status": "established", "europe_scope": True, "institute_id": "alpha"},
        {"id": "N", "name": "Network peer", "status": "planned", "institute_id": "network"},
        {"id": "O", "name": "Other", "status": "established", "institute_id": "other"},
        {"id": "EU", "name": "European Union", "status": "established", "kind": "supranational", "institute_id": "eu-ai-office"},
    ]
    for state in states:
        state.setdefault("kind", "state")
        state["page_path"] = agent_files.state_page(state["id"])
        state["display"] = {}
        state["memberships"] = [{"body": "intl-network"}] if state["id"] in ("OWN", "A", "N", "EU") else [{"body": "unrelated-network"}]
    return {"jurisdictions": states, "institutes": [
        {"id": j["institute_id"], "jurisdiction_id": j["id"], "name": j["name"] + " institute", "display": {}, "functions": []} for j in states
    ], "dataset": {"vocabularies": {"function": {
        "testing": {"label": "Testing", "summary": "Runs tests", "group": "Science"},
        "policy": {"label": "Policy", "summary": "Advises", "group": "Policy"},
        "research": {"label": "Research", "summary": "Does research", "group": "Science"},
        "retired": {"label": "Old", "summary": "Retired", "group": "Science", "deprecated": True},
    }}}}


@pytest.mark.parametrize("europe, eu, network, expected", [
    (True, False, True, ["own", "alpha", "beta"]),
    (True, True, True, ["own", "alpha", "beta", "eu-ai-office"]),
    (False, False, True, ["own", "alpha", "eu-ai-office", "network"]),
    (False, False, False, ["own", "alpha", "eu-ai-office", "other"]),
])
def test_peer_rule(peer_data, europe, eu, network, expected):
    state = next(j for j in peer_data["jurisdictions"] if j["id"] == "OWN")
    state.update(europe_scope=europe, eu_member=eu)
    if not network:
        state["memberships"] = [{"body": "unrelated-network"}]
    assert state_pages.peer_set(peer_data, "OWN")[0] == expected
    peer_data["jurisdictions"].reverse()
    peer_data["institutes"].reverse()
    assert state_pages.peer_set(peer_data, "OWN")[0] == expected
    state.pop("institute_id")
    peer_data["institutes"] = [i for i in peer_data["institutes"] if i["id"] != "own"]
    assert state_pages.peer_set(peer_data, "OWN")[0] == expected[1:]


@pytest.mark.parametrize("optional", [False, True])
def test_next_step_and_standing_rows(published_state, page_parts, optional):
    record, = published_state["jurisdictions"]
    record.update(status_confidence="medium", status_since="2024-01", check={"last_checked": "2026-10-01", "passes": [{"date": "2026-11-03"}, {"date": "2026-11-01"}]}, next_check={"date": "2027-01-01", "reason": "PRIVATE reason"},
                  display={"latest_development": {"date": "2026-11-20", "texts": ["First update.", "Do not repeat."]}})
    record["pending_step"] = {"step": 'Adopt <policy> & publish', "decider": "Cabinet & ministry", "source_ids": ["pending"]}
    if optional:
        record["pending_step"].update(instrument="draft_policy", expected="2027-01")
    published_state["sources"] = [{"id": "pending", "title": "Government <source>", "url": "https://example.org/source?a=1&b=2", "access_note": "PRIVATE access"}]
    rendered = render_record(record)
    page = BeautifulSoup(state_pages.render_state_page(published_state, "GB", rendered, SITE_SOURCE, "style.css", **page_parts), "html.parser")
    rows = {r.select_one(".k").text: r.select_one(".v") for r in page.select(".state-rows .row")}
    assert list(rows) == ["This means", "What we count", "Next step", "Latest", "Confidence", "Checked"]
    assert rows["Next step"].get_text().startswith('Adopt <policy> & publish; Cabinet & ministry')
    assert ("draft policy; expected January 2027" in rows["Next step"].text) is optional
    assert rows["Next step"].a["href"] == published_state["sources"][0]["url"]
    assert rows["Next step"].a.text == "Government <source>"
    assert not rows["Next step"].find("policy")
    assert rows["Latest"].text == "20 November 2026: First update."
    assert rows["Confidence"].text == "Medium: " + rendered["confidence"]
    assert rows["Checked"].text == "Last full check by 1 October 2026; latest search pass 3 November 2026; next check by 1 January 2027"
    assert page.select_one(".state-status").text == "Established since January 2024 · medium confidence"
    assert "PRIVATE" not in page.get_text()
    del record["pending_step"]
    rows = BeautifulSoup(state_pages.standing_rows(published_state["dataset"], record, rendered, []), "html.parser")
    assert rows.find("div", string="Next step").find_next_sibling().text == "None on record. The tracker records a next step only where a primary source names it."


@pytest.mark.parametrize("part, expected", [
    ({}, None),
    ({"check": {"last_checked": "2026-01-01"}}, "Last full check by 1 January 2026"),
    ({"check": {"passes": [{"date": "2026-02-01"}]}}, "latest search pass 1 February 2026"),
    ({"next_check": {"date": "2026-03-01"}}, "next check by 1 March 2026"),
])
def test_checked_parts_are_optional(published_state, part, expected):
    record, = published_state["jurisdictions"]
    record.update(part)
    soup = BeautifulSoup(state_pages.standing_rows(published_state["dataset"], record, {}, []), "html.parser")
    label = soup.find("div", class_="k", string="Checked")
    assert (label.find_next_sibling().text if label else None) == expected
    assert not soup.find("div", class_="k", string="Confidence")


@pytest.mark.parametrize("level, shown", [("high", False), ("medium", True), ("low", True)])
def test_state_confidence_uses_page_wording(published_state, level, shown):
    record, = published_state["jurisdictions"]
    record["status_confidence"] = level
    rendered = render_record(record)
    soup = BeautifulSoup(state_pages.standing_rows(published_state["dataset"], record, rendered, []), "html.parser")
    label = soup.find("div", class_="k", string="Confidence")
    assert bool(label) is shown
    if shown:
        assert label.find_next_sibling().text == level.capitalize() + ": " + rendered["confidence"]


@pytest.mark.parametrize("own", [True, False])
def test_peers_tables_and_borderline_lines(peer_data, own):
    state = next(j for j in peer_data["jurisdictions"] if j["id"] == "OWN")
    state.update(europe_scope=True, eu_member=True)
    state["related_bodies"] = [{"id": "body", "name": "Body <one>"}, {"id": "second", "name": "Second body"}]
    state["claims"] = [
        {"kind": "function", "body_id": "body", "code": "testing", "basis": "activity"},
        {"kind": "function", "body_id": "body", "code": "policy", "basis": "mandate"},
        {"kind": "function", "body_id": "second", "code": "testing", "basis": "mandate"},
        {"kind": "function", "body_id": "body", "code": "research", "basis": "activity", "expired": True},
        {"kind": "function", "body_id": "unrelated", "code": "research", "basis": "activity"},
        {"kind": "development", "body_id": "body", "code": "research", "basis": "activity"},
    ]
    if not own:
        state.pop("institute_id")
        peer_data["institutes"] = [i for i in peer_data["institutes"] if i["id"] != "own"]
    alpha = next(i for i in peer_data["institutes"] if i["id"] == "alpha")
    alpha.update(legal_form="unit_in_existing_body", host="Ministry", functions=[{"code": "testing", "value": "both"}, {"code": "policy", "value": "mandate"}, {"code": "research", "value": "not_found"}])
    alpha["display"] = {"budget": "fund", "funding_records": {"fund": {"display": {"value": "GBP 20m"}}}, "staff": "staff", "staff_records": {"staff": {"display": {"total": "50"}}}}
    peer_data["ids"] = state_pages.peer_set(peer_data, "OWN")[0]
    soup = BeautifulSoup(render_record(state, peers=peer_data)["html"], "html.parser")
    setup, matrix = soup.select("table")
    assert [th.text for th in setup.select("thead th")] == ["State and institute", "Status", "Set up as", "Budget, as published", "Staff"]
    assert [a["href"] for a in setup.select("tbody th a")] == [agent_files.state_page(next(i["jurisdiction_id"] for i in peer_data["institutes"] if i["id"] == iid)) for iid in peer_data["ids"]]
    assert "Unit in an existing body (Ministry)" in setup.text and "£20m" in setup.text
    assert "Not published" in setup.text
    assert bool(setup.select("tr.state-own")) is own
    assert bool(matrix.select("thead .state-own")) is own
    assert [r.text for r in matrix.select(".state-group")] == ["Science", "Policy"]
    assert "Old" not in matrix.text
    assert matrix.select(".fn-activity") and matrix.select(".fn-mandate")
    lines = [n.text for n in matrix.select(".state-body-line")]
    assert lines == ([] if own else ["Own state: Body <one>, active", "Own state: Second body, on record", "Own state: Body <one>, on record"])
    assert ("makes no claim about Own state" in soup.text) is (not own)
    assert [li.text for li in soup.select(".state-legend li")] == ["Active", "Assigned", "Blank: no public text found; it may still be done"]
    assert not soup.select(".cn, .cites")
