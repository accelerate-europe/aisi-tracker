"""The page's outside links: every web address the page links to that is not a saved source.

The weekly source monitor checks each for reachability only (docs/source-snapshots.md#outside-links). A saved
source is re-read by the monitor itself; the site's own address is not an outside link. The list follows what the
page's script links (site/index.html): each source's archived copy, each institute's website and each named body's, the correction form
(once: the page prefills it per record), the dataset file in the repository and the DOI, plus every address the
page's markup links directly.

    uv run --locked scripts/outside_links.py   # prints the list, one link per line: URL, kind, what it belongs to
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

if __package__:
    from .row_checks import named_bodies
else:
    from row_checks import named_bodies  # type: ignore[import-not-found, no-redef]

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site/index.html"
SITE = "https://aisi.accelerate-europe.org/"  # agent_files.PUBLIC_URL; not imported, so the monitor needs no build module
MARKUP_LINK = re.compile(r'href="(https?://[^"]+)"')


def outside_links(data: dict, page: str) -> list[dict]:
    """[{url, kind, of}], sorted by URL; `of` names the records or "page" that link it, sorted."""
    found: dict[str, dict] = {}

    def add(url: str | None, kind: str, of: str) -> None:
        if url and not url.startswith(SITE):
            link = found.setdefault(url, {"url": url, "kind": kind, "of": set()})
            link["of"].add(of)

    for source in data["sources"]:
        add(source.get("archive_url"), "archive", source["id"])
    for institute in data.get("institutes", []):
        add(institute.get("website"), "website", institute["id"])
    for of, body in named_bodies(data):
        add(body.get("website"), "website", of)
    meta = data.get("dataset", {})
    if meta.get("repository"):
        add(meta["repository"] + "/issues/new?template=correction.yml", "page", "page")
        add(meta["repository"] + "/blob/main/data/aisi.json", "page", "page")
    if meta.get("doi"):
        add("https://doi.org/" + meta["doi"], "page", "page")
    for url in MARKUP_LINK.findall(page):
        add(html.unescape(url), "page", "page")
    saved = {source["url"] for source in data["sources"]}
    return [{**link, "of": sorted(link["of"])} for url, link in sorted(found.items()) if url not in saved]


def main() -> int:
    data = json.loads((ROOT / "data/aisi.json").read_text(encoding="utf-8"))
    links = outside_links(data, PAGE.read_text(encoding="utf-8"))
    for link in links:
        print(link["url"], link["kind"], ",".join(link["of"]), sep="\t")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
