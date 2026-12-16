# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4>=4.12", "playwright==1.63.0"]
# ///
"""Pre-render a built site in place: open its index.html in headless Chrome and save the rendered page.

build.py runs this on its staged output: uv run --locked scripts/prerender.py --dist DIR. The page script, opened
as ?prerender, renders as usual and then marks the page data-prerendered, keeping the untouched
page as <template id="page-template"> for hydration (see the comment at the top of the page script).
Chrome is a build requirement: without it this exits with NOT_RUN (3) and the build fails.
"""

import argparse
import hashlib
import json
import re
import statistics
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from bs4 import BeautifulSoup

from browser_lock import browser_slot
from check_page import LOCALE, NOT_RUN, QuietHandler, browser_env, chrome_problem, find_chrome
from display import page_data, state_page_lists
from state_pages import write_state_pages

WIDTH, HEIGHT = 1440, 900  # desktop; at other widths the page regroups its card rows before the data arrives
TIMEOUT_MS = 60_000


@dataclass
class RenderedPages:
    html: str
    root_seconds: float
    states: dict[str, dict]
    state_seconds: float
    per_page_seconds: list[float]
    palette: dict | None = None  # the state pages' palette file (window.paletteData), when state pages are rendered


def load_page(browser, url: str, selector: str, page_json: str | None = None):
    """Both render modes report caught render failures before waiting for readiness. page_json, when given, is served
    in place of data/page.json (the state render's data, display.page_data with state_render)."""
    page = browser.new_page()
    if page_json is not None:
        page.route("**/data/page.json*", lambda route: route.fulfill(status=200, content_type="application/json", body=page_json))
    errors = []
    fatal_errors = []
    render_errors = []

    def page_error(error):
        errors.append(str(error))
        fatal_errors.append(str(error))

    def console_message(message):
        if message.type == "error":
            errors.append(message.text)
            # The page catches render exceptions and reports them here.
            # Resource errors (for example a favicon 404) are diagnostic only.
            if message.text.startswith("Could not render institute tracker"):
                render_errors.append(message.text)

    page.on("pageerror", page_error)
    page.on("console", console_message)
    page.goto(url, wait_until="load")
    try:
        deadline = time.monotonic() + TIMEOUT_MS / 1000
        while True:
            rendered = page.locator(selector).count()
            if render_errors:
                raise RuntimeError("rendering failed")
            # Uncaught page errors are fatal only before completion;
            # the page's own caught-render failure is always fatal.
            if rendered:
                break
            if fatal_errors:
                raise RuntimeError("rendering failed")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"render timed out after {TIMEOUT_MS} ms")
            # Playwright dispatches page events during this short wait.
            page.wait_for_timeout(50)
    except Exception as exc:  # noqa: BLE001 - report the page's own errors with the timeout
        raise RuntimeError(f"the page did not finish rendering: {exc}; page errors: {errors}") from exc
    return page


def render_pages(dist: Path, chrome: str, record_ids: tuple[str, ...] = (), lists: dict | None = None, state_data: str | None = None) -> RenderedPages:
    """Capture the root before rendering states, using the same unmodified served file. lists: what each state's page
    lists in full (display.state_page_lists), handed to the page's renderer with the record's id. state_data: the page
    data with the fields only the state pages draw, served to the state render in place of data/page.json."""
    from playwright.sync_api import sync_playwright

    handler = partial(QuietHandler, directory=str(dist))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory(prefix="prerender-") as profile, sync_playwright() as playwright:
                browser = playwright.chromium.launch_persistent_context(
                    profile, executable_path=chrome, headless=True, env=browser_env(),
                    viewport={"width": WIDTH, "height": HEIGHT}, color_scheme="light", locale=LOCALE)
                try:
                    base = f"http://127.0.0.1:{server.server_port}/"
                    started = time.perf_counter()
                    page = load_page(browser, base + "?prerender", "html[data-prerendered]")
                    html = page.content()
                    root_seconds = time.perf_counter() - started
                    states, per_page, palette = {}, [], None
                    state_seconds = 0.0
                    if record_ids:
                        started = time.perf_counter()
                        page = load_page(browser, base + "?prerender-states", "html[data-states-ready]", state_data)
                        for record_id in record_ids:
                            before = time.perf_counter()
                            states[record_id] = page.evaluate("([id, lists]) => window.renderState(id, lists)", [record_id, (lists or {}).get(record_id)])
                            per_page.append(time.perf_counter() - before)
                        palette = page.evaluate("() => window.paletteData()")
                        state_seconds = time.perf_counter() - started
                    return RenderedPages(html, root_seconds, states, state_seconds, per_page, palette)
                finally:
                    browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


def prerender(dist: Path, chrome: str) -> str:
    """The original root-only render interface, also used by the browser fixtures."""
    return render_pages(dist, chrome).html


def state_page_parts(rendered_html: str) -> dict[str, str]:
    """Use the rendered frame, excluding the inert hydration copy."""
    page = BeautifulSoup(rendered_html, "html.parser")
    for template in page.select("template"):
        template.decompose()
    parts = {}
    for name, selector in (("topbar", "body > header .topbar"), ("footer", "body > footer")):
        nodes = page.select(selector)
        if len(nodes) != 1:
            raise ValueError(f"expected one rendered {selector}, found {len(nodes)}")
        parts[name] = str(nodes[0])
    return parts


def split_map(html: str, dist: Path) -> str:
    """Move each saved map drawing out of the page into assets/map-<layout>.svg and leave an empty <svg> carrying the
    attributes and a data-src URL (versioned by content): the drawing is about a third of the page's bytes and no
    text, and search engines read only the first 2 MB of a page. The page script fills the shell from the file
    (loadSavedMap in site/index.html) and keeps the page's own styles on it; the head script saved-map-early, given
    both URLs here, starts the visible one's download before the page body is parsed."""
    urls = {}

    def move(found: re.Match) -> str:
        attrs, body = found["attrs"], found["body"]
        name = f"map-{found['layout']}.svg"
        text = f'<svg xmlns="http://www.w3.org/2000/svg"{attrs}>{body}</svg>\n'
        (dist / "assets" / name).write_text(text, encoding="utf-8")
        urls[found["layout"]] = f"assets/{name}?v={hashlib.sha256(text.encode()).hexdigest()[:10]}"
        return f'<svg{attrs} data-src="{urls[found["layout"]]}"></svg>'

    html, moved = re.subn(r'<svg(?P<attrs>[^>]*class="map-(?P<layout>wide|narrow)"[^>]*)>(?P<body>.*?)</svg>', move, html, flags=re.S)
    if moved != 2 or set(urls) != {"wide", "narrow"}:
        raise RuntimeError(f"expected the saved page to hold one wide and one narrow map drawing, found {moved}")
    # The head script starts the visible drawing's download before the body is parsed (site/index.html, saved-map-early).
    html, named = re.subn(r'<script id="saved-map-early"', f'<script id="saved-map-early" data-wide="{urls["wide"]}" data-narrow="{urls["narrow"]}"', html)
    if named != 1:
        raise RuntimeError(f"expected one saved-map-early script in the page, found {named}")
    return html


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", type=Path, required=True, help="built site whose index.html is replaced")
    parser.add_argument("--state-pages", choices=("all", "none"), default="all", help="static state pages to build (default: all)")
    args = parser.parse_args()
    chrome = find_chrome()
    if chrome is None:
        print(f"NOT RUN: pre-rendering the page needs Playwright's Chromium: {chrome_problem()}.", file=sys.stderr)
        return NOT_RUN
    page = args.dist / "index.html"
    site_source = page.read_text(encoding="utf-8")
    record_ids, lists, state_data = (), None, None
    if args.state_pages == "all":
        published = json.loads((args.dist / "data/aisi.json").read_text(encoding="utf-8"))
        record_ids = tuple(j["id"] for j in published["jurisdictions"])
        lists = state_page_lists(published)
        # The same build mark as page.json, so the page takes the data as its own build's.
        mark = json.loads((args.dist / "data/page.json").read_text(encoding="utf-8"))["build_mark"]
        state_data = page_data(published, mark, state_render=True)
    with browser_slot("prerender", wait=None):
        rendered = render_pages(args.dist, chrome, record_ids, lists, state_data)
        html = split_map(rendered.html, args.dist)
    if "data-prerendered" not in html or '<template id="page-template">' not in html:
        print("error: the rendered page lacks its pre-rendering markers", file=sys.stderr)
        return 1
    temporary = page.with_name(page.name + ".tmp")
    temporary.write_text(html, encoding="utf-8")
    temporary.replace(page)
    print(f"root render: {rendered.root_seconds:.2f} s")
    started = time.perf_counter()
    report = write_state_pages(args.dist, rendered.states, site_source, palette=rendered.palette, **state_page_parts(rendered.html)) if record_ids else {"pages": 0, "bytes": {}, "style_bytes": 0, "script_bytes": 0}
    write_seconds = time.perf_counter() - started
    milliseconds = [seconds * 1000 for seconds in rendered.per_page_seconds] or [0.0]
    print(f"state pages: {report['pages']} pages, render {rendered.state_seconds:.2f} s "
          f"(per page {min(milliseconds):.2f}/{statistics.median(milliseconds):.2f}/{max(milliseconds):.2f} ms), "
          f"write {write_seconds:.2f} s, {sum(report['bytes'].values())} bytes (+ style {report['style_bytes']} and script {report['script_bytes']} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
