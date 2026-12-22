"""The Publications page (publications.html): every work credited to a tracked institute once, newest first.

A static page in Full method's frame (method_copy.static_page), written from display.publication_works, the list its Atom feed
also gives. The whole list is in the file; the script adds the filters, whose state the address keeps
(#institute=gb-aisi&kind=evaluation&q=cyber), so the tracker's institute pages link to their own part of the list.
"""

import html

if __package__:
    from .agent_files import PUBLIC_URL, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, image_alt_text, share_tags
    from .display import publication_works
    from .method_copy import METHOD_TITLE, page_heading, static_page
    from .state_pages import collation_key, outside_text, version_line
    from .summaries import LANGUAGE_NAMES, MONTHS
else:
    from agent_files import PUBLIC_URL, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, image_alt_text, share_tags
    from display import publication_works
    from method_copy import METHOD_TITLE, page_heading, static_page
    from state_pages import collation_key, outside_text, version_line
    from summaries import LANGUAGE_NAMES, MONTHS

SITE_NAME = METHOD_TITLE.split(" | ", 1)[1]
TITLE = f"Publications | {SITE_NAME}"
DESCRIPTION = "Reports, evaluations, guidance and tools from the AI security institutes and the EU AI Office, newest first, with a feed."
# outputs[].type in readers' words, in the order the filter lists them.
KINDS = {"evaluation": "Evaluation", "joint_testing": "Joint testing", "report": "Report", "guidance": "Guidance",
         "tool": "Tool", "dataset": "Dataset", "digest": "Digest", "other": "Other"}

STYLE = """<style>
/* This block is the Publications page's only own style. */
.publications-page main .measure { gap: var(--sp-6); }
.publications-page :is(.panel, main, footer) > .measure > * { max-width: var(--text-width); }
.publications-page .panel .measure { gap: var(--sp-4); }
.publications-page .panel p { margin: 0; }
.publications-page .list-links { display: flex; flex-wrap: wrap; align-items: center; gap: 0 var(--sp-4); }
.publications-page #publications-show-all { text-decoration: underline; text-decoration-color: var(--link-line); text-underline-offset: var(--underline-offset); margin-inline-start: var(--sp-2); }
.publications-page main section { gap: var(--sp-4); padding-top: var(--sp-5); }
.publications-page h2 { font: var(--type-label); }
.publications-page .publication-row { display: grid; grid-template-columns: 3.5rem minmax(0, 1fr); column-gap: var(--gap-date); align-items: first baseline; } /* the widest date, "30 Nov", and its gap */
.publications-page .publication-row > :not(.development-label) { grid-column: 2; margin: 0; }
.publications-page .publication-row > .publication-title { grid-row: 1; }
</style>"""

SCRIPT = """<span id="opens-new-tab" hidden>opens in a new tab</span><script>(function () {
  function $(id) { return document.getElementById(id); }
  function fold(t) { return t.normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").toLowerCase(); }
  var fields = { institute: $("publication-institute"), kind: $("publication-kind"), q: $("publication-search") }, count = $("publication-count"), all = $("publications-show-all");
  var rows = [].map.call(document.querySelectorAll("main .publication-row"), function (row) {
    return { row: row, institute: row.dataset.institutes.split(" "), kind: [row.dataset.kind], text: fold([].map.call(row.querySelectorAll("[data-title]"), function (t) { return t.textContent; }).join(" ")) };
  });
  function draw() {
    var words = fold(fields.q.value).split(/\\s+/).filter(Boolean), shown = 0;
    rows.forEach(function (r) {
      var on = ["institute", "kind"].every(function (key) { return !fields[key].value || r[key].indexOf(fields[key].value) > -1; }) && words.every(function (w) { return r.text.indexOf(w) > -1; });
      r.row.hidden = !on; if (on) shown++;
    });
    document.querySelectorAll("main section").forEach(function (month) { month.hidden = !month.querySelector(".publication-row:not([hidden])"); });
    ["institute", "kind"].forEach(function (key) { fields[key].parentNode.classList.toggle("is-filtered", !!fields[key].value); });
    count.textContent = shown === rows.length ? count.dataset.all : shown + " of " + count.dataset.all;
    all.hidden = !Object.keys(fields).some(function (key) { return fields[key].value; });
  }
  function read() { // the address names the filters; a value the list does not have leaves its filter open
    var asked = new URLSearchParams(location.hash.slice(1));
    Object.keys(fields).forEach(function (key) {
      var field = fields[key], value = asked.get(key) || "";
      field.value = field.options && ![].some.call(field.options, function (o) { return o.value === value; }) ? "" : value;
    });
    draw();
  }
  function changed() {
    var set = new URLSearchParams(); Object.keys(fields).forEach(function (key) { if (fields[key].value) set.set(key, fields[key].value); });
    var hash = set.toString();
    try { history.replaceState(null, "", hash ? "#" + hash : location.pathname + location.search); } catch (e) { /* Safari limits how often */ }
    draw();
  }
  Object.keys(fields).forEach(function (key) { fields[key].addEventListener("input", changed); });
  all.addEventListener("click", function () { Object.keys(fields).forEach(function (key) { fields[key].value = ""; }); changed(); fields.q.focus(); });
  window.addEventListener("hashchange", read); read();
  document.querySelectorAll("main a[href^=http]").forEach(function (a) { a.target = "_blank"; a.rel = "noopener"; a.setAttribute("aria-describedby", "opens-new-tab"); }); // as externalLinks on the tracker's page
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


def entry(work: dict) -> str:
    english, original = work["title_en"], work["title"]
    language = (work["language"] or "en").split("-")[0]
    lang = f' lang="{e(work["title_language"])}"' if (work["title_language"] or "en").split("-")[0] != "en" else ""
    link = f'<a class="standalone source-title ext" data-title href="{e(work["url"])}"{"" if english else lang}>{outside_text(english or original)}</a>'
    facts = [work["name"], KINDS[work["type"]], *([f"in {LANGUAGE_NAMES[language]}"] if language != "en" else [])]
    return (f'<li class="publication-row" data-lineage="{e(work["lineage"])}" data-institutes="{e(" ".join(i["id"] for i in work["institutes"]))}" data-kind="{e(work["type"])}">'
            f'<span class="development-label"><time class="development-date" datetime="{e(work["date"])}">{day_name(work["date"])}</time></span>'
            f'<p class="development-text publication-title">{link}</p>'
            + (f'<p class="small" data-title{lang}>{e(original)}</p>' if english and english != original else "")
            + f'<p class="small publication-facts">{e(" · ".join(facts))}</p></li>')


def select(name: str, label: str, everything: str, options: list[tuple[str, str]]) -> str:
    # An option's id is its filter's address, so a link to it names something this page has.
    rows = "".join(f'<option value="{e(value)}" id="{name}={e(value)}">{e(text)}</option>' for value, text in options)
    return (f'<span class="selectwrap status-control"><select class="field" id="publication-{name}" aria-label="{label}" autocomplete="off">'
            f'<option value="">{everything}</option>{rows}</select></span>')


def publications_page(published: dict, site_source: str) -> str:
    dataset = published["dataset"]
    works = publication_works(published)
    months: dict[str, list[dict]] = {}
    for work in works:
        months.setdefault(work["date"][:7], []).append(work)
    institutes = {i["id"]: i["name"] for work in works for i in work["institutes"]}
    kinds = {work["type"] for work in works}
    total = f"{len(works)} publication" + ("" if len(works) == 1 else "s")
    controls = (
        '<div class="tbar"><span class="search ico i-search"><input class="field" id="publication-search" type="search" placeholder="Search titles" aria-label="Search titles" autocomplete="off"></span>'
        '<div class="toolbar-actions">'
        + select("institute", "Institute", "All institutes", sorted(institutes.items(), key=lambda item: (collation_key(item[1]), item[0])))
        + select("kind", "Kind", "All kinds", [(kind, label) for kind, label in KINDS.items() if kind in kinds])
        + "</div></div>"
        f'<p class="small"><span id="publication-count" role="status" data-all="{total}">{total}</span>'
        '<button type="button" class="linkbtn" id="publications-show-all" hidden>Show all</button></p>'
    )
    sections = "".join(
        f'<section aria-labelledby="month-{month}"><h2 id="month-{month}">{month_name(month)}</h2>'
        f'<ol class="development-list quiet-links">{"".join(entry(work) for work in group)}</ol></section>' for month, group in months.items())
    head = (
        '<p class="running-text">Reports, evaluations, guidance and tools that this tracker credits to the AI security institutes and the EU AI Office, newest first. Joint work is listed once. A new edition keeps the date of the first.</p>'
        f'<div class="list-links"><span class="small">{e(version_line(dataset))}</span>'
        f'<a class="feed-link ico i-feed" href="{PUBLICATIONS_FEED_PATH}">Feed</a>'
        '<a class="section-dl dl-text" href="data/outputs.csv" download="outputs.csv"><span class="vh">Download publications (CSV)</span><span class="dl-format" aria-hidden="true">CSV</span></a></div>'
    )
    return static_page(
        dataset, site_source, title=TITLE, heading="Publications", description=DESCRIPTION, back="index.html#publications", body_class="publications-page",
        share=share_tags(TITLE, PUBLICATIONS_PATH, image_alt_text(published, page_heading(site_source) or METHOD_TITLE)),
        links=f'<link rel="canonical" href="{e(PUBLIC_URL + PUBLICATIONS_PATH)}">'
              f'<link rel="alternate" type="application/atom+xml" href="{PUBLICATIONS_FEED_PATH}" title="Publications (Atom feed)">',
        style=STYLE, head=head, main=controls + sections, script=SCRIPT)
