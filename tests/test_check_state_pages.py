"""State-page gate checks against a small built site, without a browser."""

import json
import posixpath
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from scripts import agent_files, check_page
from scripts.wordmark import WORDMARK_HTML

SAVED_WORDMARK = WORDMARK_HTML  # as the saved pages carry it: the new-tab description comes back when the script runs


# The tracker page's sections, as the palette lists them
SECTIONS = sorted({*check_page.SECTION_HEADINGS, *(group["anchor"] for group in check_page.GROUP_ITEMS), "definition"})


@pytest.fixture
def built_state(tmp_path):
    data = {"dataset": {"version": "2.0.0", "status_definitions": {"established": "Created.", "exploring": "Studied.", "none_identified": "Nothing found."}}, "institutes": [], "sources": [], "jurisdictions": [
        {"id": "GB", "name": "United Kingdom", "kind": "state", "europe_scope": True, "status": "established", "status_since": "2023-11-02", "institute_id": "gb-aisi",
         "check": {"last_checked": "2026-10-16", "last_checked_basis": "historical_upper_bound", "method": "individual"}},
    ]}
    name = agent_files.state_page("GB")
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    for asset in ("favicon.svg", "method.html", "publications.html", "publications.xml", "feed.xml", "api/v2/jurisdictions/GB.json", "assets/style.css"):
        target = tmp_path / asset
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture", encoding="utf-8")
    headings = "".join(f'<h2 id="{anchor}">Section</h2>' for anchor in SECTIONS)
    row = f'<a href="{name}">United Kingdom</a>' if check_page.state_pages_listed() else "United Kingdom"
    (tmp_path / "index.html").write_text(
        f'<body><header>{SAVED_WORDMARK}</header>{headings}<article id="c-gb"></article><table class="world"><tbody id="world-rows"><tr data-j="GB"><td>{row}</td></tr></tbody></table><span id="status-def-established"></span><footer>{SAVED_WORDMARK}</footer></body>', encoding="utf-8")
    address = agent_files.PUBLIC_URL + name
    listed = check_page.state_pages_listed()  # the fixture is a site as the build makes it under the flag as committed
    (tmp_path / "sitemap.xml").write_text(
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + (f"<url><loc>{address}</loc></url>" if listed else "") + "</urlset>", encoding="utf-8")

    def relative(asset):
        return posixpath.relpath(asset, Path(name).parent.as_posix())

    if listed:  # the pages' index, which each page's foot links to while listed
        (tmp_path / agent_files.state_index()).write_text("fixture", encoding="utf-8")
    (path.parent / "palette.json").write_text(json.dumps({"labels": {}, "sections": [["Section", anchor, ""] for anchor in SECTIONS], "states": [
        {"id": "GB", "name": "United Kingdom", "status": "established", "where": "Europe", "path": name, "others": []}],
        "pages": [["Page", target, ""] for target in ("publications.html", "method.html", "index.html#world", "publications.xml", "feed.xml", *([agent_files.state_index()] if listed else []))],
        "works": [], "rules": [], "downloads": [["Staff", "data/staff.csv"]]}), encoding="utf-8")
    (tmp_path / "data").mkdir(exist_ok=True)
    (tmp_path / "data/datapackage.json").write_text('{"resources": [{"name": "staff", "path": "staff.csv"}]}', encoding="utf-8")

    api = relative("api/v2/jurisdictions/GB.json")
    back = relative("index.html")
    title, description = "United Kingdom | Tracker", "United Kingdom: Established."
    path.write_text(f'''<!doctype html><html><head><title>{title}</title>
      <meta name="description" content="{description}">
      <meta property="og:description" content="{description}">
      <meta name="twitter:description" content="{description}">
      {agent_files.share_tags(title, name, "Tracker map")}
      {"" if listed else '<meta name="robots" content="noindex">'}
      <link rel="icon" href="{relative("favicon.svg")}">
      <link rel="alternate" type="application/json" href="{api}">
      <link rel="stylesheet" href="{relative("assets/style.css")}?v=123#style">
      </head><body><header><div class="topbar">{SAVED_WORDMARK}</div><a class="navtitle" href="{back}">Back to the tracker</a><nav class="secnav"><a href="{back}#functions">Compare the institutes</a></nav>
      <h1 id="state-name">United Kingdom<span class="vh">: Established</span><i class="sw st-established"><svg><circle class="status-fill"></circle></svg></i></h1>
      <div class="state-head" id="c-gb"><p class="state-status"><a class="status-word" href="{relative("index.html")}#status-def-established">Established</a> 2 Nov 2023</p><div class="state-key"><div class="row">Institute</div></div></div></header>
      <main><div class="measure"><section class="state-section" id="record"><h2>Record</h2><article class="card"><a href="#c-gb">Record</a></article></section>
      <section class="state-section" id="sources"><h2>Sources</h2><div class="state-sources"><div class="how" id="how"><p>How we checked</p><p class="running-text">Last full check: by 16 Oct 2026.</p></div></div></section>
      <section class="state-section" id="cite-section"><h2>Cite</h2><p class="cite running-text" id="cite">Citation. <a href="https://doi.org/10.5281/zenodo.123456"><span class="ext-tail">DOI</span></a></p>
      <p class="state-actions"><a href="{api}" download data-command="record-json">Download this record (JSON)</a>
      <a href="mailto:editor@example.org" data-command="correction">Suggest a correction</a>
      <a href="{back}" data-command="back">Main page</a><a href="{back}#functions">Compare the institutes</a>{'<a href="index.html">All states</a>' if listed else ''}<a href="{relative("method.html")}" data-command="method">Full method</a></p></section>
      </div></main><footer><div class="foot-id">{SAVED_WORDMARK}<div id="foot"><p>Code: MIT</p></div></div></footer>
      <dialog class="palette" id="palette" data-root="{relative("index.html")[:-len("index.html")]}" data-states="palette.json?v=1"><input id="palette-q"><div id="palette-list"></div></dialog></body></html>''', encoding="utf-8")
    return tmp_path, data, path


def test_tracker_wordmark_is_the_template_as_saved(built_state):
    dist, data, _ = built_state
    index = dist / "index.html"
    index.write_text(index.read_text(encoding="utf-8").replace("Accelerate Europe</span>", "Accelerate</span>", 1), encoding="utf-8")
    assert any("header wordmark is not the template's" in error for error in check_page.check_state_pages(dist, data))


@pytest.mark.parametrize("change, problem", [
    (lambda soup: soup.select_one("article").insert(0, soup.new_tag("h4")), "heading levels out of order"),
    (lambda soup: soup.select_one("footer").decompose(), "expected one non-empty footer"),
])
def test_state_page_frame_and_headings(built_state, change, problem):
    dist, data, path = built_state
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    change(soup)
    path.write_text(str(soup), encoding="utf-8")
    errors = check_page.check_state_pages(dist, data)
    assert any(problem in error for error in errors), errors


@pytest.mark.parametrize("region", ["header", "footer"])
@pytest.mark.parametrize("change", ["missing", "wrong-url", "duplicate"])
def test_state_page_requires_ae_wordmark_links(built_state, region, change):
    dist, data, path = built_state
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    link = soup.select_one(f"{region} a.wordmark")
    if change == "missing":
        link.decompose()
    elif change == "wrong-url":
        link["href"] = "https://example.org/"
    else:
        link.insert_after(BeautifulSoup(WORDMARK_HTML, "html.parser").a)
    path.write_text(str(soup), encoding="utf-8")
    errors = check_page.check_state_pages(dist, data)
    assert any(f"expected one AE wordmark in {region}" in error for error in errors), errors


def test_state_pages_pass(built_state):
    dist, data, _ = built_state
    assert check_page.check_state_pages(dist, data) == []


@pytest.mark.parametrize("before, after", [
    ("check: by 16 Oct 2026.", "check on or before 16 Oct 2026."),  # the earlier wording
    ("check: by 16 Oct 2026.", "check: by 1 Oct 2026."),  # not the record's date
    ("check: by 16 Oct 2026.", "check: by 16 Oct 2026.</p><p>Next\u00a0check by 16 Jan 2027."),
    ("check: by 16 Oct 2026.", "check: 16 Oct 2026."),  # an upper bound said as the day
    ("Last full check:", '<abbr class="g" aria-description="Completed by this date.">Last full check</abbr>:'),  # a tooltip
    ('<p class="running-text">Last full check:', '<p class="running-text" title="The exact day was not recorded.">Last full check:'),
])
def test_state_page_check_date_wording(built_state, before, after):
    dist, data, path = built_state
    path.write_text(path.read_text(encoding="utf-8").replace(before, after), encoding="utf-8")
    assert check_page.check_state_pages(dist, data)
    # A recorded full check is dated on its day, so there the bare date is right.
    data["jurisdictions"][0]["check"]["last_checked_basis"] = "recorded_full_check"
    assert bool(check_page.check_state_pages(dist, data)) == (after != "check: 16 Oct 2026.")


@pytest.mark.parametrize("answer, passes", [
    ("", False),
    ('<p class="running-text why-fallback">We found no law or government decision in the United Kingdom that gives a body the task of testing advanced AI models.</p>', True),
    ('<p class="running-text why-none">A written reason.<sup class="cites">1</sup></p>', False),  # the record has no written reason
    ('<p class="running-text why-fallback">We found no body.</p><div class="body-group closest">Closest body</div>', False),
])
def test_a_none_identified_page_answers_why(built_state, answer, passes):
    dist, data, path = built_state
    data["jurisdictions"][0].update(status="none_identified")
    section = f'<section class="state-section" id="why"><h2>Testland does not currently have an AI security institute</h2>{answer}</section>' if answer else ""
    path.write_text(path.read_text(encoding="utf-8").replace('<section class="state-section" id="sources">', section + '<section class="state-section" id="sources">'), encoding="utf-8")
    assert any("No institute must" in e or "No institute section" in e for e in check_page.check_state_pages(dist, data)) is not passes
    if answer and "why-none" in answer:
        data["jurisdictions"][0]["check"]["why_none"] = "A written reason."
        assert not any("No institute must" in e or "No institute section" in e for e in check_page.check_state_pages(dist, data))


def test_the_status_line_defines_its_word_and_says_since_where_the_status_is_under_way(built_state):
    dist, data, path = built_state
    record, definitions = data["jurisdictions"][0], data["dataset"]["status_definitions"]
    page = check_page.BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    line = str(page.select_one(".state-status"))

    def fault(html, **changes):
        return check_page.status_line_fault(check_page.BeautifulSoup(html, "html.parser").p, {**record, **changes}, definitions, where)

    where = check_page.STATUS_HEAD
    assert fault(line) is None
    assert "linked to its definition" in fault('<p class="state-status">Established 2 Nov 2023</p>')
    assert "without a tooltip" in fault(line.replace('<a ', '<a aria-description="Created." '))
    where = "the line"  # on the tracker's own page the word is plain: the definitions are there
    assert "without a tooltip" in fault(line)
    line = line.replace(line[line.index("<a "):line.index(">Established")], '<span class="status-word"').replace("</a>", "</span>")
    assert fault(line) is None
    exploring = line.replace('<span class="status-word"', '<abbr class="g status-word" aria-description="Studied."').replace("</span>", "</abbr>").replace("Established", "Exploring")
    assert "defined term" in fault(exploring.replace(' aria-description="Studied."', ""), status="exploring")
    assert fault(exploring, status="exploring") == "the line must open with 'Exploring since 2 Nov 2023'"
    assert fault(exploring.replace("</abbr> ", "</abbr> since "), status="exploring") is None
    assert fault(line.replace("</span> ", "</span> since ")) == "the line must open with 'Established 2 Nov 2023'"
    undated = {k: v for k, v in record.items() if k != "status_since"}
    assert check_page.status_line_fault(check_page.BeautifulSoup(line, "html.parser").p, undated, definitions, "the line") == "the line must open with 'Established'"


def test_a_finding_never_repeats_the_status_above_it(built_state):
    dist, data, path = built_state
    record = data["jurisdictions"][0]
    row = '<div class="row"><div class="k">Finding</div><div class="v">{}</div></div>'
    said = check_page.STATUS_LABELS[record["status"]]
    card = '<article id="c-gb">' + row.format(said + " 1 June 2026: Cabinet confirms an exploration.") + "</article>"
    assert check_page.check_finding_repeats(card, data) == [f"GB: the finding repeats the status above it: '{said} 1 June 2026: Cabinet confirms an exploration.'"]
    assert check_page.check_finding_repeats(card.replace(said + " 1 June 2026: ", ""), data) == []
    none = dict(record, status="none_identified")

    def opened(text):
        return check_page.finding_repeat_fault(BeautifulSoup(row.format(text), "html.parser").div, none)

    assert opened("No qualifying institute identified. NASK describes research.") and opened("No qualifying designation confirmed; the bill is pending.")
    assert opened("No qualifying institute identified as of October 2026.") is None and opened("NASK describes research.") is None
    path.write_text(path.read_text(encoding="utf-8").replace('<div class="state-key">', '<div class="state-key">' + row.format(said + " 1 June 2026: Cabinet confirms."), 1), encoding="utf-8")
    assert any("repeats the status" in e for e in check_page.check_state_pages(dist, data))
    path.write_text(path.read_text(encoding="utf-8").replace(row.format(said + " 1 June 2026: Cabinet confirms."), row.format("Cabinet confirms.").replace("Finding", "Testing").replace("Cabinet", "Testing planned; cabinet")), encoding="utf-8")
    assert any("the Testing row's value opens with its label again" in e for e in check_page.check_state_pages(dist, data))


def test_a_parliament_step_line_says_the_status_is_unchanged(built_state):
    _, data, _ = built_state
    data["jurisdictions"][0]["timeline"] = [{"id": "step", "event": "parliament_step"}, {"id": "plan", "event": "commitment"}]
    row = '<li class="development-row" data-j="GB" data-events="{}"><p>House adopts an amendment.{}</p></li>'
    mark = ' <span class="small qualifiers status-unchanged">status unchanged</span>'
    assert check_page.check_parliament_steps(row.format("step", mark) + row.format("plan", ""), data) == []
    glued = mark.replace("unchanged<", '<span class="cite-glue">unchanged<span class="cites"><a class="cn">12</a></span></span><')
    assert check_page.check_parliament_steps(row.format("step", glued), data) == []  # as saved: the marker sits with the last word
    assert len(check_page.check_parliament_steps(row.format("step", ""), data)) == 1  # the step's line lacks it
    assert len(check_page.check_parliament_steps(row.format("plan", mark), data)) == 1  # another line carries it
    assert len(check_page.check_parliament_steps(row.format("step", mark.replace("unchanged<", "the same<")), data)) == 1


def test_a_state_page_lists_its_developments(built_state, monkeypatch):
    dist, data, path = built_state
    monkeypatch.setattr(check_page, "state_page_lists", lambda data: {"GB": {"developments": [{"events": ["step"]}, {"events": []}], "publications": []}})
    assert any("must list the state's 2 developments" in e for e in check_page.check_state_pages(dist, data))
    rows = '<section id="news"><ol><li class="development-row" data-events="step"></li><li class="development-row" data-events=""></li></ol></section>'
    path.write_text(path.read_text(encoding="utf-8").replace("</main>", rows + "</main>", 1), encoding="utf-8")
    assert not any("developments" in e for e in check_page.check_state_pages(dist, data))


def test_a_status_note_is_drawn_wherever_it_is_set(built_state):
    dist, data, path = built_state
    note = "Parliament has voted funds; the cabinet has not decided."
    data["jurisdictions"][0].update(status_note=note, status_note_source_ids=["one"])
    assert any("status note" in e for e in check_page.check_state_pages(dist, data))
    drawn = f'<p class="small status-note">{note}<sup class="cites"><a class="cn" data-source-id="one">1</a></sup></p>'
    path.write_text(path.read_text(encoding="utf-8").replace('<div class="state-key">', drawn + '<div class="state-key">'), encoding="utf-8")
    assert not any("status note" in e for e in check_page.check_state_pages(dist, data))
    again = path.read_text(encoding="utf-8").replace("<main", drawn + "<main", 1)
    path.write_text(again, encoding="utf-8")
    assert any("nowhere else" in e for e in check_page.check_state_pages(dist, data))
    path.write_text(again.replace(drawn + "<main", "<main"), encoding="utf-8")
    card = f'<article id="c-gb"><div class="row"><div class="k">Status</div><div class="v">Established</div>{drawn}</div></article>'
    assert check_page.check_status_notes(card, data) == []
    assert check_page.check_status_notes(card.replace(drawn, ""), data) == ["GB: the card must show the record's status note once, under the status"]
    assert check_page.check_status_notes(card.replace('data-source-id="one"', 'data-source-id="other"'), data) == ["GB: the card must cite the status note's own sources (['one'])"]
    data["jurisdictions"][0]["status_note"] = " ".join(["word"] * 31)
    assert any("over the limit" in e for e in check_page.check_status_notes(card.replace(note, data["jurisdictions"][0]["status_note"]), data))
    del data["jurisdictions"][0]["status_note"]
    assert check_page.check_status_notes(card, data) == ["GB: the card shows a status note the record does not have"]
    assert any("status note the record does not have" in e for e in check_page.check_state_pages(dist, data))
    path.write_text(again.replace(drawn + '<div class="state-key">', '<div class="state-key">'), encoding="utf-8")  # only the stray one is left
    assert any("nowhere else" in e for e in check_page.check_state_pages(dist, data))


def test_state_page_broad_search_has_its_own_label(built_state):
    dist, data, path = built_state
    data["jurisdictions"][0]["check"].update(method="broad_search", last_checked_basis="recorded_full_check")
    assert check_page.check_state_pages(dist, data)
    path.write_text(path.read_text(encoding="utf-8").replace("Last full check:", "Multi-state search:"), encoding="utf-8")
    assert check_page.check_state_pages(dist, data) == []


def test_missing_state_page(built_state):
    dist, data, path = built_state
    path.rename(path.with_suffix(".absent"))
    assert check_page.check_state_pages(dist, data) == [f"{agent_files.state_page('GB')}: missing state page"]


@pytest.mark.parametrize("selector, attribute, value, problem", [
    ('link[rel="canonical"]', "href", agent_files.PUBLIC_URL, "canonical link"),
    ('link[rel="stylesheet"]', "href", "missing.css?v=123#style", "relative links without a built file or anchor"),
    ('link[rel="stylesheet"]', "href", "/assets/style.css", "relative links without a built file or anchor"),
    ('article a[href^="#"]', "href", "#missing", "relative links without a built file or anchor"),
    ('article a[href^="#"]', "href", "../method.html#missing", "relative links without a built file or anchor"),
    ('link[rel="alternate"]', "href", "../api/v1/jurisdictions/GB.json", "resolve to api/v2/jurisdictions/GB.json"),
    ('a.navtitle', "href", "../index.html#c-fr", "back links"),
    ('.secnav a', "href", "../index.html#map", "links to the comparison"),
])
def test_state_page_bad_links(built_state, selector, attribute, value, problem):
    dist, data, path = built_state
    soup = BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")
    soup.select_one(selector)[attribute] = value
    path.write_text(str(soup), encoding="utf-8")
    errors = check_page.check_state_pages(dist, data)
    assert any(problem in error for error in errors), errors
    assert all(error.startswith(agent_files.state_page("GB") + ": ") for error in errors)


def test_unexpected_state_page(built_state):
    dist, data, path = built_state
    extra = path.with_name("extra.html")
    extra.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    assert check_page.check_state_pages(dist, data) == [f"{extra.relative_to(dist)}: unexpected state page"]


def test_state_page_gzip_budget(built_state, monkeypatch):
    dist, data, path = built_state
    monkeypatch.setattr(check_page, "STATE_PAGE_GZIP_BUDGET", check_page.gzip_size(path) - 1)
    assert any("over its budget" in error for error in check_page.check_state_pages(dist, data))


@pytest.mark.parametrize("change, problem", [
    (lambda dist, page: (page.parent / "palette.json").rename(page.parent / "palette.absent"), "the state pages' palette file is missing"),
    (lambda dist, page: (page.parent / "palette.json").write_text('{"labels": {}, "sections": [], "states": []}', encoding="utf-8"), "palette.json must list every jurisdiction with its page"),
    (lambda dist, page: (page.parent / "palette.json").write_text((page.parent / "palette.json").read_text(encoding="utf-8").replace('"world"', '"gone"'), encoding="utf-8"), "sections without an anchor on the tracker's page: ['gone']"),
    (lambda dist, page: (page.parent / "palette.json").write_text((page.parent / "palette.json").read_text(encoding="utf-8").replace('["Section", "map", ""], ', ""), encoding="utf-8"), "palette.json must list the tracker page's sections once each"),
    (lambda dist, page: (page.parent / "palette.json").write_text((page.parent / "palette.json").read_text(encoding="utf-8").replace("data/staff.csv", "data/other.csv"), encoding="utf-8"), "palette.json must list the downloads once each"),
    (lambda dist, page: (page.parent / "palette.json").write_text((page.parent / "palette.json").read_text(encoding="utf-8").replace('"publications.html"', '"gone.html"'), encoding="utf-8"), "palette.json: pages missing: ['publications.html']"),
    (lambda dist, page: page.write_text(page.read_text(encoding="utf-8").replace(' data-states="palette.json?v=1"', ""), encoding="utf-8"), "the page needs the palette dialog"),
    (lambda dist, page: page.write_text(page.read_text(encoding="utf-8").replace('<dialog class="palette" id="palette"', '<dialog class="palette" id="other"'), encoding="utf-8"), "the page needs the palette dialog"),
])
def test_state_page_palette(built_state, change, problem):
    dist, data, path = built_state
    change(dist, path)
    assert any(problem in error for error in check_page.check_state_pages(dist, data))


@pytest.mark.parametrize("public", [False, True])
def test_state_page_entry_points_follow_the_listing_flag(tmp_path, public):
    """Both states of agent_files.STATE_PAGES_LISTED: a site built one way passes that way and fails the other."""
    data = {"dataset": {"version": "2.0.0"}, "jurisdictions": [{"id": "GB", "name": "United Kingdom"}, {"id": "GH", "name": "Ghana"}]}

    def site(listed: bool) -> Path:
        root = tmp_path / ("listed" if listed else "unlisted")
        (root / "state").mkdir(parents=True)
        (root / "data").mkdir()
        (root / "api/v2").mkdir(parents=True)
        card = '<article class="card" data-j="GB"><div class="top">' + ('<h4 class="name"><a href="state/gb.html">United Kingdom</a></h4>' if listed else '<h4 class="name">United Kingdom</h4>') + "</div></article>"
        names = "".join(f'<tr data-j="{j["id"]}"><td>' + (f'<a href="{agent_files.state_page(j["id"])}">{j["name"]}</a>' if listed else f'<strong>{j["name"]}</strong>') + "</td></tr>" for j in data["jurisdictions"])
        row = f'<table class="world"><tbody id="world-rows">{names}</tbody></table>'
        (root / "index.html").write_text(f"<body>{card}{row}</body>", encoding="utf-8")
        (root / "method.html").write_text("<body></body>", encoding="utf-8")
        pages = [agent_files.PUBLIC_URL + agent_files.state_page(j["id"]) for j in data["jurisdictions"]]
        (root / "sitemap.xml").write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + "".join(f"<url><loc>{p}</loc></url>" for p in pages if listed) + "</urlset>", encoding="utf-8")
        rows = [dict(j, **({"page": page} if listed else {})) for j, page in zip(data["jurisdictions"], pages)]
        (root / "data/aisi.json").write_text(json.dumps({"jurisdictions": rows}), encoding="utf-8")
        (root / "api/v2/jurisdictions.json").write_text(json.dumps({"jurisdictions": rows}), encoding="utf-8")
        for j in data["jurisdictions"]:
            (root / agent_files.state_page(j["id"])).write_text("<html><head>" + ("" if listed else '<meta name="robots" content="noindex">') + "</head><body></body></html>", encoding="utf-8")
        return root

    assert check_page.state_page_listing_errors(site(public), data, public) == []
    if not public:  # every form of a link to a state page counts as an entry point
        for href in ("state/gb.html", "./state/gb.html", "/state/gb.html", agent_files.PUBLIC_URL + "state/gb.html", "state/gb.html#sources"):
            (tmp_path / "unlisted/method.html").write_text(f'<body><a href="{href}">x</a><a href="https://example.org/state/gb.html">elsewhere</a></body>', encoding="utf-8")
            assert any("method.html: links to state pages" in e for e in check_page.state_page_listing_errors(tmp_path / "unlisted", data, False)), href
        (tmp_path / "unlisted/method.html").write_text('<body><a href="https://example.org/state/gb.html">elsewhere</a></body>', encoding="utf-8")
        assert check_page.state_page_listing_errors(tmp_path / "unlisted", data, False) == []
    wrong = "\n".join(check_page.state_page_listing_errors(site(not public), data, public))
    for part in ("sitemap.xml", "noindex", "data/aisi.json", "api/v2/jurisdictions.json", "index.html" if not public else "its card has no link", *(["its table row"] if public else [])):
        assert part in wrong


@pytest.mark.parametrize("public", [False, True])
def test_sitemap_names_state_pages_only_when_listed(monkeypatch, public):
    monkeypatch.setattr(agent_files, "STATE_PAGES_LISTED", public)
    sitemap = agent_files.sitemap_xml({"dataset": {"as_of": "2026-12-14"}}, ["index.html", "method.html", "state/gb.html", "state/index.html", "state/palette.json"])
    assert (agent_files.PUBLIC_URL + "state/gb.html" in sitemap) is public
    # The index of the state pages is listed and unlisted with them, under its folder's address.
    assert (f"<loc>{agent_files.PUBLIC_URL}state/</loc>" in sitemap) is public
    assert all(agent_files.is_state_page(path) for path in ("state/index.html", "state/", "state", "state/gb.html"))
    assert not any(agent_files.is_state_page(path) for path in ("", "index.html", "method.html", "state/palette.json", "api/v1/"))
    assert agent_files.PUBLIC_URL + "method.html" in sitemap


def test_a_section_link_reads_as_its_heading(built_state):
    dist, data, path = built_state
    row = '<nav class="state-nav"><span class="group-links"><a href="#funding">{}</a></span></nav><section id="funding"><h2 id="funding-h">Funding and staff</h2></section>'
    page = path.read_text(encoding="utf-8")
    path.write_text(page.replace("</main>", row.format("Funding and staff") + "</main>", 1), encoding="utf-8")
    assert not any("section link" in e for e in check_page.check_state_pages(dist, data))
    path.write_text(page.replace("</main>", row.format("Funding") + "</main>", 1), encoding="utf-8")
    assert any("section link 'Funding' must read as its section's heading 'Funding and staff'" in e for e in check_page.check_state_pages(dist, data))


@pytest.mark.parametrize("extra, fault", [('<details><summary>Quote</summary></details>', None), ('<details><summary>Quotation</summary></details>', "fold label 'Quotation'"),
                                          ('<details><summary>2 more sources</summary></details>', None),
                                          ('<details><summary>1 more source</summary></details>', "hides one record"),
                                          ('<details><summary>Earlier and other funding records (1)</summary></details>', "hides one record"),
                                          ('<time datetime="2026-08-31">31 Aug 2026</time>', None), ('<time datetime="2026-08-31">Aug 2026</time>', "date 'Aug 2026'"),
                                          ('<time datetime="2026-08">Aug 2026</time>', None), ('<time datetime="2026">31 Aug 2026</time>', "date '31 Aug 2026'")])
def test_folds_and_dates_keep_one_form(built_state, extra, fault):
    dist, data, path = built_state
    path.write_text(path.read_text(encoding="utf-8").replace("</main>", extra + "</main>", 1), encoding="utf-8")
    found = [e for e in check_page.check_state_pages(dist, data) if "fold label" in e or "hides one record" in e or "does not give its datetime" in e]
    assert (found == []) if fault is None else any(fault in e for e in found)


FUNDING = ('<section class="state-section" id="funding"><h2>Funding and staff</h2><div data-record="funding" data-record-id="r">'
           '<p class="funding-native"><span class="budget-amount">€68.5m</span> proposed</p>{text}</div></section>')


@pytest.mark.parametrize("head, text, fault", [
    ("", '<p class="funding-caption">For the budget title.</p>', None),
    ("", '<p class="funding-caption">€68.5m for the budget title.</p>', "repeats its figure €68.5m"),
    ("", '<details><summary>Source statement</summary><p>€68.5m for the budget title.</p></details>', None),  # a closed fold
    ('<div class="row"><div class="v">€68.5m</div></div>', "", "the head repeats €68.5m"),
])
def test_each_figure_reads_once(built_state, head, text, fault):
    dist, data, path = built_state
    path.write_text(path.read_text(encoding="utf-8").replace("</main>", head + FUNDING.format(text=text) + "</main>", 1), encoding="utf-8")
    found = [e for e in check_page.check_state_pages(dist, data) if "repeats" in e]
    assert (found == []) if fault is None else any(fault in e for e in found)


def test_functions_vocabulary_one_access_line_and_no_evaluation_work_row():
    """Item 4 (owner, 16 Dec 2026): model access is one line under Model testing; Evaluation work has no row (owner, 21 Dec 2026)."""
    data = {"institutes": [{"id": "i", "model_access": {"value": "none_found"}}]}
    record = {"id": "XX", "institute_id": "i"}
    good = ('<main><section id="does"><ul><li data-code="model_testing"><p class="fn-access">We found no privileged model access.</p></li></ul></section>'
            '</main>')
    assert check_page.functions_vocabulary_faults(BeautifulSoup(good, "html.parser"), record, data) == []
    for broken, message in (
        (good.replace('data-code="model_testing"', 'data-code="research"'), "under Model testing"),
        (good.replace("no privileged", "OpenAI"), "expected"),
        (good.replace('<section id="does">', '<section id="does"><div class="state-rows"></div>'), "head rows"),
        (good.replace("</main>", '<div class="row" data-row="Evaluation work"></div></main>'), "no Evaluation work row"),
        (good.replace('<p class="fn-access">We found no privileged model access.</p>', ""), "under Model testing"),
        (good.replace('<section id="does">', '<section id="does" hidden>').replace('<ul><li data-code="model_testing"><p class="fn-access">We found no privileged model access.</p></li></ul>', ""), "under Model testing"),
    ):
        assert any(message in fault for fault in check_page.functions_vocabulary_faults(BeautifulSoup(broken, "html.parser"), record, data)), message


def test_link_style_faults_follow_the_one_link_rule():
    """Owner, 16 Dec 2026 (item 28): quiet in lists, underlined in sentences; the arrow on outside links only."""

    def faults(body):
        return check_page.link_style_faults(BeautifulSoup(f"<main>{body}</main>", "html.parser"))

    good = (
        '<ul class="quiet-links"><li><a href="https://example.org/a">Title <span class="ext-tail">a</span></a></li></ul>'
        '<p>See <a href="#outputs">Outputs</a> and <a href="https://example.org/b">the <span class="ext-tail">report</span></a>.</p>'
        '<p class="cn"><a class="cn" href="#s1">1</a></p>'
    )
    assert faults(good) == []
    assert any("without the arrow" in f for f in faults('<p><a href="https://example.org/c">report</a></p>'))
    assert any("with the arrow" in f for f in faults('<p><a href="#x">here <span class="ext-tail">x</span></a></p>'))
    assert any("outside a quiet-links list" in f for f in faults('<ul><li><a href="#x">Item</a></li></ul>'))
    assert any("in a sentence inside a quiet-links" in f for f in faults('<ul class="quiet-links"><li><p>Text <a href="#x">here</a>.</p></li></ul>'))
    assert any("in a sentence inside a quiet-links" in f for f in faults('<ul class="quiet-links"><li>See <a href="#outputs">Outputs</a>.</li></ul>'))
    assert any("in a sentence inside a quiet-links" in f for f in faults('<table class="quiet-links"><tr><td>See <a href="#x">this</a>.</td></tr></table>'))
    assert any("in a sentence inside a quiet-links" in f for f in faults('<ul class="quiet-links"><li>A <a href="#x">report</a> exists.</li></ul>'))
    host = check_page.PUBLIC_URL.split("//", 1)[1].split("/", 1)[0]
    assert faults(f'<p><a href="https://{host}:443/state/de.html">page</a></p>') == []  # the tracker's own address, default port spelt out
    assert any("with the arrow" in f for f in faults(f'<p><a href="https://{host.upper()}/x">page <span class="ext-tail">x</span></a></p>'))


FUNCTIONS = ('<div class="state-functions"><div class="fn-fold-table"><div class="fn-fold-head"><span></span>'
             '<span class="fn-fold-colhead" data-col="institute">UK AISI</span><span class="fn-fold-colhead" data-col="office">EU AI Office</span></div>'
             '<details class="fn-fold" id="fn-research"><summary class="fn-fold-line"><span class="fn-fold-name">Research</span>'
             '<span class="fn-fold-cell"><span class="vh">UK AISI: </span>Active</span><span class="fn-fold-cell"><span class="vh">EU AI Office: </span>Active</span>'
             '</summary><div class="fn-fold-body">Entries</div></details></div></div>')


@pytest.mark.parametrize("change, problem", [
    (lambda html: html, None),
    (lambda html: html.replace('<span class="vh">EU AI Office: </span>', '<span class="vh">Office: </span>'), "names its cells"),
    (lambda html: html.replace('<span class="fn-fold-name">Research</span>', '<span class="fn-fold-name"><a href="#x">Research</a></span>'), "holds a control in its line"),
    (lambda html: html.replace('data-col="institute">UK AISI<', 'data-col="institute">AISI<'), "Functions head 'AISI' is not 'UK AISI'"),
    (lambda html: html.replace('data-col="institute"', 'data-col="other"'), "has no institute column"),
])
def test_the_functions_table_names_its_columns_in_every_row(built_state, change, problem):
    """Item 37 (owner, 16 and 17 Dec 2026): one cell per head, each naming its column; nothing interactive in a row's line."""
    dist, data, path = built_state
    data["institutes"] = [{"id": "gb-aisi", "jurisdiction_id": "GB", "name": "AI Security Institute", "short_name": "UK AISI", "status": "established"}]
    path.write_text(path.read_text(encoding="utf-8").replace('</section>\n      <section class="state-section" id="sources">',
                                                             change(FUNCTIONS) + '</section>\n      <section class="state-section" id="sources">', 1), encoding="utf-8")
    errors = [e for e in check_page.check_state_pages(dist, data) if "Functions" in e]
    assert (not errors) if problem is None else any(problem in e for e in errors), errors


def test_a_record_check_with_nothing_to_test_is_a_fault(built_state):
    """The data has sources, but no page shows a source list: the checks on them must not pass."""
    dist, data, _ = built_state
    errors = check_page.check_state_pages(dist, data | {"sources": [{"id": "a", "url": "https://example.org/", "title": "A"}]})
    assert "state pages: no source entry was tested on any page" in errors
