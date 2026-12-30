# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4>=4.12", "fonttools[woff]>=4.55", "pikepdf>=9", "playwright==1.63.0"]
# [tool.uv]
# # Packages that uv.lock also holds, at its versions (docs/dependencies.md).
# constraint-dependencies = ["fonttools==4.66.1", "packaging==26.3", "pillow==12.3.0", "pycparser==3.11", "soupsieve==2.10; python_full_version < '3.11.5'", "soupsieve==4.0.1; python_full_version >= '3.11.5'"]
# ///
"""Print every state page of a built site to an A4 PDF beside it (state/it.html to state/it.pdf).

uv run --locked scripts/state_pdfs.py --dist DIR. build.py runs this on its staged output. The PDF is the page as the
browser prints it, from the page's own print styles: nothing here changes a style or a word. The pages open under the
site's public address (--address), so a link in the file leads to the site; no request leaves the host.
The same pages give the same files, byte for byte, on one host with one set of system fonts.
"""

import argparse
import io
import json
import mimetypes
import re
import sys
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import pikepdf
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

from agent_files import PUBLIC_URL, state_page, state_pdf
from browser_lock import browser_slot
from check_page import LOCALE, NOT_RUN, browser_env, chrome_problem, find_chrome

TIMEOUT_MS = 60_000


def fixed_weights(css: str) -> str:
    """Each @font-face asks for its own weight. Chromium draws a variable font's letters into a PDF as shapes (Type 3),
    which print and display less cleanly and take several times the space; a font of one weight is embedded as a font."""
    def face(rule: re.Match) -> str:
        weight = re.search(r"font-weight:\s*(\d+)", rule[0])
        return re.sub(r"(\.woff2)(['\"]?\))", rf"\1?wght={weight[1]}\2", rule[0]) if weight else rule[0]
    return re.sub(r"@font-face\s*{[^}]*}", face, css)


@lru_cache(maxsize=None)
def font_at(path: Path, weight: int) -> bytes:
    """The site's own font file at one weight, with the same outlines."""
    font = TTFont(path, recalcTimestamp=False)
    if "fvar" in font:
        font = instancer.instantiateVariableFont(font, {"wght": weight})
    font.flavor = None
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def serve(dist: Path, address: str):
    """Answer the browser from the built site, as if it were at address; refuse everything else."""
    def handle(route) -> None:
        url = urlsplit(route.request.url)
        path = dist / unquote(route.request.url.removeprefix(address).split("?")[0].split("#")[0])
        if not route.request.url.startswith(address) or not path.resolve().is_relative_to(dist) or not path.is_file():
            route.abort()
        elif weight := parse_qs(url.query).get("wght"):
            route.fulfill(body=font_at(path, int(weight[0])), content_type="font/ttf")
        elif path.suffix == ".css":
            route.fulfill(body=fixed_weights(path.read_text(encoding="utf-8")), content_type="text/css; charset=utf-8")
        else:
            route.fulfill(body=path.read_bytes(), content_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")
    return handle


def number_cells(pdf: pikepdf.Pdf) -> None:
    """Name the tagged table cells by their order in the file. The browser names them by a running number that differs
    from one run to the next, in their own IDs, in the headers that point at them and in the index of IDs."""
    names: dict[bytes, pikepdf.String] = {}

    def renamed(old: pikepdf.Object) -> pikepdf.String:
        return names.setdefault(bytes(old), pikepdf.String(f"cell{len(names):08d}"))

    def rename_all(items: pikepdf.Array, step: int = 1) -> None:
        for i in range(0, len(items), step):
            items[i] = renamed(items[i])

    def rename_index(node: pikepdf.Dictionary) -> None:
        for kid in node.get("/Kids", []):
            rename_index(kid)
        if "/Names" in node:
            rename_all(node.Names, 2)
        if "/Limits" in node:
            rename_all(node.Limits)

    if "/IDTree" not in pdf.Root.get("/StructTreeRoot", {}):
        return
    rename_index(pdf.Root.StructTreeRoot.IDTree)  # first: the index is sorted, and the new names keep its order
    for element in pdf.objects:
        if isinstance(element, pikepdf.Dictionary) and element.get("/Type") == "/StructElem":
            if "/ID" in element:
                element.ID = renamed(element.ID)
            attributes = element.get("/A", [])
            for attribute in attributes if isinstance(attributes, pikepdf.Array) else [attributes]:
                if "/Headers" in attribute:
                    rename_all(attribute.Headers)


def finished(raw: bytes, as_of: str) -> bytes:
    """The browser's file, dated by the data instead of the clock and packed: its structure for screen readers is a
    third of the bytes as the browser writes it."""
    with pikepdf.open(io.BytesIO(raw)) as pdf:
        date = f"D:{as_of.replace('-', '')}000000Z"
        pdf.docinfo["/CreationDate"] = pdf.docinfo["/ModDate"] = date
        pdf.Root.ViewerPreferences = pikepdf.Dictionary(DisplayDocTitle=True)
        number_cells(pdf)
        out = io.BytesIO()
        pdf.save(out, object_stream_mode=pikepdf.ObjectStreamMode.generate, recompress_flate=True, deterministic_id=True)
    return out.getvalue()


def print_pages(dist: Path, chrome: str, record_ids: list[str], as_of: str, address: str) -> dict[str, int]:
    """Write each record's PDF; their sizes by path."""
    from playwright.sync_api import sync_playwright

    sizes = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, env=browser_env())
        try:
            context = browser.new_context(color_scheme="light", locale=LOCALE)
            context.set_default_timeout(TIMEOUT_MS)
            context.route("**/*", serve(dist, address))
            page = context.new_page()
            for record_id in record_ids:
                page.goto(address + state_page(record_id))
                page.evaluate("document.fonts.ready")
                data = finished(page.pdf(format="A4", tagged=True, outline=True), as_of)
                path = state_pdf(record_id)
                (dist / path).write_bytes(data)
                sizes[path] = len(data)
        finally:
            browser.close()
    return sizes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", type=Path, required=True, help="built site whose state pages are printed")
    parser.add_argument("--address", default=PUBLIC_URL, help="the site's address, which the links in the files lead to")
    parser.add_argument("--only", help="record IDs, comma-separated (default: every state page)")
    args = parser.parse_args()
    chrome = find_chrome()
    if chrome is None:
        print(f"NOT RUN: printing the state pages needs Playwright's Chromium: {chrome_problem()}.", file=sys.stderr)
        return NOT_RUN
    dist = args.dist.resolve()
    published = json.loads((dist / "data/aisi.json").read_text(encoding="utf-8"))
    record_ids = args.only.split(",") if args.only else [j["id"] for j in published["jurisdictions"]]
    with browser_slot("state-pdfs", wait=None):
        started = time.perf_counter()
        sizes = print_pages(dist, chrome, record_ids, published["dataset"]["as_of"], args.address.rstrip("/") + "/")
    print(f"state PDFs: {len(sizes)} files, {sum(sizes.values())} bytes, the largest {max(sizes, key=sizes.get)} with {max(sizes.values())}, {time.perf_counter() - started:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
