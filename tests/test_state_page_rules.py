"""State page rules: the table of who does what and the institute's functions follow the record, evidence stays findable, no text repeats."""

import json

import pytest
from bs4 import BeautifulSoup

from scripts.check_page import agreement_date_faults, designation_note_faults, evidence_fold_faults, framework_order_faults, function_note_faults, opening_faults, shared_credit_faults, state_authority_faults

def finding_page(finding, entry, section="steps"):
    shape = {"steps": '<ol class="setup-steps"><li><div class="step-body"><p class="running-text">{}</p></div></li></ol>',
             "news": '<ol><li><p class="development-text">{}</p></li></ol>', "outputs": '<ol><li><p class="publication-title">{}</p></li></ol>'}[section]
    return BeautifulSoup(f'<div class="state-key"><div class="row" data-row="Finding"><div class="v">{finding}</div></div></div>'
                         f'<main><section id="{section}">' + shape.format(entry + '<span class="cites"><a class="cn">1</a></span>') + "</section></main>", "html.parser")


@pytest.mark.parametrize("section", ["steps", "news", "outputs"])
def test_the_finding_never_repeats_a_section_entry(section):
    from scripts.check_page import finding_section_repeats
    step = "Justice minister and economy state secretary confirm an exploration."
    assert finding_section_repeats(finding_page(step, step, section))
    assert finding_section_repeats(finding_page("Earlier work. " + step + " More.", step, section))
    assert finding_section_repeats(finding_page("Ministers name a body for the work. It has a budget for two years.", step, section)) == []


def test_abbreviations_neither_hide_nor_make_a_repeat():
    from scripts.check_page import finding_section_repeats
    assert finding_section_repeats(finding_page("The U.K. funds AI research.", "The U.K. funds AI research."))
    assert finding_section_repeats(finding_page("The U.K. funds a new institute.", "The U.S. funds a new institute.")) == []
    assert finding_section_repeats(finding_page("The U.K. funds AI research through universities.", "The U.K. funds AI research.")) == []
    assert finding_section_repeats(finding_page("In the U.K. a new institute is planned.", "A new institute is planned.")) == []
    assert finding_section_repeats(finding_page("In the U.K. AI research receives government funding.", "AI research receives government funding.")) == []
    assert finding_section_repeats(finding_page("Institute collaborates with the U.K. on AI research.", "Institute collaborates with the U.K.")) == []
    # Known limit, chosen over false reports: an abbreviation that ends a sentence before a capital reads as one sentence.
    assert finding_section_repeats(finding_page("It works with the U.K. Ministers confirm the institute.", "Ministers confirm the institute.")) == []


def evidence_quotes(*claims):
    return {cid: {"claim": {"basis": basis, **({"expired": True} if expired else {})}, "day": day} for cid, basis, day, expired in claims}


def test_the_status_line_is_worked_from_the_claims():
    from scripts.check_page import expected_evidence_status
    quotes = evidence_quotes(("text", "mandate", "2023-11-02", False), ("later-text", "mandate", "2025", False), ("work", "activity", "2024-02-09", False))
    row = {"value": "both", "claim_ids": ["text", "later-text", "work"], "since": "2024-02-09"}
    assert expected_evidence_status(row, quotes) == "Active since 9 Feb 2024 assigned 2 Nov 2023"
    assert expected_evidence_status({"value": "mandate", "claim_ids": ["text"]}, quotes) == "Assigned 2 Nov 2023"  # one entry: its date
    assert expected_evidence_status({"value": "activity", "claim_ids": ["work"], "since": None}, quotes) == "Active since 9 Feb 2024"
    assert expected_evidence_status({"value": "activity", "claim_ids": ["work", "text"], "since": None}, quotes) == "Active assigned 2 Nov 2023"
    assert expected_evidence_status({"value": "not_found", "claim_ids": []}, quotes) == "Not found"


def work_page(status, first="work", rest=("text",), code="research"):
    def claim(cid):
        return f'<div class="fn-claim" data-claim="{cid}"><p>{cid}</p></div>'
    return BeautifulSoup(f'<main><section id="does"><div class="work-row" data-code="{code}"><div class="work-head"><p class="ev-status">{status}</p></div>'
                         f'<div class="work-body">{claim(first)}<details><summary>More</summary>{"".join(claim(c) for c in rest)}</details></div></div></section></main>', "html.parser")


@pytest.mark.parametrize("shown, fault", [
    (work_page("Active since 9 Feb 2024 assigned 2 Nov 2023"), None),
    (work_page("Active since Feb 2024 assigned 2 Nov 2023"), "the status line reads"),  # the month, not the source's day
    (work_page("Active since 9 Feb 2024 assigned 2 Nov 2023", rest=()), "the row shows"),  # an entry is lost
    (work_page("Active since 9 Feb 2024 assigned 2 Nov 2023", rest=("text", "work")), "the row shows"),  # an entry stands twice
    (work_page("Active since 9 Feb 2024 assigned 2 Nov 2023", first="text", rest=("work",)), "expected work first"),
    (work_page("", code="talent"), "Functions has the rows"),
])
def test_what_the_institute_does_follows_its_entries(shown, fault):
    from scripts.check_page import evidence_status_faults
    quotes = {cid: {**q, "source": {"id": "s", "title": "T"}} for cid, q in evidence_quotes(("text", "mandate", "2023-11-02", False), ("work", "activity", "2024-02-09", False)).items()}
    for block in shown.select(".fn-claim"):
        block.append(BeautifulSoup('<div class="quote-excerpt" data-source-id="s"><p class="quote-source">T</p></div>', "html.parser"))
    institute = {"functions": [{"code": "research", "value": "both", "claim_ids": ["text", "work"], "since": "2024-02-09", "newest": "work"}, {"code": "talent", "value": "not_found", "claim_ids": []}]}
    faults = evidence_status_faults(shown, institute, quotes)
    assert faults == [] if fault is None else fault in " ".join(faults), faults


WHO_VOCAB = {"research": {"group": "science", "label": "Research"}, "enforcement": {"group": "rules", "label": "Enforcement"}}
WHO_RECORD = {"id": "FR", "name": "France", "eu_member": True, "claims": [{"id": "c1", "text": "It leads the programme.", "citations": {"text": ["s1"]}}], "function_coverage": {"cells": [
    {"code": "research", "searched": "Two sites.", "note": "It has two sites.", "citations": {"note": ["s2"]},
     "bodies": [{"id": "b1", "name": "Centre national", "name_en": "National Centre", "short": "CN", "basis": "activity", "claim_id": "c1", "website": "https://cn.example/", "member_id": "m1"}],
     "sector_bodies": [{"id": "b2", "name": "Bank", "basis": "mandate", "note": "It guides banks.", "citations": {"note": ["s6"]}}]},
    {"code": "enforcement", "bodies": [], "pending_law": {"note": "A bill would name it.", "citations": {"note": ["s3"]}, "named_bodies": [{"name": "Regulator"}, {"name": "Watch", "short": "W"}, {"name": "Court", "body_id": "r3"}, {"name": "Ministry", "body_id": "r2"}, {"name": "Audit"}]}}]},
    "status": "established", "related_bodies": [{"id": f"r{n}", "name": name, "kind": "ai_act_authority"} for n, name in enumerate(("Regulator", "Watch (W)", "Bank", "High Court", "Audit"))]}
WHO_INSTITUTE = {"short_name": "FRA", "national_partners": {"entries": [{"id": "m1", "relation": "member"}]}, "functions": [{"code": "research", "value": "not_found"}, {"code": "enforcement", "value": "mandate"}]}
WHO_EU = {"id": "EU", "function_coverage": {"cells": [
    {"code": "research", "bodies": [{"id": "u1", "name": "Research Council", "short": "RC", "basis": "activity", "note": "It funds a project.", "website": "https://rc.example/"}]},
    {"code": "enforcement", "bodies": [], "sector_bodies": [{"id": "u2", "name": "Bank Board", "basis": "mandate", "note": "It guides banks."}]}]}}
WHO_OFFICE = {"id": "office", "name": "European AI Office", "name_en": "EU AI Office", "functions": [{"code": "research", "value": "not_found"}, {"code": "enforcement", "value": "activity", "claim_ids": ["e1", "e2"], "newest": "e1"}],
              "claims": [{"id": "e1", "text": "It fined one firm.", "citations": {"text": ["s4"]}}, {"id": "e2", "text": "It opened a case.", "lead": True, "citations": {"text": ["s5"]}}]}


def who_cite(source):
    return f'<span class="cites"><a class="cn" data-source-id="{source}" href="#">1</a></span>'


WHO_PAGE = f"""<main><h3 id="ai-act-authorities">AI Act authorities</h3><div id="fn-enforcement"></div><section id="coverage"><p class="who-more">What each body at EU level does is on <a href="eu.html#coverage">the EU's page</a>.</p><p class="who-legend">Active Assigned Not found Pending law</p><div class="who-box"><button class="who-toggle">Show</button>
<table class="who-table"><thead><tr><th>Function</th><th>FRA</th><th>Other national bodies</th><th>At EU level</th><th>AISIs with this role</th></tr></thead><tbody>
<tr data-code="research"><th>Research</th><td data-col="institute" data-label="FRA"></td><td data-col="other" data-label="Other national bodies">
<p class="who-name" data-body="b1"><span class="fn-mark fn-activity"></span><a href="https://cn.example/">National Centre (CN)</a> <span class="who-tag">FRA member</span> <span>Active</span></p>
<div class="who-said">It leads the programme.{who_cite("s1")}</div>
<p class="who-cell">It has two sites.{who_cite("s2")}</p><div class="who-sector"><p class="who-label">Bodies for one sector</p>
<p class="who-name" data-body="b2"><span class="fn-mark fn-mandate"></span>Bank <span>Assigned</span></p><div class="who-said">It guides banks.{who_cite("s6")}</div></div><details class="who-checked"><summary>What we checked</summary><p>Two sites.</p></details></td>
<td data-col="eu" data-label="At EU level"><p class="who-name" data-body="u1"><span class="fn-mark fn-activity"></span><a href="https://rc.example/">Research Council (RC)</a> <span class="who-word">Active</span></p></td><td data-col="peer" data-label="AISIs with this role"></td></tr>
<tr data-code="enforcement"><th>Enforcement</th><td data-col="institute" data-label="FRA"><span class="fn-mark fn-mandate"></span><span class="who-word">Assigned</span><a href="#fn-enforcement">See the evidence</a></td>
<td data-col="other" data-label="Other national bodies"><div class="who-pending"><span>Pending law</span><p class="who-name">Regulator, Watch (W), Court <a href="#ai-act-authorities">and 2 more</a></p> A bill would name it.{who_cite("s3")}</div></td>
<td data-col="eu" data-label="At EU level"><p class="who-name" data-body="office"><span class="fn-mark fn-activity"></span><a href="eu.html">EU AI Office</a> <span class="who-word">Active</span></p><div class="who-said">It opened a case.{who_cite("s5")}</div>
<div class="who-sector"><p class="who-label">Bodies for one sector</p><p class="who-name" data-body="u2"><span class="fn-mark fn-mandate"></span>Bank Board <span class="who-word">Assigned</span></p></div></td>
<td data-col="peer" data-label="AISIs with this role"></td></tr></tbody></table></div></section></main>"""


@pytest.mark.parametrize("old, new, fault", [
    ("", "", None),
    ("National Centre (CN)", "CN", "does not give 'National Centre' in full"),
    ("<span>Active</span></p>", "<span>Assigned</span></p>", "in full with Active"),
    ("fn-mark fn-activity", "fn-mark fn-mandate", "National Centre has the mark"),
    ("https://cn.example/", "https://example.org/", "does not lead to its own site"),
    ("It leads the programme.", "It leads.", "has the sentence"),
    (who_cite("s1"), "", "National Centre cites []"),
    ("It leads the programme.", 'It leads the programme.<details class="quote"></details>', "a cell has a quotation"),
    ("It has two sites.", "It has three.", "the cell's note has the sentence"),
    ("who-cell", "other", "the cell's own note does not follow"),
    ("Pending law</span>", "Assigned</span>", "the pending law is not told"),
    ('href="#ai-act-authorities"', 'href="#sources"', "the pending law is not told"),  # the others' link leads to their list
    ("and 2 more", "and 3 more", "the pending law is not told"), (", Court", "", "the pending law is not told"),
    ('<h3 id="ai-act-authorities">', "<h3>", "the pending law is not told"),
    (who_cite("s3"), "", "the pending law is not told"),
    (who_cite("s3"), who_cite("s1"), "the pending law is not told"),  # another source
    ("Bodies for one sector", "Others", "the sector regulators' label"),
    ('<span class="who-tag">FRA member</span>', "", "membership tag"),
    ('<td data-col="other"', '<td data-col="other"></td><td data-col="other"', "the row has the columns"),
    ('<div class="who-pending">', '<span class="who-word who-none">Not found</span><div class="who-pending">', "'Not found' stands 1 times"),
    ('href="#fn-enforcement"', 'href="#fn-research"', "does not lead to its evidence"),
    ('fn-mandate"></span><span class="who-word">', 'fn-activity"></span><span class="who-word">', "the institute has the mark"),
    ('EU AI Office</a> <span class="who-word">Active</span>', 'EU AI Office</a> <span class="who-word">Assigned</span>', "the EU AI Office's line reads"),
    ('<a href="eu.html">EU AI Office</a>', '<a href="eu.html">Wrong body</a>', "the EU AI Office's line reads"),
    ("Research Council (RC)", "RC", "at EU level: 'RC Active' does not give 'Research Council' in full"),
    ('data-body="u1"', 'data-body="b1"', "at EU level the table has 1 bodies"),
    ('<p class="who-name" data-body="u1">', '<span class="who-status who-none">Not found</span><p class="who-name" data-body="u1">', "at EU level 'Not found'"),
    ("eu.html#coverage", "../eu.html#coverage", "does not lead once to the EU's page"),
    ('Research Council (RC)</a> <span class="who-word">Active</span></p>', 'Research Council (RC)</a> <span class="who-word">Active</span></p><div class="who-said">It funds a project.</div>', "at EU level 1 sentences stand"),
    ('<div class="who-sector"><p class="who-label">Bodies for one sector</p><p class="who-name" data-body="u2">', '<div><p class="who-name" data-body="u2">', "at EU level the sector regulators' label"),
    ("It opened a case.", "It fined one firm.", "the EU AI Office has the sentence"),
    ("<p>Two sites.</p>", "<p>One site.</p>", "what was read does not follow"),
    ("<th>At EU level</th>", "<th>Brussels</th>", "the column heads read"),
    ("<th>Research</th>", "<th>Enforcement</th>", "the row is labelled"),
    ('data-label="FRA"', 'data-label="Other national bodies"', "on a phone the columns read"),
    ("who-toggle", "other", "no one button"),
    ("Not found Pending law</p>", "Not found</p>", "the legend reads"),
    ('data-code="research"', 'data-code="talent"', "the table's rows are"),
    ('class="who-table"', 'class="other"', "0 tables of who does what"),
])
def test_the_table_of_who_does_what_follows_the_record(old, new, fault):
    from scripts.check_page import who_table_faults
    assert old in WHO_PAGE
    faults = who_table_faults(BeautifulSoup(WHO_PAGE.replace(old, new, 1) if old else WHO_PAGE, "html.parser"), WHO_RECORD, WHO_INSTITUTE, WHO_OFFICE, WHO_VOCAB, WHO_EU)
    assert faults == [] if fault is None else fault in " ".join(faults), faults


def test_a_body_left_out_under_a_pending_law_stands_among_the_authorities():
    from scripts.check_page import who_table_faults
    lacking = {**WHO_RECORD, "related_bodies": WHO_RECORD["related_bodies"][:4]}  # without Audit, the fifth body named
    faults = who_table_faults(BeautifulSoup(WHO_PAGE, "html.parser"), lacking, WHO_INSTITUTE, WHO_OFFICE, WHO_VOCAB, WHO_EU)
    assert faults == ["enforcement: under the pending law ['Audit'] are left out, but AI Act authorities does not list them"]


def test_a_body_for_the_eu_institutions_alone_says_so_at_eu_level():
    from scripts.check_page import who_table_faults
    eu = json.loads(json.dumps(WHO_EU))
    eu["function_coverage"]["cells"][0]["bodies"][0]["reach"] = "eu_institutions"
    bare = '<a href="https://rc.example/">Research Council (RC)</a> <span class="who-word">Active</span>'
    reaches = {"eu_institutions": {"label": "for EU institutions only"}}
    said, silent = (who_table_faults(BeautifulSoup(page, "html.parser"), WHO_RECORD, WHO_INSTITUTE, WHO_OFFICE, WHO_VOCAB, eu, reaches)
                    for page in (WHO_PAGE.replace(bare, bare + ' <span class="who-reach">for EU institutions only</span>'), WHO_PAGE))
    assert said == [] and len(silent) == 1 and "in full with Active for EU institutions only" in silent[0], (said, silent)


def test_a_note_stands_in_its_own_row():
    from scripts.check_page import who_table_faults
    office = {**WHO_OFFICE, "function_notes": [{"code": "research", "text": "It may fund some."}]}
    note = '<p class="fn-office-note">It may fund some.<span class="cites">3</span></p></td>'
    research, enforcement = (f'data-body="{body}"><span class="fn-mark fn-{role}"></span>{name} <span class="who-word">{word}</span></p>{end}' for body, role, name, word, end in (
        ("u1", "activity", '<a href="https://rc.example/">Research Council (RC)</a>', "Active", "</td>"), ("u2", "mandate", "Bank Board", "Assigned", "</div></td>")))
    assert research in WHO_PAGE and enforcement in WHO_PAGE
    right, wrong = (WHO_PAGE.replace(end, end.removesuffix("</td>") + note) for end in (research, enforcement))
    faults = [who_table_faults(BeautifulSoup(page, "html.parser"), WHO_RECORD, WHO_INSTITUTE, office, WHO_VOCAB, WHO_EU) for page in (right, wrong)]
    assert faults[0] == [] and len(faults[1]) == 2 and all("the office's notes read" in f for f in faults[1]), faults


def test_the_peer_column_counts_established_national_institutes():
    from scripts.check_page import peer_count_faults, state_page
    states = [("FR", "established"), ("GB", "established"), ("DE", "planned"), ("AT", "none_identified")]
    data = {"jurisdictions": [{"id": c, "status": s, "institute_id": c.lower() if c != "AT" else None} for c, s in states],
            "institutes": [{"id": c.lower(), "jurisdiction_id": c, "functions": [{"code": "research", "value": "activity"}]} for c, _ in states[:3]]}
    page = '<main><section id="coverage"><div class="who-box"><table><tr data-code="research"><td class="who-peer">{} {}</td></tr></table><p class="who-count">AISIs with this role: the {} national institutes on record</p></div></section></main>'

    def faults(said, example, state="AT", count=2):
        link = f'<a href="{state_page(example).rsplit("/", 1)[-1]}">Example</a>' if example else ""
        return peer_count_faults(BeautifulSoup(page.format(said, link, count), "html.parser"), data, next(j for j in data["jurisdictions"] if j["id"] == state))
    assert faults("2 of 2", "GB") == [] and faults("2 of 2", None, "FR") == []
    assert "the records give 2 of 2" in faults("3 of 3", "GB")[0]  # a planned institute counted
    assert "the records give 2 of 2" in faults("1 of 2", "GB")[0]
    assert "no other institute" in faults("2 of 2", "DE")[0]
    assert "is missing" in faults("2 of 2", None)[0]
    assert "beside the own institute" in faults("2 of 2", "GB", "DE")[0]  # a planned institute has the role too
    assert "does not count 2 institutes" in faults("2 of 2", "GB", count=3)[0]


@pytest.mark.parametrize("count, entries, link, whole, fault", [
    (5, 5, None, 5, None), (6, 5, ("All 6 publications", "gb"), 6, None),
    (6, 6, ("All 6 publications", "gb"), 6, "expected the newest of 6"), (6, 5, None, 6, "no link"), (5, 5, ("All 5 publications", "gb"), 5, "but a link"),
    (6, 5, ("All 6 publications", "gb"), 7, "the whole list holds 7"), (6, 5, ("All 6 publications", "fr"), 6, "leads to"),
])
def test_publications_shows_five_and_links_the_rest(count, entries, link, whole, fault):
    from collections import Counter
    from scripts.check_page import publications_faults
    rows = "".join(f'<li class="publication-row" data-lineage="w{n}"><span class="development-date">May 2026</span></li>' for n in range(entries))
    more = f'<a href="../publications.html#institute={link[1]}">{link[0]}</a>' if link else ""
    faults = publications_faults(BeautifulSoup(f'<main><section id="outputs"><ol>{rows}</ol>{more}</section></main>', "html.parser"),
                                 [{"lineage": f"w{n}"} for n in range(count)], {"id": "gb"}, Counter({"gb": whole}))
    assert faults == [] if fault is None else fault in " ".join(faults), faults


@pytest.mark.parametrize("shown", ["w0 w1 w2 w3 w5", "w1 w0 w2 w3 w4"])  # an older work for a newer one; the right five in another order
def test_publications_shows_the_newest_five_in_order(shown):
    from collections import Counter
    from scripts.check_page import publications_faults
    page = "".join(f'<li class="publication-row" data-lineage="{lineage}"><span class="development-date">May 2026</span></li>' for lineage in shown.split())
    faults = publications_faults(BeautifulSoup(f'<main><section id="outputs">{page}</section></main>', "html.parser"), [{"lineage": f"w{n}"} for n in range(6)], {"id": "gb"}, Counter({"gb": 6}))
    assert "expected the newest of 6" in faults[0]


def test_a_date_of_a_first_version_says_so():
    from collections import Counter
    from scripts.check_page import publications_faults
    page = '<main><section id="outputs"><li class="publication-row" data-lineage="w"><span class="development-date">{}May 2026</span></li></section></main>'
    faults = lambda words, row: publications_faults(BeautifulSoup(page.format(words), "html.parser"), [{"lineage": "w", **row}], {"id": "gb"}, Counter())  # noqa: E731
    assert faults("", {}) == faults("First published ", {"first_published": True}) == []
    assert "first version" in faults("", {"first_published": True})[0] and "first version" in faults("First published ", {})[0]


def test_a_function_quote_names_its_source():
    from scripts.check_page import evidence_status_faults, quote_source_text
    assert quote_source_text({"title": "Titel", "title_en": "Title", "publisher": "Pub"}) == "Title Pub"
    assert quote_source_text({"title": "Pub", "publisher": "Pub"}) == "Pub"  # a publisher that is its own title stands once
    assert quote_source_text({"title": "T"}) == "T"
    quotes = {"work": {"claim": {"basis": "activity"}, "source": {"id": "s", "title": "T", "publisher": "P"}, "day": "2024"}}

    def page(line):
        return BeautifulSoup('<main><section id="does"><div class="claim fn-claim" data-claim="work"><details class="quote"><div class="quote-body">'
                             f'<div class="quote-excerpt" data-source-id="s">{line}</div></div></details></div></section></main>', "html.parser")
    shown = '<p class="quote-source"><span class="meta-item">T</span><span class="sep-gap"> </span><span class="meta-item">P</span></p>'
    assert evidence_status_faults(page(shown), {"functions": []}, quotes) == []
    assert evidence_status_faults(page(""), {"functions": []}, quotes)  # no source line
    assert evidence_status_faults(page('<p class="quote-source">T</p>'), {"functions": []}, quotes)  # the publisher left out


def test_a_short_view_gives_a_date_once():
    from scripts.check_page import expected_short_date
    quotes = evidence_quotes(("text", "mandate", "2023-11-02", False), ("later", "mandate", "2025", False), ("work", "activity", "2024-02-09", False), ("undated", "mandate", None, False))
    row = {"value": "both", "claim_ids": ["text", "later", "work"], "since": "2024-02-09"}
    assert expected_short_date(row, quotes) == ""  # the status line says "assigned 2 Nov 2023"
    assert expected_short_date({**row, "claim_ids": ["later", "text", "work"]}, quotes) == "2025"
    assert expected_short_date({"value": "mandate", "claim_ids": ["text"]}, quotes) == ""  # one entry
    assert expected_short_date({"value": "mandate", "claim_ids": ["undated"]}, quotes) == ""
    assert expected_short_date({"value": "not_found", "claim_ids": []}, quotes) == ""


BSI = "Bundesamt für Sicherheit in der Informationstechnik (BSI), with AISI Deutschland"


def outputs_page(credits, shared=None, folded=0):
    rows = [f'<li class="publication-row" data-lineage="o{n}"><p class="publication-title">T</p>' + (f'<p class="publication-credit">{c}</p>' if c else "") + "</li>" for n, c in enumerate(credits)]
    line = f'<p class="publication-shared">{shared}</p>' if shared else ""
    earlier = f'<details><ol>{"".join(rows[len(rows) - folded:])}</ol></details>' if folded else ""
    return BeautifulSoup(f'<section id="outputs">{line}<ol class="development-list">{"".join(rows[:len(rows) - folded])}</ol>{earlier}</section>', "html.parser")


@pytest.mark.parametrize(("names", "credits", "shared", "fault"), [
    ([BSI] * 3, [None] * 3, "All by the <abbr>BSI</abbr>, with AISI\xa0Deutschland", None),
    ([BSI] * 3, [None] * 3, f"All by {BSI}", None),  # a publisher without a short form reads in full
    ([BSI] * 3, [None] * 3, "All by AISI Deutschland", "the shared credit reads"),  # never the institute alone
    ([BSI] * 3, [BSI] * 3, None, "0 shared credit lines"),
    ([BSI] * 3, [None, None, BSI], "All by the BSI, with AISI Deutschland", "o2: the credit reads"),
    ([BSI, BSI, "AISI Deutschland"], [BSI, BSI, None], None, None),  # one of its own in the fold: each keeps its credit
    ([BSI, BSI, "AISI Deutschland"], [None] * 3, "All by the BSI, with AISI Deutschland", "1 shared credit lines"),
    ([BSI, BSI, "NIST, with AISI Deutschland"], [BSI, BSI, None], None, "o2: the credit reads None"),
    ([BSI], [BSI], None, None),  # one entry is no list
    (["AISI Deutschland"] * 2, [None] * 2, None, None),
])
def test_one_credit_for_a_whole_list_reads_once(names, credits, shared, fault):
    listed = [{"lineage": f"o{n}", "name": name} for n, name in enumerate(names)]
    faults = shared_credit_faults(outputs_page(credits, shared, folded=1 if len(names) > 2 else 0), listed, "AISI Deutschland")
    assert faults == [] if fault is None else len(faults) == 1 and fault in faults[0]


def framework_page(labels, shown=0):
    label = "Notifying authorities" if shown > 1 else "Notifying authority"
    acts = "<h3>AI Act authorities</h3>" + authority_list(("notifying", f"{label} (proposed)", [(f"b{k}", f"Authority {k}") for k in range(shown)]))
    rows = "".join(acts if label == "AI Act authorities" else f'<div class="row" data-row="{label}">x</div>' for label in labels)
    return BeautifulSoup(f'<main><section id="framework">{rows}</section></main>', "html.parser")


OFFICE, ROLE, LINK, ACTS = "Work with the EU AI Office", "Role under the AI Act", "Link to AI Act authorities", "AI Act authorities"


@pytest.mark.parametrize(("page", "bodies", "institute", "fault"), [
    (([OFFICE, ROLE, LINK, ACTS], 6), 6, {"ai_act_role": {"text": "x"}, "eu_position": {"text": "x"}}, None),
    ((["EU status"],), 0, None, None),
    (([ACTS, ROLE], 1), 1, {"ai_act_role": {"text": "x"}}, "before the institute's own relations"),
    (([ACTS], 2), 3, None, "it has 2 bodies, the record 3"),
    ((["EU status", ACTS], 1), 1, None, "EU status is a row beside others"),
    ((["EU status"],), 1, None, "have the roles []"),
    (([ACTS], 1), 1, {"ai_act_role": {"text": "x"}}, "does not follow the record's ai_act_role"),
])
def test_the_eu_framework_opens_with_the_institute(page, bodies, institute, fault):
    record = {"related_bodies": [{"id": f"b{k}", "kind": "ai_act_authority", "name": f"Authority {k}", "authority_roles": ["notifying"], "designation_state": "proposed"} for k in range(bodies)]}
    faults = framework_order_faults(framework_page(*page), record, institute)
    assert faults == [] if fault is None else len(faults) == 1 and fault in faults[0]


def test_a_page_without_the_authorities_heading_is_seen():
    record = {"status": "established", "eu_member": True, "related_bodies": [{**body, "kind": "ai_act_authority"} for body in AUTHORITIES]}
    page = lambda heading: BeautifulSoup(f'<main><section id="coverage"><div class="state-part">{heading}{AUTHORITY_PAGE}</div></section></main>', "html.parser")  # noqa: E731
    assert framework_order_faults(page("<h3>AI Act authorities</h3>"), record, None) == []
    assert framework_order_faults(page(""), record, None) == ["the AI Act authorities on record have no heading on the page"]
    closest = {**record, "status": "none_identified", "closest_body": {"body_id": "z"}, "related_bodies": [*record["related_bodies"], {"id": "z", "name": "Z", "kind": "ai_act_authority", "authority_roles": ["notifying"]}]}
    assert framework_order_faults(page("<h3>AI Act authorities</h3>"), closest, None) == []  # the closest body has its own place
    assert len(framework_order_faults(page(""), closest, None)) == 1


ROW = '<main><section id="does"><details><summary>More evidence (2)</summary>{}</details></section></main>'


@pytest.mark.parametrize("html, fault", [
    (ROW.format('<p hidden="until-found">Text</p>'), None),
    (ROW.format(""), "opens on no text"),
    (ROW.format("<p>Text</p><p hidden>More</p>"), "hides evidence from find-in-page"),
])
def test_evidence_rows_stay_findable(html, fault):
    faults = evidence_fold_faults(BeautifulSoup(html, "html.parser"))
    assert (faults == []) if fault is None else (len(faults) == 1 and fault in faults[0])


def test_members_and_the_parent_body_link_to_their_sites():
    from scripts.check_page import body_link_faults
    institute = {"national_partners": {"entries": [{"name": "A", "relation": "member", "website": "https://a.example/"}, {"name": "B", "relation": "member"},
                                                   {"name": "C", "relation": "works_with", "website": "https://c.example/"}]},
                 "reports_to": {"name": "D", "website": "https://d.example/"}}
    page = '<main><div class="state-key"><a href="https://a.example/">A</a> B {}</div></main>'
    assert body_link_faults(BeautifulSoup(page.format('<a href="https://d.example/">D</a>'), "html.parser"), institute) == []
    assert body_link_faults(BeautifulSoup(page.format("D"), "html.parser"), institute) == ["D is not linked to its site https://d.example/"]
    assert body_link_faults(BeautifulSoup("<main></main>", "html.parser"), None) == []


def noted(kind, text, source, code):
    return f'<div data-code="{code}"><p class="{kind}">{text}<span class="cites"><a class="cn" data-source-id="{source}">1</a></span></p></div>'


OWN, OFFICE_NOTE = noted("fn-own-note", "It may set one up.", "s", "a"), noted("fn-office-note", "It may open one.", "o", "b")
BARE = OWN  # no row has the function of this note, so its own name heads it
OWN = BARE.replace('<div data-code="a">', '<div class="work-note" data-code="a"><p class="work-name">Alpha</p>')


@pytest.mark.parametrize(("page", "right"), [
    (OWN + OFFICE_NOTE, True), (OWN, False), (OFFICE_NOTE, False), (OWN + OFFICE_NOTE + OWN, False), (OWN + OFFICE_NOTE + OFFICE_NOTE, False),
    (OWN.replace("may", "will") + OFFICE_NOTE, False), (OWN.replace('id="s"', 'id="x"') + OFFICE_NOTE, False), (OWN + OFFICE_NOTE.replace('id="o"', 'id="x"'), False),
    (OWN.replace('code="a"', 'code="c"') + OFFICE_NOTE, False),  # under another function
    (BARE + OFFICE_NOTE, False), (OWN.replace("Alpha", "Beta") + OFFICE_NOTE, False), (OWN.replace('<p class="work-name">Alpha</p>', "") + OFFICE_NOTE, False),
    (OWN.replace('<p class="work-name">Alpha</p>', "").replace("</p></div>", '</p><p class="work-name">Alpha</p></div>') + OFFICE_NOTE, False),  # the name below its note
    ('<div class="work-note" data-code="a"><p class="work-name">Alpha</p></div>' + BARE + OFFICE_NOTE, False),  # the note elsewhere
])
def test_every_function_note_stands_once_with_its_own_sources(page, right):
    record = {"id": "FR", "status": "established", "eu_member": True, "function_coverage": {"cells": [{"code": "b", "bodies": []}]}}
    own = {**WHO_INSTITUTE, "function_notes": [{"code": "a", "text": "It may set one up.", "citations": {"text": ["s"]}}]}
    office = {"functions": [], "function_notes": [{"code": "b", "text": "It may open one.", "citations": {"text": ["o"]}}, {"code": "a", "text": "On a function the table has no row for."}]}
    assert (function_note_faults(BeautifulSoup(f"<main>{page}</main>", "html.parser"), record, own, office, {"a": {"label": "Alpha"}, "b": {"label": "Beta"}, "c": {"label": "Gamma"}}) == []) == right


def named(body, source, text="A decree names it."):
    return f'<p class="designation-note" data-authority-note="{body}">{text}<span class="cites"><a class="cn" data-source-id="{source}">1</a></span></p>'


def role_lines(x="", y="", x2="", z="", elsewhere=""):
    """x and y hold the first role, x and z the second; each body's line holds what is given for it."""
    line = lambda body, after: f'<li><span class="authority" data-authority="{body}">{body}</span>{after}</li>'  # noqa: E731
    return f'<ul class="authority-roles"><li data-role="single_point_of_contact"><ul>{line("x", x)}{line("y", y)}</ul></li><li data-role="market_surveillance"><ul>{line("x", x2)}{line("z", z)}</ul></li></ul><section id="news">{elsewhere}</section>'


@pytest.mark.parametrize(("page", "right"), [
    (role_lines(named("x", "s"), named("y", "t")), True),  # one wording, two sources
    (role_lines(named("x", "t"), named("y", "s")), False), (role_lines(named("x", "s")), False), (role_lines(named("x", "s"), named("y", "t", "It names it.")), False),
    (role_lines(named("x", "s"), named("y", "t"), elsewhere=named("y", "t")), False),  # a copy elsewhere
    (role_lines(named("x", "s"), named("y", "t"), elsewhere=named("y", "t").replace("<p ", "<span ").replace("</p>", "</span>")), False),  # whatever its element
    (role_lines(named("x", "s"), named("y", "t"), z=named("z", "s")), False),  # a note the record does not have
    (role_lines(y=named("y", "t"), x2=named("x", "s")), False),  # under its body's name in the second role
    (role_lines(named("y", "t"), named("x", "s")), False),  # under another body's name
    (role_lines(named("x", "s"), elsewhere=named("y", "t")), False),  # in another section
])
def test_every_designation_note_stands_once_under_its_first_role_line(page, right):
    bodies = [{"id": body, "kind": "ai_act_authority", "designation_note": "A decree names it.", "citations": {"designation_note": [source]}} for body, source in (("x", "s"), ("y", "t"))]
    record = {"id": "FR", "status": "established", "related_bodies": [*bodies, {"id": "z", "kind": "ai_act_authority"}]}
    assert (designation_note_faults(BeautifulSoup(f"<main>{page}</main>", "html.parser"), record) == []) == right


def cited(*ids):
    return '<span class="cites">' + "".join(f'<a class="cn" data-source-id="{s}">1</a>' for s in ids) + "</span>"


def authority_list(*roles):
    """Roles as (code, heading with its marks, [(body, text with its marks)])."""
    lines = lambda held: "".join(f'<li><span class="authority" data-authority="{body}">{text}</span></li>' for body, text in held)  # noqa: E731
    return '<ul class="authority-roles">' + "".join(f'<li data-role="{role}"><p class="authority-head">{head}</p><ul class="authority-list">{lines(held)}</ul></li>' for role, head, held in roles) + "</ul>"


AUTHORITIES = [
    {"id": "a", "name": "Agency (AG)", "authority_roles": ["single_point_of_contact", "market_surveillance"], "designation_state": "designated", "designation_basis": "law", "source_ids": ["s1", "s2"], "designation_note": "most bans", "citations": {"designation_note": ["s2"]}},
    {"id": "b", "name": "Bank", "authority_roles": ["market_surveillance"], "designation_state": "designated", "designation_basis": "decree", "source_ids": ["s1"]},
    {"id": "c", "name": "Council", "authority_roles": ["market_surveillance"], "designation_state": "designated", "designation_basis": "decree", "source_ids": ["s1"], "designation_note": "AI in insurance", "citations": {"designation_note": ["s1"]}},
]
AUTHORITY_PAGE = authority_list(("single_point_of_contact", "Single point of contact (designated by law)" + cited("s1", "s2"), [("a", "Agency (AG)")]),
                                ("market_surveillance", "Market-surveillance authorities (designated by decree)" + cited("s1"),
                                 [("a", "Agency (AG) (designated by law): most bans" + cited("s2")), ("b", "Bank"), ("c", "Council: AI in insurance" + cited("s1"))]))


@pytest.mark.parametrize(("old", "new"), [
    ("", ""),
    ("authorities (designated by decree)", "authorities (designated by law)"),  # not the commonest
    ("Agency (AG) (designated by law): most", "Agency (AG): most"), ("Bank<", "Bank (designated by decree)<"),
    (">Agency (AG)<", ">AG<"), (">Agency (AG)<", ">Agency (AG): most bans<"),  # in full; what it covers once
    ("Council: AI in insurance", "Council"), ("most bans" + cited("s2"), "most bans" + cited("s1")), ("most bans" + cited("s2"), "most bans"),
    ("decree)" + cited("s1"), "decree)"),  # the shared source is the heading's
    ("Bank</span></li><li>", "Bank</span>"),  # two on one line
    ("</ul></li></ul>", '</ul><span class="authority" data-authority="b">Bank</span></li></ul>'),  # one beside the lines
    ("Bank</span></li>", "Bank</span> (proposed)</li>"), ("</p><ul", "</p>Not all named.<ul"),  # words beside the names
    ('<li><span class="authority" data-authority="b">Bank</span></li>', ""),
])
def test_a_state_pages_authorities_are_the_records_line_by_line(old, new):
    assert old in AUTHORITY_PAGE
    faults = state_authority_faults(BeautifulSoup(f"<div>{AUTHORITY_PAGE.replace(old, new, 1)}</div>", "html.parser"), AUTHORITIES)
    assert (faults == []) == (old == new), faults


def test_an_authority_line_gives_the_basis_of_its_own_role():
    bodies = [{**AUTHORITIES[0], "designation_basis_by_role": {"market_surveillance": "decree"}}, *AUTHORITIES[1:]]
    page = AUTHORITY_PAGE.replace("Agency (AG) (designated by law): most", "Agency (AG): most", 1)  # there its basis is now the heading's
    assert state_authority_faults(BeautifulSoup(f"<div>{page}</div>", "html.parser"), bodies) == []
    assert state_authority_faults(BeautifulSoup(f"<div>{AUTHORITY_PAGE}</div>", "html.parser"), bodies)


def test_each_agreement_says_what_its_own_date_is():
    line = '<div class="partner-line"><p class="partner-name">{}</p><p class="running-text"><span class="value-line">Tests models.</span> <span class="qualifiers">{} 5 May 2026<span class="cites">1</span></span></p></div>'
    institute = {"agreements": [{"counterparty": "A", "scope": "Tests models.", "state": "signed", "date": "2026-05-05", "date_basis": "announced"},
                                {"counterparty": "B", "scope": "Tests models.", "state": "signed", "date": "2026-05-05"}]}

    def faults(first, second, extra=""):
        return agreement_date_faults(BeautifulSoup(f'<main><section id="partners">{line.format("A", first)}{line.format("B", second)}{extra}</section></main>', "html.parser"), institute)
    assert faults("Signed by", "Signed") == []
    assert len(faults("Signed", "Signed by")) == 2  # one text, one date: only the two words are swapped
    assert len(faults("Signed", "Signed", "<p>Signed by 5 May 2026</p>")) == 1  # said elsewhere
    assert len(faults("Signed", "Signed by", "<button>A</button><button>B</button>")) == 2  # a button that controls no line names none


@pytest.mark.parametrize("label,faults", [("<h3>Sources on record</h3>", 0), ("", 1), ("<h3>Sources</h3>", 1)])
def test_the_source_list_under_the_check_line_is_named(label, faults):
    from scripts.check_page import source_label_faults
    html = f'<main><div class="srcs state-sources"><div class="how"><p>Last full check</p></div>{label}<ol><li>A</li></ol></div></main>'
    assert len(source_label_faults(BeautifulSoup(html, "html.parser"))) == faults


def test_a_source_list_with_an_uncited_source_claims_no_citation():
    from scripts.check_page import source_label_faults
    def page(label):
        items = '<li data-source-id="a">A</li><li data-source-id="b">B</li>'
        return BeautifulSoup(f'<main><p>Fact<a class="cn" data-source-id="a">1</a></p><div class="state-sources"><h3>{label}</h3><ol>{items}</ol></div></main>', "html.parser")
    assert source_label_faults(page("Sources on record")) == []
    assert len(source_label_faults(page("Sources cited"))) == 1


def test_every_commitment_and_proposal_instrument_has_a_status_word():
    import json
    from pathlib import Path

    from scripts.display import status_word_errors
    data = json.loads((Path(__file__).parents[1] / "data/aisi.json").read_text())
    assert status_word_errors(data) == []
    data["jurisdictions"][0].setdefault("timeline", []).append({"id": "x", "event": "commitment", "instrument": "unknown"})
    assert len(status_word_errors(data)) == 1


@pytest.mark.parametrize("cites,label,faults", [(True, "Sources cited", 0), (False, "Sources on record", 0), (True, "Sources on record", 1), (False, "Sources cited", 1)])
def test_the_source_label_follows_whether_the_page_cites(cites, label, faults):
    from scripts.check_page import source_label_faults
    cn = '<p>Fact<a class="cn" href="#s1">1</a></p>' if cites else ""
    html = f'<main>{cn}<div class="srcs state-sources"><div class="how"></div><h3>{label}</h3><ol><li>A</li></ol></div></main>'
    assert len(source_label_faults(BeautifulSoup(html, "html.parser"))) == faults


def test_the_interval_oracle_reads_the_instrument_and_refuses_an_unknown_one():
    from scripts.check_page import expected_intervals
    institute = {"id": "i", "outputs": []}

    def state(**event):
        return {"id": "A", "status": "established", "timeline": [
            {"id": "c", "date": "2024-01-01", "event": "commitment", **event},
            {"id": "d", "date": "2024-01-11", "event": "designated", "instrument": "decision"}]}
    assert expected_intervals(state(instrument="decision"), institute, "2026-01-01")[0].startswith("Decided 1 Jan 2024")
    assert expected_intervals(state(instrument="speech"), institute, "2026-01-01")[0].startswith("Announced 1 Jan 2024")
    assert expected_intervals(state(), institute, "2026-01-01")[0].startswith("Announced 1 Jan 2024")  # no instrument: the event's word
    with pytest.raises(ValueError, match="no Status qualifier word"):
        expected_intervals(state(instrument="law"), institute, "2026-01-01")


OPENING = {"status": "exploring", "timeline": [{"id": "advice", "description": "The ministry publishes a report. It asks for no new institute."}]}
OPENING_LISTS = {"steps": [{"id": "advice", "cited": ["s1", "s2"]}], "developments": []}
OPENING_PAGE = f'<div class="state-head"><p class="state-opening">{OPENING["timeline"][0]["description"]}<span class="cites"><a class="cn" data-source-id="s1">1</a><a class="cn" data-source-id="s2">2</a></span></p></div><main></main>'


def test_a_single_event_opens_the_page_in_full_and_a_list_has_no_opening():
    def faults(page, record=OPENING, lists=OPENING_LISTS):
        return " ".join(opening_faults(BeautifulSoup(page, "html.parser"), record, lists))

    assert not faults(OPENING_PAGE)
    assert "expected 1" in faults("<main></main>") and "the opening reads" in faults(OPENING_PAGE.replace(" It asks for no new institute.", ""))
    assert "sources" in faults(OPENING_PAGE.replace('data-source-id="s2"', 'data-source-id="s3"'))
    for giver, told, wrong in (("government's AI Commission", "The government-appointed AI Commission recommends an institute.", "A commission recommends an institute."),
                               ("the government", "A government report recommends an institute.", "A report recommends an institute."),
                               ("Ministry of Finance", "The Ministry of Finance gives advice on an institute.", "The Ministry of Finance writes about an institute."),
                               ("Ministry of Finance", "Advised by the Ministry of Finance, the government began exploring an institute.", "Advised by experts, the government began exploring an institute."),
                               (None, "An advisory report names an institute.", "A report names an institute.")):
        for text, right in ((told, True), (wrong, False)):  # the opening stands in for the clause on whose advice it is
            event = {"id": "advice", "description": text, **({"by": giver} if giver else {})}
            found = faults(OPENING_PAGE.replace(OPENING["timeline"][0]["description"], text), {**OPENING, "display": {"advisory": True}, "timeline": [event]})
            assert (not found) if right else "rests on advice" in found, text
    assert "beside its opening" in faults(OPENING_PAGE.replace("<main>", '<main><ol class="setup-steps"></ol>'))
    for record, lists in ((OPENING, {**OPENING_LISTS, "developments": [{}]}), ({**OPENING, "next_step": {"text": "A decision is due."}}, OPENING_LISTS),
                          (OPENING, {"steps": OPENING_LISTS["steps"] * 2}), (OPENING, {"steps": [{**OPENING_LISTS["steps"][0], "also": ["second"]}]}), ({**OPENING, "status": "none_identified"}, OPENING_LISTS)):
        assert "expected 0" in faults(OPENING_PAGE, record, lists) and not faults("<main></main>", record, lists)
