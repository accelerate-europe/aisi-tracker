"""Static state pages around the records drawn by the tracker's own renderer."""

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
    from .agent_files import FEED_PATH, PUBLIC_URL, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, build_stamp, STATE_PAGE, api_root, image_alt_text, share_tags, state_index, state_page, state_pages_listed, state_pdf
    from .display import institute_names, publication_works
    from .method_copy import METHOD_TITLE, page_heading, rule_label
    from .summaries import long_date
else:
    from agent_files import FEED_PATH, PUBLIC_URL, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, build_stamp, STATE_PAGE, api_root, image_alt_text, share_tags, state_index, state_page, state_pages_listed, state_pdf
    from display import institute_names, publication_works
    from method_copy import METHOD_TITLE, page_heading, rule_label
    from summaries import long_date

INDEX = state_index()
ALL_STATES = "All states"  # the foot link to the tracker page's table of every state
STATES_TABLE = "index.html#world"
MAIN_PAGE = "Main page"  # the foot link back; it and the bar's title lead to the top of the tracker's page (owner, 22 Dec 2026)
COMPARE = "Compare the institutes"  # in the bar and at the foot: the first comparison on the tracker's page
DOCUMENT = "AI safety and security institutions"  # what a state's page is called, above its name and at the foot of its print (owner, 30 Dec 2026)


def version_line(dataset: dict) -> str:
    """The version, with the build on a development build, and the data date, as every page gives them."""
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
# GB and DE have an institute (established, and below it), PL is European with None identified and a closest body,
# GH is outside Europe.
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
.state-page { --step-a: var(--sp-2); --step-b: var(--sp-4); --step-c: var(--sp-7); --step-d: var(--sp-10); } /* one scale of distances, as on paper: a heading to its text, one item to the next, over a heading inside a section, between sections (owner, 30 Dec 2026) */
.state-page { --text-edge: var(--text-width); } /* resolved in the page's body type, inherited as a length by the head, main and footer alike */
.state-page :is(.panel, main, footer) > .measure > :not(.state-nav) { max-width: var(--text-edge); }
.state-section :is(p, li, h3, blockquote, .original, .small, .running-text, .development-label, .quote-text, .body-name, .fn-row, .partner-lines, .publication-rule), .state-section .row > .v { max-width: none; }
.state-section > :not(h2, .state-part), .state-part > :not(table, .partner-chips) { max-width: var(--text-edge); } /* after the fill rule, which it outranks or ties */
:root[data-js] .state-page { --reading-top: calc(var(--secnav-height) + var(--state-nav-h, var(--groupnav-height))); } /* under the section row too, which sticks only with the script */
@media (width <= 640px) {
  .state-page .card .row:has(> .v > ul) { grid-template-columns: minmax(0, 1fr); row-gap: var(--sp-1); } /* a list takes the full width under its label */
}
/* What others do, or what a state without an institute does (owner, 22 and 29 Dec 2026): a table on wide screens, with the institute's column on a light ground; on phones each function is a block with its columns' names. */
.state-page .who-sub { font: var(--type-body); color: var(--muted); margin: calc(-1 * var(--sp-1)) 0 var(--step-b); }
.state-page .who-legend { color: var(--muted); } .state-page .who-legend > span { margin-inline-end: var(--sp-2); }
.state-page main > .measure > .state-section:is(#coverage, #setups), .state-page .state-section > .state-part:has(> .who-box, > .who-table), .state-page .state-part > .who-box { max-width: none; } /* a table of several bodies takes the page's width; the text around it keeps the one edge */
:is(.who-table, .work-name) abbr.g { white-space: normal; }
/* At a glance, over the table: a line for each function, which leads to its entry below; on a phone the bodies are counted by role, so that the whole picture stands on one screen. */
.who-glance { width: 100%; border-collapse: collapse; font: var(--type-meta); } .state-page .state-part:has(> .who-glance) > .who-glance { max-width: none; }
.who-glance :is(th, td), .who-glance tr:last-child td { text-align: start; vertical-align: baseline; font: inherit; padding: var(--sp-1) var(--sp-4) var(--sp-1) 0; border-bottom: var(--rule) solid var(--line); }
.who-glance thead th { color: var(--muted); border-color: var(--ink); vertical-align: bottom; } .who-glance .who-lane th { font: var(--type-label); font-size: inherit; padding-top: var(--sp-4); }
.who-glance th > a::after { content: "\\00a0\\2193" / ""; color: var(--muted); } .who-glance :is(.who-word, .who-none) { color: var(--muted); } .who-glance .print-body { margin-inline-end: var(--sp-2); } .glance-more { white-space: nowrap; } .glance-law.glance-law:not(:first-child) { display: block; } /* on its own line: whom a pending law names is not one of the others */ .who-glance .glance-more:not(:last-child) { margin-inline-end: var(--sp-2); } :is(.who-glance, .glance-key) .fn-mark { margin-inline-end: var(--sp-1); } .who-glance .glance-count { white-space: nowrap; margin-inline-end: var(--sp-1); }
@media (width > 640px) { .who-glance .glance-few, .glance-key { display: none; } .who-glance thead th:first-child { width: 18%; } .who-glance thead .who-institute { width: 15%; } }
@media (width > 1000px) { .who-glance, .who-box:not(.who-peers) > .who-table { table-layout: fixed; } } /* the overview and the table under it have the same columns */
@media (width <= 640px) {
  .who-glance .glance-names { display: none; } .who-glance :is(th, td) { padding: var(--sp-2) var(--sp-2) var(--sp-2) 0; } .who-glance thead :is(th, .nobr-run) { white-space: normal; } .state-page .glance-key { color: var(--muted); margin: 0 0 var(--step-a); } .who-glance .glance-few > .who-status { display: block; white-space: nowrap; }
  .who-glance .who-institute .fn-mark + .who-word { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); } /* the mark alone: the line over the overview names it */
}
.who-table { width: 100%; border-collapse: collapse; table-layout: fixed; font: var(--type-body); }
.who-table :is(th, td) { text-align: start; vertical-align: top; font-weight: 400; padding: var(--sp-3) var(--sp-4) var(--sp-3) 0; border-top: var(--rule) solid var(--line); overflow-wrap: break-word; }
.who-table thead th { font: var(--type-meta); font-weight: var(--weight-emphasis); border-top: 0; border-bottom: var(--rule-strong) solid var(--ink); vertical-align: bottom; }
/* Its head row stays under the section row while the table is in view, so a mark never loses its column's name (owner, 16 Dec 2026, item 23); a jump lands below it. */
.who-box > .who-table > thead > tr > th { position: sticky; top: var(--reading-top); z-index: 3; background: var(--ground); } .who-box > .who-table > thead > tr > .who-institute { background: var(--surface); }
.who-table tbody :is(tr, a, button, summary, [tabindex]) { scroll-margin-top: calc(var(--reading-top) + var(--reading-head-height, var(--control)) + var(--sp-2)); }
.who-table thead th:first-child { width: 18%; } .who-table thead .who-institute { width: 15%; } .setup-table thead :first-child:is(td) { width: 14%; border: 0; border-bottom: var(--rule-strong) solid var(--ink); } .who-table .who-peer { width: 19%; }
.who-table tbody :is(th, td) { border-bottom: 0; }
.who-table .who-lane th { font: var(--type-label); font-size: var(--size-body); border-top: 0; padding: var(--step-c) 0 0; overflow-wrap: normal; } .who-table tbody:first-of-type > .who-lane th { padding-top: var(--step-b); } .who-table .who-lane td { border-top: 0; } .who-table .who-lane + tr > :is(th, td), .state-work > h3 + .work-row { border-top: 0; padding-top: var(--step-a); } /* the first row under a group's name belongs to it */
.who-table .who-institute { background: var(--surface); padding-inline: var(--sp-3); }
.who-table td + .who-other, .who-table th + .who-other:not(:nth-child(2)) { padding-inline-start: var(--sp-4); }
.who-table p { margin: 0; }
.who-name .fn-mark, .who-status .fn-mark { margin-inline-end: var(--sp-1); }
.who-name, .who-status .who-word { font-weight: var(--weight-emphasis); }
.who-name .who-word { font: var(--type-meta); color: var(--muted); margin-inline-start: var(--sp-2); white-space: nowrap; } .who-reach { font: var(--type-meta); color: var(--muted); }
.who-tag { font: var(--type-meta); border: var(--rule) solid var(--line); padding: 0 var(--sp-1); margin-inline-start: var(--sp-2); display: inline-block; max-width: calc(100% - var(--sp-2)); } .who-tag .nobr-run { white-space: normal; } /* one box that wraps inside where its column is narrower */
.who-none, .who-none .who-word { color: var(--muted); font-weight: 400; }
.who-said { font: var(--type-meta); color: var(--muted); } .who-said a { color: var(--ink); }
:is(.who-body, .who-bodies) + :is(.who-body, .who-bodies, .who-cell) { margin-top: var(--sp-3); }
.who-sector:not(:first-child) { margin-top: var(--sp-3); padding-top: var(--sp-2); border-top: var(--rule) dashed var(--line); } .who-box > .who-count { margin-top: var(--sp-4); } .who-pending > .who-name { font-weight: 400; } .who-label { font: var(--type-meta); font-weight: var(--weight-emphasis); }
.who-table details { font: var(--type-meta); }
@media (640px < width <= 1000px) { .who-table thead .who-institute { width: 19%; } .who-table .who-peer .nobr-run { white-space: normal; } } /* a name of one long word keeps to its column; so does a date in the narrow peer column */
@media screen { :root[data-js] .who-box:not(.who-peers) .who-peer { display: none; } } :root:not([data-js]) .who-tool { display: none; } .state-section .who-box > .who-tool { max-width: var(--text-edge); } /* on paper the comparison stands open */
.state-page .state-work > h3 { font: var(--type-label); margin: var(--step-c) 0 0; } .state-page .state-work > h3:first-child { margin-top: 0; }
.work-row { display: grid; grid-template-columns: 12rem minmax(0, 1fr); gap: var(--sp-1) var(--sp-5); padding: var(--sp-3) 0; border-top: var(--rule) solid var(--line); scroll-margin-top: calc(var(--reading-top) + var(--sp-2)); }
.work-row p, .work-note p { margin: 0; } .work-row .work-body > * + * { margin-top: var(--sp-3); } .work-row .work-body > .fn-access { margin-top: var(--sp-4); } /* clear of the Quote above: its (i) keeps its hit area */ .work-body > details.work-more.quiet { margin-top: var(--fold-in); } .work-note { padding: var(--sp-3) 0; border-top: var(--rule) solid var(--line); } .work-head .ev-status { font: var(--type-meta); }
@media (width <= 640px) {
  .work-row { grid-template-columns: minmax(0, 1fr); }
  .who-table, .who-table :is(tbody, tr, th, td) { display: block; width: auto; } .who-table thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  .who-table :is(tbody th, tbody td) { border: 0; padding: 0; } .who-table tbody tr:not(.who-lane) { border-top: var(--rule) solid var(--line); padding: var(--sp-3) 0; } .who-table .who-lane { padding: var(--step-c) 0 0; } .who-table tbody:first-of-type > .who-lane { padding-top: 0; } .who-table .who-lane.who-lane th, .who-table .who-lane + tr > :is(th, td:not(.who-institute)) { padding: 0; } .who-table .who-lane + tr:not(.who-lane) { border-top: 0; padding-top: var(--step-a); } .who-table .who-lane td { display: none; }
  .who-table tbody th[scope="row"] { font-weight: var(--weight-emphasis); }
  .who-table td[data-label] { margin-top: var(--sp-2); padding-inline: 0; } .who-table td.who-institute { padding: var(--sp-2); } .setup-table td, .who-table .who-peer { width: auto; }
  .who-table td[data-label]::before { content: attr(data-label); display: block; font: var(--type-meta); color: var(--muted); }
}
.state-page .state-kind { font: var(--type-label); font-weight: var(--weight-body, 400); color: var(--muted); margin: 0 0 calc(var(--sp-1) - var(--sp-6)); } /* close to the name, inside the title block's own gap */
.state-page .state-name { margin: 0 0 var(--sp-3); scroll-margin-top: 100vh; } /* "back to top" shows the page from its first line */
.state-page .state-name > .sw { width: .32em; height: .32em; margin-left: .06em; vertical-align: .09em; translate: none; } /* the status mark ends the name as a full stop ends a sentence: a period's gap, low on the line, not centred like a mark beside text (owner, 30 Dec 2026) */
.state-page .state-name > .sw :is(.status-fill, .status-ring, .status-none, .status-level) { stroke-width: .05em; } /* the stroke scales with the heading; radius 42 of 50 keeps the outer edge inside the box at every width */
.state-page .state-name > .sw .status-none-ground { stroke-width: .12em; }
.state-page .funding-native, .state-page .funding-caption { margin-bottom: 0; }
.state-page .funding-native .budget-amount { font-weight: 600; } /* the figure heads its record; its terms and the source's sentence are muted lines on it */
.state-page .funding-caption { font: var(--type-meta); color: var(--muted); margin-top: var(--sp-1); }
.state-page .state-status { font: var(--type-label); margin: 0; }
.state-page .state-status .qualifiers { display: block; font: var(--type-meta); font-weight: var(--weight-body, 400); }
.state-page .state-opening { max-width: var(--content-width); margin: var(--sp-3) 0 0; } .state-page .state-opening + .state-checkline { margin-top: var(--sp-3); }
.state-page .state-answer { max-width: var(--content-width); margin: var(--sp-4) 0 0; border-bottom: 0; }
.state-page .found-note { max-width: var(--content-width); margin: var(--sp-4) 0 0; }
.state-page :is(.state-why, .state-bodies) { border-bottom: 0; } /* the next section's rule closes it */
.state-page .state-why > .body-group { margin-top: var(--sp-5); }
.state-page .authority-roles { gap: var(--sp-4); } .state-page .authority-note + .authority-roles { margin-top: var(--sp-4); } .state-page .authority-head { margin: 0 0 var(--sp-1); } .state-page .authority-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: var(--sp-2); } .state-page p.designation-note { margin: 0; color: var(--muted); }
.state-page .setup-steps .development-row { display: block; }
.state-page :is(.setup-steps > li, h3, .who-box)[id] { scroll-margin-top: calc(var(--reading-top) + var(--sp-2)); }
.state-page .closest-reason, .state-page .authority-note { margin: var(--sp-2) 0 0; }
.state-page .state-part { max-width: var(--content-width); }
.state-page .state-part > * + * { margin-top: var(--sp-5); }
.state-page .state-part > h3 { font: var(--type-label); margin: var(--step-c) 0 var(--step-a); }
.state-page .state-part > h3:first-child { margin-top: 0; }
.state-page .state-part > h3 + * { margin-top: 0; }
.state-page .setup-steps { list-style: none; margin: 0; padding: 0; }
.state-page .setup-steps > li { position: relative; display: grid; align-items: baseline; grid-template-columns: var(--sp-5) minmax(0, 1fr); padding: 0 0 var(--sp-4); } /* the mark has its own column, so no mark reaches the date; it stands on the step's first line: the legend's status mark, or a neutral dot */
.state-page .setup-steps > li:last-child { padding-bottom: 0; }
.state-page .steps-earlier { margin-bottom: var(--gap-row); } /* the earlier steps fold above the latest ones */
.state-page .steps-earlier > .setup-steps { margin-top: var(--sp-3); }
.state-page .setup-steps .step-mark { font: var(--type-meta); } /* the date's size, beside which it stands */
.state-page .setup-steps .step-dot { display: inline-block; width: var(--sp-2); height: var(--sp-2); margin-left: calc((var(--mark) - var(--sp-2)) / 2); border-radius: 50%; background: var(--muted); } /* centred under a status mark */
.state-page .setup-steps .step-body { min-width: 0; }
.state-page .setup-steps > li:not(:last-child)::after { content: ""; position: absolute; left: calc((var(--mark) - var(--rule)) / 2); top: calc(var(--size-body) * var(--leading-body) / 2 + var(--sp-2)); bottom: calc(var(--sp-2) - var(--size-body) * var(--leading-body) / 2); width: var(--rule); background: var(--link-line); }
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
.state-page .fund-detail-body h3 { font: var(--type-label); margin: 0 0 var(--step-a); }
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
.state-page .state-section { display: block; border-top: 0; padding-top: 0; margin: var(--step-d) 0 0; /* sections are parted by space; a line belongs to a table */ scroll-margin-top: calc(var(--secnav-height) + var(--state-nav-h, var(--groupnav-height)) + var(--sp-2)); }
.state-page .state-nav + .state-section { margin-top: 0; padding-top: var(--sp-2); }
.state-page .state-section > h2 { font: var(--type-label); font-size: clamp(1.25rem, 1rem + .8vw, 1.5rem); margin: 0 0 var(--step-a); }
.state-page :is(.state-rest, .state-bodies, .state-why, .state-sources, .cite) { max-width: var(--text-edge); } /* boxes and lists end at the one edge too (item 15c) */
.state-page .state-sources > ol { margin-top: 0; } .state-page .state-sources > h3 { margin: 0 0 var(--step-a); }
.state-page .state-sources > details { margin-top: var(--sp-3); } .state-page .source-quotes > .quote-body, .state-page .source-quotes .quote-text { font: var(--type-meta); }
.state-page .state-checkline { color: var(--muted); margin: var(--sp-2) 0 0; } .state-page .state-key + .state-checkline { margin-top: var(--sp-4); }
.state-page .state-head > .status-note { margin-top: var(--sp-1); max-width: var(--content-width); }
.state-page .state-checkline a { color: inherit; white-space: nowrap; }
.state-page .state-sources > .how { display: flex; flex-direction: column; gap: var(--sp-2); margin: var(--step-c) 0 0; font: var(--type-meta); color: var(--muted); scroll-margin-top: calc(var(--secnav-height) + var(--state-nav-h, var(--groupnav-height)) + var(--sp-2)); }
.state-page .state-sources > .how .running-text { font: inherit; } .state-page .state-sources > .how > h3 { color: var(--ink); }
.state-page #cite-section > h2 { font: var(--type-label); margin-bottom: var(--sp-2); } .state-page #cite-section > .cite { font: var(--type-meta); } /* with the credits and licences, at the foot */
.state-page .state-actions { display: flex; flex-wrap: wrap; gap: var(--sp-2) var(--sp-5); font: var(--type-meta); margin: var(--sp-4) 0 var(--sp-5); }
.state-page .secnav .navtitle { display: inline-flex; border-right: 0; }
:root[data-js] .state-page .secnav .btn.theme-toggle { display: inline-flex; }
@media print { /* what only these pages have; the policy is the tracker page's print section */
  .state-page .state-nav, .state-page .state-actions, .state-page .partner-chips, .who-tool { display: none !important; }
  :root[data-js] .state-page .partner-lines > .partner-line:not(.open) { display: flex; }
  .state-page details::details-content { content-visibility: visible; display: contents; }
  /* Words that only lead to a place on the screen. */
  .state-page :is(.archive-copy, .sep-gap:has(+ .archive-copy), .publication-count, .state-checkline, .who-institute .who-said:has(> a[href^="#"]), a[href$="#definition"], .who-legend > a, a[href*="publications.html"]:not(.print-part, .development-text *), .quote, .source-statement, .reread-tail, .sep-gap:has(+ .reread-tail)), #coverage :is(.who-legend, .who-peer, .who-more, .who-box .who-institute:not(:has(.fn-own-note))), .state-page footer .wordmark, .state-page #foot :is(.sep-gap, .meta-item:has(> a)) { display: none; }
  /* One grid for the sheet: names and dates in the rail, then the text; inside the text, a cell's name or an entry's date, then its words. */
  /* One vertical scale (owner, 30 Dec 2026): a heading to its own content, between entries, before a group, before a section. A list in small type takes the same steps, closer. */
  .state-page, .state-page :is(.print-overview, .print-sources, .print-notes) { --gap-a: calc(1.5mm * var(--dense)); --gap-b: calc(3mm * var(--dense)); --gap-c: calc(6.5mm * var(--dense)); --gap-d: calc(10mm * var(--dense)); }
  .state-page { --closer: 1; --dense: var(--closer); } .state-page :is(.print-overview, .print-notes) { --dense: calc(.5 * var(--closer)); } .state-page .print-sources { --dense: .35; }
  .state-page { --rail: 41mm; --cell: 25mm; --text-width: 100vw; --content-width: 100vw; --text-edge: 100vw; }
  .state-page .topbar, .state-page .topbar .measure { min-height: 0; padding-block: 0; } .state-page .topbar { padding-top: 1mm; } /* the star stands above its line */ .state-page .masthead > .topbar .measure { display: flex; justify-content: space-between; align-items: baseline; } .state-page .print-address { margin: 0; max-width: none; text-align: end; font: 400 7pt/1.4 var(--head); color: var(--muted); } .state-page .print-address::before { content: var(--print-version); display: block; }
  .state-page .print-part { font: var(--type-meta); color: var(--muted); margin-inline-start: 3mm; letter-spacing: 0; } .state-page :is(.print-part, .print-address a) { color: var(--muted); text-decoration: none; }
  .state-page .masthead > .panel { padding-block: 4mm 0; } .state-page .masthead > .panel > .measure { padding-block-end: 0; gap: 0; } .state-page :is(main, footer) > .measure { padding-block: 0; } .state-page .state-name { margin-bottom: var(--gap-a); }
  .state-page .state-section, .state-page .state-nav + .state-section { margin-top: var(--gap-d); padding-top: 0; border-top: 0; } /* sections are parted by space; a line belongs to a table (owner, 30 Dec 2026) */
  .state-page .state-section > h2 { font-size: 14pt; line-height: 1.25; margin-bottom: var(--gap-a); }
  .state-page .state-part > * + * { margin-top: var(--gap-b); } .state-page .state-part > h3 { margin: var(--gap-c) 0 var(--gap-a); } .state-page .state-part > h3:first-child, .state-page .state-part > h3 + * { margin-top: 0; }
  /* Only a name or a date stands in the rail. Text without one starts at the edge; a section with neither has its own short heading there, beside the text (owner, 30 Dec 2026: no empty rail). */
  .state-page #bodies:not(:has(.gl)) > .state-bodies { margin-inline-start: var(--rail); padding-top: 1mm; min-height: 7mm; } .state-page #bodies:not(:has(.gl)) { position: relative; } .state-page #bodies:not(:has(.gl)) > h2 { position: absolute; inset: 0 auto auto 0; margin: 0; }
  .state-page .state-sources > .how { break-inside: avoid; break-after: avoid; }
  /* The citation, the credits and the licences: one small grey paragraph at the very end. The credits stand in the room that the citation keeps for them, so they never open a sheet of their own. */
  .state-page .state-section#cite-section { border: 0; margin-top: var(--gap-c); padding: 0 0 10mm; break-inside: avoid; } .state-page #cite-section > h2, .state-page .build-line { display: none; }
  .state-page #cite-section > .cite { border: 0; padding: 0; margin: 0; } .state-page footer { margin-top: -10mm; padding: 0; border: 0; } .state-page .foot-id { display: block; } .state-page :is(.cite, #foot, #foot p) { font: 400 6.5pt/1.4 var(--body); color: var(--muted); max-width: none; } .state-page #foot > p { display: inline; clip-path: none; margin: 0 .3em 0 0; } .state-page #foot .meta-item { display: inline; } .state-page #foot .meta-item::after { content: ". "; white-space: normal; } .state-page .cite .url { white-space: nowrap; }
  .state-page .state-key, .state-page .state-why > .body-group { margin-top: var(--gap-b); }
  .state-page .card .row, .state-page :is(.state-why, .state-bodies) > .body-group:has(> .gl), .state-page .framework-lines > li, .state-page .authority-roles > li, .state-page #partners > .state-part { display: grid; grid-template-columns: var(--rail) minmax(0, 1fr); gap: 0; }
  .state-page .body-group > .gl { margin: 0; padding-inline-end: 4mm; } .state-page .body-group.closest { break-inside: avoid; } .state-page .body-group > .gl ~ * { grid-column: 2; margin-top: 0; } .state-page .body-group > .gl ~ * ~ * { margin-top: var(--gap-b); }
  .state-page #bodies:has(.gl) .body-group:not(:has(> .gl)) > :is(ul, details) { margin-inline-start: var(--rail); } .state-page .state-bodies > .body-group { margin-top: 0; } .state-page .state-bodies > .body-group + .body-group { margin-top: var(--gap-b); } .state-page .body-group > ul { margin-top: 0; }
  .state-page .framework-lines { gap: var(--gap-b); } .state-page .framework-lines > li > :not(.development-label) { grid-column: 2; display: block; }
  .state-page .authority-roles { gap: var(--gap-b); margin: var(--gap-b) 0 0; } .state-page .authority-roles > li { break-inside: avoid; } .state-page h3 + .body-group > :first-child { break-before: avoid; } .state-page .body-group > p:has(+ :is(ul, ol)) { break-after: avoid; } /* a heading, the note under it and the first entry stay on one sheet */ .state-page .authority-roles > li > .authority-head { margin: 0; padding-inline-end: 4mm; break-inside: avoid; break-after: auto; } .state-page .authority-head .cites { display: block; top: 0; margin: 0; line-height: 1.4; } .state-page .authority-list { gap: 0; } .state-page .body-group > .authority-more + ul { gap: 0; } .state-page .body-group > .authority-more + ul > li { margin: 0; } .state-page .body-group > .authority-more + ul > li + li { margin-top: var(--gap-b); } .state-page .state-part > .body-group > .authority-more { margin: var(--gap-c) 0 var(--gap-a); font: var(--type-meta); color: var(--muted); break-after: avoid; } .state-page .state-part > .body-group > ul:not(.authority-roles) { margin: 0; padding: 0; list-style: none; } .state-page .body-group .det { display: block; } .state-page .body-group li { break-inside: avoid; }
  .state-page .state-part > .body-group > .authority-roles { gap: var(--gap-b); margin: var(--gap-b) 0 0; } .state-page .state-part > .body-group > .authority-roles > li { display: grid; } .state-page .state-part > .body-group .authority-list { gap: 0; } /* under the table of functions the page's own rules for these lists carry more weight */
  .state-page #partners > .state-part { row-gap: var(--gap-c); } .state-page #partners > .state-part > h3 { grid-column: 1; margin: 0; padding-inline-end: 4mm; } .state-page #partners > .state-part > :not(h3) { grid-column: 2; margin: 0; }
  .state-page .partner-lines > .partner-line { gap: 0; } .state-page .partner-lines > .partner-line + .partner-line { margin-top: var(--gap-b); } .state-page .partner-line > .partner-name { break-after: avoid; } .state-page .partner-line > .partner-name:not(:first-child) { margin-top: var(--gap-b); } .state-page .partner-line > p { break-inside: avoid; } .state-page .partner-line > p:not(.partner-name) + p:not(.partner-name) { margin-top: var(--gap-a); }
  .state-page :is(#partners > .state-part, .fund-record-group) > h3 { break-after: auto; } /* beside its text: "avoid" would tie the whole grid row together */
  .state-page #outputs .development-list { grid-template-columns: var(--rail) minmax(0, 1fr); gap: var(--gap-b) 0; }
  .state-page .setup-steps > li { grid-template-columns: var(--sp-5) calc(var(--rail) - var(--sp-5)) minmax(0, 1fr); padding-bottom: var(--gap-b); break-inside: avoid; }
  .state-page .setup-steps > li > .step-body { display: contents; } .state-page .step-body > .development-label { grid-column: 2; margin-inline-end: var(--sp-3); padding-top: .15em; white-space: normal; } .state-page .step-body > :not(.development-label) { grid-column: 3; display: block; }
  /* The table of functions is a list on the sheet: a function's name in the rail, then each column's cell after its name (data-label), so a full cell takes the width that empty ones would hold. */
  .state-page .who-box > .who-table, .state-page .who-box > .who-table > tbody { display: block; } .who-box > .who-table > thead { display: none; }
  /* A function is a table of its own whose head is its name: where it breaks, between two entries, the next sheet repeats the name; the head's last line takes its height back, so the name stands beside the first entry. In the table of functions a row stays whole where a sheet holds it; an institute's function, with its evidence, may break. */
  .state-page .work-row, .who-box > .who-table > tbody > tr:not(.who-lane) { display: table; table-layout: fixed; box-sizing: border-box; width: 100%; height: 13mm; padding: 0; border-top: var(--rule) solid var(--line); break-inside: avoid; } .who-box > .who-table > tbody > tr:has(.who-body:nth-of-type(4)) { break-inside: auto; }
  .state-page .work-row > .work-head, .who-box > .who-table > tbody > tr:not(.who-lane) > th { display: table-header-group; break-inside: avoid; } .state-page .work-row > .work-head > *, .who-box > .who-table > tbody > tr:not(.who-lane) > th > * { display: block; width: calc(var(--rail) - 4mm); } .state-page .work-row > .work-head > :first-child, .who-box > .who-table > tbody > tr:not(.who-lane) > th > :first-child { margin-top: var(--row-top, var(--gap-b)); } .state-page .work-row > .work-head > :last-child, .who-box > .who-table > tbody > tr:not(.who-lane) > th > :last-child { margin-bottom: -100mm; }
  .state-page .work-row { height: 22mm; break-inside: auto; } .state-page .work-row:not(:has(.ev-line ~ .work-more > .ev-line:nth-of-type(5))) { break-inside: avoid; } /* whole up to five entries: the name and dates beside a shorter piece would be cut */ .state-page .work-row > .work-body { margin-inline-start: var(--rail); padding: var(--row-top, var(--gap-b)) 0 var(--gap-b); } .state-page .work-row > .work-body, .who-box > .who-table > tbody > tr > td[data-label] { box-decoration-break: clone; } /* the padding too, so a repeated name and its next entry share a line */
  .who-box > .who-table > tbody > .who-lane { display: block; margin-top: var(--gap-c); padding: 0; border-top: 0; break-after: avoid; } .who-box > .who-table > tbody > .who-lane + tr { --row-top: var(--gap-a); border-top: 0; } .who-box > .who-table > tbody > .who-lane > td { display: none; }
  .who-box > .who-table > tbody > tr > :is(th, td) { display: block; border: 0; padding: 0; width: auto; background: none; }
  .who-box > .who-table > tbody > .who-lane > th { font: var(--type-label); }
  .who-box > .who-table > tbody > tr > td[data-label] { position: relative; margin-inline-start: var(--rail); padding: var(--row-top, var(--gap-b)) 0 0 var(--cell); break-inside: auto; } .who-box > .who-table > tbody > tr > td[data-label]:not(:empty, .who-institute:not(:has(.fn-own-note))) ~ td[data-label] { padding-top: var(--gap-b); } .who-box > .who-table > tbody > tr > td[data-label]:nth-last-child(2) { padding-bottom: var(--gap-b); } /* the last cell, the comparison, stands at a glance on page 1 */
  .who-box > .who-table > tbody > tr > td[data-label]:empty { display: none; }
  .who-box > .who-table td[data-label]::before { content: attr(data-label); position: absolute; inset-inline-start: 0; width: calc(var(--cell) - 2mm); font: var(--type-meta); padding-top: .15em; color: var(--muted); }
  .state-page .who-said { font: var(--type-body); color: var(--ink); } .state-page .who-tag { border: 0; padding: 0; }
  .who-label, .who-box > .who-table > tbody > tr > .who-institute { break-after: avoid; } .who-body { break-inside: avoid; } :is(.who-body, .who-bodies) + :is(.who-body, .who-bodies, .who-cell) { margin-top: var(--gap-b); }
  .setup-table thead :first-child:is(td) { width: var(--rail); } .setup-table tr { break-inside: avoid; } .state-part > p:has(+ .setup-table) { break-inside: avoid; break-after: avoid; } .setup-table tbody > tr:first-child { break-after: avoid; } .setup-table tbody > tr > * { padding-block: var(--gap-a); }
  .state-page .work-head .sep-gap, .state-page .work-head .meta-item::after { display: none; } .state-page .work-head .meta-item { display: block; }
  .state-page .ev-line { display: grid; grid-template-columns: var(--cell) minmax(0, 1fr); gap: 0; break-inside: avoid; } .state-page .ev-line > .ev-val { grid-column: 2; } .state-page .ev-line > .ev-key { padding-top: .15em; }
  .state-page .work-body > :is(.fn-access, .fn-own-note) { margin-inline-start: var(--cell); }
  .state-page .member-names:has(+ .member-details) { display: none; } .state-page .member-list > li { margin: 0; } .state-page .state-key details > :not(summary) { margin-block: var(--gap-a) 0; } /* the members' list names them again, with what they are */
  .state-page .work-row .work-body > * + *, .state-page details.work-more > .ev-line { margin-top: var(--gap-b); }
  /* A fold's name on paper is a label: before its text, or on a line over its list. */
  .state-page details:is(.more, .quote) { margin-block: 0; } .state-page details > summary { font: var(--type-meta); color: var(--muted); min-height: 0; padding: 0; margin: 0; }
  .state-page details.work-more > summary, .state-page .state-key details:is(.partner-how, .member-details) > summary { display: none; } /* its entries follow the first one; the row's name says what the head's are */
  .state-page details:is(.quote, .source-statement, .record-note, .who-checked) > summary { break-after: auto; } /* beside its text: "avoid" would tie the whole row together */
  .state-page details:is(.quote, .source-statement, .record-note) { display: grid; gap: 0; grid-template-columns: 11mm minmax(0, 1fr); margin-top: var(--gap-a); } .state-page details:is(.source-statement, .record-note) { grid-template-columns: var(--cell) minmax(0, 1fr); }
  .state-page details:is(.source-statement, .record-note) > :not(summary) { margin: 0; font: var(--type-meta); color: var(--ink); } .state-page .fund-record-group .toggle-row { display: block; } .state-page .toggle-row:not(:has(> :not(.source-statement))) { display: none; }
  .state-page details.quote .quote-body { margin: 0; font: var(--type-meta); } .state-page .quote-excerpt > .quotation { border: 0; padding: 0; } .state-page .quote-excerpt > .quotation > .quote-text { font: var(--type-meta); } .state-page .quote-source { margin-top: 0; }
  .state-page details.who-checked { margin-top: var(--gap-a); } .state-page details.who-checked > :is(summary, p) { display: inline; font: var(--type-meta); color: var(--muted); } .state-page details.who-checked > summary { margin-inline-end: .5em; font-weight: var(--weight-emphasis); }
  /* Resources: a record's group in the rail. */
  .state-page .fund-record-group { display: grid; grid-template-columns: var(--rail) minmax(0, 1fr); } .state-page .fund-record-group > h3 { grid-column: 1; margin: 0; } .state-page .fund-record-group > :not(h3) { grid-column: 2; } .state-page .fund-detail-body { display: block; } .state-page .fund-detail-body .fund-record-group.fund-record-group > *, .state-page .fund-detail-body .fund-record-group .funding-record > * { margin-block: 0; } .state-page .fund-detail-body .fund-record-group.fund-record-group > :not(h3) ~ * { margin-top: var(--gap-b); }
  .state-page .fund-detail-body .fund-record-group .funding-record > :is(.fund-budget-summary, .toggle-row, details) { margin-top: var(--gap-a); } .state-page .fund-detail-body .fund-record-group .toggle-row > details.more { margin: 0; } .state-page .fund-detail-body > .fund-record-group ~ .fund-record-group { margin-top: var(--gap-c); }
  .state-page .fund-detail-body > .fund-earlier { margin-top: var(--gap-c); } .state-page .fund-detail-body .fund-earlier > summary { margin: 0 0 var(--gap-a); } .state-page .fund-detail-body > .staffing-note { margin: var(--gap-c) 0 0; } .state-page .funding-record { break-inside: avoid; }
  /* Sources: small, in two columns, every number hanging. Nothing inside an entry is positioned: Chromium does not balance the columns on the list's last page around a positioned part. */
  .state-page .state-sources { font-size: 7.5pt; line-height: 1.25; }
  .state-page .state-sources > h3 { margin: var(--gap-b) 0 var(--gap-a); } .state-page .state-sources > .how { margin-bottom: var(--gap-b); font: var(--type-meta); }
  .state-page .state-sources :is(.original, .reread), .state-page .state-sources > details { display: none; } /* what only the web page needs: original titles, reading dates, sources that no statement cites */
  .state-page .state-sources ol { display: block; columns: 2; column-gap: 7mm; list-style: none; margin: 0; padding: 0; }
  .state-page .state-sources li { padding-inline-start: 6.5mm; margin: 0 0 .9mm; max-width: none; break-inside: avoid; } .state-page .state-sources :is(li, li *), .state-page .state-sources li *::before, .state-page .state-sources li *::after { position: static; } .state-page .state-sources li::before { content: counter(list-item) "."; display: inline-block; width: 5mm; margin-inline: -6.5mm 1.5mm; text-align: end; }
  /* Made for the sheet by printedState: the functions at a glance, the line that ends the first part, and the sources by statement. */
  .state-page .print-overview table { width: 100%; border-collapse: collapse; font-size: 8.5pt; line-height: 1.3; }
  .state-page .print-overview :is(th, td) { text-align: start; vertical-align: baseline; font-weight: 400; padding: var(--gap-a) 3mm var(--gap-a) 0; border-bottom: var(--rule) solid var(--line); } .state-page .print-overview th:first-child { width: var(--rail); }
  .state-page .print-overview thead th { font: var(--type-meta); color: var(--muted); border-color: var(--ink); padding-top: 0; vertical-align: bottom; } .state-page .print-overview .who-lane th { font-weight: 600; padding-top: var(--gap-c); border-bottom: 0; }
  .state-page .print-overview thead .who-institute { width: 21mm; } .state-page .print-overview thead .who-eu { width: 44mm; } .state-page .print-overview thead .who-institute ~ .who-eu { width: 41mm; } .state-page .print-overview:has(.who-eu) { --dense: calc(.4 * var(--closer)); } /* with the EU's bodies too, page 1 still holds it */ .state-page .print-overview thead .who-peer { width: 16mm; } .state-page .print-overview :is(.who-institute, td) { background: none; } .state-page .print-overview tr { break-inside: avoid; }
  .state-page .print-body { margin-inline-end: 1.8mm; } .state-page .print-body + .who-word { white-space: nowrap; } .state-page .print-overview .fn-mark { margin-inline-end: 1mm; } .state-page .print-overview .who-word { font-weight: 400; color: var(--muted); } .state-page .print-overview .who-peer { color: var(--muted); }
  .state-page .print-overview th[scope="row"] { font: inherit; white-space: nowrap; } .state-page .print-overview :is(tbody, .print-notes) { break-inside: avoid; } /* where the key facts are long, whole groups go to the next page */ .state-page .state-part > p { max-width: none; } .state-page .print-notes p { margin: var(--gap-b) 0 0; font-size: 7.5pt; line-height: 1.35; max-width: none; }
  .state-page .state-kind { font: 400 11pt/1.3 var(--head); color: inherit; margin-bottom: var(--gap-a); }
  .state-page .state-status .qualifiers > :not(:has(.conf)), .state-page .state-head:has(.state-key) > .status-note, .state-page #why > h2 { display: none; } .state-page .state-status :is(.value-line, .qualifiers) { display: inline; } .state-page .state-status .qualifiers { color: var(--muted); margin-inline-start: 3mm; } .state-page .state-section#why { margin-top: var(--gap-b); } /* the title block is three lines: the document, the state, its status; the timeline carries what qualifies the status (owner, 30 Dec 2026) */
  .state-page .who-pending a[href="#ai-act-authorities"]::after { content: ", named under AI Act authorities"; }
  .state-page .who-sub { margin: 0 0 var(--gap-b); } .state-page #coverage :is(.who-glance, .glance-key, .who-glance ~ h3:has(~ .who-box)) { display: none; } .state-page #coverage :is(.who-sub, .who-opening) { break-after: avoid; } .state-page #coverage .who-opening { break-inside: avoid; } .state-page #coverage .who-opening + .who-opening { break-after: auto; } /* one opening paragraph goes with the first function, not alone at the foot of a page; two may stand there */
  :root[data-print="statements"] :is(#cite-section, footer) { display: none; } .state-page .print-end { margin-top: var(--gap-d); break-before: avoid; break-inside: avoid; } .state-page .print-end p { font: 400 6.5pt/1.35 var(--body); color: var(--muted); margin: 0 0 var(--gap-b); padding: 0; border: 0; } /* they end the list instead */
  .state-page .state-part > .fund-detail-body + .fund-detail-body { margin-top: var(--gap-c); } .state-page .fund-earlier > summary { font-weight: 600; color: var(--ink); }
  .state-page:has(#who-table) #sources { break-before: page; margin-top: 0; }
  :root[data-print="statements"] :is(.cites, .state-sources > :not(.print-sources)) { display: none; }
  .state-page .print-sources { columns: 2; column-gap: 6mm; font-size: 7.2pt; line-height: 1.27; }
  .state-page .print-sources *, .state-page .print-sources *::before, .state-page .print-sources *::after { position: static; } .state-page .print-sources .source-mark::before { position: relative; } .state-page .print-sources :is(h3, h4, p) { margin: 0; max-width: none; } .state-page .print-sources h3 { font: 600 10pt/1.25 var(--head); margin: var(--gap-d) 0 var(--gap-a); } .state-page .print-sources h3:first-child { margin-top: 0; } .state-page .print-sources h4 { font: 600 7.5pt/1.3 var(--head); margin: var(--gap-c) 0 var(--gap-a); } .state-page .print-sources h3 + h4 { margin-top: 0; }
  .state-page .print-sources p { margin-bottom: var(--gap-b); color: var(--muted); break-inside: avoid; } .state-page .print-sources p > b { font-weight: 600; color: var(--ink); } .state-page .print-source:not(:last-child)::after { content: ";"; }
  /* Three levels: the answer, the findings, and what supports them. A link is plain text on the sheet and still leads on in the PDF; */
  .state-page .state-name { font-size: 30pt; } .state-page .state-status { font-size: 13pt; } .state-page .state-checkline { margin-top: 1mm; }
  .state-page .found-note { margin-top: var(--gap-b); max-width: none; } .state-page .state-head > :is(.state-opening, .status-note) { margin-top: var(--gap-b); max-width: none; color: var(--ink); } .state-page .state-opening + .state-key { margin-top: var(--gap-c); } .state-page :is(.state-why > :is(.why-none, .why-fallback), .state-opening, .state-head > .status-note) { font-size: 11pt; line-height: 1.4; }
  .state-page a { text-decoration: none; }
  .state-page .who-table a.ext, .state-page .partner-name { font-weight: var(--weight-emphasis); }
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
    return {
        "pages": [["Publications", PUBLICATIONS_PATH, "reports topics institutes papers"], ["Full method", "method.html", "rules definition"],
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
    description = f"{record['name']}: {rendered['status'] if institute else rendered['sentence']}"  # without an institute the status says what is not there, or only explored
    if institute:
        description += f", {institute_names(published)[institute['id']]['display']}"  # the name the page heads with, without the record's status suffix
    description += f". Record from the {site_name}, version {dataset['version']}, data as of {as_of}."
    description = html.escape(description, quote=True)
    api = DEPTH + f"{api_root(published)}/jurisdictions/{record_id}.json"
    name = html.escape(record["name"])
    doi = "https://doi.org/" + dataset["doi"] if dataset.get("doi") else ""
    page_url = PUBLIC_URL + path
    pdf = f'<a href="{posixpath.basename(state_pdf(record_id))}" download="{record_id}.pdf">Download as PDF</a>'
    cite = (
        f'<p class="cite running-text" id="cite">{html.escape(dataset["publisher"])} ({dataset["as_of"][:4]}). {name}. In: {html.escape(site_name)}, '
        f'version {html.escape(dataset["version"])}, data as of {html.escape(as_of)}. <a class="url" href="{html.escape(page_url, quote=True)}">{html.escape(page_url)}</a>'
        + (f'. <a class="url" href="{html.escape(doi, quote=True)}">{outside_text(doi)}</a>' if doi else "") + '</p>'
        # The citation names the version only; a development build also names its build, on its own line.
        + (f'<p class="small running-text build-line">{html.escape(version_line(dataset))}</p>' if build_stamp(dataset["version"]) else "")
        + '<p class="state-actions">' + pdf
        # data-command: the palette's row for the link (PALETTE_COMMANDS in site/index.html)
        + f'<a href="{html.escape(api, quote=True)}" download="{record_id}.json" data-command="record-json">Download this record (JSON)</a>'
        f'<a href="{html.escape(rendered["correctionHref"], quote=True)}" data-command="correction">{outside_text("Suggest a correction")}</a>'
        f'<a href="{DEPTH}index.html" data-command="back">{MAIN_PAGE}</a><a href="{DEPTH}index.html#functions">{COMPARE}</a>'
        f'<a href="{DEPTH}{STATES_TABLE}">{ALL_STATES}</a>'  # the list of every state is one step away from each page (hub, 17 Dec 2026)
        f'<a href="{DEPTH}method.html" data-command="method">Full method</a></p>'
    )
    # A link from one part of the record to another (the check line to "How we checked") stays on the page.
    page_ids = frozenset(tag["id"] for part in [rendered["head"], *(section["html"] for section in rendered["sections"])]
                         for tag in BeautifulSoup(part, "html.parser").find_all(id=True))
    # The PDF stands in the head too (30 Dec 2026): it ends the line with the date of the data.
    head, dated = re.subn(r'(<p class="small state-checkline">.*?)(?=</p>)', lambda line: f"{line[1]} \u00b7 {pdf}", fix_depth(rendered["head"], page_ids), count=1, flags=re.S)
    if not dated:
        raise ValueError(f"{record_id}: the page's head has no line with the date of the data")
    sections = [dict(section, html=fix_depth(section["html"], page_ids)) for section in rendered["sections"]] + [{"id": "cite-section", "nav": "Cite", "title": "Cite", "html": cite}]
    share = share_tags(title, path, image_alt_text(published, page_heading(site_source) or METHOD_TITLE))
    return page_frame(
        site_source, title=title, description=description, share=share, path=path, style_url=style_url,
        links=f'<link rel="alternate" type="application/json" href="{html.escape(api, quote=True)}" title="This record (JSON)">',
        print_name=f"{DOCUMENT}: {record['name']} \u00b7 {dataset['publisher']} \u00b7 {as_of}", print_version=f"{site_name}, v{version_line(dataset).removesuffix('.')[1:]}",
        heading=f'{name}<span class="vh">: {html.escape(rendered["status"])}</span>{rendered["stop"]}', head=head,
        main=section_row(record["name"], sections) + "".join(section_html(section) for section in sections),
        topbar=topbar, footer=footer, script_url=script_url, palette_url=palette_url)


def page_frame(site_source: str, *, title: str, description: str, share: str, path: str, style_url: str, links: str, heading: str, head: str,
               main: str, topbar: str, footer: str, script_url: str, palette_url: str, print_name: str, print_version: str) -> str:
    """The frame every page in the state folder has: the main page's head, bar and footer around a name and its parts.
    description, links, heading, head and main arrive as HTML. print_name: the line at the foot of every printed sheet;
    print_version: the line beside the wordmark on the first (the print section in site/index.html)."""
    printed = "; ".join(f"--print-{key}: '" + re.sub(r"(['\\])", r"\\\1", text) + "'" for key, text in (("name", print_name), ("version", print_version)))
    theme = re.search(r'<script id="theme-boot">.*?</script>', site_source, re.S)
    fonts = re.findall(r'<link rel="preload"[^>]+as="font"[^>]*>', site_source)
    return (
        f'<!doctype html><html lang="en" style="{html.escape(printed, quote=True)}"><head><meta charset="utf-8">'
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
        f'<p class="state-kind">{DOCUMENT}</p><h1 id="state-name" class="state-name" tabindex="-1">{heading}</h1>'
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


def state_index_forward() -> str:
    """The former list of the state pages, shared before 1.7.0: its address leads on to the tracker page's table of every state."""
    target = html.escape(DEPTH + STATES_TABLE, quote=True)
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{ALL_STATES}</title><meta name="robots" content="noindex"><meta http-equiv="refresh" content="0; url={target}">'
            f'<link rel="canonical" href="{html.escape(PUBLIC_URL, quote=True)}"></head><body><p><a href="{target}">{ALL_STATES}</a></p></body></html>\n')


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
    if sizes:
        (dist / INDEX).write_text(state_index_forward(), encoding="utf-8")
    return {"pages": len(sizes), "bytes": sizes, "style_bytes": len(style), "script_bytes": len(script)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help="print sampled page paths, comma-separated")
    args = parser.parse_args()
    if args.sample:
        print(",".join(state_page(record_id) for record_id in STATE_SAMPLE))
