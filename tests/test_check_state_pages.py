"""State-page gate checks against a small built site, without a browser."""

import posixpath
from pathlib import Path

import pytest
from bs4 import BeautifulSoup

from scripts import agent_files, check_page
from scripts.wordmark import WORDMARK_HTML


@pytest.fixture
def built_state(tmp_path):
    data = {"dataset": {"version": "2.0.0"}, "jurisdictions": [
        {"id": "GB", "name": "United Kingdom", "status": "established"},
    ]}
    name = agent_files.state_page("GB")
    path = tmp_path / name
    path.parent.mkdir(parents=True)
    for asset in ("favicon.svg", "method.html", "api/v2/jurisdictions/GB.json", "assets/style.css"):
        target = tmp_path / asset
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("fixture", encoding="utf-8")
    (tmp_path / "index.html").write_text('<h2 id="world">Worldwide</h2><article id="c-gb"></article>', encoding="utf-8")
    address = agent_files.PUBLIC_URL + name
    (tmp_path / "sitemap.xml").write_text(
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{address}</loc></url></urlset>', encoding="utf-8")

    def relative(asset):
        return posixpath.relpath(asset, Path(name).parent.as_posix())

    api = relative("api/v2/jurisdictions/GB.json")
    back = relative("index.html") + "#c-gb"
    title, description = "United Kingdom | Tracker", "United Kingdom: Established."
    path.write_text(f'''<!doctype html><html><head><title>{title}</title>
      <meta name="description" content="{description}">
      <meta property="og:description" content="{description}">
      <meta name="twitter:description" content="{description}">
      {agent_files.share_tags(title, name, "Tracker map")}
      <link rel="canonical" href="{address}">
      <link rel="icon" href="{relative("favicon.svg")}">
      <link rel="alternate" type="application/json" href="{api}">
      <link rel="stylesheet" href="{relative("assets/style.css")}?v=123#style">
      </head><body><header><div class="topbar">{WORDMARK_HTML}</div><a class="navtitle" href="{back}">Back to the tracker</a>
      </header><main><div class="measure"><div class="state-heading"><h1 id="state-name">United Kingdom</h1><span class="smark"><i class="sw st-established" aria-hidden="true"><svg><circle class="status-fill"></circle></svg></i><span>Established</span></span></div>
      <section aria-labelledby="stands"><h2 id="stands">Where United Kingdom stands</h2><div class="row"><div class="k">Next step</div><div class="v">None on record.</div></div></section>
      <section aria-labelledby="record"><h2 id="record">The record</h2><article class="card" id="c-gb" aria-labelledby="state-name"><a href="#c-gb">Record</a></article></section>
      <section aria-labelledby="peers"><h2 id="peers">What peers set up</h2></section>
      <section aria-labelledby="cite-share"><h2 id="cite-share">Cite and share</h2>
      <p class="running-text state-links"><a href="{api}" download>Download this record (JSON)</a>
      <a href="mailto:editor@example.org">Suggest a correction</a>
      <a href="{back}">See it on the tracker</a><a href="{relative("method.html")}">Full method</a></p>
      <p class="cite running-text" id="cite">Citation. <a href="https://doi.org/10.5281/zenodo.123456">DOI</a></p>
      </section></div></main><footer><div class="foot-id">{WORDMARK_HTML}<div id="foot"><p>Code: MIT</p></div></div></footer></body></html>''', encoding="utf-8")
    return tmp_path, data, path


@pytest.mark.parametrize("change, problem", [
    (lambda soup: soup.select_one("article").insert(0, soup.new_tag("h4")), "heading levels out of order"),
    (lambda soup: soup.select_one("#peers").decompose(), "four state sections in order"),
    (lambda soup: soup.select_one(".row").decompose(), "Next step row"),
    (lambda soup: soup.main.append(soup.select_one(".state-links")), "link line must contain"),
    (lambda soup: soup.header.append(soup.select_one(".state-heading")), "h1 inside main"),
    (lambda soup: soup.select_one(".smark").decompose(), "status mark"),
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


def test_state_page_byte_budget(built_state, monkeypatch):
    dist, data, path = built_state
    monkeypatch.setattr(check_page, "STATE_PAGE_BYTES_BUDGET", path.stat().st_size - 1)
    assert any("over its budget" in error for error in check_page.check_state_pages(dist, data))
