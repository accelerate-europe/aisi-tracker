"""State documents and their root-relative links, without a browser."""

import ast
import hashlib
import html
import importlib
import json
import posixpath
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
</style></head><body><h1>Tracker heading</h1>
<dialog class="palette" id="palette" aria-label="Find"><input id="palette-q"></dialog><script>
(function () {
  var before = 1;
  // shared-script:start
  // A whole-line comment is dropped.
  function $(id) { return document.getElementById(id); } // kept
  // shared-script:end
  var after = 2;
})();
</script></body></html>'''


def render_record(record, *, sources=False):
    """Run the actual record renderer and state adapter with a small DOM, without Chrome."""
    source = (Path(__file__).parents[1] / "site/index.html").read_text()

    def function(name):
        start = source.index("  function " + name + "(")
        line = source[start:source.index("\n", start)]
        return line if line.endswith("}") else source[start:source.index("\n  }", start) + 4]

    helpers = "\n".join(function(name) for name in (
        "sourceFooter", "appendUncited", "correctionUrl", "correctionLink", "instituteCard", "negativeCard", "recordCard", "renderStates", "statusMark", "statusSwatch", "statusDrawing", "svgEl", "statusSince", "statusSources", "statusWord", "namedBodySources", "unique", "closestBodyInSummary", "reasonForSummary", "authorityOrder", "bodyClaims", "shownLead", "hasFundingRecords", "stateRowOrder",
    ))
    # The row orders, as the page declares them.
    helpers = "\n".join(line for line in source.splitlines() if line.startswith(("  var STATE_KEY = ", "  var STATUS_DEFS = ", "  var SINCE = "))) + "\n" + helpers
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
    matches(selector) { const [tag,...classes]=selector.split('.'); return (!tag || this.tag===tag) && classes.every(c=>this.classList.contains(c)); },
    querySelector(selector) { return this.children.find(c=>c.matches(selector.replace(':scope > ', ''))) || null; },
    querySelectorAll() { return []; },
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
const j={display:{}, ...payload.record, summary:'First sentence. Further detail.', check:{last_checked:'2026-11-25'}, source_ids:payload.sources?['source']:[]};
const STATE_PAGES=true, SOURCE_ORDERS={}, TRACK={}, LABEL={established:'Established',none_identified:'None identified'};
const m={as_of:'2026-11-25',repository:'https://example.org/repository'}, S={source:{}};
const window={}, ROOT=el('html'), entries=el('div');
const $=()=>({closest:()=>({querySelector:()=>entries})}), recordSetup=()=>({J:{[j.id]:j},I:{},S,m});
const enhance=()=>{}, savedLinks=()=>{}, stateParts=()=>({}); // this record has no institute and no developments: no parts
// statePage() moves the finished record's parts with real selectors, which this small DOM does not have: the gate reads its
// result on every built page (check_state_pages). Here the record passes through whole, so the frame around it is tested.
const statePage=(j,card,m)=>({head:'<div class="state-head" id="'+card.id+'"><p class="state-status">'+LABEL[j.status]+'</p><p class="small state-checkline">Data as of</p></div>',
  sections:[{id:'record',nav:'Record',title:'Record & <more>',html:card.outerHTML.replace(' id="'+card.id+'"','')}],
  status:LABEL[j.status], sentence:'No AI security institute identified', stop:statusSwatch(j.status).outerHTML, correctionHref:correctionLink(j,m).href});
const citedOrder=()=>[]; // this record cites nothing
const shownFinding=j=>({text:j.summary, ids:[]}), findingText=j=>j.summary, firstSentence=s=>s.split('. ')[0]+'.', nonbreakingDates=s=>s;
const recordSources=r=>r?r.source_ids || []:[], citations=()=>()=>el('span'), fieldCitations=()=>[], citeTarget=n=>n;
const nonIdentifiedBodies=()=>[], howWeChecked=()=>null, writtenNote=()=>null, statusNote=()=>null;
const sourceList=()=>el('ol',null,'Source');
const separated=parts=>{const n=el('span');n.append(...parts);return n;};
const qualified=value=>value, statusQualifiers=()=>[], SHOWN_LABEL={}, prose=s=>s;
''' + helpers + r'''
renderStates({jurisdictions:[j]}); console.log(JSON.stringify(window.renderState(j.id)));
'''
    record = dict(record, page_path=agent_files.state_page(record["id"]))
    result = subprocess.run(["node", "-e", script], input=json.dumps({"record": record, "sources": sources}), text=True, capture_output=True)
    assert result.returncode == 0, result.stderr[-2000:]
    return json.loads(result.stdout)


@pytest.fixture
def published_state():
    return {
        "dataset": {
            "version": "2.1.0-dev", "as_of": "2026-11-25",
            "publisher": "Test publisher", "maintainers": [{"name": "Tester"}],
            "license": "CC BY 4.0", "license_note": "Quotations remain with their rights holders.",
            "doi": "10.5281/zenodo.123456",
            "citation": f'<Citation> & {agent_files.PUBLIC_URL} https://doi.org/10.5281/zenodo.123456',
            "status_definitions": {"established": "Created.", "planned": "Committed.", "none_identified": "None found."},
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
    description = f'Synthetic & <State>: {status if with_institute else rendered["sentence"]}'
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
    assert soup.select_one('a[download$=".json"]')["href"] == api
    # Back to the top of the tracker's page, and to its first comparison, from the bar and the foot (owner, 22 Dec 2026).
    assert soup.select_one(".navtitle")["href"] == soup.find("a", string="Main page")["href"] == "../index.html"
    assert [a["href"] for a in soup.find_all("a", string="Compare the institutes")] == ["../index.html#functions"] * 2
    assert soup.find("a", string="Full method")["href"] == "../method.html"
    links = soup.select("main #cite-section > .state-actions > a")
    listed = ["All states"] if agent_files.state_pages_listed() else []  # listed, the foot links to the table of all states
    assert [a.get_text() for a in links] == ["Download as PDF", "Download this record (JSON)", "Suggest a correction", "Main page", "Compare the institutes", *listed, "Full method"]
    if listed:
        assert links[5]["href"] == "../index.html#world"
    # The PDF stands in the head too, on the line with the date of the data.
    assert [a["href"] for a in soup.select("header .state-head > .state-checkline > a[download]")] == ["gb.pdf"]
    assert links[0]["href"] == posixpath.basename(agent_files.state_pdf("GB")) and links[2]["href"] == rendered["correctionHref"]
    # The foot line of every printed sheet and the line at the head of the first, as the CSS strings that the print section reads.
    assert soup.html["style"].startswith(f"--print-name: 'AI safety and security institutions: {record['name']} \u00b7 ")
    assert "; --print-version: 'AI Security Institutes tracker, version 2.1.0-dev" in soup.html["style"]
    assert soup.select_one(".state-kind").get_text() == "AI safety and security institutions" and soup.select_one(".state-kind + h1#state-name")  # the same words above the name
    heading, *sections = soup.select("h1, h2, h3, h4, h5, h6")
    assert heading.get_text() == f'{record["name"]}: {status}' and next(heading.stripped_strings) == record["name"]
    assert heading.select_one(f":scope > .sw.st-{record['status']} svg circle")
    assert [h.name for h in sections] == ["h2", "h2"] and [h.get_text() for h in sections] == ["Record & <more>", "Cite"]
    assert [(a["href"], a.get_text()) for a in soup.select("nav.state-nav .group-links a")] == [("#record", "Record"), ("#cite-section", "Cite")]
    assert soup.select_one("nav.state-nav .state-navname").get_text() == record["name"]
    for section in soup.select("main section.state-section"):
        assert soup.find(id=section["aria-labelledby"]).name == "h2"
    assert not soup.select(".state-crumbs")  # the header's title and the foot link lead back
    assert soup.select_one("header .state-head#c-gb > .state-status").get_text() == status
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
    assert soup.select_one("#theme-boot")
    assert soup.select_one("main.gutter > .measure > section#record > .card")
    page_url = agent_files.PUBLIC_URL + agent_files.state_page("GB")
    assert soup.select_one("#cite").get_text() == f"Test publisher (2026). Synthetic & <State>. In: AI Security Institutes tracker, version 2.1.0-dev, data as of 25 November 2026. {page_url}. https://doi.org/10.5281/zenodo.123456"
    assert [a["href"] for a in soup.select("#cite a")] == [page_url, "https://doi.org/10.5281/zenodo.123456"]
    assert soup.select_one("#cite + .state-actions")
    assert not soup.select('script[type="application/ld+json"]')
    for tag in soup.select('link[rel="canonical"], meta[property="og:url"], meta[property="og:image"], meta[name="twitter:image"], #cite'):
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
    assert page.select_one("main #cite").get_text().startswith("Test publisher (2026). ")
    marked = BeautifulSoup(preview.mark_html(
        str(page), agent_files.state_page("GB"),
        {"branch": "test", "commit": "a" * 40, "run_url": "https://example.org/run", "built": "2026-11-25T12:00:00Z", "as_of": "2026-11-25", "version": "2.1.0-dev", "preview_url": preview.PREVIEW_URL},
        "editor@example.org", ("../data/page.json", "../data/datapackage.json", "mark"),
    ), "html.parser")
    assert marked.select_one("#cite").get_text() == preview.NOTICE
    assert "Test publisher (2026)" not in marked.get_text()


@pytest.mark.parametrize("data_ext", [True, False])
def test_inherited_fragments_keep_their_saved_new_tab_form(published_state, page_parts, data_ext):
    record, = published_state["jurisdictions"]
    parts = {}
    for name, fragment in page_parts.items():
        soup = BeautifulSoup(fragment, "html.parser")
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
    # A link that leaves the site keeps the tracker's saved form, and the description it points to is on the page.
    described = page.select('[aria-describedby~="opens-new-tab"]')
    assert described and len(page.select("#opens-new-tab")) == 1
    assert len(page.select('[data-ext][target="_blank"][rel="noopener"]')) == (len(described) if data_ext else 0)
    assert page.select_one("footer a.wordmark")["aria-describedby"] == "licence-note opens-new-tab"


@pytest.mark.parametrize(("kind", "europe", "status"), [
    ("supranational", False, "none_identified"),
    ("state", True, "none_identified"),
    ("state", False, "none_identified"),
    ("state", False, "established"),
])
def test_page_data_gives_every_record_its_page(published_state, page_parts, kind, europe, status):
    record, = published_state["jurisdictions"]
    record.update(kind=kind, europe_scope=europe, status=status)
    published_state["sources"] = []
    page = json.loads(display.page_data(published_state))["jurisdictions"]
    shown, = page
    assert shown["page_path"] == agent_files.state_page("GB")
    assert "page_path" not in record
    soup = BeautifulSoup(state_pages.render_state_page(published_state, "GB", render_record(record), SITE_SOURCE, "style.css", **page_parts), "html.parser")
    assert soup.select_one(".navtitle")["href"] == "../index.html"


def test_state_style_fonts_and_print():
    style = state_pages.state_style(SITE_SOURCE)
    assert 'url(../assets/fonts/example.woff2)' in style
    assert 'url("../assets/fonts/quoted.woff2")' in style
    assert "url('../assets/fonts/single.woff2')" in style
    assert 'url(https://example.org/image.svg)' in style
    assert 'Source-only design notes' not in style
    assert '@media print' in style
    assert 'details::details-content' in style
    # The print policy has one home, the tracker page's print section, which every state page's style carries.
    real = (Path(__file__).parents[1] / "site/index.html").read_text(encoding="utf-8")
    assert real.count("@media print") == 1 and state_pages.STATE_STYLE.count("@media print") == 1
    assert "print-color-adjust: exact" in state_pages.state_style(real).rsplit("@media print", 2)[1]


def test_write_state_pages_sizes_and_shared_style(tmp_path, published_state, page_parts):
    (tmp_path / "data").mkdir()
    (tmp_path / "data/aisi.json").write_text(json.dumps(published_state), encoding="utf-8")
    record, = published_state["jurisdictions"]
    rendered = {"GB": render_record(record)}
    report = state_pages.write_state_pages(tmp_path, rendered, SITE_SOURCE, **page_parts)
    style = (tmp_path / state_pages.STYLE).read_bytes()
    path = agent_files.state_page("GB")
    page = (tmp_path / path).read_bytes()
    script = (tmp_path / state_pages.SCRIPT).read_bytes()
    assert report == {"pages": 1, "bytes": {path: len(page)}, "style_bytes": len(style), "script_bytes": len(script)}
    # The script is the tracker script's shared part alone, between its marks.
    assert script.decode() == "(function () {\n  function $(id) { return document.getElementById(id); } // kept\n  externalLinks(document.body);\n  statePalette();\n  euTableHeads();\n  printFolds();\n  openHashFolds();\n})();\n"
    soup = BeautifulSoup(page, "html.parser")
    # The palette: the tracker's own dialog, the way back to the site's root and, once the build hands its content over, the palette file.
    dialog = soup.select_one("body > dialog#palette.palette")
    assert dialog["data-root"] == state_pages.DEPTH and not dialog.has_attr("data-states") and dialog.select_one("#palette-q")
    assert not (tmp_path / state_pages.PALETTE).exists()
    listed = {"states": [{"id": "GB", "name": "United Kingdom", "path": path}], "sections": [], "labels": {}}
    state_pages.write_state_pages(tmp_path, rendered, SITE_SOURCE, palette=listed, **page_parts)
    saved = (tmp_path / state_pages.PALETTE).read_bytes()
    assert json.loads(saved).items() >= listed.items()  # with the rest of the site, from the published data (state_pages.site_index)
    assert ["Publications", "publications.html"] in [entry[:2] for entry in json.loads(saved)["pages"]]
    dialog = BeautifulSoup((tmp_path / path).read_bytes(), "html.parser").select_one("dialog#palette")
    assert dialog["data-states"] == "palette.json?v=" + hashlib.sha256(saved).hexdigest()[:10]
    assert soup.select_one('link[rel="stylesheet"]')["href"] == "style.css?v=" + hashlib.sha256(style).hexdigest()[:10]
    assert soup.select_one("body > script[src]")["src"] == "state.js?v=" + hashlib.sha256(script).hexdigest()[:10]


def test_the_former_index_leads_on_to_the_table_of_every_state(tmp_path, published_state, page_parts):
    """1.6 had a list of the state pages at state/; its address, shared since, now forwards to the tracker page's table."""
    (tmp_path / "data").mkdir()
    (tmp_path / "data/aisi.json").write_text(json.dumps(published_state), encoding="utf-8")
    report = state_pages.write_state_pages(tmp_path, {"GB": render_record(*published_state["jurisdictions"])}, SITE_SOURCE, **page_parts)
    assert report["pages"] == 1 and state_pages.INDEX not in report["bytes"]
    soup = BeautifulSoup((tmp_path / state_pages.INDEX).read_text(encoding="utf-8"), "html.parser")
    target = state_pages.DEPTH + "index.html#world"
    assert soup.select_one('meta[http-equiv="refresh"]')["content"] == f"0; url={target}"
    assert [a["href"] for a in soup.select("a")] == [target]  # for a browser that does not follow the refresh
    assert soup.select_one('meta[name="robots"]')["content"] == "noindex"
    assert soup.select_one('link[rel="canonical"]')["href"] == agent_files.PUBLIC_URL
    assert 'id="world"' in (Path(__file__).parents[1] / "site/index.html").read_text(encoding="utf-8")
    # No page built, no forward.
    empty = tmp_path / "empty"
    (empty / "data").mkdir(parents=True)
    (empty / "data/aisi.json").write_text(json.dumps(published_state), encoding="utf-8")
    state_pages.write_state_pages(empty, {}, SITE_SOURCE, **page_parts)
    assert not (empty / state_pages.INDEX).exists()


@pytest.mark.parametrize("status", ["none_identified", "established"])
@pytest.mark.parametrize("sources", [False, True])
def test_a_state_record_repeats_neither_its_name_nor_a_link_to_its_own_page(published_state, status, sources):
    record, = published_state["jurisdictions"]
    record["status"] = status
    rendered = render_record(record, sources=sources)
    own = BeautifulSoup(rendered["sections"][0]["html"], "html.parser")
    assert 'id="c-gb"' in rendered["head"]
    assert not own.select(f'a[href="{agent_files.state_page("GB")}"], details, h4, [aria-labelledby], a.state-dl')
    assert own.select_one("article.card")
    if status == "none_identified":
        assert own.select_one("article.card > p").get_text() == "First sentence. Further detail."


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
            files = eval(compile(ast.Expression(changed.value), "check_preview.py", "eval"), {"state_page": agent_files.state_page, "state_pdf": agent_files.state_pdf})
            assert "places/records/*.html" in files
            test_write_state_pages_sizes_and_shared_style(tmp_path, published_state, page_parts)
            assert "url(../../assets/fonts/example.woff2)" in state_pages.state_style(SITE_SOURCE)
            page = BeautifulSoup((tmp_path / agent_files.state_page("GB")).read_text(), "html.parser")
            assert page.select_one(".navtitle")["href"] == "../../index.html"
            assert page.footer.find("a", string="Full method")["href"] == "../../method.html"
        finally:
            patch.undo()
            importlib.reload(state_pages)


@pytest.mark.parametrize("mode", [None, "all", "none"])
def test_prerender_defaults_to_every_record(monkeypatch, tmp_path, published_state, rendered_root, page_parts, mode):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "scripts"))
    from scripts import prerender

    (tmp_path / "data").mkdir()
    published_state = {"sources": [], **published_state}  # page_data reads the sources, which this fixture leaves out
    (tmp_path / "data/aisi.json").write_text(json.dumps(published_state))
    (tmp_path / "data/page.json").write_text(json.dumps({"build_mark": "fixture-mark"}))
    (tmp_path / "index.html").write_text(SITE_SOURCE)
    captured = []
    inherited = []

    def render(dist, chrome, record_ids, lists, state_data):
        # Each state's full lists travel with the record ids (display.state_page_lists); none when no page is built.
        assert lists == (None if mode == "none" else {})
        # The state render reads the fields only the state pages draw, which page.json leaves out, under page.json's build mark.
        from display import page_data
        assert state_data == (None if mode == "none" else page_data(published_state, "fixture-mark", state_render=True))
        captured.append(record_ids)
        return prerender.RenderedPages(rendered_root, 0, {}, 0, [])

    def write(*args, **kwargs):
        inherited.append(kwargs)
        return {"pages": 0, "bytes": {}, "style_bytes": 0, "script_bytes": 0}

    monkeypatch.setattr(sys, "argv", ["prerender.py", "--dist", str(tmp_path)] + (["--state-pages", mode] if mode else []))
    monkeypatch.setattr(prerender, "find_chrome", lambda: "fixture-chrome")
    monkeypatch.setattr(prerender, "browser_slot", lambda *a, **k: nullcontext())
    monkeypatch.setattr(prerender, "render_pages", render)
    monkeypatch.setattr(prerender, "split_map", lambda text, dist: text)
    monkeypatch.setattr(prerender, "write_state_pages", write)
    assert prerender.main() == 0
    assert captured == [() if mode == "none" else ("GB",)]
    assert inherited == ([] if mode == "none" else [{**page_parts, "palette": None}])  # the fixture render hands over no palette content


def test_version_line_names_the_build_on_development_builds_only(monkeypatch):
    """Owner, 16 Dec 2026: a development build names its commit and the commit's time; a release reads as before."""
    monkeypatch.setenv(agent_files.BUILD_COMMIT_ENV, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa 2026-07-16T14:07:31+00:00")
    assert state_pages.version_line({"version": "1.7.0-dev", "as_of": "2026-12-16"}) == (
        "Version 1.7.0-dev, build aaaaaaa, 16 Jul 2026, 16:07 CEST; data as of 16 December 2026.")
    assert state_pages.version_line({"version": "1.7.0", "as_of": "2026-12-16"}) == "Version 1.7.0, data as of 16 December 2026."
    monkeypatch.delenv(agent_files.BUILD_COMMIT_ENV)
    assert state_pages.version_line({"version": "1.7.0-dev", "as_of": "2026-12-16"}) == "Version 1.7.0-dev, data as of 16 December 2026."
