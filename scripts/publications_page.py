"""The Publications page (publications.html): every work credited to a tracked institute once, newest first.

A static page in Full method's frame (method_copy.static_page), written from display.publication_works, the list its Atom feed
also gives. The whole list is in the file, so the browser's own search finds every work; the script adds the filters, whose
state the address keeps (#topic=cyber,safeguards&institute=gb-aisi), so the tracker's institute pages link to their own part.
"""

import html
from collections import Counter

if __package__:
    from .agent_files import PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, image_alt_text, share_tags
    from .display import publication_works
    from .method_copy import METHOD_TITLE, page_heading, static_page
    from .state_pages import collation_key, outside_text, version_line
    from .summaries import LANGUAGE_NAMES, MONTHS
else:
    from agent_files import PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, image_alt_text, share_tags
    from display import publication_works
    from method_copy import METHOD_TITLE, page_heading, static_page
    from state_pages import collation_key, outside_text, version_line
    from summaries import LANGUAGE_NAMES, MONTHS

SITE_NAME = METHOD_TITLE.split(" | ", 1)[1]
TITLE = f"Publications | {SITE_NAME}"
DESCRIPTION = "Publications by AI security institutes, newest first."
# A state as its filter button names it; the hint has the institute's full name.
PLACES = {"GB": "UK", "US": "US", "KR": "Korea", "EU": "EU"}
# outputs[].type in readers' words.
KINDS = {"evaluation": "Evaluation", "joint_testing": "Joint testing", "report": "Report", "guidance": "Guidance",
         "tool": "Tool", "dataset": "Dataset", "digest": "Digest", "other": "Other"}

STYLE = """<style>
/* This block is the Publications page's only own style. */
.publications-page main .measure { gap: var(--sp-6); }
.publications-page :is(.panel, main, footer) > .measure > * { max-width: var(--text-width); }
.publications-page .panel .measure { gap: var(--sp-4); }
.publications-page .panel p { margin: 0; }
.publications-page .list-links { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--sp-4); }
.publications-page main > .measure > .publication-filters { display: grid; gap: var(--sp-3); max-width: none; }
.publications-page .filter-row { display: flex; flex-wrap: wrap; gap: var(--sp-2); }
.publications-page .filter-row button { flex: none; font: var(--type-meta); align-items: center; scroll-margin-top: 100vh; } /* the address names a button: its page still opens at the top */
.publications-page .filter-row button:disabled { color: var(--muted); background: none; cursor: default; }
.publications-page .publication-row:target { background: var(--highlight-fill); box-shadow: 0 0 0 var(--sp-2) var(--highlight-fill); }
.publications-page .publication-row:focus { outline: none; }
.publications-page .filter-row .n { color: var(--muted); }
.publications-page #publications-clear { text-decoration: underline; text-decoration-color: var(--link-line); text-underline-offset: var(--underline-offset); margin-inline-start: var(--sp-2); }
@media (width <= 700px) { /* one line each, scrolled sideways to the page's edge, so the list starts on the first screen */
  .publications-page .filter-row { flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin-inline: calc(-1 * var(--sp-5)); padding-inline: var(--sp-5); }
}
.publications-page main section { gap: var(--sp-4); padding-top: var(--sp-5); }
.publications-page h2 { font: var(--type-label); }
.publications-page .publication-row { display: grid; grid-template-columns: 3.5rem minmax(0, 1fr); column-gap: var(--gap-date); align-items: first baseline; } /* the widest date, "30 Nov", and its gap */
.publications-page .publication-row > :not(.development-label) { grid-column: 2; margin: 0; }
.publications-page .publication-row > .publication-title { grid-row: 1; }
</style>"""

SCRIPT = """<script>(function () {
  function $(id) { return document.getElementById(id); }
  var filters = ["topic", "institute"], count = $("publication-count"), clear = $("publications-clear");
  var buttons = [].slice.call(document.querySelectorAll(".filter-row button")), rows = [].slice.call(document.querySelectorAll("main .publication-row"));
  function chosen(key) { return buttons.filter(function (b) { return b.dataset.filter === key && b.getAttribute("aria-pressed") === "true"; }).map(function (b) { return b.value; }); }
  function draw() { // one of the chosen values in each row of buttons that has any
    var asked = filters.map(function (key) { return [key, chosen(key)]; }).filter(function (f) { return f[1].length; }), shown = 0;
    function fits(row, asked) { return asked.every(function (f) { var own = row.dataset[f[0]].split(" "); return f[1].some(function (value) { return own.indexOf(value) > -1; }); }); }
    rows.forEach(function (row) { row.hidden = !fits(row, asked); if (!row.hidden) shown++; });
    filters.forEach(function (key) { // a button's number: its works among those the other row leaves; none left, it is off but keeps its place
      var others = asked.filter(function (f) { return f[0] !== key; }), left = rows.filter(function (row) { return fits(row, others); });
      buttons.filter(function (b) { return b.dataset.filter === key; }).forEach(function (b) {
        var n = left.filter(function (row) { return row.dataset[key].split(" ").indexOf(b.value) > -1; }).length;
        b.querySelector(".n").textContent = n; b.disabled = !n && b.getAttribute("aria-pressed") !== "true";
      });
    });
    document.querySelectorAll("main section").forEach(function (month) { month.hidden = !month.querySelector(".publication-row:not([hidden])"); });
    count.textContent = asked.length ? shown + " of " + count.dataset.all : count.dataset.all;
    clear.hidden = !asked.length;
  }
  function read() { // the address names the filters; a value without a button is passed over
    var asked = new URLSearchParams(location.hash.slice(1));
    buttons.forEach(function (b) { b.setAttribute("aria-pressed", String((asked.get(b.dataset.filter) || "").split(",").indexOf(b.value) > -1)); });
    draw();
    document.querySelectorAll(".filter-row").forEach(function (line) { // a phone's row shows the first that is on
      var on = line.querySelector('[aria-pressed="true"]'); line.scrollLeft = on ? on.offsetLeft - line.firstElementChild.offsetLeft : 0;
    });
  }
  function changed() {
    var hash = filters.map(function (key) { return [key, chosen(key).join(",")]; }).filter(function (f) { return f[1]; }).map(function (f) { return f.join("="); }).join("&");
    try { history.replaceState(null, "", hash ? "#" + hash : location.pathname + location.search); } catch (e) { /* Safari limits how often */ }
    draw();
  }
  buttons.forEach(function (b) { b.addEventListener("click", function () { b.setAttribute("aria-pressed", String(b.getAttribute("aria-pressed") !== "true")); changed(); }); });
  clear.addEventListener("click", function () { buttons.forEach(function (b) { b.setAttribute("aria-pressed", "false"); }); changed(); buttons[0].focus(); });
  function arrive() { read(); var to = document.getElementById(location.hash.slice(1)); if (to && to.matches(".publication-row")) { to.scrollIntoView(); to.focus({ preventScroll: true }); } } // from the palette: a filter may have hidden the entry
  window.addEventListener("hashchange", arrive); arrive();
})();</script>"""


def e(text: str) -> str:
    return html.escape(text, quote=True)


def month_name(month: str) -> str:
    """ "2026-12" as "December 2026"; a date known only to its year stands under the year."""
    return f"{MONTHS[int(month[5:7]) - 1]} {month[:4]}" if len(month) > 4 else month


def day_name(date: str) -> str:
    """The date under its month's heading: "11 Dec", or "Dec" or "2026" where the source gives no more."""
    if len(date) == 4:
        return date
    month = MONTHS[int(date[5:7]) - 1][:3]
    return f"{int(date[8:])} {month}" if len(date) == 10 else month


def entry(work: dict, topics: dict) -> str:
    english, original = work["title_en"], work["title"]
    language = (work["language"] or "en").split("-")[0]
    lang = f' lang="{e(work["title_language"])}"' if (work["title_language"] or "en").split("-")[0] != "en" else ""
    link = f'<a class="standalone source-title ext" data-title href="{e(work["url"])}"{"" if english else lang}>{outside_text(english or original)}</a>'
    facts = [work["name"], KINDS[work["type"]], *([f"in {LANGUAGE_NAMES[language]}"] if language != "en" else []), *([", ".join(topics[topic]["label"] for topic in work["topics"])] if work["topics"] else [])]
    first = '<span class="date-basis">First published </span>' if work.get("first_published") else ""  # the linked document is a later version
    return (f'<li class="publication-row" id="p-{e(work["lineage"])}" tabindex="-1" data-lineage="{e(work["lineage"])}" data-institute="{e(" ".join(i["id"] for i in work["institutes"]))}" data-topic="{" ".join(work["topics"])}">'
            f'<span class="development-label">{first}<time class="development-date" datetime="{e(work["date"])}">{day_name(work["date"])}</time></span>'
            f'<p class="development-text publication-title">{link}</p>'
            + (f'<p class="small" data-title{lang}>{e(original)}</p>' if english and english != original else "")
            + f'<p class="small publication-facts">{e(" · ".join(facts))}</p></li>')


def filter_row(name: str, label: str, options: list[tuple[str, str, str, int]]) -> str:
    """One row of buttons, each (value, text, hint, number of works). A button's id is its filter's address, so a link to it
    names something this page has."""
    return (f'<div class="filter-row" role="group" aria-label="{label}">'
            + "".join(f'<button type="button" class="btn" id="{name}={e(value)}" data-filter="{name}" value="{e(value)}" aria-pressed="false" title="{e(hint)}">{e(text)} <span class="n">{n}</span></button>'
                      for value, text, hint, n in options) + "</div>")


def publications_page(published: dict, site_source: str) -> str:
    dataset = published["dataset"]
    works = publication_works(published)
    months: dict[str, list[dict]] = {}
    for work in works:
        months.setdefault(work["date"][:7], []).append(work)
    topics = dataset["vocabularies"]["topic"]
    by_topic = Counter(topic for work in works for topic in work["topics"])
    by_institute = Counter(i["id"] for work in works for i in work["institutes"])
    institutes = [i for i in published["institutes"] if by_institute[i["id"]]]
    states = {j["id"]: j["name"] for j in published["jurisdictions"]}
    homes = Counter(i["jurisdiction_id"] for i in institutes)

    def place(institute: dict) -> str:  # by state, as a reader looks for it; two institutes of one state by their own names
        home = institute["jurisdiction_id"]
        return PLACES.get(home, states[home]) if homes[home] == 1 else institute.get("short_name") or institute["name"]

    total = f"{len(works)} publication" + ("" if len(works) == 1 else "s")
    controls = (
        '<div class="publication-filters tbar">'
        + filter_row("topic", "Topics", [(topic, row["label"], row["definition"], by_topic[topic]) for topic, row in topics.items() if by_topic[topic]])
        + filter_row("institute", "Institutes", sorted(((i["id"], place(i), i["name"], by_institute[i["id"]]) for i in institutes), key=lambda o: (-o[3], collation_key(o[1]), o[0])))
        + "</div>"
        f'<p class="small"><span id="publication-count" role="status" data-all="{total}">{total}</span>'
        '<button type="button" class="linkbtn" id="publications-clear" hidden>Clear</button></p>'
    )
    sections = "".join(
        f'<section aria-labelledby="month-{month}"><h2 id="month-{month}">{month_name(month)}</h2>'
        f'<ol class="development-list quiet-links">{"".join(entry(work, topics) for work in group)}</ol></section>' for month, group in months.items())
    head = (
        '<p class="running-text">By AI security institutes, newest first.</p>'
        '<div class="list-links">'
        f'<a class="feed-link ico i-feed" href="{PUBLICATIONS_FEED_PATH}" title="Atom feed of publications only">Subscribe (RSS)</a>'
        '<a class="section-dl dl-text" href="data/outputs.csv" download="outputs.csv"><span class="vh">Download publications (CSV)</span><span class="dl-format" aria-hidden="true">CSV</span></a></div>'
    )
    return static_page(
        dataset, site_source, title=TITLE, heading="Publications", description=DESCRIPTION, back="index.html#publications", body_class="publications-page",
        share=share_tags(TITLE, PUBLICATIONS_PATH, image_alt_text(published, page_heading(site_source) or METHOD_TITLE)),
        links=f'<link rel="alternate" type="application/atom+xml" href="{PUBLICATIONS_FEED_PATH}" title="Publications (Atom feed)">',
        style=STYLE, foot=version_line(dataset), head=head, main=controls + sections, script=SCRIPT)
