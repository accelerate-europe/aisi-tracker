# /// script
# requires-python = ">=3.11"
# dependencies = ["beautifulsoup4>=4.12", "fonttools[woff]>=4.55", "pikepdf>=9", "playwright==1.63.0", "pypdfium2>=5"]
# [tool.uv]
# # Packages that uv.lock also holds, at its versions (docs/dependencies.md).
# constraint-dependencies = ["fonttools==4.66.1", "packaging==26.3", "pillow==12.3.0", "pycparser==3.11", "soupsieve==2.10; python_full_version < '3.11.5'", "soupsieve==4.0.1; python_full_version >= '3.11.5'"]
# ///
"""Print every state page of a built site to an A4 PDF beside it (state/it.html to state/it.pdf).

uv run --locked scripts/state_pdfs.py --dist DIR. build.py runs this on its staged output. The PDF is the page as the
browser prints it, from the page's own print styles: nothing here changes a word, or a style but one, the space between
entries, where that spares a nearly empty sheet or keeps the overview's key beside it (SPACINGS). The pages open under the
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
import pypdfium2
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

from agent_files import PUBLIC_URL, state_page, state_pdf
from browser_lock import browser_slot
from check_page import LOCALE, NOT_RUN, browser_env, chrome_problem, find_chrome
from printed_words import SHOWN_JS, lost_words, words

TIMEOUT_MS = 60_000
# Read as the browser starts to print, after the page's own script has made its paper form (printedState in site/index.html).
PAPER_JS = f"""() => window.addEventListener('beforeprint', () => {{
  const all = selector => [...document.querySelectorAll(selector)], cited = all('.state-head a.cn, main a.cn').length;
  window.paper = [[all('.cites, .cite-group, .cn').some(n => n.getClientRects().length), 'citation numbers stand in the text'],
    [!all('.print-sources > h3').length || cited && !all('.print-source').length, 'the sources are not listed by section']].filter(([wrong]) => wrong).map(([, fault]) => fault);
  window.shown = {SHOWN_JS};
}})"""
# The sources start on a new sheet, so a few lines before them, or their heading, can stand alone on a sheet. Such a page is printed again with
# its spaces at these shares of their size (--closer in scripts/state_pages.py), and so is one whose overview fills the first sheet and leaves the
# key to its marks to the next. The file with the fewest such faults is taken, the widest spaces first.
SPACINGS = (0.9, 0.75, 0.6)
NEARLY_EMPTY = 0.35  # the last line stands this far down the sheet or higher
KEY = "Active: a public text reports the work"  # the key's first words (whoDoesWhat in site/index.html)
FOOT = 0.93  # below this the sheet has only its foot
SEARCH_HEADING = "How we searched"  # the source list's last part, on every state's paper; the web page has no such heading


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


def lists_sources(pdf: pikepdf.Pdf) -> bool:
    """Whether the file's own table of contents holds the source list."""
    with pdf.open_outline() as outline:
        entries = list(outline.root)
        while entries:
            entry = entries.pop()
            if entry.title.strip() == SEARCH_HEADING:
                return True
            entries += entry.children
    return False


def sheet_texts(data: bytes) -> list[str]:
    """The words a reader's search finds in the file, sheet by sheet."""
    pdf = pypdfium2.PdfDocument(data)
    try:
        return [page.get_textpage().get_text_range() for page in pdf]
    finally:
        pdf.close()


def has_nearly_empty_sheet(data: bytes) -> bool:
    """Whether a sheet other than the last holds only a few lines: the one before the source list, which starts on a new sheet, or
    one where the browser leaves a heading alone because the two columns under it just do not fit."""
    pdf = pypdfium2.PdfDocument(data)
    try:
        for sheet in list(pdf)[:-1]:
            text, height = sheet.get_textpage(), sheet.get_height()
            lines = [1 - text.get_rect(i)[1] / height for i in range(text.count_rects())]
            if max((line for line in lines if line < FOOT), default=0) < NEARLY_EMPTY:
                return True
        return False
    finally:
        pdf.close()


def key_stands_apart(data: bytes) -> bool:
    """Whether a sheet opens with the key to the overview's marks, so that the overview stands on the sheet before without it."""
    return any(sheet.partition("\n")[2].startswith(KEY) for sheet in sheet_texts(data))  # the foot line comes first in a sheet's text


def printed(page) -> bytes:
    """The page as the browser prints it, closer where that mends its division into sheets."""
    def at(spacing: float | None) -> bytes:
        page.evaluate("share => document.querySelector('.state-page').style.setProperty('--closer', share)", spacing and str(spacing))
        return page.pdf(format="A4", tagged=True, outline=True)

    def faults(data: bytes) -> int:
        return has_nearly_empty_sheet(data) + key_stands_apart(data)

    first = at(None)
    if not faults(first):
        return first
    # min takes the first of equals, so the page stays as it is where closer spaces mend nothing.
    return at(min((None, *SPACINGS), key=lambda spacing: faults(at(spacing))))


def print_pages(dist: Path, chrome: str, record_ids: list[str], as_of: str, address: str) -> dict[str, int]:
    """Write each record's PDF; their sizes by path. A page whose script failed, or whose paper form is not complete, stops the
    build: the file would be the web page's text with numbers that lead nowhere. So does a file that lacks a word its page shows."""
    from playwright.sync_api import sync_playwright

    sizes, faults = {}, []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=chrome, env=browser_env())
        try:
            context = browser.new_context(color_scheme="light", locale=LOCALE)
            context.set_default_timeout(TIMEOUT_MS)
            context.route("**/*", serve(dist, address))
            page = context.new_page()
            page.emulate_media(media="print")
            page.on("pageerror", lambda error: faults.append(f"{urlsplit(page.url).path}: {error}"))
            for record_id in record_ids:
                page.goto(address + state_page(record_id))
                page.evaluate("document.fonts.ready")
                page.evaluate(PAPER_JS)
                data, path = finished(printed(page), as_of), state_pdf(record_id)
                faults += [f"{path}: {fault}" for fault in page.evaluate("window.paper || ['the page was not prepared for print']")]
                shown = page.evaluate("window.shown || ''")
                if not words(shown):
                    faults.append(f"{path}: the page gave no text to compare the file with")
                elif lost := lost_words(shown, "\n".join(sheet_texts(data))):
                    faults.append(f"{path}: {lost.total()} words the page shows are not in the file: {', '.join(list(lost)[:12])}")
                with pikepdf.open(io.BytesIO(data)) as pdf:
                    if not lists_sources(pdf):
                        faults.append(f"{path}: the file's contents have no {SEARCH_HEADING!r}")
                (dist / path).write_bytes(data)
                sizes[path] = len(data)
        finally:
            browser.close()
    if faults:
        raise SystemExit("state PDFs: " + "\n".join([f"{len(faults)} faults", *faults[:20]]))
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
