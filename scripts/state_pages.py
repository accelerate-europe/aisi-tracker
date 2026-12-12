"""Static state pages around the cards drawn by the tracker's own renderer."""

import argparse
import hashlib
import html
import json
import posixpath
import re
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

if __package__:
    from .agent_files import PUBLIC_URL, STATE_PAGE, api_root, image_alt_text, share_tags, state_page
    from .display import has_card
    from .method_copy import METHOD_TITLE, page_heading
    from .summaries import long_date
else:
    from agent_files import PUBLIC_URL, STATE_PAGE, api_root, image_alt_text, share_tags, state_page
    from display import has_card
    from method_copy import METHOD_TITLE, page_heading
    from summaries import long_date

STYLE = posixpath.join(posixpath.dirname(STATE_PAGE), "style.css")
SCRIPT = posixpath.join(posixpath.dirname(STATE_PAGE), "state.js")
SHARED_SCRIPT = ("  // shared-script:start\n", "  // shared-script:end\n")  # the marks in site/index.html's script
DEPTH = "../" * STATE_PAGE.count("/")
# GB and DE have an institute card (established, and below it), PL is European with None identified and a closest body,
# GH is outside Europe with no tracker card.
STATE_SAMPLE = ("GB", "DE", "PL", "GH")

STATE_STYLE = """
/* This block is the state pages' only own style. */
.state-page .cards { display: block; max-width: var(--content-width); }
.state-page .state-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--sp-2) var(--sp-4); }
.state-page .secnav .navtitle { display: inline-flex; border-right: 0; }
:root[data-js] .state-page .secnav .btn.theme-toggle { display: inline-flex; }
@media print {
  .state-page .secnav, .state-page .theme-toggle { display: none !important; }
  .state-page details::details-content { content-visibility: visible; display: contents; }
  .state-page .card .row { break-inside: avoid; }
}
"""

PRINT_SCRIPT = """<script>(function () {
  var opened = [];
  window.addEventListener("beforeprint", function () {
    document.querySelectorAll("details:not([open])").forEach(function (fold) { opened.push(fold); fold.open = true; });
  });
  window.addEventListener("afterprint", function () {
    opened.forEach(function (fold) { fold.open = false; }); opened = [];
  });
})();</script>"""


def state_style(site_source: str) -> str:
    """Keep the site's CSS and font paths usable from the shared stylesheet."""
    style = re.search(r"<style>(.*?)</style>", site_source, re.S)
    if style is None:
        raise ValueError("the site source has no style block")
    css = re.sub(r"/\*.*?\*/", "", style[1], flags=re.S)
    assets = posixpath.relpath("assets", posixpath.dirname(STYLE))
    css = re.sub(r"(url\(\s*['\"]?)assets/", lambda match: match[1] + assets + "/", css)
    return css + STATE_STYLE


def state_script(site_source: str) -> str:
    """The state pages' script: the part of the tracker's own script that needs only a page's markup (theme toggle,
    tips, citation lists, links that leave the site), copied whole between its two marks, so the behaviour has one home.
    Its last line gives the page's saved links their new tab back, as the tracker's script does when it takes over."""
    start, end = SHARED_SCRIPT
    if site_source.count(start) != 1 or site_source.count(end) != 1:
        raise ValueError("the site script must mark its shared part once (shared-script:start, shared-script:end)")
    shared = site_source[site_source.index(start) + len(start):site_source.index(end)]
    shared = re.sub(r"^[ \t]*//.*\n", "", shared, flags=re.M)  # whole-line comments only
    return "(function () {\n" + shared + "  externalLinks(document.body);\n})();\n"


def fix_depth(fragment_html: str) -> str:
    """Keep local anchors local; other root-page links go back to the tracker."""
    fragment = BeautifulSoup(fragment_html, "html.parser")
    ids = {tag["id"] for tag in fragment.find_all(id=True)}
    for tag in fragment.find_all(True):
        for attribute in ("href", "src"):
            if attribute not in tag.attrs:
                continue
            value = tag[attribute]
            if value.startswith("/") or urlsplit(value).scheme:
                continue
            if value.startswith("#"):
                if value[1:] not in ids:
                    tag[attribute] = DEPTH + "index.html" + value
            else:
                tag[attribute] = DEPTH + value
    return str(fragment)


def static_fragment(fragment_html: str, *, drop_id: bool = False) -> str:
    """A fragment of the rendered tracker page, with its links made relative to a state page. Links keep the saved
    form of the tracker's own page: a link that leaves the site says it opens in a new tab, and the script opens it so."""
    fragment = BeautifulSoup(fragment_html, "html.parser")
    if drop_id:
        fragment.find(True).attrs.pop("id", None)
    return fix_depth(str(fragment))


def render_state_page(published: dict, record_id: str, rendered: dict, site_source: str, style_url: str, *, topbar: str, footer: str, citation: str, script_url: str = "state.js") -> str:
    """A complete state record with the main page's rendered frame and citation."""
    dataset = published["dataset"]
    record = next(j for j in published["jurisdictions"] if j["id"] == record_id)
    institutes = {i["id"]: i for i in published["institutes"]}
    institute = institutes[record["institute_id"]] if record.get("institute_id") else None
    code = record_id.lower()
    heading_id = "state-name"
    card = BeautifulSoup(fix_depth(rendered["html"]), "html.parser")
    card.find(id=f"c-{code}")["aria-labelledby"] = heading_id
    path = state_page(record_id)
    site_name = METHOD_TITLE.split(" | ", 1)[1]
    title = f"{record['name']} | {site_name}"
    as_of = long_date(dataset["as_of"])
    description = f"{record['name']}: {rendered['status']}"
    if institute:
        description += f", {institute['name']}"
    description += f". Record from the {site_name}, version {dataset['version']}, data as of {as_of}."
    description = html.escape(description, quote=True)
    back = DEPTH + "index.html#" + (f"c-{code}" if has_card(record) else "world")
    api = DEPTH + f"{api_root(published)}/jurisdictions/{record_id}.json"
    theme = re.search(r'<script id="theme-boot">.*?</script>', site_source, re.S)
    fonts = re.findall(r'<link rel="preload"[^>]+as="font"[^>]*>', site_source)
    share = share_tags(title, path, image_alt_text(published, page_heading(site_source) or METHOD_TITLE))
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{html.escape(title)}</title>'
        f'<meta name="description" content="{description}">'
        f'<meta property="og:description" content="{description}"><meta name="twitter:description" content="{description}">'
        + share
        + f'<link rel="canonical" href="{html.escape(PUBLIC_URL + path, quote=True)}">'
        f'<link rel="alternate" type="application/json" href="{html.escape(api, quote=True)}" title="This record (JSON)">'
        f'<link rel="icon" href="{DEPTH}favicon.svg" type="image/svg+xml">'
        + (theme.group() if theme else "")
        + fix_depth("".join(fonts))
        + f'<link rel="stylesheet" href="{html.escape(style_url, quote=True)}">'
        '</head><body class="state-page"><header class="masthead">'
        + static_fragment(topbar, drop_id=True)
        + '<nav class="secnav gutter" aria-label="Site"><div class="measure">'
        f'<a href="{html.escape(back, quote=True)}" class="navtitle" aria-label="Back to the tracker"><span class="long">AI Security Institutes</span><span class="short">AISIs</span></a>'
        '<button type="button" class="btn ico i-theme theme-toggle" id="theme-toggle" aria-label="Theme: follows system"></button></div></nav>'
        f'<div class="panel gutter"><div class="measure"><div class="state-heading"><h1 id="{heading_id}">{html.escape(record["name"])}</h1>'
        + rendered["statusHtml"] + '</div>'
        f'<p class="updated">Updated {html.escape(as_of)} · v{html.escape(dataset["version"])}</p></div></div></header>'
        '<main class="gutter"><div class="measure">'
        f'<div class="cards{" minis" if rendered["minis"] else ""}">'
        + str(card)
        + '</div><p class="running-text">'
        f'<a href="{html.escape(api, quote=True)}" download>Download this record (JSON)</a> · '
        f'<a href="{html.escape(rendered["correctionHref"], quote=True)}">Suggest a correction</a> · '
        f'<a href="{html.escape(back, quote=True)}">See it on the tracker</a> · '
        f'<a href="{DEPTH}method.html">Full method</a></p>'
        + static_fragment(citation)
        + '</div></main>'
        + static_fragment(footer)
        + '<span id="opens-new-tab" hidden>opens in a new tab</span>'
        f'<script src="{html.escape(script_url, quote=True)}" defer></script>'
        + PRINT_SCRIPT
        + '</body></html>\n'
    )


def write_state_pages(dist: Path, rendered: dict[str, dict], site_source: str, *, topbar: str, footer: str, citation: str) -> dict:
    """Write selected records beside the tracker and report their UTF-8 sizes."""
    published = json.loads((dist / "data/aisi.json").read_text(encoding="utf-8"))
    style = state_style(site_source).encode("utf-8")
    style_path = dist / STYLE
    style_path.parent.mkdir(parents=True, exist_ok=True)
    style_path.write_bytes(style)
    style_url = posixpath.relpath(STYLE, posixpath.dirname(STATE_PAGE)) + f"?v={hashlib.sha256(style).hexdigest()[:10]}"
    script = state_script(site_source).encode("utf-8")
    (dist / SCRIPT).write_bytes(script)
    script_url = posixpath.relpath(SCRIPT, posixpath.dirname(STATE_PAGE)) + f"?v={hashlib.sha256(script).hexdigest()[:10]}"
    sizes = {}
    for record_id, card in rendered.items():
        path = state_page(record_id)
        page = render_state_page(published, record_id, card, site_source, style_url, topbar=topbar, footer=footer, citation=citation, script_url=script_url).encode("utf-8")
        (dist / path).parent.mkdir(parents=True, exist_ok=True)
        (dist / path).write_bytes(page)
        sizes[path] = len(page)
    return {"pages": len(sizes), "bytes": sizes, "style_bytes": len(style), "script_bytes": len(script)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help="print sampled page paths, comma-separated")
    args = parser.parse_args()
    if args.sample:
        print(",".join(state_page(record_id) for record_id in STATE_SAMPLE))
