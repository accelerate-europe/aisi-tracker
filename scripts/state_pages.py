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
    from .method_copy import METHOD_TITLE, THEME_SCRIPT, page_heading
    from .summaries import long_date
else:
    from agent_files import PUBLIC_URL, STATE_PAGE, api_root, image_alt_text, share_tags, state_page
    from display import has_card
    from method_copy import METHOD_TITLE, THEME_SCRIPT, page_heading
    from summaries import long_date

STYLE = posixpath.join(posixpath.dirname(STATE_PAGE), "style.css")
DEPTH = "../" * STATE_PAGE.count("/")
# GB has an institute card, AT is European with None identified, GH is outside Europe with no tracker card.
STATE_SAMPLE = ("GB", "AT", "GH")

STATE_STYLE = """
/* This block is the state pages' only own style. */
.state-page .cards { display: block; max-width: var(--content-width); }
.state-page .state-heading { display: flex; flex-wrap: wrap; align-items: baseline; gap: var(--sp-2) var(--sp-4); }
.state-page .secnav .navtitle { display: inline-flex; border-right: 0; }
:root[data-js] .state-page .secnav .btn.theme-toggle { display: inline-flex; }
.state-page main > .measure { display: block; padding-top: var(--sp-6); padding-bottom: var(--sp-10); }
.state-crumbs { font: var(--type-meta); color: var(--muted); margin: 0 0 var(--sp-3); }
.state-crumbs a { color: inherit; }
.state-heading h1 { font: var(--type-title); letter-spacing: var(--tracking-title); margin: 0 0 var(--sp-3); }
.state-heading .smark > span { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
.state-status { font: var(--type-label); margin: 0 0 var(--sp-4); }
.state-answer { max-width: 49rem; margin: 0 0 var(--sp-5); }
.state-jump { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-5); font: var(--type-meta); border-block: var(--rule) solid var(--line); padding: var(--sp-3) 0; margin-bottom: var(--sp-7); }
.state-jump a { color: var(--ink); }
.state-page section.state-section { display: block; border-top: 0; padding-top: var(--sp-4); margin: 0 0 var(--gap-section); }
.state-section h2 { font: var(--type-label); font-size: clamp(1.25rem, 1rem + .8vw, 1.5rem); margin: 0 0 var(--sp-4); padding-bottom: var(--sp-2); border-bottom: var(--rule-strong) solid var(--ink); }
.state-section h3 { font: var(--type-label); margin: var(--sp-6) 0 var(--sp-3); }
.state-rows .row { display: grid; grid-template-columns: minmax(7rem, 11rem) minmax(0, 49rem); gap: var(--sp-4); padding: var(--sp-2) 0; font: var(--type-body); }
.state-rows .k { font: var(--type-meta); color: var(--muted); }
.state-scroll { overflow-x: auto; max-width: 100%; contain: inline-size; position: relative; }
.state-table { border-collapse: collapse; font: var(--type-meta); min-width: 36rem; width: 100%; }
.state-table th, .state-table td { text-align: left; vertical-align: top; padding: var(--sp-2) var(--sp-3) var(--sp-2) 0; border-bottom: var(--rule) solid var(--line); }
.state-table thead th { color: var(--muted); font-weight: 400; border-bottom-color: var(--ink); }
.state-table tbody th { font-weight: var(--weight-emphasis); }
.state-table tr.state-own > *, .state-table .state-own { background: var(--surface); }
.state-detail { display: block; color: var(--muted); }
.state-functions { min-width: 0; width: auto; }
.state-functions td, .state-functions thead th:not(:first-child) { text-align: center; padding-right: var(--sp-2); min-width: 3.25rem; }
.state-functions tbody th { font-weight: 400; padding-right: var(--sp-5); min-width: 12rem; }
.state-functions .state-group th { font: var(--type-label); font-size: var(--size-meta); padding-top: var(--sp-4); }
.state-body-line { display: block; font-weight: var(--weight-emphasis); margin-top: var(--sp-1); padding-left: var(--sp-3); border-left: 2px solid var(--edge); }
.state-legend { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-5); list-style: none; padding: 0; margin: 0 0 var(--sp-3); font: var(--type-meta); }
.state-legend li { display: inline-flex; align-items: center; gap: var(--sp-2); white-space: normal; }
.state-citation, .state-address { overflow-wrap: anywhere; }
@media (width <= 640px) { .state-rows .row { grid-template-columns: 1fr; gap: 0; } }
@media print {
  .state-page .secnav, .state-page .theme-toggle, .state-jump, .state-print { display: none !important; }
  .state-page details::details-content { content-visibility: visible; display: contents; }
  .state-page .card .row { break-inside: avoid; }
  .state-table { min-width: 0; }
  .state-scroll { overflow: visible; contain: none; }
}
"""

PRINT_SCRIPT = """<script>(function () {
  var opened = [];
  var button = document.querySelector(".state-print");
  if (button) { button.hidden = false; button.addEventListener("click", function () { window.print(); }); }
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
    """Inherited links open in place without the main page's new-tab script or description."""
    fragment = BeautifulSoup(fragment_html, "html.parser")
    if drop_id:
        fragment.find(True).attrs.pop("id", None)
    for link in fragment.select("a"):
        described = link.get("aria-describedby", "").split()
        if link.has_attr("data-ext") or "opens-new-tab" in described:
            for attribute in ("data-ext", "target", "rel"):
                link.attrs.pop(attribute, None)
            described = [target for target in described if target != "opens-new-tab"]
            if described:
                link["aria-describedby"] = " ".join(described)
            else:
                link.attrs.pop("aria-describedby", None)
            if link.has_attr("aria-label"):
                link["aria-label"] = link["aria-label"].removesuffix(", opens in a new tab")
    return fix_depth(str(fragment))


def peer_set(published: dict, record_id: str) -> tuple[list[str], str]:
    """Europe compares other European states on record, adding the EU Office last for EU members.

    Outside Europe, Network members compare other Network members; all others compare established
    institutes. Sort peers by state name then institute ID; include the own institute first, once.
    """
    states = {j["id"]: j for j in published["jurisdictions"]}
    institutes = {i["id"]: i for i in published["institutes"]}
    state = states[record_id]
    own = state.get("institute_id")

    def network(j):
        return any(m["body"] == "intl-network" for m in j.get("memberships", []))

    if state.get("europe_scope"):
        selected = [i for i in institutes.values() if states[i["jurisdiction_id"]].get("europe_scope") and states[i["jurisdiction_id"]].get("kind") == "state"]
        label = "Institutes of the other European states on record"
    elif network(state):
        selected = [i for i in institutes.values() if network(states[i["jurisdiction_id"]])]
        label = "Institutes of the other members of the International Network for Advanced AI Measurement, Evaluation and Science"
    else:
        selected = [i for i in institutes.values() if states[i["jurisdiction_id"]]["status"] == "established"]
        label = "Established institutes"
    peers = [i["id"] for i in sorted(selected, key=lambda i: (states[i["jurisdiction_id"]]["name"], i["id"])) if i["id"] != own]
    if state.get("europe_scope") and state.get("eu_member") and "eu-ai-office" in institutes and own != "eu-ai-office":
        peers = [iid for iid in peers if iid != "eu-ai-office"] + ["eu-ai-office"]
        label += ", and the EU AI Office, the EU's own institute"
    return ([own] if own else []) + peers, label


def standing_rows(dataset: dict, record: dict, rendered: dict, sources: list[dict]) -> str:
    """The dated state of the record, without research notes or inferred next steps."""
    def row(label, value):
        return f'<div class="row"><div class="k">{label}</div><div class="v">{value}</div></div>'

    rows = [row("This means", html.escape(dataset["status_definitions"][record["status"]])),
            row("What we count", html.escape(dataset["definition"]) + f' <a href="{DEPTH}method.html">Full method</a>')]
    pending = record.get("pending_step")
    if pending:
        parts = [pending["step"], pending["decider"]]
        if pending.get("instrument"):
            parts.append(pending["instrument"].replace("_", " "))
        if pending.get("expected"):
            parts.append("expected " + long_date(pending["expected"]))
        value = html.escape("; ".join(parts))
        lookup = {s["id"]: s for s in sources}
        links = [f'<a href="{html.escape(lookup[sid]["url"], quote=True)}">{html.escape(lookup[sid]["title"])}</a>' for sid in dict.fromkeys(pending["source_ids"])]
        value += ". " + " · ".join(links)
    else:
        value = "None on record. The tracker records a next step only where a primary source names it."
    rows.append(row("Next step", value))
    latest = record.get("display", {}).get("latest_development")
    if latest and latest.get("texts"):
        # The producer orders the group's texts as they appear in News (display.recent_developments).
        rows.append(row("Latest", html.escape(long_date(latest["date"]) + ": " + rendered["latestText"])))
    if rendered.get("confidence"):
        rows.append(row("Confidence", html.escape(record["status_confidence"].capitalize() + ": " + rendered["confidence"])))
    check = record.get("check", {})
    checked = []
    if check.get("last_checked"):
        checked.append("Last full check by " + long_date(check["last_checked"]))
    passes = [p["date"] for p in check.get("passes", []) if p.get("date")]
    if passes:
        checked.append("latest search pass " + long_date(max(passes)))
    if record.get("next_check", {}).get("date"):
        checked.append("next check by " + long_date(record["next_check"]["date"]))
    if checked:
        rows.append(row("Checked", html.escape("; ".join(checked))))
    return "".join(rows)


def page_citation(dataset: dict, record: dict) -> str:
    """Retain the compiler credit from the dataset's citation while citing this page."""
    compiler = re.search(r"(Compiled by .+?)\. (?=https?://|$)", dataset["citation"])
    if compiler is None:
        raise ValueError("dataset.citation has no compiler credit")
    return (f'{dataset["publisher"]} ({dataset["as_of"][:4]}). {record["name"]}. In: '
            f'{METHOD_TITLE.split(" | ", 1)[1]}, version {dataset["version"]}, data as of {long_date(dataset["as_of"])}. '
            f'{compiler[1]}. {PUBLIC_URL + state_page(record["id"])}. https://doi.org/{dataset["doi"]}')


def render_state_page(published: dict, record_id: str, rendered: dict, site_source: str, style_url: str, *, topbar: str, footer: str, citation: str) -> str:
    """A complete state record with the main page's frame and a citation of its own."""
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
    peer_ids, peer_label = peer_set(published, record_id)
    states = {j["id"]: j for j in published["jurisdictions"]}
    names = [states[institutes[iid]["jurisdiction_id"]]["name"] for iid in peer_ids if iid != record.get("institute_id")]
    peer_lead = peer_label + (": " + ", ".join(names) if names else ": none on record") + "."
    since = " since " + long_date(record["status_since"]) if record.get("status_since") else ""
    confidence = " · " + record["status_confidence"] + " confidence" if rendered.get("confidence") else ""
    answer = f'<p class="state-answer running-text">{html.escape(rendered["summary"])}</p>' if record["status"] != "none_identified" else ""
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
        '<button type="button" class="btn ico i-theme theme-toggle" id="theme-toggle" aria-label="Theme: follows system"></button></div></nav></header>'
        '<main class="gutter"><div class="measure">'
        f'<p class="state-crumbs"><a href="{DEPTH}index.html#europe">States</a> / {html.escape(record["name"])}</p>'
        f'<div class="state-heading"><h1 id="{heading_id}">{html.escape(record["name"])}</h1>'
        + rendered["statusHtml"] + '</div>'
        f'<p class="state-status">{html.escape(rendered["status"] + since + confidence)}</p>'
        + answer
        + '<nav class="state-jump" aria-label="On this page"><a href="#stands">Where it stands</a><a href="#record">The record</a><a href="#peers">What peers set up</a><a href="#cite-share">Cite and share</a></nav>'
        f'<section class="state-section" aria-labelledby="stands"><h2 id="stands">Where {html.escape(record["name"])} stands</h2><div class="state-rows">'
        + standing_rows(dataset, record, rendered, published.get("sources", []))
        + '</div></section><section class="state-section" aria-labelledby="record"><h2 id="record">The record</h2>'
        f'<div class="cards{" minis" if rendered["minis"] else ""}">'
        + str(card)
        + '</div></section><section class="state-section" aria-labelledby="peers"><h2 id="peers">What peers set up</h2>'
        f'<p class="running-text">{html.escape(peer_lead)}</p>'
        + static_fragment(rendered["peersHtml"])
        + f'<p class="small running-text"><a href="{DEPTH}index.html#functions">All institutes side by side</a></p></section>'
        '<section class="state-section" aria-labelledby="cite-share"><h2 id="cite-share">Cite and share</h2>'
        f'<p id="cite" class="cite running-text state-citation">{html.escape(page_citation(dataset, record))}</p>'
        '<p class="running-text state-links">'
        f'<a href="{html.escape(api, quote=True)}" download>Download this record (JSON)</a> · '
        f'<a href="{html.escape(rendered["correctionHref"], quote=True)}">Suggest a correction</a> · '
        f'<a href="{html.escape(back, quote=True)}">See it on the tracker</a> · '
        f'<a href="{DEPTH}method.html">Full method</a></p>'
        '<button type="button" class="btn state-print" hidden>Print or save as PDF</button>'
        f'<p class="small running-text state-address">Page address: {html.escape(PUBLIC_URL + path)}</p></section>'
        '</div></main>'
        + static_fragment(footer)
        + THEME_SCRIPT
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
    sizes = {}
    for record_id, card in rendered.items():
        path = state_page(record_id)
        page = render_state_page(published, record_id, card, site_source, style_url, topbar=topbar, footer=footer, citation=citation).encode("utf-8")
        (dist / path).parent.mkdir(parents=True, exist_ok=True)
        (dist / path).write_bytes(page)
        sizes[path] = len(page)
    return {"pages": len(sizes), "bytes": sizes, "style_bytes": len(style)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help="print sampled page paths, comma-separated")
    args = parser.parse_args()
    if args.sample:
        print(",".join(state_page(record_id) for record_id in STATE_SAMPLE))
