"""News acceptance, including independent gate mutations, without a browser."""

import copy
import json
import re
import subprocess
from pathlib import Path
from xml.etree import ElementTree

import pytest
from bs4 import BeautifulSoup
from jsonschema import Draft202012Validator

from scripts import agent_files, check_page, display, method_copy, publications_page, published


ROOT = Path(__file__).resolve().parents[1]


def sample():
    def output(lineage, day, title=None, **extra):
        return {"lineage": lineage, "title": title or lineage, "date": "2020-01-01",
                "credit": {"institute_id": "a", "date": day}, "source_ids": ["first", "second"], "topics": ["none"], **extra}

    return {
        "dataset": {"title": "Test tracker", "publisher": "Test publisher", "license": "CC BY 4.0", "display": {"developments": []},
                    "vocabularies": {"topic": {"cyber": {"label": "Cyber", "definition": "On cyber."}, "safeguards": {"label": "Safeguards", "definition": "On safeguards."}}}},
        "changelog": [{"version": "1.0.0", "date": "2026-12-01", "summary": "Release.", "changes": ["Change."]}],
        "jurisdictions": [{"id": "AT", "name": "Austria"}, {"id": "GB", "name": "United Kingdom"}],
        "institutes": [
            {"id": "a", "name": "Institute (planned)", "jurisdiction_id": "AT", "outputs": [
                output("z", "2026-12-01", "Same title"), output("a", "2026-12-01", "Same title"),
                output("third", "2026-11-30"), output("fourth", "2026-11-29"),
                output("earlier", "2026-11-02"), output("boundary", "2026-11-01"),
                output("month-inside", "2026-11"), output("outside", "2026-10-31"),
                output("month-outside", "2026-10"), output("year", "2026"),
                output("uncredited", "2099-12-31", credit=None),
            ]},
            {"id": "b", "name": "Institute", "jurisdiction_id": "GB", "outputs": [
                output("a", "2026-12-01", "A title", credit={"institute_id": "b", "date": "2026-12-01"})]},
        ],
        "sources": [{"id": "first", "url": "https://example.org/first?a=1&b=2", "language": "de", "title": "Source", "title_en": "Source translation"},
                    {"id": "second", "url": "https://example.org/second", "title": "Second"}],
    }


def test_order_credit_date_window_and_input_order():
    data = sample()
    before = copy.deepcopy(data)
    rows = display.recent_publications(data)
    assert [(r["institute_id"], r["lineage"]) for r in rows] == [
        ("a", "a"), ("a", "z"), ("b", "a"), ("a", "third"), ("a", "fourth"),
        ("a", "earlier"), ("a", "boundary"), ("a", "month-inside"),
    ]
    assert rows[0]["name"] == "Institute (Austria)"
    assert rows[2]["name"] == "Institute (United Kingdom)"
    assert rows[0]["url"] == data["sources"][0]["url"]
    assert rows[0]["title"] == "Same title" and rows[0]["title_en"] is None
    assert rows[0]["language"] is None  # no cited source carries "Same title" as its own title
    assert data == before
    assert check_page.expected_publications(data) == rows
    data["institutes"].reverse()
    data["sources"].reverse()
    for institute in data["institutes"]:
        institute["outputs"].reverse()
    assert display.recent_publications(data) == rows


def test_title_english_and_language_follow_naming():
    """English shown, the original kept (owner decision, 15 Nov 2026), from the source the Developments line uses."""
    data = sample()
    data["institutes"] = [data["institutes"][0]]
    work = data["institutes"][0]["outputs"][0]
    work["title"], work["source_ids"] = "Bericht", ["first", "own"]
    data["sources"].append({"id": "own", "url": "https://example.org/own", "language": "de", "title": "Bericht", "title_en": "Report",
                            "output_role": "document", "output_lineage": work["lineage"]})
    row = next(r for r in display.recent_publications(data) if r["lineage"] == work["lineage"])
    assert (row["title"], row["title_en"], row["language"], row["url"]) == ("Bericht", "Report", "de", "https://example.org/own")  # its own document, not the source cited first
    assert published.output_titles_en(work, {s["id"]: s for s in data["sources"]}) == ["Report"]
    assert check_page.expected_publications(data) == display.recent_publications(data)
    assert display.check_output_titles(data) == []
    second = {**data["sources"][-1], "id": "own-2", "title_en": "A report"}
    data["sources"].append(second)
    work["source_ids"].append("own-2")
    assert display.check_output_titles(data) == ["a: output " + work["lineage"] + " has conflicting English titles ['A report', 'Report']"]
    second["title_en"] = "Report"  # the same translation twice is one title
    assert display.check_output_titles(data) == [] and published.output_titles_en(work, {s["id"]: s for s in data["sources"]}) == ["Report"]
    data["sources"] = [s for s in data["sources"] if s["id"] != "own-2"]
    work["source_ids"].remove("own-2")
    data["sources"][-1]["output_role"] = "context"  # a context source's translation never names the work
    row = next(r for r in display.recent_publications(data) if r["lineage"] == work["lineage"])
    assert (row["title_en"], row["language"]) == (None, "de")
    assert check_page.expected_publications(data) == display.recent_publications(data)


def test_named_contribution_names_the_publisher_with_the_institute():
    """Owner decision, 3 Dec 2026: "OpenAI, with UK AISI", never the crediting institute as byline; order keeps the institute."""
    data = sample()
    data["institutes"][1]["short_name"] = "UK Institute"
    data["sources"][0]["publisher"] = "OpenAI"
    contributed = data["institutes"][1]["outputs"][0]
    rows = display.recent_publications(data)
    assert rows[2]["name"] == "Institute (United Kingdom)"  # own work keeps the display name
    contributed["attribution"] = "named_contributor"
    rows = display.recent_publications(data)
    assert [(r["institute_id"], r["lineage"]) for r in rows][:3] == [("a", "a"), ("a", "z"), ("b", "a")]
    assert rows[2]["name"] == "OpenAI, with UK Institute"
    assert check_page.expected_publications(data) == rows
    entry = next(e for e in agent_files.feed_entries({**data, "changelog": []})
                 if e["kind"] == "publication" and e["id"].endswith("/b/a"))
    assert entry["title"] == "OpenAI, with UK Institute: A title"
    data["sources"][0]["publisher"] = "Institute"  # published by the institute itself: no "X, with X"
    assert display.recent_publications(data)[2]["name"] == "Institute (United Kingdom)"
    assert check_page.expected_publications(data) == display.recent_publications(data)
    del data["sources"][0]["publisher"]  # no recorded publisher: the institute stands
    assert display.recent_publications(data)[2]["name"] == "Institute (United Kingdom)"
    assert check_page.expected_publications(data) == display.recent_publications(data)


def test_first_five_survive_a_gap_and_empty_and_unknown_language():
    data = sample()
    data["institutes"] = [data["institutes"][0]]
    data["institutes"][0]["outputs"] = data["institutes"][0]["outputs"][:6]
    data["institutes"][0]["outputs"][0]["credit"]["date"] = "2099-01-01"
    del data["sources"][0]["language"]
    assert len(display.recent_publications(data)) == 5
    assert all(r["language"] is None for r in display.recent_publications(data))
    data["institutes"][0]["outputs"] = []
    assert display.recent_publications(data) == []


def test_shared_fold_counts_expands_focuses_and_collapses():
    source = (ROOT / "site/index.html").read_text()
    helper = source[source.index("  var FOLD_MIN ="):source.index("  function shownAndHidden(")] + source[source.index("  function updateFold("):source.index("  function instituteFields(")]
    script = r'''
const assert=require('node:assert/strict');
let focused=null, click=null, scrolled=false;
const earlier=Array.from({length:3},()=>({hidden:true,focus(){focused=this;},classList:{names:new Set(),toggle(c,on){on?this.names.add(c):this.names.delete(c);},contains(c){return this.names.has(c);}}}));
const control={hidden:true,attrs:{},setAttribute(k,v){this.attrs[k]=v;},getAttribute(k){return this.attrs[k];},
 addEventListener(event,fn){assert.equal(event,'click');click=fn;},scrollIntoView(){scrolled=true;}};
function $(id){return id==='list'?{querySelectorAll:()=>earlier}:control;}
''' + helper + r'''
updateFold('list','control');
assert.equal(control.hidden,false);assert.equal(control.textContent,'Show earlier (3)');
assert.equal(control.attrs['aria-expanded'],'false');assert.ok(earlier.every(r=>r.hidden));
click({detail:1});assert.ok(earlier.every(r=>!r.hidden));assert.equal(control.textContent,'Show earlier (3)');
assert.equal(control.attrs['aria-expanded'],'true');assert.equal(focused,earlier[0]);
assert.ok(earlier[0].classList.contains('pointer-opened')); // a mouse or tap open: focus moves, no ring
focused=control;click({detail:1});assert.ok(earlier.every(r=>r.hidden));assert.equal(control.textContent,'Show earlier (3)');
assert.equal(focused,control);assert.ok(scrolled);assert.equal(control.attrs['aria-expanded'],'false');
click({detail:0});assert.equal(focused,earlier[0]);assert.ok(!earlier[0].classList.contains('pointer-opened')); // a keyboard open keeps the ring
'''
    subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)
    assert 'updateFold("development-list", "developments-more")' in source
    assert 'updateFold("publication-list", "publications-more")' in source


def test_news_palette_and_shared_arrival():
    source = (ROOT / "site/index.html").read_text()
    group_items = re.search(r"var GROUP_ITEMS = (\[.*?\]);", source, re.S).group(0)
    palette = source[source.index("    var SECTIONS ="):source.index("    return SECTIONS;")]
    entries = json.loads(subprocess.check_output(["node", "-e", group_items + palette + "console.log(JSON.stringify(SECTIONS));"], text=True))
    assert [row for row in entries if row[1] in ("news", "developments", "publications")] == [
        ["News", "news", ""], ["Developments", "developments", "News"], ["Publications", "publications", "News"],
    ]
    aliases = json.loads(re.search(r"var ANCHOR_ALIASES = (\{.*?\});", source).group(1))
    assert aliases == check_page.ANCHOR_ALIASES
    anchor_target = source[source.index("  function anchorTarget("):source.index("  (function () { // at once")]
    helpers = source[source.index("    var aliasedHash ="):source.index('    window.addEventListener("hashchange", function () { openTarget(false); });')]
    script = r'''
const assert=require('node:assert/strict');
let scrolled=null, scheduled=false, navChoice=null, focused=null;
const window={scrollY:1500,scrollTo(x,y){scrolled=[x,y];this.scrollY=y;}}, location={hash:''}, history={state:null,replaceState(state,title,hash){location.hash=hash;}};
const sections=Object.fromEntries(['developments','publications'].map((id,i)=>[id,{
 tagName:'SECTION',documentTop:2000+i*600,getBoundingClientRect(){return {top:this.documentTop-window.scrollY};},
 closest(selector){return selector==='section'?this:null;},scrollIntoView(){scrolled=this;}
}]));
const nodes=Object.fromEntries(Object.entries(sections).map(([id,section])=>[id,{
 id,tagName:'H2',parentElement:section,classList:{contains:()=>false},
 matches:selector=>selector.split(',').map(s=>s.trim()).includes('h2'),closest:selector=>selector==='section'?section:null,scrollIntoView(){scrolled=this;},
 hasAttribute:()=>false,focus(){focused=this;}
}]));
Object.entries(sections).forEach(([id,section])=>{section.querySelector=selector=>selector==='h2'?nodes[id]:null;});
nodes.news={id:'news',tagName:'DIV',classList:{contains:c=>c==='group'},matches:s=>s==='.group',
 querySelector:s=>s==='.group-nav'?{getBoundingClientRect:()=>({height:36})}:sections.developments,
 closest:()=>null,scrollIntoView(){scrolled=this;}};
Object.values(sections).forEach(s=>s.parentElement=nodes.news);
const document={getElementById:id=>nodes[id],querySelector:()=>({getBoundingClientRect:()=>({height:60})})}, groups=[[],Object.values(sections),[]];
function markArrival(card){assert.equal(card,null);}
function scheduleSpy(){scheduled=true;}
''' + "const ANCHOR_ALIASES=" + json.dumps(aliases) + ";\n" + anchor_target + helpers + r'''
for(const id of ['updates','news','developments','publications','developments-h']){
 location.hash='#'+id;scrolled=null;scheduled=false;navChoice=null;focused=null;
 openTarget(false);
 const canonical=ANCHOR_ALIASES[id]||id;
 assert.equal(location.hash,'#'+canonical);
 const section=sections[canonical==='news'?'developments':canonical];
 const y=section.documentTop-96;
 assert.deepEqual(scrolled,[0,y]);
 assert.deepEqual(navChoice,{index:1,y,target:section});assert.ok(scheduled);
 assert.equal(focused,nodes[canonical==='news'?'developments':canonical]);  // one arrival: the item's heading takes focus
}
'''
    subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)


def rendered_rows(rows):
    """Run the actual item renderer and shared dateline, preserving their DOM order."""
    source = (ROOT / "site/index.html").read_text()
    helpers = source[source.index("  var MON ="):source.index("  function saveText(")]
    helpers += source[source.index("  function sepGap("):source.index("  // One footer for full records")]
    helpers += source[source.index("  function updateDateline("):source.index("  // Both News lists")]
    script = r'''
function el(tag, cls, text) { return {tag,tagName:tag.toUpperCase(),className:cls||'',dataset:{},attrs:{},children:text==null?[]:[{text}],
 setAttribute(k,v){this.attrs[k]=v;},appendChild(n){this.children.push(n);return n;}}; }
const document={createTextNode:text=>({text}),createDocumentFragment:()=>el('#fragment')};
function esc(s){return String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');}
function html(n){if('text' in n)return esc(n.text);if(n.tag==='#fragment')return n.children.map(html).join('');
 const attrs={...n.attrs};if(n.href)attrs.href=n.href;if(n.lang)attrs.lang=n.lang;
 return '<'+n.tag+' class="'+esc(n.className)+'"'+Object.entries(attrs).map(([k,v])=>' '+k+'="'+esc(v)+'"').join('')+
 Object.entries(n.dataset).map(([k,v])=>' data-'+k+'="'+esc(v)+'"').join('')+'>'+n.children.map(html).join('')+'</'+n.tag+'>';}
''' + helpers + "\nconsole.log(JSON.parse(require('fs').readFileSync(0,'utf8')).map(publicationItem).map(html).join(''));"
    return subprocess.check_output(["node", "-e", script], input=json.dumps(rows), text=True)


def page(data):
    soup = BeautifulSoup((ROOT / "site/index.html").read_text(), "html.parser")
    rows = display.recent_publications(data)
    data["dataset"]["display"]["publications"] = rows
    target = soup.select_one("#publication-list")
    for n, row in enumerate(BeautifulSoup(rendered_rows(rows), "html.parser").select("li")):
        if n >= 5:
            row["class"].append("earlier")
            row["hidden"] = ""
        target.append(row)
    control = soup.select_one("#publications-more")
    if len(rows) > 5:
        del control["hidden"]
        control.string = f"Show earlier ({len(rows) - 5})"
    footer = soup.select_one("footer")
    footer.append(soup.new_tag("a", href="feed.xml", attrs={"class": "foot-feed", "data-tip": "Atom feed of developments, publications and releases, for a feed reader"}))
    footer.contents[-1].string = "Follow news"
    return soup


@pytest.mark.parametrize("selector", [".secnav .measure", ".group-links"])
@pytest.mark.parametrize("separator", ['<span class="sep-gap"> </span>', '<span class="meta-item">Testing</span>', '<span>·</span>', '|'])
def test_navigation_rejects_separator_markup_and_glyphs(selector, separator):
    soup = page(sample())
    assert check_page.check_navigation_markup(soup) == []
    soup.select_one(selector).append(check_page.BeautifulSoup(separator, "html.parser"))
    assert any("separator" in e for e in check_page.check_section_bar(soup))


@pytest.mark.parametrize("label", ['<span class="group-label">Compare</span>', '<span class="group-label" hidden></span>', '<span hidden>Compare</span>', 'Compare'])
def test_navigation_rejects_repeated_group_labels_even_when_hidden(label):
    soup = page(sample())
    soup.select_one('.group-nav').insert(0, check_page.BeautifulSoup(label, "html.parser"))
    assert any("repeats a label" in e for e in check_page.check_section_bar(soup))


def test_gate_accepts_renderer_and_rejects_old_page():
    data = sample()
    soup = page(data)
    assert check_page.check_publications(soup, data) == []
    assert check_page.check_update_links(soup) == []
    assert check_page.check_section_bar(soup) == []
    assert [h["id"] for h in soup.select("main h2")] == list(check_page.SECTION_HEADINGS)
    assert [(h["id"], h.get_text()) for h in soup.select('#news > section > h2, #news > section > .head-line > h2')] == [("developments", "Developments"), ("publications", "Publications")]
    soup.select_one("#publication-section").decompose()
    soup.select_one('.secnav a[href="#news"]').string = "Updates"
    soup.select_one("#developments").string = "Updates"
    assert check_page.check_publications(soup, data)
    assert check_page.check_section_bar(soup)
    assert check_page.check_update_links(soup)


@pytest.mark.parametrize("mutation", ["order", "date", "name", "url", "title", "language", "dateline-last", "six-visible", "count", "window", "note", "term-heading", "intro", "old-tab", "old-heading", "missing-feed", "wrong-download", "no-footer-feed", "producer-and-page",
                                     "h3-subheading", "h3-developments", "wrong-publications-heading", "reversed-items", "extra-between-items", "missing-body-style", "missing-news-row", "duplicate-news-row", "wrong-news-row-target", "wrong-news-row-name", "old-tab-mapping", "old-tab-target", "foot-before-fold", "shared-foot", "old-one-section"])
def test_gate_rejects_mutations(mutation):
    data = sample()
    soup = page(data)
    first = soup.select_one("#publication-list > li")
    if mutation == "order":
        first.insert_before(first.find_next_sibling().extract())
    elif mutation in ("date", "name", "title", "url", "language"):
        node = first.select_one({"date": ".development-date", "name": ".development-name", "title": "a", "url": "a", "language": "a"}[mutation])
        if mutation in ("url", "language"):
            node[{"url": "href", "language": "lang"}[mutation]] = "wrong"
        else:
            node.string = "wrong"
    elif mutation == "dateline-last":
        first.append(first.select_one(".development-label").extract())
    elif mutation == "six-visible":
        del soup.select_one("#publication-list .earlier")["hidden"]
    elif mutation in ("count", "window"):
        control = soup.select_one("#publications-more")
        if mutation == "count":
            control.string = "Show 99 earlier"
        else:
            control["data-tip"] = "Earlier publications"
    elif mutation == "note":
        soup.select_one("#publications").insert_after(soup.new_tag("button", attrs={"class": "info", "type": "button", "data-tip": "Credited work."}))
    elif mutation == "term-heading":  # the former form: the heading word as a dotted term
        heading = soup.select_one("#publications")
        heading.string = ""
        term = soup.new_tag("abbr", attrs={"class": "g", "tabindex": "0", "aria-description": "Reports, evaluations, tools and other work credited to an institute by name, newest first."})
        term.string = "Publications"
        heading.append(term)
    elif mutation == "intro":
        soup.select_one("#publication-section").insert(0, soup.new_tag("p"))
    elif mutation == "old-tab":
        soup.select_one('.secnav a[href="#news"]').string = "Updates"
    elif mutation == "old-heading":
        soup.select_one("#developments").string = "News"
    elif mutation == "missing-feed":
        soup.select_one("#publications-feed").decompose()
    elif mutation == "wrong-download":
        soup.select_one("#publications-download")["href"] = "data/news.csv"
    elif mutation == "no-footer-feed":
        soup.select_one("footer .foot-feed").decompose()
    elif mutation == "producer-and-page":
        data["dataset"]["display"]["publications"][0]["title"] = "Both wrong"
        first.select_one("a").string = "Both wrong"
    elif mutation in ("h3-subheading", "h3-developments"):
        soup.select_one("#publications" if mutation == "h3-subheading" else "#developments").name = "h3"
    elif mutation == "wrong-publications-heading":
        soup.select_one("#publications").string = "News"
    elif mutation == "reversed-items":
        soup.select_one("#development-section").insert_before(soup.select_one("#publication-section").extract())
    elif mutation == "extra-between-items":
        extra = soup.new_tag("p")
        extra.string = "Stray text between the two News items"
        soup.select_one("#publication-section").insert_before(extra)
    elif mutation == "missing-body-style":
        soup.select_one("#publication-section > .section-body")["class"] = []
    elif mutation in ("missing-news-row", "duplicate-news-row", "wrong-news-row-target", "wrong-news-row-name"):
        row = soup.select_one('nav[aria-label="News sections"]')
        if mutation == "missing-news-row":
            row.decompose()
        elif mutation == "duplicate-news-row":
            row.insert_before(copy.deepcopy(row))
        elif mutation == "wrong-news-row-target":
            row.select_one('a')["href"] = "#news"
        else:
            row["aria-label"] = "Wrong sections"
    elif mutation == "old-tab-mapping":
        soup.select_one('.secnav a[href="#news"]')["data-sections"] = "news"
    elif mutation == "old-tab-target":
        soup.select_one('.secnav a[href="#news"]')["href"] = "#developments"
    elif mutation == "foot-before-fold":
        soup.select_one("#publications-more").insert_before(soup.select_one("#publication-section .section-foot").extract())
    elif mutation == "shared-foot":
        soup.select_one('#news').append(soup.select_one("#publication-section .section-foot").extract())
    elif mutation == "old-one-section":
        news = soup.select_one('#news')
        wrapper = soup.new_tag("section", attrs={"aria-labelledby": "old-news"})
        heading = soup.new_tag("h2", id="old-news")
        heading.string = "News"
        body = soup.new_tag("div", attrs={"class": "section-body"})
        wrapper.extend([heading, body])
        for identity, anchor in (("development-section", "developments"), ("publication-section", "publications")):
            section = soup.select_one(f"#{identity}").extract()
            section.name = "div"
            section.attrs = {"id": identity, "class": "statusgroup"}
            section.select_one(f"#{anchor}").name = "h3"
            section.select_one(".section-body").unwrap()
            body.append(section)
        news.append(wrapper)
        assert check_page.check_section_bar(soup)
    assert check_page.check_publications(soup, data) + check_page.check_update_links(soup), mutation


def test_feed_publications_are_complete_stable_and_checked(tmp_path, monkeypatch):
    data = sample()
    data["sources"][0]["url"] = "https://example.org/report.pdf?a=1&b=2"
    soup = page(data)
    soup.head.append(soup.new_tag("link", rel="canonical", href=agent_files.PUBLIC_URL))
    atom = soup.new_tag("link", rel="alternate", type="application/atom+xml", href="feed.xml")
    soup.head.append(atom)
    (tmp_path / "data").mkdir()
    (tmp_path / "data/aisi.json").write_text(json.dumps(data))
    feed = agent_files.feed_xml(data)
    (tmp_path / "feed.xml").write_text(feed)
    assert check_page.check_feed(soup, tmp_path) == []
    ns = "{http://www.w3.org/2005/Atom}"
    entries = ElementTree.fromstring(feed).findall(ns + "entry")
    publications = [e for e in entries if ":publication/" in e.findtext(ns + "id")]
    assert all(e.find(ns + "link").get("type") is None for e in publications)
    assert len(publications) == len(display.recent_publications(data)) < 11  # the page's selection, not the back catalogue
    assert "2026-01-01T00:00:00Z" not in {e.findtext(ns + "updated") for e in publications}  # the oldest output is outside the window
    assert entries[0].findtext(ns + "id").startswith("tag:aisi.accelerate-europe.org,2026:publication/")
    first_id = agent_files.feed_publication_id({"institute_id": "a/b", "lineage": "a/b & c"})
    assert first_id == "tag:aisi.accelerate-europe.org,2026:publication/a%2Fb/a%2Fb%20%26%20c"
    first = data["institutes"][0]["outputs"][0]
    first_feed_id = agent_files.feed_publication_id({"institute_id": data["institutes"][0]["id"], "lineage": first["lineage"]})
    first.update(title="New title")
    first["credit"]["date"] = "2027-01-01"
    monkeypatch.setattr(agent_files, "PUBLIC_URL", "https://moved.example.org/")
    assert first_feed_id in {e["id"] for e in agent_files.feed_entries(data) if e["kind"] == "publication"}
    for field in ("id", "title", "updated", "link", "content"):
        root = ElementTree.fromstring(feed)
        node = root.find(ns + "entry").find(ns + field)
        if field == "link":
            node.set("href", "https://wrong.example.org/")
        else:
            node.text = "wrong"
        (tmp_path / "feed.xml").write_text(ElementTree.tostring(root, encoding="unicode"))
        assert check_page.check_feed(soup, tmp_path), field


def test_method_rename_only_and_generated_contract():
    data = json.loads((ROOT / "data/aisi.json").read_text())
    rule, = [r for r in data["dataset"]["method"] if r["id"] == "news"]
    assert rule["text"] == "Developments lists material developments: changes of status, changes of mandate or name, budget decisions for the institute itself, agreements, and steps in parliament. A step in parliament is a text adopted by a chamber that names the body before the act is complete; the completed act, such as an enacted budget or law, is recorded as its own event and can change the status. A budget decision appears only where its date is known. Individual publications and changes of head are not listed."
    assert method_copy.rule_label(rule) == "Developments"
    assert method_copy.check_method_copy(data["dataset"]) == []
    schema = json.loads((ROOT / "schema/aisi.schema.json").read_text())
    output_schema = schema["properties"]["institutes"]["items"]["properties"]["outputs"]["items"]
    assert "title_en" not in output_schema["properties"]
    publication_schema = schema["properties"]["dataset"]["properties"]["display"]["properties"]["publications"]
    validator = Draft202012Validator({**publication_schema, "$defs": schema["$defs"]})
    assert list(validator.iter_errors(display.recent_publications(data))) == []
    assert display.recent_publications(data) == check_page.expected_publications(data)


def test_a_first_version_is_marked_where_the_date_is_its_own():
    """The mark follows the output's date; a credit of another day says nothing about publication."""
    data = sample()
    output = next(o for i in data["institutes"] for o in i["outputs"] if o.get("credit"))
    output |= {"date_basis": "first_published", "date": output["credit"]["date"]}
    marked = lambda: [r["lineage"] for r in display.publication_rows(data) if r.get("first_published")]  # noqa: E731
    assert marked() == [output["lineage"]] and check_page.expected_publications(data) == display.recent_publications(data)
    output["date"] = "2020-01-01"
    assert marked() == []


def joint_sample():
    """Two institutes credited for one work: b first, as its author; a later, as a named contributor to another document."""
    data = sample()
    for state in data["jurisdictions"]:
        state["kind"] = "state"
    data["dataset"] |= {"version": "1.0.0", "as_of": "2026-12-01", "license_note": " ".join(check_page.LICENCE_NOTE_LINES), "maintainers": [{"name": "A Person"}]}
    data["institutes"][0]["short_name"], data["institutes"][1]["short_name"] = "A-AISI", "United Kingdom AISI"
    for institute in data["institutes"]:
        institute["outputs"] = [{"attribution": "own_publication", "type": "report"} | o for o in institute["outputs"] if o["credit"]]
    a, b = (institute["outputs"] for institute in data["institutes"])
    a[1] |= {"lineage": "joint", "attribution": "named_contributor", "credit": {"institute_id": "a", "date": "2026-11-20"}, "source_ids": ["second"], "topics": ["cyber", "safeguards"]}
    b[0] |= {"lineage": "joint", "type": "joint_testing", "credit": {"institute_id": "b", "date": "2026-11-10"}, "topics": ["cyber", "safeguards"]}
    return data


def test_a_joint_work_is_listed_once_and_led_by_its_earliest_credit():
    data = joint_sample()
    works = {w["lineage"]: w for w in display.publication_works(data)}
    assert len(works) == len(display.publication_works(data)) == len({r["lineage"] for r in display.publication_rows(data)})
    joint = works["joint"]
    assert (joint["date"], joint["url"], joint["type"], joint["institute_id"]) == ("2026-11-10", data["sources"][0]["url"], "joint_testing", "b")
    assert joint["name"] == "United Kingdom AISI, A-AISI (Austria)"  # the leading institute first; a country only where the name lacks it
    contributor, author = data["institutes"][0]["outputs"][1], data["institutes"][1]["outputs"][0]
    contributor["credit"]["date"] = "2026-11-10"  # on one date the author leads
    assert {w["lineage"]: w for w in display.publication_works(data)}["joint"]["institute_id"] == "b"
    author["attribution"] = "named_contributor"  # both contribute: publication_rows' order, and the publisher stays named
    for source in data["sources"]:
        source["publisher"] = "OpenAI"
    joint = {w["lineage"]: w for w in display.publication_works(data)}["joint"]
    assert (joint["institute_id"], joint["name"]) == ("a", "OpenAI, with A-AISI (Austria), United Kingdom AISI")


def write_publications(data, folder):
    (folder / "publications.html").write_text(publications_page.publications_page(data, (ROOT / "site/index.html").read_text()), encoding="utf-8")
    (folder / "publications.xml").write_text(agent_files.publications_feed_xml(data), encoding="utf-8")


def test_publications_page_and_feed_pass_the_gate_and_mutations_fail(tmp_path):
    data = joint_sample()
    write_publications(data, tmp_path)
    assert check_page.check_publications_page(tmp_path, data) == []
    page, feed = ((tmp_path / name).read_text() for name in ("publications.html", "publications.xml"))
    entries = {e["id"] for e in agent_files.feed_entries(data) if e["kind"] == "publication"}
    assert entries & set(re.findall(r"<id>([^<]*)</id>", feed))  # one work, one id in both feeds
    for name, old, new in (("publications.html", 'data-lineage="joint"', 'data-lineage="z-2"'), ("publications.html", 'datetime="2026-11-10"', 'datetime="2026-11-20"'),
                           ("publications.html", 'data-institute="b a"', 'data-institute="b"'), ("publications.html", 'data-filter="institute" value="b"', 'data-filter="institute" value="c"'),
                           ("publications.html", 'id="p-joint"', 'id="p-other"'),
                           ("publications.html", 'data-topic="cyber safeguards"', 'data-topic="cyber"'), ("publications.html", " · Cyber, Safeguards<", "<"),
                           ("publications.html", 'data-filter="topic" value="safeguards"', 'data-filter="topic" value="none"'), ("publications.xml", 'category term="cyber"', 'category term="other"'),
                           ("publications.xml", "publication/b/joint", "publication/b/other")):
        text = page if name.endswith("html") else feed
        assert old in text, old
        (tmp_path / name).write_text(text.replace(old, new), encoding="utf-8")
        assert check_page.check_publications_page(tmp_path, data), old
        (tmp_path / name).write_text(text, encoding="utf-8")


def test_a_work_links_the_document_it_names(tmp_path):
    """Not an index or a notice that the record happens to cite first; the entry names the language of what it opens."""
    data = joint_sample()
    output = data["institutes"][1]["outputs"][0]
    first = data["sources"][0]
    own = {"output_role": "document", "output_lineage": "joint", "publisher": "B", "type": "primary"}
    data["sources"] += [own | {"id": "notice", "url": "https://example.org/notice", "title": "A notice", "language": "ko"},
                        own | {"id": "work", "url": "https://example.org/work.pdf", "title": output["title"], "language": "en"}]
    first["title"], first["output_role"] = "Our publications", "context"
    lead = lambda: next(w for w in display.publication_works(data) if w["lineage"] == "joint")  # noqa: E731
    output["source_ids"] = [first["id"], "notice", "work"]
    assert (lead()["url"], lead()["language"]) == ("https://example.org/work.pdf", "en")
    write_publications(data, tmp_path)
    assert check_page.check_publications_page(tmp_path, data) == []
    output["source_ids"] = [first["id"], "notice"]
    assert (lead()["url"], lead()["language"]) == ("https://example.org/notice", "ko")
    write_publications(data, tmp_path)
    assert " · in Korean" in (tmp_path / "publications.html").read_text()
    assert check_page.check_publications_page(tmp_path, data) == []
    output["source_ids"] = [first["id"]]
    assert lead()["url"] == first["url"]


def test_publications_gate_accepts_edge_records(tmp_path):
    """The lead alone gives the kind, also where two credits share a date and a link; one work is "1 publication"."""
    data = joint_sample()
    a, b = (institute["outputs"] for institute in data["institutes"])
    a[1] |= {"credit": {"institute_id": "a", "date": "2026-11-10"}, "source_ids": list(b[0]["source_ids"]), "type": "evaluation"}
    a[:] = [a[1]]
    b[:] = [b[0]]
    write_publications(data, tmp_path)
    assert '"publication-count"' in (tmp_path / "publications.html").read_text() and "1 publication<" in (tmp_path / "publications.html").read_text()
    assert check_page.check_publications_page(tmp_path, data) == []


def test_publications_page_without_works(tmp_path):
    data = joint_sample()
    for institute in data["institutes"]:
        institute["outputs"] = []
    write_publications(data, tmp_path)
    assert check_page.check_publications_page(tmp_path, data) == []
