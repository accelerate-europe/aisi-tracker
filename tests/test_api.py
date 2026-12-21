"""The static per-record API matches the full dataset it is generated from (built from the real data)."""

import csv
import hashlib
import json
import os
import re
import sys

import pytest

from scripts import agent_files, build


def test_other_copy_anchor_and_its_source_are_in_the_record_api():
    from scripts.agent_files import record_sources

    anchor = {"kind": "membership", "text": "The lab belongs to the institute.", "source_id": "unit-source"}
    record = {"id": "lab", "source_ids": ["quote-source", "unit-source"]}
    published = {"sources": [
        {"id": "quote-source", "url": "https://example.org/quote", "title": "Quote source", "excerpts": [
            {"text": "The lab tests models.", "supports": ["/institutes/0/name"], "anchors": [anchor]}]},
        {"id": "unit-source", "url": "https://example.org/unit", "title": "Unit membership", "excerpts": []}]}
    exported = record_sources(published, [("/institutes/0", "/record", record)])
    sources = {s["id"]: s for s in exported}
    assert sources["quote-source"]["excerpts"] == [{"text": "The lab tests models.", "supports": ["/record/name"], "anchors": [anchor]}]
    assert sources["unit-source"]["title"] == "Unit membership"


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("api") / "site"
    argv = sys.argv
    sys.argv = ["build.py", "--out", str(out)]
    try:
        build.main()
    finally:
        sys.argv = argv
    return out


def test_module_fixture_build_skips_the_browser(site):
    """The module-scoped build must not pre-render: the fast check starts no Chrome."""
    assert not re.search(r"<html[^>]*data-prerendered", (site / "index.html").read_text(encoding="utf-8"))


def unrendered(errors):
    """Gate errors bar card presence: cards exist only in the pre-rendered page, which tests never make
    (no browser in the fast check); the gate checks card links on the real pre-rendered build."""
    return [e for e in errors if not e.endswith("links to a card the page lacks")]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_function_summaries_reach_download_page_and_datapackage(site):
    expected = load(build.DATA)["dataset"]["vocabularies"]["function"]
    assert all(entry["summary"] for entry in expected.values())
    for name in ("aisi.json", "page.json"):
        assert load(site / "data" / name)["dataset"]["vocabularies"]["function"] == expected
    assert load(site / "data/datapackage.json")["vocabularies"]["function"] == expected


def named_sources(node):
    """Hand-written walk: strings in any *source_ids list or anywhere under a citations object."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key.endswith("source_ids") or key == "citations":
                yield from strings(value)
            else:
                yield from named_sources(value)
    elif isinstance(node, list):
        for value in node:
            yield from named_sources(value)


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from strings(value)


def resolve(document, pointer):
    for part in pointer.split("/")[1:]:
        document = document[int(part)] if isinstance(document, list) else document[part.replace("~1", "/").replace("~0", "~")]
    return document


def file_parts(full, kind, index):
    """(aisi.json prefix, file prefix, record) for every record a file holds, worked out by hand."""
    record = full[kind][index]
    parts = [(f"/{kind}/{index}", "/record", record)]
    if kind == "jurisdictions" and record.get("institute_id"):
        (n,) = [n for n, i in enumerate(full["institutes"]) if i["id"] == record["institute_id"]]
        parts.append((f"/institutes/{n}", "/institute/record", full["institutes"][n]))
    return parts


def test_api_files_match_aisi_json(site):
    full = load(site / "data/aisi.json")
    root = site / f"api/v{full['dataset']['version'].split('.')[0]}"
    sources = {s["id"]: s for s in full["sources"]}
    compact = load(root / "jurisdictions.json")["jurisdictions"]
    listed = agent_files.state_pages_listed()  # the built site follows the flag: unlisted pages have no address in data or API
    assert compact == [{"id": j["id"], "name": j["name"], "status": j["status"], "status_since": j.get("status_since"),
                        "institute": j.get("institute_id")} | ({"page": j["page"]} if listed else {}) for j in full["jurisdictions"]]
    page_file = load(site / "data/page.json")
    assert page_file["state_pages_listed"] is listed
    pages = {j["id"]: j for j in page_file["jurisdictions"]}
    for j in full["jurisdictions"]:
        assert j.get("page") == (agent_files.PUBLIC_URL + agent_files.state_page(j["id"]) if listed else None)
        assert pages[j["id"]].get("page") == j.get("page")
        assert pages[j["id"]]["page_path"] == agent_files.state_page(j["id"])  # the state pages' own palette needs it either way
        assert "card" not in j and "page_path" not in j
    for kind in ("jurisdictions", "institutes"):
        assert sorted(p.stem for p in (root / kind).iterdir()) == sorted(r["id"] for r in full[kind])
        for index, record in enumerate(full[kind]):
            served = load(root / kind / f"{record['id']}.json")
            parts = file_parts(full, kind, index)
            assert served["aisi_json_pointer"] == parts[0][0] and served["record"] == record
            assert served["dataset"]["version"] == full["dataset"]["version"]
            expected_excerpts = {}
            for source in full["sources"]:
                for excerpt in source.get("excerpts", []):
                    inner = [target + p.removeprefix(prefix) for p in excerpt["supports"]
                             for prefix, target, _ in parts if p == prefix or p.startswith(prefix + "/")]
                    if inner:
                        expected_excerpts.setdefault(source["id"], []).append({**excerpt, "supports": inner})
            named = set().union(*(set(named_sources(r)) for _, _, r in parts))
            expected_ids = (named & set(sources)) | set(expected_excerpts)
            assert [s["id"] for s in served["sources"]] == sorted(expected_ids)
            for entry in served["sources"]:
                original = sources[entry["id"]]
                assert set(entry) <= {"id", "title", "title_en", "url", "archive_url", "excerpts"}
                for key in ("title", "title_en", "url", "archive_url"):
                    assert entry.get(key) == original.get(key)
                assert [dict(sorted(e.items())) for e in entry["excerpts"]] == [dict(sorted(e.items())) for e in expected_excerpts.get(entry["id"], [])]


def test_currency_symbols_are_page_only_and_exports_keep_iso(site):
    from scripts.check_page import page_currency

    authored = load(build.DATA)
    full = load(site / "data/aisi.json")
    page = load(site / "data/page.json")
    root = site / f"api/v{full['dataset']['version'].split('.')[0]}"
    with (site / "data/funding.csv").open(newline="") as stream:
        rows = {row["id"]: row for row in csv.DictReader(stream)}
    inputs = {record["id"]: record for institute in authored["institutes"] for record in institute.get("funding", [])}
    pages = {institute["id"]: institute for institute in page["institutes"]}
    changed_on_page = 0
    for institute in full["institutes"]:
        served = load(root / "institutes" / f"{institute['id']}.json")["record"]
        assert served.get("funding", []) == institute.get("funding", [])
        assert served["display"]["funding_records"] == institute["display"]["funding_records"]
        for record in institute.get("funding", []):
            original = inputs[record["id"]]
            assert record.get("currency") == original.get("currency")
            assert rows[record["id"]]["currency"] == (original.get("currency") or "")
            for key in ("description", "notes", "annual_basis"):
                if key in original:
                    assert record.get(key) == original[key]
                    assert rows[record["id"]][key] == (original[key] or "")
            labels = record.get("display", {})
            if record.get("amount") is not None:
                for key in ("value", "native_value"):
                    value = labels[key]
                    assert re.search(r"\b(?:EUR|" + re.escape(record["currency"]) + r") [\d~]", value), value
                    assert pages[institute["id"]]["display"]["funding_records"][record["id"]]["display"][key] == value
                    changed_on_page += page_currency(value) != value
    assert changed_on_page > 0


def test_state_file_embeds_its_institute_and_every_pointer_resolves_inside_it(site):
    full = load(site / "data/aisi.json")
    root = site / f"api/v{full['dataset']['version'].split('.')[0]}"
    embedded = 0
    for index, record in enumerate(full["jurisdictions"]):
        served = load(root / "jurisdictions" / f"{record['id']}.json")
        assert list(served) == ["dataset", "aisi_json_pointer", "record", "institute", "sources"]
        if not record.get("institute_id"):
            assert served["institute"] is None
        else:
            embedded += 1
            institute = served["institute"]
            pointer = institute["aisi_json_pointer"]
            assert resolve(full, pointer) == institute["record"] == load(root / "institutes" / f"{record['institute_id']}.json")["record"]
            assert (institute["record"]["id"], institute["record"]["jurisdiction_id"]) == (record["institute_id"], record["id"])
        for _, target, _ in file_parts(full, "jurisdictions", index):
            assert resolve(served, target) is not None
        for entry in served["sources"]:
            for excerpt in entry["excerpts"]:
                for pointer in excerpt["supports"]:
                    (prefix, target) = next((p, t) for p, t, _ in sorted(file_parts(full, "jurisdictions", index), key=lambda x: -len(x[1])) if pointer == t or pointer.startswith(t + "/"))
                    assert resolve(served, pointer) == resolve(full, prefix + pointer.removeprefix(target)), (record["id"], pointer)
    assert embedded == len(full["institutes"])


def test_state_file_keeps_off_card_sources_and_no_private_copies(site):
    from scripts.display import DOWNLOAD_ONLY_FIELDS

    full = load(site / "data/aisi.json")
    root = site / f"api/v{full['dataset']['version'].split('.')[0]}"
    # Local paths, the snapshot setting and, when configured, the private store's own path.
    private_markers = ["/Users/", "file://", "AISI_SNAPSHOTS"]
    if os.environ.get("AISI_SNAPSHOTS"):
        private_markers.append(os.path.expanduser(os.environ["AISI_SNAPSHOTS"]).rstrip("/"))
    checked = 0
    for institute in full["institutes"]:
        off_card = set().union(*(set(named_sources(institute.get(f, {}))) for f in DOWNLOAD_ONLY_FIELDS)) - set(institute["display"]["source_links"])
        off_card &= {s["id"] for s in full["sources"]}
        served = load(root / "jurisdictions" / f"{institute['jurisdiction_id']}.json")
        assert off_card <= {s["id"] for s in served["sources"]}, institute["id"]
        checked += len(off_card)
        text = json.dumps(served, ensure_ascii=False)
        assert '"snapshot"' not in text and "sha256" not in text.replace("sha256:", "")
        assert not any(marker in text for marker in private_markers), institute["id"]
    assert checked, "no off-card source found to check"


def test_api_major_follows_the_dataset_version(site):
    from scripts.agent_files import api_files

    full = load(site / "data/aisi.json")
    full["dataset"]["version"] = "7.2.0"
    paths = list(api_files(full))
    assert paths and all(path.startswith("api/v7/") for path in paths)


def test_api_index_lists_every_file_pattern_and_record(site):
    full = load(site / "data/aisi.json")
    major = full["dataset"]["version"].split(".")[0]
    index = load(site / f"api/v{major}/index.json")
    assert index["api_version"] == major
    assert index["institute_ids"] == [i["id"] for i in full["institutes"]]
    here = site / f"api/v{major}"
    for entry in index["files"]:
        for path in [entry["path"]] if "{id}" not in entry["path"] else [
                entry["path"].replace("{id}", r["id"]) for r in full[entry["path"].split("/")[0]]]:
            assert (here / path).is_file(), path
    for path in index["full_dataset"].values():
        assert (here / path).resolve().is_file(), path
    assert index["status_definitions"] == full["dataset"]["status_definitions"]


def test_api_landing_page_links_resolve(site):
    from bs4 import BeautifulSoup

    major = load(site / "data/aisi.json")["dataset"]["version"].split(".")[0]
    here = site / f"api/v{major}"
    page = BeautifulSoup((here / "index.html").read_text(encoding="utf-8"), "html.parser")
    hrefs = [a["href"] for a in page.select("main a")]
    assert {"index.json", "jurisdictions.json", "../../data/aisi.json", "../../llms.txt"} <= set(hrefs)
    for href in hrefs:
        target = (here / href).resolve()
        assert (target / "index.html").is_file() if href.endswith("/") else target.is_file(), href
    # Every file item has one shape: the path in code (linked for a file), for a URL pattern
    # ", for example" and a linked example in code, then ": " and a description ending in a full stop.
    items = page.select("main ul > li")
    assert items
    for li in items:
        codes = li.find_all("code", recursive=True)
        text = " ".join(li.get_text().split())
        path = codes[0].get_text()
        assert text.startswith(path), text
        rest = text[len(path):]
        if "{id}" in path:
            example = codes[1].get_text()
            assert codes[1].parent.name == "a" and codes[1].parent["href"] == example, text
            assert rest.startswith(f", for example {example}: "), text
        else:
            assert codes[0].parent.name == "a" and codes[0].parent["href"] == path and len(codes) == 1, text
            assert rest.startswith(": "), text
        assert text.endswith(".") and text.count(": ") >= 1, text


def test_every_page_has_the_same_wordmark_in_head_and_footer(site):
    from bs4 import BeautifulSoup

    from scripts import preview
    from scripts.wordmark import WORDMARK_HTML

    main = (build.ROOT / "site/index.html").read_text(encoding="utf-8")
    major = load(site / "data/aisi.json")["dataset"]["version"].split(".")[0]
    pages = {name: (site / name).read_text(encoding="utf-8") for name in ("index.html", "method.html", f"api/v{major}/index.html", "404.html")}
    pages.update({"main source": main,
                  "preview index": preview.index_html({"folders": {}, "frozen": {}}, set()),
                  "preview 404": preview.not_found_html()})
    assert main.count(WORDMARK_HTML) == 2  # the authored source spells the one shared string
    def shape(node):  # parsed, so a pre-rendered page's literal star equals the source's &#9733;
        return node.name, dict(node.attrs), node.get_text(), [(c.name, dict(c.attrs), c.get_text()) for c in node.find_all(True)]
    want = shape(BeautifulSoup(WORDMARK_HTML, "html.parser").select_one(".wordmark"))
    for name, text in pages.items():
        page = BeautifulSoup(text, "html.parser")
        assert [shape(n) for n in page.select(".wordmark")] == [want, want], name
        assert len(page.select("body > header")) == 1, name
        assert len(page.select("body > header .wordmark")) == 1, name
        assert len(page.select("body > footer .wordmark")) == 1, name


def test_orientation_is_one_text_in_three_places(site):
    from bs4 import BeautifulSoup

    from scripts.agent_files import PUBLIC_URL

    major = load(site / "data/aisi.json")["dataset"]["version"].split(".")[0]
    sections = [(s["heading"], s["text"]) for s in load(site / f"api/v{major}/index.json")["orientation"]]
    block = BeautifulSoup((site / "index.html").read_text(encoding="utf-8"), "html.parser").select_one("#using-data")
    assert [a["href"] for a in block.select(".dlist a")] == [f"api/v{major}/index.json", "llms.txt", "feed.xml"]
    assert all(a.select_one(".d").get_text(strip=True) for a in block.select(".dlist a"))
    llms = (site / "llms.txt").read_text(encoding="utf-8")
    for heading, text in sections:
        assert text in llms
    # The per-record examples in the Files list link built files.
    examples = re.findall(r"\]\((https://[^)]*/api/v\d+/(?:jurisdictions|institutes)/[^)]*)\) \(`[^`]*\{id\}\.json`", llms)
    assert len(examples) == 2, examples
    for link in examples:
        assert (site / link.removeprefix(PUBLIC_URL)).is_file(), link
    readme = (build.ROOT / "README.md").read_text(encoding="utf-8")
    assert "<!-- agents:start -->" not in readme and "llms.txt" in readme


def test_gate_accepts_the_built_agent_files(site):
    from scripts import check_page

    assert unrendered(check_page.check_agent_files(site)) == []


@pytest.mark.parametrize(("url", "message"), [
    ("https://public-url-not-decided.invalid/", "still the placeholder"),
    ("http://example.org/", "https address ending in /"),
    ("https://example.org/aisi", "https address ending in /"),
    ("https://example.org/aisi/", None),
])
def test_public_url_must_be_a_real_https_address(url, message):
    from scripts import agent_files

    errors = agent_files.public_url_errors(url)
    assert (message is None and errors == []) or (len(errors) == 1 and message in errors[0])


@pytest.mark.parametrize("page", ["<!-- build:head -->", "<!-- build:head --><!-- build:head --><!-- build:using-data -->"])
def test_page_needs_each_build_marker_once(site, page):
    with pytest.raises(ValueError, match="needs exactly one"):
        build.generated_page(page, load(site / "data/aisi.json"), [])


def test_social_metadata_urls_and_shipped_image(site):
    from bs4 import BeautifulSoup
    from PIL import Image
    from scripts import agent_files

    page = BeautifulSoup((site / "index.html").read_text(), "html.parser")
    assert [node["content"] for node in page.select('meta[name="twitter:card"]')] == [
        "summary_large_image"
    ]
    assert [node["href"] for node in page.select('link[rel="canonical"]')] == [
        agent_files.PUBLIC_URL
    ]
    assert [node["content"] for node in page.select('meta[property="og:url"]')] == [
        agent_files.PUBLIC_URL
    ]
    assert [node["content"] for node in page.select('meta[property="og:image"]')] == [
        agent_files.PUBLIC_URL + "social-preview.png"
    ]
    with Image.open(site / "social-preview.png") as image:
        assert image.format == "PNG"
        assert image.size == (1200, 630)
        assert image.info["Title"] == page.h1.get_text()  # the image shows the heading; the title in the head is longer
    assert [n["content"] for n in page.select('meta[name="twitter:image"]')] == [agent_files.PUBLIC_URL + "social-preview.png"]
    assert [n["content"] for n in page.select('meta[property="og:site_name"]')] == [agent_files.SITE_NAME]
    for selector in ('meta[property="og:title"]', 'meta[name="twitter:title"]'):
        assert [n["content"] for n in page.select(selector)] == [page.title.get_text()]
    method = BeautifulSoup((site / "method.html").read_text(), "html.parser")
    for prop, want in (("og:title", method.title.get_text()), ("twitter:title", method.title.get_text()), ("og:url", agent_files.PUBLIC_URL + "method.html"),
                       ("og:image", agent_files.PUBLIC_URL + "social-preview.png"), ("twitter:image", agent_files.PUBLIC_URL + "social-preview.png")):
        assert [n["content"] for n in method.select(f'meta[property="{prop}"], meta[name="{prop}"]')] == [want], prop
    for selector in ('meta[property="og:description"]', 'meta[name="twitter:description"]', 'meta[name="description"]'):
        assert method.select_one(selector)["content"]


def test_head_urls_follow_public_url(dataset, monkeypatch):
    from bs4 import BeautifulSoup
    from scripts import agent_files

    monkeypatch.setattr(agent_files, "PUBLIC_URL", "https://example.org/tracker/")
    head = BeautifulSoup(agent_files.head_links(dataset, "Example <title>"), "html.parser")
    credit = ", ".join(m["name"] for m in dataset["dataset"]["maintainers"])
    assert head.select_one('meta[property="og:image:alt"]')["content"] == f"Example <title>. {dataset['dataset']['publisher']}, compiled by {credit}."
    assert (
        head.select_one('link[rel="canonical"]')["href"]
        == "https://example.org/tracker/"
    )
    assert (
        head.select_one('meta[property="og:url"]')["content"]
        == "https://example.org/tracker/"
    )
    assert (
        head.select_one('meta[property="og:image"]')["content"]
        == "https://example.org/tracker/social-preview.png"
    )


def test_cff_repository_code_uses_dataset_metadata(dataset):
    import yaml
    from scripts import agent_files

    dataset["dataset"]["repository"] = "https://github.com/example/tracker"
    cff = yaml.safe_load(agent_files.citation_cff(dataset))
    assert cff["repository-code"] == "https://github.com/example/tracker"
    assert cff["type"] == "dataset"
    assert cff["license"] == "CC-BY-4.0"  # a single SPDX string: Zenodo rejects a list
    assert "license-url" not in cff
    assert "CC BY 4.0 (LICENSE-DATA). Code: MIT (LICENSE)." in cff["message"]
    assert cff["date-released"] == dataset["changelog"][-1]["date"] == dataset["dataset"]["as_of"]
    assert dataset["dataset"]["license_note"] in cff["message"]
    del dataset["dataset"]["repository"]
    assert "repository-code" not in yaml.safe_load(agent_files.citation_cff(dataset))


def test_licence_notice_in_generated_files(dataset, build_env, monkeypatch):
    import yaml
    from conftest import write_json

    notice = (
        "The licence covers our own compilation, text and data. "
        "Quotations from sources remain with their rights holders."
    )
    write_json(build.DATA, dataset)
    monkeypatch.setattr(sys, "argv", ["build.py"])
    build.main()
    site = build.DIST
    assert load(site / "data/aisi.json")["dataset"]["license_note"] == notice
    assert load(site / "data/datapackage.json")["license_note"] == notice
    assert notice in (site / "llms.txt").read_text()
    assert notice in yaml.safe_load((build.ROOT / "CITATION.cff").read_text())["message"]
    for path in (site / "api").rglob("*.json"):
        assert load(path)["dataset"]["license_note"] == notice, path


@pytest.mark.parametrize(
    ("name", "old", "new", "message"),
    [
        (
            "index.html",
            'href="favicon.svg"',
            'href="/favicon.svg"',
            "index.html: expected relative SVG favicon",
        ),
        (
            "404.html",
            'href="/favicon.svg"',
            'href="favicon.svg"',
            "404.html: expected root-relative SVG favicon",
        ),
        (
            "method.html",
            'href="favicon.svg"',
            'href="/favicon.svg"',
            "method.html: expected relative SVG favicon",
        ),
        (
            "404.html",
            'href="/"',
            'href="index.html"',
            "404.html: missing root recovery link",
        ),
        (
            "404.html",
            'content="noindex"',
            'content="index"',
            "404.html: missing noindex",
        ),
        (
            "404.html",
            "<h1>Page not found</h1>",
            "<p>Welcome</p>",
            "404.html: missing h1",
        ),
        (
            "favicon.svg",
            'viewBox="0 0 32 32"',
            'viewBox="0 0 0 0"',
            "favicon.svg: expected a 32-unit SVG icon",
        ),
        (
            "LICENSE-DATA",
            "Creative Commons Attribution 4.0 International Public License",
            "MIT License",
            "LICENSE-DATA: missing CC BY 4.0 legal code",
        ),
        (
            "LICENSE",
            "Permission is hereby granted",
            "All rights reserved",
            "LICENSE: missing MIT licence text",
        ),
    ],
)
def test_launch_asset_mutations(site, tmp_path, name, old, new, message):
    from scripts import check_page

    for file in ("index.html", "404.html", "method.html", "favicon.svg", "LICENSE", "LICENSE-DATA"):
        (tmp_path / file).write_bytes((site / file).read_bytes())
    assert check_page.check_launch_assets(tmp_path) == []
    path = tmp_path / name
    assert old in path.read_text(encoding="utf-8")
    path.write_text(
        path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8"
    )
    assert message in check_page.check_launch_assets(tmp_path)


@pytest.mark.parametrize("missing", ["404.html", "method.html", "favicon.svg", "LICENSE", "LICENSE-DATA"])
def test_launch_assets_missing_file(site, tmp_path, missing):
    from scripts import check_page

    for file in ("index.html", "404.html", "method.html", "favicon.svg", "LICENSE", "LICENSE-DATA"):
        if file != missing:
            (tmp_path / file).write_bytes((site / file).read_bytes())
    assert any(missing in error for error in check_page.check_launch_assets(tmp_path))


def test_404_heading_allows_different_wording(site, tmp_path):
    from scripts import check_page

    for file in ("index.html", "404.html", "method.html", "favicon.svg", "LICENSE", "LICENSE-DATA"):
        (tmp_path / file).write_bytes((site / file).read_bytes())
    path = tmp_path / "404.html"
    path.write_text(path.read_text().replace("<h1>Page not found</h1>", "<h1>Nothing here</h1>"))
    assert check_page.check_launch_assets(tmp_path) == []


def test_legal_code_packaged_verbatim_and_error_page_not_indexed(site, dataset):
    from scripts import agent_files

    for name in ("LICENSE", "LICENSE-DATA"):
        assert (site / name).read_bytes() == (build.ROOT / name).read_bytes(), name
    sitemap = agent_files.sitemap_xml(
        dataset, ["", "404.html", "method.html", "api/v1/index.html", "LICENSE-DATA", "favicon.svg", "feed.xml", "assets/d3.js", "data/aisi.json"]
    )
    assert "404.html" not in sitemap
    assert re.findall(r"<loc>([^<]*)</loc>", sitemap) == [agent_files.PUBLIC_URL + path for path in ("", "api/v1/", "method.html")]


@pytest.mark.parametrize(
    "dependency",
    ['<script src="/extra.js"></script>', '<link rel="stylesheet" href="/extra.css">'],
)
def test_error_page_rejects_external_dependencies(site, tmp_path, dependency):
    from scripts import check_page

    for file in ("index.html", "404.html", "method.html", "favicon.svg", "LICENSE", "LICENSE-DATA"):
        (tmp_path / file).write_bytes((site / file).read_bytes())
    assert check_page.check_launch_assets(tmp_path) == []
    path = tmp_path / "404.html"
    path.write_text(
        path.read_text(encoding="utf-8").replace("</head>", dependency + "</head>"),
        encoding="utf-8",
    )
    assert (
        "404.html: recovery page must be self-contained"
        in check_page.check_launch_assets(tmp_path)
    )


def test_legal_code_matches_official_download():
    # Retrieved from https://creativecommons.org/licenses/by/4.0/legalcode.txt.
    expected = "9ba9550ad48438d0836ddab3da480b3b69ffa0aac7b7878b5a0039e7ab429411"
    assert (
        hashlib.sha256((build.ROOT / "LICENSE-DATA").read_bytes()).hexdigest()
        == expected
    )


def test_orientation_rule_needs_its_lead_in(dataset):
    from scripts import agent_files

    rule = next(r for r in dataset["dataset"]["method"] if r["id"] == "missing-values")
    rule["text"] = "Missing values. An empty value means: not known."
    with pytest.raises(ValueError, match="missing-values must open with its name"):
        agent_files.method_rule(dataset["dataset"], "missing-values")


def test_doi_reaches_cff_api_and_json_ld(dataset):
    import yaml
    from scripts import agent_files

    doi = "10.5281/zenodo.1234567"
    dataset["dataset"]["doi"] = doi
    cff = yaml.safe_load(agent_files.citation_cff(dataset))
    assert cff["doi"] == doi
    assert cff["identifiers"] == [{"type": "doi", "value": doi, "description": "Concept DOI; resolves to the latest version"}]
    assert cff["license"] == "CC-BY-4.0"  # still a single string with a DOI
    assert agent_files.api_index(dataset)["dataset"]["doi"] == doi
    assert agent_files.record_file(dataset, "jurisdictions", 0)["dataset"]["doi"] == doi
    assert agent_files.json_ld(dataset, [])["identifier"] == "https://doi.org/" + doi
    del dataset["dataset"]["doi"]
    cff = yaml.safe_load(agent_files.citation_cff(dataset))
    assert "doi" not in cff and "identifiers" not in cff
    assert "doi" not in agent_files.api_index(dataset)["dataset"]
    assert "identifier" not in agent_files.json_ld(dataset, [])


def test_zenodo_json_from_the_cff_fields(dataset):
    import yaml
    from scripts import agent_files

    dataset["dataset"]["repository"] = "https://github.com/example/tracker"
    dataset["dataset"]["version"] = "2.3.4"
    dataset["dataset"]["maintainers"] = [{"name": "Ada Lovelace", "affiliation": "Example Lab", "orcid": "0000-0002-1825-0097"}]
    zenodo = json.loads(agent_files.zenodo_json(dataset))
    cff = yaml.safe_load(agent_files.citation_cff(dataset))
    assert zenodo["upload_type"] == "dataset"
    assert (zenodo["title"], zenodo["description"], zenodo["notes"]) == (cff["title"], cff["abstract"], cff["message"])
    assert zenodo["version"] == cff["version"] == "2.3.4"  # no "v"
    assert zenodo["license"] == "CC-BY-4.0"  # a single string: a list fails the Zenodo release
    assert "publication_date" not in zenodo
    assert zenodo["creators"] == [{"name": "Lovelace, Ada", "affiliation": "Example Lab", "orcid": "0000-0002-1825-0097"}]
    assert cff["authors"][1]["orcid"] == "https://orcid.org/0000-0002-1825-0097"
    assert zenodo["imprint_publisher"] == dataset["dataset"]["publisher"]
    assert zenodo["related_identifiers"] == [
        {"relation": "isDocumentedBy", "identifier": agent_files.PUBLIC_URL, "resource_type": "other"},
        {"relation": "isSupplementTo", "identifier": "https://github.com/example/tracker/tree/v2.3.4", "resource_type": "software"},
    ]
    assert "contributors" not in zenodo  # none authored, none written
    dataset["dataset"]["contributors"] = [{"name": "Grace Hopper", "affiliation": "Example Lab", "credit": "co_designer"}]
    assert json.loads(agent_files.zenodo_json(dataset))["contributors"] == [{"name": "Hopper, Grace", "type": "ProjectMember", "affiliation": "Example Lab"}]
    assert yaml.safe_load(agent_files.citation_cff(dataset))["authors"] == cff["authors"]  # a contributor is no author
    rdm = agent_files.zenodo_rdm_metadata(dataset["dataset"], "2.3.4")
    assert rdm["contributors"] == [{"person_or_org": {"type": "personal", "family_name": "Hopper", "given_name": "Grace"}, "role": {"id": "projectmember"},
                                    "affiliations": [{"name": "Example Lab"}]}]
    assert rdm["creators"][1:] == [{"person_or_org": {"type": "personal", "family_name": "Lovelace", "given_name": "Ada", "identifiers": [{"scheme": "orcid", "identifier": "0000-0002-1825-0097"}]},
                                    "affiliations": [{"name": "Example Lab"}]}]
    assert agent_files.credits(dataset["dataset"]) == ["Compiled by Ada Lovelace (Example Lab)", "Co-designed with Grace Hopper"]
    two = dataset["dataset"] | {"maintainers": [{"name": "Zoe Example", "affiliation": "B"}, {"name": "Ada Lovelace", "affiliation": "A"}]}
    assert agent_files.credits(two)[0] == "Compiled by Ada Lovelace (A) and Zoe Example (B)"  # display.maintainers' order, not the authored one
    del dataset["dataset"]["contributors"]
    del dataset["dataset"]["maintainers"][0]["orcid"]
    assert "orcid" not in json.loads(agent_files.zenodo_json(dataset))["creators"][0]
    assert "orcid" not in yaml.safe_load(agent_files.citation_cff(dataset))["authors"][1]


def test_repository_zenodo_json_is_current():
    data = json.loads(build.DATA.read_text(encoding="utf-8"))
    tracked = json.loads((build.ROOT / ".zenodo.json").read_text(encoding="utf-8"))
    assert tracked["license"] == "CC-BY-4.0"
    assert tracked["related_identifiers"][1]["identifier"].endswith("/tree/v" + data["changelog"][-1]["version"])


def test_feed_has_one_entry_per_release_with_stable_ids(dataset, site):
    from xml.etree import ElementTree

    from bs4 import BeautifulSoup
    from scripts import agent_files, check_page

    ns = "{http://www.w3.org/2005/Atom}"
    previous = dataset["changelog"][-1]["version"]
    dataset["changelog"] = dataset["changelog"] + [{"date": "2099-11-03", "version": "9.0.0", "summary": "A & B <c>.", "changes": ["One."]}]
    root = ElementTree.fromstring(agent_files.feed_xml(dataset))
    entries = root.findall(ns + "entry")
    assert [e.findtext(ns + "title") for e in entries][:2] == ["Version 9.0.0", f"Version {previous}"]
    assert entries[0].findtext(ns + "summary") == "A & B <c>."
    assert root.findtext(ns + "updated") == "2099-11-03T00:00:00Z"
    # An entry's id depends on its version only, so later edits to its text or new releases never change it.
    dataset["changelog"][-1]["summary"] = "Edited."
    again = ElementTree.fromstring(agent_files.feed_xml(dataset)).findall(ns + "entry")
    assert [e.findtext(ns + "id") for e in again] == [e.findtext(ns + "id") for e in entries]
    assert entries[1].findtext(ns + "id") == f"tag:aisi.accelerate-europe.org,2026:release/{previous}"
    # The built site carries the feed, linked from the head, and the gate accepts it.
    page = BeautifulSoup((site / "index.html").read_text(encoding="utf-8"), "html.parser")
    assert unrendered(check_page.check_feed(page, site)) == []
    assert agent_files.PUBLIC_URL + "feed.xml" not in (site / "sitemap.xml").read_text()  # the sitemap lists pages only


def test_feed_carries_each_news_item_with_a_permanent_id(site, tmp_path):
    import shutil
    from xml.etree import ElementTree

    from bs4 import BeautifulSoup
    from scripts import agent_files, check_page

    ns = "{http://www.w3.org/2005/Atom}"
    published = json.loads((site / "data/aisi.json").read_text(encoding="utf-8"))
    # A hand-made Developments item and release on one day, with markup and an ampersand in the text and source.
    published["sources"].append({"id": "t-src", "url": "https://example.org/a?b=1&c=2", "title": 'Report "A" <draft>'})
    item = {"jurisdiction": "GB", "name": "United Kingdom", "date": "2099-01-02", "events": ["gb-zz"], "order": "gb-zz", "texts": ['Plan "B" & <C>.'], "citations": {"display": ["t-src"]}}
    published["dataset"]["display"]["developments"].insert(0, item)
    published["changelog"].append({"date": "2099-01-02", "version": "9.9.9", "summary": "S.", "changes": ["C."]})
    root = ElementTree.fromstring(agent_files.feed_xml(published))
    entries = root.findall(ns + "entry")
    assert [e.findtext(ns + "id") for e in entries][:2] == ["tag:aisi.accelerate-europe.org,2026:news/GB/2099-01-02", "tag:aisi.accelerate-europe.org,2026:release/9.9.9"]
    first = entries[0]
    assert first.findtext(ns + "title") == 'United Kingdom: Plan "B" & <C>.'
    assert first.findtext(ns + "summary") == 'Plan "B" & <C>.'
    assert first.find(ns + "link").get("href") == agent_files.PUBLIC_URL + "#c-gb"
    content = BeautifulSoup(first.findtext(ns + "content"), "html.parser")
    assert content.p.get_text() == 'Plan "B" & <C>.'
    assert [(a["href"], a.get_text()) for a in content.select("a")] == [("https://example.org/a?b=1&c=2", 'Report "A" <draft>')]
    # A later event on the same day joins the item and keeps its id; rewording keeps it too.
    item["events"].append("gb-aa")
    item["texts"] = ["Reworded."]
    assert agent_files.feed_news_id(item) == "tag:aisi.accelerate-europe.org,2026:news/GB/2099-01-02"
    partial = {"jurisdiction": "GB", "date": "2026-07", "order": "gb-3"}
    assert agent_files.feed_news_id(partial) == "tag:aisi.accelerate-europe.org,2026:news/GB/2026-07/gb-3"
    assert agent_files.feed_day("2026-07") == "2026-07-01T00:00:00Z" and agent_files.feed_day("2026") == "2026-01-01T00:00:00Z"
    # The gate checks the built feed against the page's Developments items, including content and same-date order.
    built = tmp_path / "built"
    shutil.copytree(site / "data", built / "data")
    page = BeautifulSoup((site / "index.html").read_text(encoding="utf-8"), "html.parser")
    good = (site / "feed.xml").read_text(encoding="utf-8")
    (built / "feed.xml").write_text(good, encoding="utf-8")
    assert unrendered(check_page.check_feed(page, built)) == []
    link = re.search(r'&lt;a href=&quot;[^&]+', good)
    assert link, "the built feed has a Developments source link"
    (built / "feed.xml").write_text(good.replace(link[0], link[0] + "x", 1), encoding="utf-8")
    assert any("source links differ" in e for e in unrendered(check_page.check_feed(page, built)))
    # The same-date pair through the gate: accepted as generated, rejected with the release first.
    (built / "data/aisi.json").write_text(json.dumps(published), encoding="utf-8")
    pair = agent_files.feed_xml(published)
    (built / "feed.xml").write_text(pair, encoding="utf-8")
    assert unrendered(check_page.check_feed(page, built)) == []
    one, two = re.findall(r"<entry>.*?</entry>\n", pair, flags=re.S)[:2]
    (built / "feed.xml").write_text(pair.replace(one + two, two + one, 1), encoding="utf-8")
    assert any("release precedes a Developments item" in e for e in unrendered(check_page.check_feed(page, built)))


def test_feed_ids_survive_a_site_move_and_the_gate_rejects_wrong_entries(dataset, site, tmp_path, monkeypatch):
    import shutil

    from bs4 import BeautifulSoup
    from scripts import agent_files, check_page

    before = agent_files.feed_xml(dataset)
    monkeypatch.setattr(agent_files, "PUBLIC_URL", "https://example.org/tracker/")
    moved = agent_files.feed_xml(dataset)
    ids = lambda text: re.findall(r"<id>([^<]+)</id>", text)  # noqa: E731
    assert ids(moved) == ids(before)
    monkeypatch.undo()
    page = BeautifulSoup((site / "index.html").read_text(encoding="utf-8"), "html.parser")
    built = tmp_path / "built"
    shutil.copytree(site / "data", built / "data")
    good = (site / "feed.xml").read_text(encoding="utf-8")
    version = re.search(r"release/([^<]+)<", good)[1]
    updated = re.search(r"<entry>\n<id>[^<]+</id>\n<title>[^<]+</title>\n(<updated>[^<]+</updated>)", good)[1]
    for old, new in (
        (f"release/{version}<", "release/x y<"),
        (updated, "<updated>not-a-dateT00:00:00Z</updated>"),
        (f'{agent_files.PUBLIC_URL}#changes"', 'https://example.org/#changes"'),
    ):
        assert old in good
        (built / "feed.xml").write_text(good.replace(old, new, 1), encoding="utf-8")
        assert unrendered(check_page.check_feed(page, built)), new
    # A release listed twice (two changelog entries with one version) gives two entries with one id.
    first = re.search(r"<entry>.*?</entry>\n", good, flags=re.S)[0]
    (built / "feed.xml").write_text(good.replace(first, first + first, 1), encoding="utf-8")
    assert any("repeat" in e for e in unrendered(check_page.check_feed(page, built)))
