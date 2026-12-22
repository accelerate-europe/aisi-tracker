"""State page rules from the owner's answers of 17 Dec 2026: the other-bodies column says "Not searched" exactly where the coverage
search has no cell, the coverage lead's counts match the cells and the table, and the source list is named."""

import copy

import pytest
from bs4 import BeautifulSoup

from scripts.check_page import coverage_scope_faults, evidence_fold_faults, framework_order_faults, key_gap_faults, shared_credit_faults

RECORD = {"function_coverage": {"date": "2026-12-01", "cells": [{"code": "research", "bodies": [], "source_ids": []}]}}


def page(words):
    rows = "".join(f'<details class="fn-fold" data-code="{code}"><summary class="fn-fold-line"><span class="fn-fold-cell" data-col="other">'
                   f'<span class="fn-fold-word">{word}</span></span></summary></details>' for code, word in words.items())
    return BeautifulSoup(f'<main><div class="fn-fold-table">{rows}</div></main>', "html.parser")


def test_a_function_outside_the_search_reads_not_searched():
    assert coverage_scope_faults(page({"research": "No body named", "talent": "Not searched"}), RECORD) == []


def test_the_check_refuses_the_wrong_word_either_way():
    assert len(coverage_scope_faults(page({"research": "Not searched", "talent": "Not searched"}), RECORD)) == 1
    assert len(coverage_scope_faults(page({"research": "No body named", "talent": "Not yet coded"}), RECORD)) == 1


def test_a_state_without_a_coverage_search_is_not_checked():
    assert coverage_scope_faults(page({"talent": "Not yet coded"}), {}) == []


def lead_page(lead, marks):
    rows = "".join(f'<details class="fn-fold" data-code="{code}"><summary class="fn-fold-line"><span class="fn-fold-cell" data-col="other">'
                   f'<span class="fn-mark fn-{mark}"></span></span></summary></details>' for code, mark in marks.items())
    return BeautifulSoup(f'<main><p class="coverage-count">{lead}</p><div class="fn-fold-table">{rows}</div></main>', "html.parser")


CELLS = {"function_coverage": {"date": "2026-12-01", "cells": [
    {"code": "a", "bodies": [{"basis": "mandate"}], "source_ids": []}, {"code": "b", "bodies": [{"basis": "activity"}], "source_ids": []},
    {"code": "c", "bodies": [], "source_ids": []}]}}
VOCAB = {"a": {"label": "Alpha"}, "b": {"label": "Beta"}, "c": {"label": "Gamma"}}
MARKS = {"a": "mandate", "b": "activity", "c": "not_found"}
RIGHT = ("In Italy, 1 of these 3 functions is assigned to national bodies, and 1 more has active national work (Beta). "
         "For the other 1, no national body is named.")


def test_the_lead_matches_the_cells_and_the_table():
    from scripts.check_page import coverage_lead_faults
    assert coverage_lead_faults(lead_page(RIGHT, MARKS), CELLS, VOCAB) == []


def test_the_lead_names_functions_in_the_order_of_the_table():
    from scripts.check_page import coverage_lead_faults
    cells = copy.deepcopy(CELLS)
    cells["function_coverage"]["cells"][2]["bodies"] = [{"basis": "activity"}]
    vocab = {"a": {"label": "Alpha", "group": "one"}, "b": {"label": "Beta", "group": "two"}, "c": {"label": "Gamma", "group": "one"}}
    lead = "In Italy, 1 of these 3 functions is assigned to national bodies, and 2 more have active national work ({})."
    table = {"a": "mandate", "c": "activity", "b": "activity"}  # the table draws group one, then group two
    assert coverage_lead_faults(lead_page(lead.format("Gamma; Beta"), table), cells, vocab) == []
    assert coverage_lead_faults(lead_page(lead.format("Beta; Gamma"), table), cells, vocab)


@pytest.mark.parametrize("lead,marks", [
    (RIGHT.replace("(Beta)", "(Gamma)"), MARKS),  # the wrong function named
    (RIGHT.replace("1 more has", "2 more have"), MARKS),  # the count beside the right name
    (RIGHT, {**MARKS, "a": "activity"}),  # the table draws an assigned function as active work
    ("In Italy, 1 of these 3 functions is assigned to national bodies. For the other 2, no national body is named.", MARKS),
    (RIGHT, {**MARKS, "c": "activity"}),  # the table draws no blank
])
def test_the_lead_check_refuses_a_count_that_does_not_match(lead, marks):
    from scripts.check_page import coverage_lead_faults
    assert coverage_lead_faults(lead_page(lead, marks), CELLS, VOCAB)


@pytest.mark.parametrize("label,faults", [("<h3>Sources on record</h3>", 0), ("", 1), ("<h3>Sources</h3>", 1)])
def test_the_source_list_under_the_check_line_is_named(label, faults):
    from scripts.check_page import source_label_faults
    html = f'<main><div class="srcs state-sources"><div class="how"><p>Last full check</p></div>{label}<ol><li>A</li></ol></div></main>'
    assert len(source_label_faults(BeautifulSoup(html, "html.parser"))) == faults


def test_every_commitment_and_proposal_instrument_has_a_status_word():
    import json
    from pathlib import Path

    from scripts.display import status_word_errors
    data = json.loads((Path(__file__).parents[1] / "data/aisi.json").read_text())
    assert status_word_errors(data) == []
    data["jurisdictions"][0].setdefault("timeline", []).append({"id": "x", "event": "commitment", "instrument": "unknown"})
    assert len(status_word_errors(data)) == 1



def test_functions_outside_the_search_do_not_count_in_the_lead_table():
    from scripts.check_page import coverage_lead_faults
    assert coverage_lead_faults(lead_page(RIGHT, {**MARKS, "talent": "not_found"}), CELLS, VOCAB) == []


def test_a_lead_with_no_assigned_function_starts_with_the_active_work():
    from scripts.check_page import coverage_lead_faults
    cells = {"function_coverage": {"date": "2026-12-01", "cells": [c if c["code"] != "a" else {**c, "bodies": []} for c in CELLS["function_coverage"]["cells"]]}}
    lead = "In Italy, 1 of these 3 functions has active national work (Beta). For the other 2, no national body is named."
    assert coverage_lead_faults(lead_page(lead, {**MARKS, "a": "not_found"}), cells, VOCAB) == []


@pytest.mark.parametrize("cites,label,faults", [(True, "Sources cited", 0), (False, "Sources on record", 0), (True, "Sources on record", 1), (False, "Sources cited", 1)])
def test_the_source_label_follows_whether_the_page_cites(cites, label, faults):
    from scripts.check_page import source_label_faults
    cn = '<p>Fact<a class="cn" href="#s1">1</a></p>' if cites else ""
    html = f'<main>{cn}<div class="srcs state-sources"><div class="how"></div><h3>{label}</h3><ol><li>A</li></ol></div></main>'
    assert len(source_label_faults(BeautifulSoup(html, "html.parser"))) == faults


def test_a_missing_lead_fails_and_the_table_is_still_checked():
    from scripts.check_page import coverage_lead_faults
    without = lambda marks: BeautifulSoup(str(lead_page(RIGHT, marks)).replace('<p class="coverage-count">' + RIGHT + "</p>", ""), "html.parser")  # noqa: E731
    assert coverage_lead_faults(without(MARKS), CELLS, VOCAB) == ["coverage lead missing above the coverage table"]
    assert coverage_lead_faults(without(MARKS), {**CELLS, "institute_id": "x"}, VOCAB) == []  # an institute's table has no lead
    assert len(coverage_lead_faults(without({**MARKS, "a": "activity"}), {**CELLS, "institute_id": "x"}, VOCAB)) == 1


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


def test_an_all_lead_must_say_assigned():
    from scripts.check_page import coverage_lead_faults
    cells = {"function_coverage": {"date": "2026-12-01", "cells": [{"code": "a", "bodies": [{"basis": "mandate"}], "source_ids": []}]}}
    ok = "All 1 of these functions are assigned to national bodies."
    assert coverage_lead_faults(lead_page(ok, {"a": "mandate"}), cells, VOCAB) == []
    assert coverage_lead_faults(lead_page("All 1 of these functions have no national body named.", {"a": "mandate"}), cells, VOCAB)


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


def evidence_page(status, word="Active", cell="Active"):
    return BeautifulSoup('<main><div class="state-functions"></div><details class="fn-fold" data-code="research"><summary class="fn-fold-line">'
                         f'<span class="fn-fold-cell" data-col="institute"><span class="fn-fold-word">{cell}</span></span></summary>'
                         '<div class="fn-fold-body ev-tray"><div class="ev-actor" data-col="institute"><div class="ev-head">'
                         f'<p class="ev-status"><span class="fn-mark"></span><strong class="ev-word">{word}</strong>{status}</p></div></div></div></details></main>', "html.parser")


def test_evidence_status_faults():
    from scripts.check_page import evidence_status_faults
    quotes = evidence_quotes(("work", "activity", "2024-02-09", False))
    institute = {"functions": [{"code": "research", "value": "activity", "claim_ids": ["work"], "since": "2024-02-09"}]}
    assert evidence_status_faults(evidence_page(' <span class="ev-dates">since 9 Feb 2024</span>'), institute, quotes) == []
    assert evidence_status_faults(evidence_page(' <span class="ev-dates">since Feb 2024</span>'), institute, quotes)  # month, not the source's day
    assert evidence_status_faults(evidence_page(' <span class="ev-dates">since 9 Feb 2024</span>', cell="Assigned"), institute, quotes)
    wrong = {"functions": [{**institute["functions"][0], "since": "2025-01-01"}]}  # a wrong generated date: the line follows the claims
    assert evidence_status_faults(evidence_page(' <span class="ev-dates">since 1 Jan 2025</span>'), wrong, quotes)
    page = evidence_page(' <span class="ev-dates">since 9 Feb 2024</span>')
    page.select_one(".ev-actor").decompose()
    assert evidence_status_faults(page, institute, quotes)  # a missing block
    page = evidence_page(' <span class="ev-dates">since 9 Feb 2024</span>')
    page.select_one(".ev-head").append(copy.copy(page.select_one(".ev-status")))
    assert evidence_status_faults(page, institute, quotes)  # two status lines
    blank = {"functions": [{"code": "research", "value": "not_found", "claim_ids": []}]}
    page = evidence_page("")
    page.select_one(".ev-actor").decompose()
    assert evidence_status_faults(page, blank, quotes) == []  # no entries, not Model testing: no block, rightly
    page = evidence_page(' <span class="ev-dates">since 9 Feb 2024</span>')
    fold = page.select_one("details.fn-fold")
    fold.name = "div"
    fold.select_one(".ev-tray").decompose()
    assert evidence_status_faults(page, institute, quotes)  # a coded row drawn without its fold


def test_a_function_quote_names_its_source():
    from scripts.check_page import evidence_status_faults, quote_source_text
    assert quote_source_text({"title": "Titel", "title_en": "Title", "publisher": "Pub"}) == "Title Pub"
    assert quote_source_text({"title": "Pub", "publisher": "Pub"}) == "Pub"  # a publisher that is its own title stands once
    assert quote_source_text({"title": "T"}) == "T"
    quotes = {"work": {"claim": {"basis": "activity"}, "source": {"id": "s", "title": "T", "publisher": "P"}, "day": "2024"}}

    def page(line):
        return BeautifulSoup('<div class="state-functions"><div class="claim fn-claim" data-claim="work"><details class="quote"><div class="quote-body">'
                             f'<div class="quote-excerpt" data-source-id="s">{line}</div></div></details></div></div>', "html.parser")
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


def test_a_card_without_an_institute_names_the_step_that_set_its_status():
    from scripts.check_page import status_step_fault
    record = {"status": "exploring", "status_since": "2024-11-26", "timeline": [
        {"event": "parliament_step", "date": "2024-11-26", "short": "Another act that day."},
        {"event": "exploration_started", "date": "2024-11-26", "short": "Commission recommends an institute."},
        {"event": "exploration_started", "date": "2025-01-01", "short": "A later step."}]}

    def card(finding):
        return BeautifulSoup(f'<div><div class="row"><div class="k">Finding</div><div class="v">{finding}<span class="cites">1</span></div></div></div>', "html.parser")
    assert status_step_fault(card("Commission recommends an institute."), record) is None
    assert status_step_fault(card("A later step."), record)
    assert status_step_fault(card("Another act that day."), record)
    assert status_step_fault(BeautifulSoup("<div></div>", "html.parser"), record)  # no Finding at all
    assert status_step_fault(BeautifulSoup("<div></div>", "html.parser"), {**record, "institute_id": "x"}) is None


def facts(outer, rows):
    drawn = "".join(f'<div class="row"><div class="k">{label}</div><div class="v">{value}</div></div>' for label, value in rows)
    return BeautifulSoup(outer.format(drawn), "html.parser")


GAP = '<span class="missing">Not published</span>'
CARD = facts('<article class="card">{}</article>', [("Institute", "Example"), ("Head", GAP), ("Partners", '<span class="missing na">\u2013</span>'),
                                                    ("Annual budget", "No yearly figure"), ("Staff", GAP)]).article


@pytest.mark.parametrize(("rows", "finding"), [
    ([("Institute", "Example"), ("Not published", "Head; Staff")], None),
    ([("Institute", "Example")], "names []"),
    ([("Institute", "Example"), ("Not published", "Staff; Head")], "names ['Staff', 'Head']"),
    ([("Institute", "Example"), ("Not published", "Head; Annual budget; Staff")], "Annual budget"),
    ([("Not published", "Head; Staff"), ("Institute", "Example")], "not the key facts' last"),
    ([("Head", GAP), ("Not published", "Head; Staff")], "row of their own"),
])
def test_the_heads_last_row_names_what_the_card_reads_as_not_published(rows, finding):
    faults = key_gap_faults(facts('<div class="state-head"><div class="card state-key">{}</div></div>', rows), CARD)
    assert faults == [] if finding is None else any(finding in fault for fault in faults)


def test_a_state_without_gaps_has_no_not_published_row():
    page = facts('<div class="state-head"><div class="card state-key">{}</div></div>', [("Finding", "None")])
    assert key_gap_faults(page, None) == []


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
    named = " ".join(f'<span class="authority" data-authority="b{k}">Authority {k}</span>' for k in range(shown))
    label = "Notifying authorities" if shown > 1 else "Notifying authority"
    acts = f'<ul class="authority-roles"><li data-role="notifying"><span class="authority-role">{label}</span> (proposed): {named}</li></ul>'
    rows = "".join(f'<div class="row" data-row="{label}">{acts if label == "AI Act authorities" else "x"}</div>' for label in labels)
    return BeautifulSoup(f'<main><section id="framework">{rows}</section></main>', "html.parser")


OFFICE, ROLE, LINK, ACTS = "Work with the EU AI Office", "Role under the AI Act", "Link to AI Act authorities", "AI Act authorities"


@pytest.mark.parametrize(("page", "bodies", "institute", "fault"), [
    (([OFFICE, ROLE, LINK, ACTS], 6), 6, {"ai_act_role": {"text": "x"}, "eu_position": {"text": "x"}}, None),
    ((["EU status"],), 0, None, None),
    (([ACTS, ROLE], 1), 1, {"ai_act_role": {"text": "x"}}, "EU framework's rows read"),
    ((["EU status", ACTS], 1), 1, None, "EU framework's rows read"),
    (([ACTS], 2), 3, None, "names 2 bodies, not the 3 on record"),
    ((["EU status"],), 1, None, "have 0 role lists"),
    (([ACTS], 1), 1, {"ai_act_role": {"text": "x"}}, "does not follow the record's ai_act_role"),
])
def test_the_eu_framework_opens_with_the_institute(page, bodies, institute, fault):
    record = {"related_bodies": [{"id": f"b{k}", "kind": "ai_act_authority", "name": f"Authority {k}", "authority_roles": ["notifying"], "designation_state": "proposed"} for k in range(bodies)]}
    faults = framework_order_faults(framework_page(*page), record, institute)
    assert faults == [] if fault is None else len(faults) == 1 and fault in faults[0]


ROW = '<div class="state-functions">{before}<details class="fn-fold" id="fn-x"><summary>Model testing</summary><div class="fn-fold-body">{body}</div></details></div>'


@pytest.mark.parametrize("html, fault", [
    (ROW.format(before='<button class="info">i</button>', body='<details class="quote"><summary>Quote</summary><p>Text</p></details>'), None),
    (ROW.format(before="", body='<p hidden="until-found">Text</p>'), None),
    (ROW.format(before='<button class="cite-group">2,3</button>', body='<p>Text<button class="cite-group">13,14</button></p>'), None),
    (ROW.format(before="<button>Show all evidence</button>", body="<p>Text</p>"), "a control over the evidence rows"),
    (ROW.format(before="", body=""), "opens on no text"),
    (ROW.format(before="", body="<p>Text</p><p hidden>More</p>"), "hides evidence from find-in-page"),
    ('<div class="state-functions"><div class="fn-fold" id="fn-x"><div class="fn-fold-body">Text</div></div></div>', "no native disclosure"),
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
