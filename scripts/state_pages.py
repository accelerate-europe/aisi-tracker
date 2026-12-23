"""Static state pages around the cards drawn by the tracker's own renderer."""

import argparse
import hashlib
import html
import json
import posixpath
import re
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

if __package__:
    from .agent_files import FEED_PATH, PUBLIC_URL, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, build_stamp, STATE_PAGE, api_root, image_alt_text, share_tags, state_index, state_page, state_pages_listed
    from .display import institute_names, publication_works
    from .method_copy import METHOD_TITLE, page_heading, rule_label
    from .summaries import long_date
else:
    from agent_files import FEED_PATH, PUBLIC_URL, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, build_stamp, STATE_PAGE, api_root, image_alt_text, share_tags, state_index, state_page, state_pages_listed
    from display import institute_names, publication_works
    from method_copy import METHOD_TITLE, page_heading, rule_label
    from summaries import long_date

INDEX = state_index()
ALL_STATES = "All states"  # the foot link to the index of the state pages
MAIN_PAGE = "Main page"  # the foot link back; it and the bar's title lead to the top of the tracker's page (owner, 22 Dec 2026)
COMPARE = "Compare the institutes"  # in the bar and at the foot: the first comparison on the tracker's page
EU_LEVEL = "EU level"  # the tracker page's heading for the EU's own row


def version_line(dataset: dict) -> str:
    """The version, with the build on a development build, and the data date, as the state index and pages give them."""
    stamp, version, as_of = build_stamp(dataset["version"]), dataset["version"], long_date(dataset["as_of"])
    return f"Version {version}, {stamp}; data as of {as_of}." if stamp else f"Version {version}, data as of {as_of}."


def collation_key(name: str) -> str:
    """A name as localeCompare orders it, closely enough for state names: accents and case set aside."""
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).casefold()
STYLE = posixpath.join(posixpath.dirname(STATE_PAGE), "style.css")
SCRIPT = posixpath.join(posixpath.dirname(STATE_PAGE), "state.js")
PALETTE = posixpath.join(posixpath.dirname(STATE_PAGE), "palette.json")  # the palette's states and the tracker page's sections, fetched when it first opens
SHARED_SCRIPT = ("  // shared-script:start\n", "  // shared-script:end\n")  # the marks in site/index.html's script
DEPTH = "../" * STATE_PAGE.count("/")
# GB and DE have an institute card (established, and below it), PL is European with None identified and a closest body,
# GH is outside Europe with no tracker card.
STATE_SAMPLE = ("GB", "DE", "PL", "GH")

STATE_STYLE = """
/* This block is the state pages' only own style. */
/* One right edge (owner, 16 Dec 2026, item 15c): the reading measure is resolved once, in the section's body type, and caps the
   section's blocks; everything inside fills them, so a label and value row, a paragraph, a small note, a list and a heading all
   end at the same edge, with ragged lines inside. The exceptions: the section row, the EU comparison tables and chip rows. */
@property --text-edge { syntax: "<length>"; inherits: true; initial-value: 0px; }
.state-section { --text-edge: var(--text-width); }
/* One content column (owner, 16 Dec 2026, item 31): everything but the site bar and the section row ends at the one edge, left-aligned,
   the head, the section dividers, tables and the footer included; resolved once, in body type, for the whole page. */
.state-page { --text-edge: var(--text-width); } /* resolved in the page's body type, inherited as a length by the head, main and footer alike */
.state-page :is(.panel, main, footer) > .measure > :not(.state-nav) { max-width: var(--text-edge); }
.state-section :is(p, li, h3, blockquote, .original, .small, .running-text, .development-label, .quote-text, .body-name, .fn-row, .partner-lines, .publication-rule), .state-section .row > .v { max-width: none; }
.state-section > :not(h2, .state-part), .state-part > :not(table, .partner-chips) { max-width: var(--text-edge); } /* after the fill rule, which it outranks or ties */
:root[data-js] .state-page { --reading-top: calc(var(--secnav-height) + var(--state-nav-h, var(--groupnav-height))); } /* under the section row too, which sticks only with the script */
@media (width <= 640px) {
  .state-page .card .row:has(> .v > ul) { grid-template-columns: minmax(0, 1fr); row-gap: var(--sp-1); } /* a list takes the full width under its label */
}
/* Who does what (owner, 22 Dec 2026): a table on wide screens, with the institute's column on a light ground; on phones each function is a block with its columns' names. */
.state-page .who-sub { font: var(--type-body); color: var(--muted); margin: calc(-1 * var(--sp-2)) 0 var(--sp-4); }
.state-page .who-legend { color: var(--muted); } .state-page .who-legend > span { margin-inline-end: var(--sp-2); }
.state-page main > .measure > .state-section:is(#coverage, #setups), .state-page .state-section > .state-part:has(> .who-box, > .who-table), .state-page .state-part > .who-box { max-width: none; } /* a table of several bodies takes the page's width; the text around it keeps the one edge */
:is(.who-table, .work-name) abbr.g { white-space: normal; }
.who-table { width: 100%; border-collapse: collapse; table-layout: fixed; font: var(--type-body); }
.who-table :is(th, td) { text-align: start; vertical-align: top; font-weight: 400; padding: var(--sp-3) var(--sp-4) var(--sp-3) 0; border-top: var(--rule) solid var(--line); overflow-wrap: break-word; }
.who-table thead th { font: var(--type-meta); font-weight: var(--weight-emphasis); border-top: 0; border-bottom: var(--rule-strong) solid var(--ink); vertical-align: bottom; }
/* Its head row stays under the section row while the table is in view, so a mark never loses its column's name (owner, 16 Dec 2026, item 23); a jump lands below it. */
.who-box > .who-table > thead > tr > th { position: sticky; top: var(--reading-top); z-index: 3; background: var(--ground); } .who-box > .who-table > thead > tr > .who-institute { background: var(--surface); }
.who-table tbody :is(tr, a, button, summary, [tabindex]) { scroll-margin-top: calc(var(--reading-top) + var(--reading-head-height, var(--control)) + var(--sp-2)); }
.who-table thead th:first-child { width: 18%; } .who-table thead .who-institute { width: 15%; } .setup-table thead :first-child:is(td) { width: 14%; border: 0; border-bottom: var(--rule-strong) solid var(--ink); } .who-table .who-peer { width: 19%; }
.who-table tbody :is(th, td) { border-bottom: 0; }
.who-table .who-lane th { font: var(--type-label); font-size: var(--size-body); border-top: 0; padding-top: var(--sp-5); overflow-wrap: normal; } .who-table .who-lane td { border-top: 0; }
.who-table .who-institute { background: var(--surface); padding-inline: var(--sp-3); }
.who-table td + .who-other, .who-table th + .who-other:not(:nth-child(2)) { padding-inline-start: var(--sp-4); }
.who-table p { margin: 0; }
.who-name .fn-mark, .who-status .fn-mark { margin-inline-end: var(--sp-1); vertical-align: baseline; }
.who-name, .who-status .who-word { font-weight: var(--weight-emphasis); }
.who-name .who-word { font: var(--type-meta); color: var(--muted); margin-inline-start: var(--sp-2); white-space: nowrap; }
.who-tag { font: var(--type-meta); border: var(--rule) solid var(--line); padding: 0 var(--sp-1); margin-inline-start: var(--sp-2); white-space: nowrap; }
.who-none, .who-none .who-word { color: var(--muted); font-weight: 400; }
.who-said { font: var(--type-meta); color: var(--muted); } .who-said a { color: var(--ink); }
:is(.who-body, .who-bodies) + :is(.who-body, .who-bodies, .who-cell) { margin-top: var(--sp-3); }
.who-sector:not(:first-child) { margin-top: var(--sp-3); padding-top: var(--sp-2); border-top: var(--rule) dashed var(--line); } .who-box > .who-count { margin-top: var(--sp-4); } .who-pending > .who-name { font-weight: 400; } .who-label { font: var(--type-meta); font-weight: var(--weight-emphasis); }
.who-table details { font: var(--type-meta); }
@media (640px < width <= 1000px) { .who-table thead .who-institute { width: 19%; } } /* a name of one long word keeps to its column */
@media screen { :root[data-js] .who-box:not(.who-peers) .who-peer { display: none; } } :root:not([data-js]) .who-tool { display: none; } .state-section .who-box > .who-tool { max-width: var(--text-edge); } /* on paper the comparison stands open */
.state-page .state-work > h3 { font: var(--type-label); margin: var(--sp-5) 0 var(--sp-2); } .state-page .state-work > h3:first-child { margin-top: 0; }
.work-row { display: grid; grid-template-columns: 12rem minmax(0, 1fr); gap: var(--sp-1) var(--sp-5); padding: var(--sp-3) 0; border-top: var(--rule) solid var(--line); scroll-margin-top: calc(var(--reading-top) + var(--sp-2)); }
.work-row p, .work-note p { margin: 0; } .work-row .work-body > * + * { margin-top: var(--sp-3); } .work-row .work-body > .fn-access { margin-top: var(--sp-4); } /* clear of the Quote above: its (i) keeps its hit area */ .work-body > details.work-more.quiet { margin-top: var(--fold-in); } .work-note { padding: var(--sp-3) 0; border-top: var(--rule) solid var(--line); } .work-head .ev-status { font: var(--type-meta); }
@media (width <= 640px) {
  .work-row { grid-template-columns: minmax(0, 1fr); }
  .who-table, .who-table :is(tbody, tr, th, td) { display: block; width: auto; } .who-table thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .who-table :is(tbody th, tbody td) { border: 0; padding: 0; } .who-table tbody tr:not(.who-lane) { border-top: var(--rule) solid var(--line); padding: var(--sp-3) 0; } .who-table .who-lane { padding: var(--sp-5) 0 var(--sp-2); } .who-table .who-lane td { display: none; }
  .who-table tbody th[scope="row"] { font-weight: var(--weight-emphasis); }
  .who-table td[data-label] { margin-top: var(--sp-2); padding-inline: 0; } .who-table td.who-institute { padding: var(--sp-2); } .setup-table td, .who-table .who-peer { width: auto; }
  .who-table td[data-label]::before { content: attr(data-label); display: block; font: var(--type-meta); color: var(--muted); }
}
.state-page .state-name { margin: 0 0 var(--sp-3); scroll-margin-top: 100vh; } /* "back to top" shows the page from its first line */
.state-page .state-name > .sw { width: .32em; height: .32em; margin-left: .06em; vertical-align: .09em; } /* the status mark follows the name by a period's gap, its centre at half the x-height, so it reads as the name's mark and not as a full stop */
.state-page .state-name > .sw :is(.status-fill, .status-ring, .status-none, .status-level) { stroke-width: .05em; } /* the stroke scales with the heading; radius 42 of 50 keeps the outer edge inside the box at every width */
.state-page .state-name > .sw .status-none-ground { stroke-width: .12em; }
.state-page .funding-native, .state-page .funding-caption { margin-bottom: 0; }
.state-page .funding-native .budget-amount { font-weight: 600; } /* the figure heads its record; its terms and the source's sentence are muted lines on it */
.state-page .funding-caption { font: var(--type-meta); color: var(--muted); margin-top: var(--sp-1); }
.state-page .state-status { font: var(--type-label); margin: 0; }
.state-page .state-status .qualifiers { display: block; font: var(--type-meta); font-weight: var(--weight-body, 400); }
.state-page .state-answer { max-width: var(--content-width); margin: var(--sp-4) 0 0; border-bottom: 0; }
.state-page :is(.state-why, .state-bodies) { border-bottom: 0; } /* the next section's rule closes it */
.state-page .state-why > .body-group { margin-top: var(--sp-5); }
.state-page .authority-roles { gap: var(--sp-4); } .state-page .authority-note + .authority-roles { margin-top: var(--sp-4); } .state-page .authority-head { margin: 0 0 var(--sp-1); } .state-page .authority-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--sp-2); } .state-page p.designation-note { margin: 0; color: var(--muted); }
.state-page .setup-steps .development-row { display: block; }
.state-page :is(.setup-steps > li, h3, .who-box)[id] { scroll-margin-top: calc(var(--reading-top) + var(--sp-2)); }
.state-page .closest-reason, .state-page .authority-note { margin: var(--sp-2) 0 0; }
.state-page .state-part { max-width: var(--content-width); }
.state-page .state-part > * + * { margin-top: var(--sp-5); }
.state-page .state-part > h3 { font: var(--type-label); margin: var(--sp-6) 0 var(--sp-3); }
.state-page .state-part > h3:first-child { margin-top: 0; }
.state-page .state-part > h3 + * { margin-top: 0; }
.state-page .setup-steps { list-style: none; margin: 0; padding: 0; }
.state-page .setup-steps > li { position: relative; display: grid; grid-template-columns: var(--sp-5) minmax(0, 1fr); padding: 0 0 var(--sp-4); } /* the mark has its own column, so no mark reaches the date */
.state-page .setup-steps > li:last-child { padding-bottom: 0; }
.state-page .steps-earlier { margin-bottom: var(--gap-row); } /* the earlier steps fold above the latest ones */
.state-page .steps-earlier > .setup-steps { margin-top: var(--sp-3); }
.state-page .setup-steps .step-mark { display: flex; align-items: center; height: calc(var(--size-body) * var(--leading-body)); } /* on the step's first line: the legend's status mark, or a neutral dot */
.state-page .setup-steps .step-dot { width: var(--sp-2); height: var(--sp-2); margin-left: calc((13px - var(--sp-2)) / 2); border-radius: 50%; background: var(--muted); } /* centred under a 13px legend mark */
.state-page .setup-steps .step-body { min-width: 0; }
.state-page .setup-steps > li:not(:last-child)::after { content: ""; position: absolute; left: calc(6.5px - var(--rule) / 2); top: calc(var(--size-body) * var(--leading-body) / 2 + var(--sp-2)); bottom: calc(var(--sp-2) - var(--size-body) * var(--leading-body) / 2); width: var(--rule); background: var(--link-line); }
.state-page :is(.setup-steps, .framework-lines) .development-label { display: inline-block; margin-inline-end: var(--sp-2); } /* the date and status open the line's own text (owner, 21 Dec 2026) */
.state-page :is(.step-body, .framework-lines > li) > p { display: inline; }
.state-page .setup-steps p, .state-page .partner-line p { margin: 0; }
.state-page .framework-lines { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--sp-3); }
.state-page .framework-lines p, .state-page .publication-rule { margin: 0; }
.state-page .publication-rule { margin-bottom: var(--sp-4); }
.state-page #outputs .development-list { display: grid; grid-template-columns: max-content minmax(0, 1fr); column-gap: var(--gap-date); } /* compact rows (owner, 16 Dec 2026): the date in its own narrow column, as wide as the longest date */
.state-page #outputs .publication-row { display: grid; grid-column: 1 / -1; grid-template-columns: subgrid; column-gap: inherit; align-items: baseline; } /* the title beside its date, wrapping under itself; the list's gap, not the row's own */
.state-page #outputs .development-date { white-space: nowrap; } .state-page #outputs .date-basis { display: block; } /* over the date, so the column keeps its width */
.state-page #outputs .publication-credit { grid-column: 2; margin: 0; color: var(--muted); } /* a co-publisher, under its title */
.state-page #outputs .publication-shared { margin: 0 0 var(--sp-3); color: var(--muted); } /* or once above the list, where every entry has the same */
.state-page .partner-chips { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
.state-page .partner-chip { max-width: 100%; height: auto; white-space: normal; text-align: start; font: var(--type-body); }
.state-page .partner-chip::after { content: ""; flex: none; align-self: center; width: var(--fold-box); height: var(--fold-box); background: var(--fold-plus); forced-color-adjust: none; print-color-adjust: exact; } /* a chip opens its partner's lines: the fold mark says so */
.state-page .partner-chip[aria-expanded="true"]::after { background: var(--fold-minus); }
.state-page .partner-chip[aria-expanded="true"] { background: var(--selected-fill); box-shadow: inset 0 calc(-1 * var(--rule-strong)) var(--ink); }
.state-page .partner-line { display: flex; flex-direction: column; gap: var(--sp-1); }
.state-page .partner-line + .partner-line { margin-top: var(--sp-3); }
.state-page .partner-name { font-weight: var(--weight-emphasis); }
:root[data-js] .state-page .partner-lines > .partner-line:not(.open) { display: none; } /* a chip opens its line; without the script every line shows and no chip does */
:root[data-js] .state-page .partner-line.open { margin-top: var(--sp-3); }
:root:not([data-js]) .state-page .partner-chips { display: none; }
.state-page .fund-detail-body { padding-top: 0; }
.state-page .fund-detail-body h3 { font: var(--type-label); margin: 0 0 var(--sp-3); }
.state-page .fund-detail-body > div > :not(h3) + * { margin-top: var(--sp-3); }
.state-page .state-key { margin-top: var(--sp-5); max-width: var(--content-width); }
.state-page .state-key > .row:last-child { margin-bottom: 0; }
.state-page main > .measure { display: block; } /* the sections set their own distances */
.state-page .state-nav { flex-wrap: wrap; column-gap: var(--sp-3); margin: 0 0 var(--sp-4); }
:root:not([data-js]) .state-page .state-nav { position: static; box-shadow: none; } /* without the script the row is a list at the top, not a bar */
/* With the script the row is one line at every width: the links scroll sideways under a fade at the edge, and the current
   section's link stays in view (the shared part's state row spy). Its measured height places a heading just under it. */
:root[data-js] .state-page .state-nav { flex-wrap: nowrap; min-width: 0; }
:root[data-js] .state-page .state-nav .group-links { flex-wrap: nowrap; min-width: 0; overflow-x: auto; overscroll-behavior-x: contain; scrollbar-width: none; padding-bottom: var(--sp-1); padding-inline: var(--sp-6); white-space: nowrap;
  mask-image: linear-gradient(to right, transparent, #000 var(--sp-6), #000 calc(100% - var(--sp-6)), transparent); } /* a fade at each edge, always on; the padding at each end is as wide, so the first and last links scroll clear of it; stateRow keeps the marked link clear too */
:root[data-js] .state-page .state-nav .group-links::-webkit-scrollbar { display: none; }
:root[data-js] .state-page .state-nav .group-links a { position: relative; flex: none; }
@media (width <= 640px) { :root[data-js] .state-page .state-nav .state-navname { display: none; } } /* the h1 names the state; on a phone the line is for the sections */
.state-page .state-nav .state-navname { color: var(--ink); font-weight: var(--weight-emphasis); text-decoration-line: none; white-space: nowrap; margin-right: var(--sp-2); }
.state-page .state-section { display: block; border-top: var(--rule) solid var(--line); padding-top: var(--sp-5); margin: var(--sp-6) 0 0; scroll-margin-top: calc(var(--secnav-height) + var(--state-nav-h, var(--groupnav-height)) + var(--sp-2)); }
.state-page .state-nav + .state-section { border-top: 0; margin-top: 0; padding-top: var(--sp-2); }
.state-page .state-section > h2 { font: var(--type-label); font-size: clamp(1.25rem, 1rem + .8vw, 1.5rem); margin: 0 0 var(--sp-4); }
.state-page :is(.state-rest, .state-bodies, .state-why, .state-sources, .cite) { max-width: var(--text-edge); } /* cards and lists end at the one edge too (item 15c) */
.state-page .state-sources > ol { margin-top: 0; }
.state-page .state-sources > details { margin-top: var(--sp-3); }
.state-page .state-checkline { color: var(--muted); margin: var(--sp-2) 0 0; }
.state-page .state-head > .status-note { margin-top: var(--sp-1); max-width: var(--content-width); }
.state-page .state-checkline a { color: inherit; white-space: nowrap; }
.state-page .state-sources > .how { display: flex; flex-direction: column; gap: var(--sp-1); margin: 0 0 var(--sp-5); color: var(--muted); scroll-margin-top: calc(var(--secnav-height) + var(--state-nav-h, var(--groupnav-height)) + var(--sp-2)); }
.state-page .state-sources > .how .running-text { font: inherit; }
.state-page .state-actions { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-5); font: var(--type-meta); margin: var(--sp-4) 0 var(--sp-5); }
.state-page .state-list { list-style: none; margin: 0; padding: 0; } /* one column; the page's own gap between list items keeps the links' hit areas apart */
.state-page .state-list .smark { white-space: normal; }
.state-page .secnav .navtitle { display: inline-flex; border-right: 0; }
:root[data-js] .state-page .secnav .btn.theme-toggle { display: inline-flex; }
@media print { /* what only these pages have; the policy is the tracker page's print section */
  .state-page .state-nav, .state-page .state-actions, .state-page .partner-chips, .who-tool { display: none !important; }
  :root[data-js] .state-page .partner-lines > .partner-line:not(.open) { display: flex; }
  .state-page details::details-content { content-visibility: visible; display: contents; }
}
"""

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
    Its last lines give the page's saved links their new tab back, as the tracker's script does when it takes over, and
    start the palette, the Functions tables' head measure, and the opening of folds for print and around a link's target."""
    start, end = SHARED_SCRIPT
    if site_source.count(start) != 1 or site_source.count(end) != 1:
        raise ValueError("the site script must mark its shared part once (shared-script:start, shared-script:end)")
    shared = site_source[site_source.index(start) + len(start):site_source.index(end)]
    shared = re.sub(r"^[ \t]*//.*\n", "", shared, flags=re.M)  # whole-line comments only
    return "(function () {\n" + shared + "  externalLinks(document.body);\n  statePalette();\n  euTableHeads();\n  printFolds();\n  openHashFolds();\n})();\n"


def static_page_palette(site_source: str) -> str:
    """The dialog and script of a page at the site's root that has no script of its own data (Full method, Publications):
    the same as a state page's, from the site's root. The script's address carries its content's hash; the palette file is
    written later (write_state_pages), so its address is the plain one."""
    dialog = re.search(r'<dialog class="palette" id="palette".*?</dialog>', site_source, re.S)
    if dialog is None:  # as with the style and fonts in static_page; the gate requires all of them on the built pages
        return ""
    version = hashlib.sha256(state_script(site_source).encode("utf-8")).hexdigest()[:10]
    return (dialog.group() + '<span id="opens-new-tab" hidden>opens in a new tab</span>'
            f'<script src="{SCRIPT}?v={version}" defer></script>')


def fix_depth(fragment_html: str, page_ids: frozenset[str] = frozenset()) -> str:
    """Keep local anchors local (the fragment's own ids and the page's other parts' ids); other root-page links go back to the tracker."""
    fragment = BeautifulSoup(fragment_html, "html.parser")
    ids = {tag["id"] for tag in fragment.find_all(id=True)} | page_ids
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


def site_index(published: dict, downloads: list[dict]) -> dict:
    """What the palette offers of the site beyond its states and the tracker page's sections (siteRows in site/index.html):
    pages and feeds [name, path, search words], publications [title, lineage, institutes, original title], Method rules
    [name, id] and downloads [title, path], from the datapackage's resources."""
    listed = [["State pages", INDEX, "all states index countries list"]] if state_pages_listed() else []
    return {
        "pages": [["Publications", PUBLICATIONS_PATH, "reports topics institutes papers"], ["Full method", "method.html", "rules definition"], *listed,
                  ["Version history", "index.html#changes", "changelog changes releases"], ["Suggest a correction", "index.html#corrections", "correct error report contact"],
                  ["Follow news", FEED_PATH, "feed rss atom subscribe developments"], ["Subscribe to publications (RSS)", PUBLICATIONS_FEED_PATH, "feed atom"],
                  ["API index", api_root(published) + "/index.html", "json scripts agents endpoints"]],
        "works": [[work["title_en"] or work["title"], work["lineage"], work["name"], *([work["title"]] if work["title_en"] else [])] for work in publication_works(published)],
        "rules": [[rule_label(rule), rule["id"]] for rule in published["dataset"].get("method", [])],
        "downloads": [[resource["title"], "data/" + resource["path"]] for resource in downloads],
    }


def palette_dialog(site_source: str, palette_url: str) -> str:
    """The tracker page's own palette dialog, with the way back to the site's root and the address of the palette file."""
    dialog = re.search(r'<dialog class="palette" id="palette".*?</dialog>', site_source, re.S)
    if dialog is None:
        raise ValueError("the site source has no palette dialog")
    places = f' data-root="{DEPTH}"' + (f' data-states="{html.escape(palette_url, quote=True)}"' if palette_url else "")
    return re.sub(r'<dialog class="palette" id="palette"(?: data-states="[^"]*")?', lambda _: '<dialog class="palette" id="palette"' + places, dialog.group(), count=1)


def static_fragment(fragment_html: str, *, drop_id: bool = False) -> str:
    """A fragment of the rendered tracker page, with its links made relative to a state page. Links keep the saved
    form of the tracker's own page: a link that leaves the site says it opens in a new tab, and the script opens it so."""
    fragment = BeautifulSoup(fragment_html, "html.parser")
    if drop_id:
        fragment.find(True).attrs.pop("id", None)
    return fix_depth(str(fragment))


def section_row(name: str, sections: list[dict]) -> str:
    """The row that stays under the site bar: the state's name, back to the top, and a link to each section."""
    links = "".join(f'<a href="#{html.escape(section["id"], quote=True)}">{html.escape(section["nav"])}</a>' for section in sections)
    return (f'<nav class="group-nav state-nav" aria-label="On this page"><a class="state-navname" href="#state-name" aria-label="{html.escape(name, quote=True)}, back to top">'
            f'{html.escape(name)}</a><span class="group-links">{links}</span></nav>')


def section_html(section: dict) -> str:
    heading = html.escape(section["id"], quote=True) + "-h"
    return (f'<section class="state-section" id="{html.escape(section["id"], quote=True)}" aria-labelledby="{heading}">'
            f'<h2 id="{heading}">{html.escape(section["title"])}</h2>{section["html"]}</section>')


def outside_text(text: str) -> str:
    """A link that leaves the site carries the arrow (owner, 16 Dec 2026, item 28): its last word in the page's ext-tail, as the
    script's bindArrow cuts it (the last word, at most six characters), so the saved page has it without the script."""
    match = re.search(r"\S+$", text)
    cut = max(match.start() if match else len(text), len(text) - 6)
    return html.escape(text[:cut]) + '<span class="ext-tail">' + html.escape(text[cut:]) + "</span>"


def render_state_page(published: dict, record_id: str, rendered: dict, site_source: str, style_url: str, *, topbar: str, footer: str, script_url: str = "state.js", palette_url: str = "") -> str:
    """A state's page: the main page's rendered frame around the parts the tracker's renderer made (statePage in site/index.html)."""
    dataset = published["dataset"]
    record = next(j for j in published["jurisdictions"] if j["id"] == record_id)
    institutes = {i["id"]: i for i in published["institutes"]}
    institute = institutes[record["institute_id"]] if record.get("institute_id") else None
    path = state_page(record_id)
    site_name = METHOD_TITLE.split(" | ", 1)[1]
    title = f"{record['name']} | {site_name}"
    as_of = long_date(dataset["as_of"])
    description = f"{record['name']}: {rendered['status']}"
    if institute:
        description += f", {institute_names(published)[institute['id']]['display']}"  # the name the page heads with, without the record's status suffix
    description += f". Record from the {site_name}, version {dataset['version']}, data as of {as_of}."
    description = html.escape(description, quote=True)
    api = DEPTH + f"{api_root(published)}/jurisdictions/{record_id}.json"
    name = html.escape(record["name"])
    doi = "https://doi.org/" + dataset["doi"] if dataset.get("doi") else ""
    page_url = PUBLIC_URL + path
    cite = (
        f'<p class="cite running-text" id="cite">{html.escape(dataset["publisher"])} ({dataset["as_of"][:4]}). {name}. In: {html.escape(site_name)}, '
        f'version {html.escape(dataset["version"])}, data as of {html.escape(as_of)}. <a class="url" href="{html.escape(page_url, quote=True)}">{html.escape(page_url)}</a>'
        + (f'. <a class="url" href="{html.escape(doi, quote=True)}">{outside_text(doi)}</a>' if doi else "") + '</p>'
        # The citation names the version only; a development build also names its build, on its own line.
        + (f'<p class="small running-text build-line">{html.escape(version_line(dataset))}</p>' if build_stamp(dataset["version"]) else "")
        + '<p class="state-actions">'
        # data-command: the palette's row for the link (PALETTE_COMMANDS in site/index.html)
        f'<a href="{html.escape(api, quote=True)}" download="{record_id}.json" data-command="record-json">Download this record (JSON)</a>'
        f'<a href="{html.escape(rendered["correctionHref"], quote=True)}" data-command="correction">{outside_text("Suggest a correction")}</a>'
        f'<a href="{DEPTH}index.html" data-command="back">{MAIN_PAGE}</a><a href="{DEPTH}index.html#functions">{COMPARE}</a>'
        # Listed, the pages' index is one step away from each page (hub, 17 Dec 2026); unlisted, nothing links to it.
        + (f'<a href="{posixpath.basename(INDEX)}">{ALL_STATES}</a>' if state_pages_listed() else "")
        + f'<a href="{DEPTH}method.html" data-command="method">Full method</a></p>'
    )
    # A link from one part of the record to another (the check line to "How we checked") stays on the page.
    page_ids = frozenset(tag["id"] for part in [rendered["head"], *(section["html"] for section in rendered["sections"])]
                         for tag in BeautifulSoup(part, "html.parser").find_all(id=True))
    sections = [dict(section, html=fix_depth(section["html"], page_ids)) for section in rendered["sections"]] + [{"id": "cite-section", "nav": "Cite", "title": "Cite", "html": cite}]
    share = share_tags(title, path, image_alt_text(published, page_heading(site_source) or METHOD_TITLE))
    return page_frame(
        site_source, title=title, description=description, share=share, path=path, style_url=style_url,
        links=f'<link rel="alternate" type="application/json" href="{html.escape(api, quote=True)}" title="This record (JSON)">',
        heading=f'{name}<span class="vh">: {html.escape(rendered["status"])}</span>{rendered["stop"]}', head=fix_depth(rendered["head"], page_ids),
        main=section_row(record["name"], sections) + "".join(section_html(section) for section in sections),
        topbar=topbar, footer=footer, script_url=script_url, palette_url=palette_url)


def page_frame(site_source: str, *, title: str, description: str, share: str, path: str, style_url: str, links: str, heading: str, head: str,
               main: str, topbar: str, footer: str, script_url: str, palette_url: str) -> str:
    """The frame every page in the state folder has: the main page's head, bar and footer around a name and its parts.
    description, links, heading, head and main arrive as HTML."""
    theme = re.search(r'<script id="theme-boot">.*?</script>', site_source, re.S)
    fonts = re.findall(r'<link rel="preload"[^>]+as="font"[^>]*>', site_source)
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{html.escape(title)}</title>'
        f'<meta name="description" content="{description}">'
        f'<meta property="og:description" content="{description}"><meta name="twitter:description" content="{description}">'
        + share
        + ("" if state_pages_listed() else '<meta name="robots" content="noindex">')  # unlisted: live at its address, kept out of search
        + links
        + f'<link rel="icon" href="{DEPTH}favicon.svg" type="image/svg+xml">'
        + (theme.group() if theme else "")
        + fix_depth("".join(fonts))
        + f'<link rel="stylesheet" href="{html.escape(style_url, quote=True)}">'
        '</head><body class="state-page"><header class="masthead">'
        + static_fragment(topbar, drop_id=True)
        + '<nav class="secnav gutter" aria-label="Site"><div class="measure">'
        f'<a href="{DEPTH}index.html" class="navtitle" aria-label="Back to the tracker"><span class="long">AI Security Institutes</span><span class="short">AISIs</span></a>'
        f'<a href="{DEPTH}index.html#functions">{COMPARE}</a>'
        '<button type="button" class="btn ico i-theme theme-toggle" id="theme-toggle" aria-label="Theme: follows system"></button></div></nav>'
        f'<div class="panel gutter"><div class="measure">'
        f'<h1 id="state-name" class="state-name" tabindex="-1">{heading}</h1>'
        + head
        + '</div></div></header>'
        '<main class="gutter" id="content"><div class="measure">'
        + main
        + '</div></main>'
        + static_fragment(footer)
        + '<span id="opens-new-tab" hidden>opens in a new tab</span>'
        + palette_dialog(site_source, palette_url)
        + f'<script src="{html.escape(script_url, quote=True)}" defer></script>'
        + '</body></html>\n'
    )


def render_state_index(published: dict, rendered: dict[str, dict], site_source: str, style_url: str, *, topbar: str, footer: str, script_url: str = "state.js", palette_url: str = "") -> str:
    """The index of the state pages that were built: every state under its status, in the order of the status
    definitions, by name within one, each with the status mark its own page shows."""
    dataset = published["dataset"]
    order = list(dataset["status_definitions"])
    # By name as the tracker's own lists sort (localeCompare): accents do not move a name ("São Tomé" sorts beside "San Marino").
    states = sorted((j for j in published["jurisdictions"] if j["id"] in rendered), key=lambda j: (order.index(j["status"]), collation_key(j["name"]), j["id"]))
    site_name = METHOD_TITLE.split(" | ", 1)[1]
    title = f"State pages | {site_name}"
    summary = f"{len(states)} pages, by status. {version_line(dataset)}"
    folder = posixpath.dirname(INDEX)
    sections = []

    def former(j: dict) -> str:  # a reader who looks for the earlier name on this page finds the state
        return f' <span class="small">formerly {html.escape(", ".join(j["former_names"]))}</span>' if j.get("former_names") else ""

    def rows(group: list) -> str:
        return "".join(f'<li><span class="smark">{rendered[j["id"]]["stop"]}<a href="{html.escape(posixpath.relpath(state_page(j["id"]), folder), quote=True)}">{html.escape(j["name"])}</a>{former(j)}</span></li>' for j in group)

    # The EU is not a state: as on the tracker's page, it stands apart under EU level, so the status groups count states only.
    union = [j for j in states if j["kind"] == "supranational"]
    if union:
        sections.append({"id": "eu-level", "nav": EU_LEVEL, "title": EU_LEVEL, "html": f'<ul class="state-list quiet-links">{rows(union)}</ul>'})
    for status in order:
        group = [j for j in states if j["status"] == status and j["kind"] != "supranational"]
        if not group:
            continue
        word = rendered[group[0]["id"]]["status"]
        sections.append({"id": "status-" + status.replace("_", "-"), "nav": f"{word} ({len(group)})", "title": f"{word} ({len(group)})", "html": f'<ul class="state-list quiet-links">{rows(group)}</ul>'})
    return page_frame(
        site_source, title=title, description=html.escape(f"State pages of the {site_name}: {summary}", quote=True),
        share=share_tags(title, INDEX.removesuffix("index.html"), image_alt_text(published, page_heading(site_source) or METHOD_TITLE)),
        path=INDEX.removesuffix("index.html"), style_url=style_url, links="", heading="State pages",
        head=f'<p class="state-checkline">{html.escape(summary)}</p>',
        main=section_row("State pages", sections) + "".join(section_html(section) for section in sections),
        topbar=topbar, footer=footer, script_url=script_url, palette_url=palette_url)


def write_state_pages(dist: Path, rendered: dict[str, dict], site_source: str, *, topbar: str, footer: str, palette: dict | None = None) -> dict:
    """Write selected records beside the tracker and report their UTF-8 sizes. palette: the palette file's content, as the
    tracker's script gives it (window.paletteData); without it the pages' palettes hold their own commands only."""
    published = json.loads((dist / "data/aisi.json").read_text(encoding="utf-8"))
    style = state_style(site_source).encode("utf-8")
    style_path = dist / STYLE
    style_path.parent.mkdir(parents=True, exist_ok=True)
    style_path.write_bytes(style)
    style_url = posixpath.relpath(STYLE, posixpath.dirname(STATE_PAGE)) + f"?v={hashlib.sha256(style).hexdigest()[:10]}"
    script = state_script(site_source).encode("utf-8")
    (dist / SCRIPT).write_bytes(script)
    script_url = posixpath.relpath(SCRIPT, posixpath.dirname(STATE_PAGE)) + f"?v={hashlib.sha256(script).hexdigest()[:10]}"
    palette_url = ""
    if palette is not None:
        package = dist / "data/datapackage.json"
        downloads = json.loads(package.read_text(encoding="utf-8"))["resources"] if package.is_file() else []
        listed = json.dumps({**palette, **site_index(published, downloads)}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        (dist / PALETTE).write_bytes(listed)
        palette_url = posixpath.relpath(PALETTE, posixpath.dirname(STATE_PAGE)) + f"?v={hashlib.sha256(listed).hexdigest()[:10]}"
    sizes = {}
    for record_id, card in rendered.items():
        path = state_page(record_id)
        page = render_state_page(published, record_id, card, site_source, style_url, topbar=topbar, footer=footer, script_url=script_url, palette_url=palette_url).encode("utf-8")
        (dist / path).parent.mkdir(parents=True, exist_ok=True)
        (dist / path).write_bytes(page)
        sizes[path] = len(page)
    if rendered:  # the index names the pages built here, so a sample build links to no missing page
        (dist / INDEX).write_text(render_state_index(published, rendered, site_source, style_url, topbar=topbar, footer=footer, script_url=script_url, palette_url=palette_url), encoding="utf-8")
    return {"pages": len(sizes), "bytes": sizes, "style_bytes": len(style), "script_bytes": len(script)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help="print sampled page paths, comma-separated")
    args = parser.parse_args()
    if args.sample:
        print(",".join(state_page(record_id) for record_id in STATE_SAMPLE))
