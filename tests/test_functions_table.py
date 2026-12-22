"""Functions table gate mutations, without starting a browser."""

import copy
import re
from pathlib import Path

import pytest

from scripts import check_page
from page_helpers import and_join


@pytest.fixture
def functions():
    data = {
        "dataset": {"vocabularies": {"function": {
            "testing": {"label": "Testing", "short": "testing", "definition": "Tests models.", "group": "Science"},
            "old": {"label": "Retired", "definition": "Old test.", "group": "Retired", "deprecated": True},
            "advice": {"label": "Advice", "short": "advice", "definition": "Advises government.", "group": "Policy"},
            "research": {"label": "Research", "short": "research", "definition": "Does research.", "group": "Science"},
            "foresight": {"label": "Foresight", "short": "foresight", "definition": "Forecasts.", "group": "Policy"},
            "incidents": {"label": "Incidents", "short": "incidents", "definition": "Responds.", "group": "Policy"},
        }}},
        "jurisdictions": [{"id": "AA", "name": "Alpha", "status": "proposed", "status_since": "2020-01-01"},
                          {"id": "ZZ", "name": "Zulu", "status": "established", "status_since": "2024"}],
        "institutes": [
            {"id": "a", "jurisdiction_id": "AA", "name": "Alpha Institute", "acronym": "AI",
             "functions": [{"code": "testing", "value": "both", "claim_ids": ["am", "aa"]},
                           {"code": "advice", "value": "not_coded", "claim_ids": []},
                           {"code": "research", "value": "activity", "claim_ids": ["ar"]},
                           {"code": "foresight", "value": "not_found", "claim_ids": []},
                           {"code": "incidents", "value": "not_found", "claim_ids": []}],
             "claims": [{"id": "am", "kind": "function", "basis": "mandate", "text": "It shall test."},
                        {"id": "aa", "kind": "function", "basis": "activity", "text": "It tested."},
                        {"id": "ar", "kind": "function", "basis": "activity", "text": "It researched."}]},
            {"id": "z", "jurisdiction_id": "ZZ", "name": "Zulu Institute", "short_name": "ZI",
             "functions": [{"code": "testing", "value": "activity", "claim_ids": ["c"]},
                           {"code": "advice", "value": "mandate", "claim_ids": ["zm"]},
                           {"code": "research", "value": "not_found", "claim_ids": []},
                           {"code": "foresight", "value": "not_found", "claim_ids": []},
                           {"code": "incidents", "value": "not_found", "claim_ids": []}],
             "claims": [{"id": "fact", "kind": "fact", "text": "A separate fact."},
                        {"id": "c", "kind": "function", "basis": "activity", "text": "It tested a model.", "source_ids": ["s"]},
                        {"id": "zm", "kind": "function", "basis": "mandate", "text": "It shall advise."}]},
        ],
        "sources": [{"id": "s", "url": "https://example.org/source", "excerpts": [
            {"text": "We tested model X.", "supports": ["/institutes/1/claims/1/text"]},
            {"text": "It shall test.", "supports": ["/institutes/0/claims/0/text"]},
            {"text": "It tested.", "supports": ["/institutes/0/claims/1/text"]},
            {"text": "It researched.", "supports": ["/institutes/0/claims/2/text"]},
            {"text": "It shall advise.", "supports": ["/institutes/1/claims/2/text"]}]}],
    }
    html = '''<nav class="secnav"><a href="#functions" data-sections="functions testing set-up funding">Compare</a></nav>
    <div class="group"><nav class="group-nav" aria-label="Compare sections"><span class="group-links"><a href="#functions">Functions</a></span></nav>
    <section aria-labelledby="functions"><h2 id="functions">Functions</h2><div id="functions-table">
    <p class="fn-summary">Most common: <span class="fn-name">testing</span><span class="fn-count"> (2 of the 2 institutes listed)</span>, <span class="fn-name">advice</span><span class="fn-count"> (1)</span> and <span class="fn-name">research</span><span class="fn-count"> (1)</span>.</p>
    <span id="hint" class="vh">Scrolls sideways</span>
    <div class="fn-scroll" role="region" tabindex="0" aria-labelledby="functions" aria-describedby="hint">
    <table class="fn-table"><caption class="vh">Functions by institute</caption><colgroup></colgroup><colgroup span="2"></colgroup><colgroup span="3"></colgroup><colgroup></colgroup><thead><tr>
    <th scope="col" rowspan="2">Institute</th><th scope="colgroup" colspan="2">Science</th><th scope="colgroup" colspan="3">Policy</th><td class="fn-pad" aria-hidden="true"></td>
    </tr><tr>
    <th scope="col" data-code="testing"><abbr class="g" tabindex="0" aria-description="Testing: Tests models.">Testing</abbr></th>
    <th scope="col" data-code="research"><abbr class="g" tabindex="0" aria-description="Research: Does research.">Research</abbr></th>
    <th scope="col" data-code="advice" class="fn-group-start"><abbr class="g" tabindex="0" aria-description="Advice: Advises government.">Advice</abbr></th>
    <th scope="col" data-code="foresight"><abbr class="g" tabindex="0" aria-description="Foresight: Forecasts.">Foresight</abbr></th>
    <th scope="col" data-code="incidents"><abbr class="g" tabindex="0" aria-description="Incidents: Responds.">Incidents</abbr></th><td class="fn-pad" aria-hidden="true"></td>
    </tr></thead>
    <tbody><tr class="fn-group"><th scope="rowgroup">Established</th><td class="fn-column fn-group-first" data-code="testing" aria-hidden="true"></td><td class="fn-column" data-code="research" aria-hidden="true"></td><td class="fn-column fn-group-start" data-code="advice" aria-hidden="true"></td><td class="fn-column" data-code="foresight" aria-hidden="true"></td><td class="fn-column" data-code="incidents" aria-hidden="true"></td><td class="fn-pad" aria-hidden="true"></td></tr>
    <tr data-institute="z"><th scope="row"><a class="g" tabindex="0" aria-description="Zulu Institute" href="{Z}">Zulu</a></th>
    <td data-code="testing" data-value="activity"><button type="button" class="fn-cell" aria-label="Zulu, Testing: Active" aria-expanded="false" aria-controls="detail-z"><span class="fn-mark fn-activity" aria-hidden="true"></span></button></td>
    <td data-code="research" data-value="not_found"><span class="vh">not found</span></td>
    <td data-code="advice" data-value="mandate" class="fn-group-start"><button type="button" class="fn-cell" aria-label="Zulu, Advice: Assigned" aria-expanded="false" aria-controls="detail-z"><span class="fn-mark fn-mandate" aria-hidden="true"></span></button></td>
    <td data-code="foresight" data-value="not_found"><span class="vh">not found</span></td>
    <td data-code="incidents" data-value="not_found"><span class="vh">not found</span></td><td class="fn-pad" aria-hidden="true"></td></tr>
    </tbody><tbody><tr class="fn-group"><th scope="rowgroup">Proposed</th><td class="fn-column fn-group-first" data-code="testing" aria-hidden="true"></td><td class="fn-column" data-code="research" aria-hidden="true"></td><td class="fn-column fn-group-start" data-code="advice" aria-hidden="true"></td><td class="fn-column" data-code="foresight" aria-hidden="true"></td><td class="fn-column" data-code="incidents" aria-hidden="true"></td><td class="fn-pad" aria-hidden="true"></td></tr>
    <tr data-institute="a"><th scope="row"><a class="g" tabindex="0" aria-description="Alpha Institute" href="{A}">Alpha</a></th>
    <td data-code="testing" data-value="both"><button type="button" class="fn-cell" aria-label="Alpha, Testing: Active" aria-expanded="false" aria-controls="detail-a"><span class="fn-mark fn-activity" aria-hidden="true"></span></button></td>
    <td data-code="research" data-value="activity"><button type="button" class="fn-cell" aria-label="Alpha, Research: Active" aria-expanded="false" aria-controls="detail-a"><span class="fn-mark fn-activity" aria-hidden="true"></span></button></td>
    <td data-code="advice" data-value="not_coded" class="fn-group-start"><span class="vh">not yet coded</span></td>
    <td data-code="foresight" data-value="not_found"><span class="vh">not found</span></td>
    <td data-code="incidents" data-value="not_found"><span class="vh">not found</span></td><td class="fn-pad" aria-hidden="true"></td></tr>
    </tbody></table></div>
    <ul class="fn-legend fn-desktop-only" role="list"><li data-value="activity">Active</li><li data-value="mandate">Assigned</li><li data-value="not_found">Blank: not found in public texts, which may not cover all of an institute's work</li><li data-value="not_coded">not yet coded</li></ul>
    <div class="section-foot"><details class="more quiet prose-panel fn-how"><summary>How this is coded</summary>
    <p class="small fn-use fn-desktop-only">Select a mark to see the quote and source.</p>
    <p class="small fn-use fn-phone-only">Select a country's row to see its functions, then a function for its quote and source.</p>
    <p class="small">We record quoted public texts.</p>
    <p class="small fn-provisional">Functions may still be added, merged or renamed.</p></details><span class="section-foot-actions"><a class="standalone section-dl dl-text" href="data/functions.csv" download="functions.csv"><span class="vh">Download functions (CSV)</span><span class="dl-format" aria-hidden="true">CSV</span></a></span></div>
    </div></section></div>'''.replace('{Z}', check_page.state_href("ZZ")).replace('{A}', check_page.state_href("AA"))
    return data, html


def test_functions_structure_keeps_unanimous_not_found_columns(functions):
    data, html = functions
    assert check_page.functions_structure(html, data) == []
    assert [i["id"] for i in check_page.function_rows(data)] == ["z", "a"]


@pytest.mark.parametrize("day, label", [("2024", "2024"), ("2024-11", "Nov 2024"), ("2024-11-20", "20 Nov 2024")])
def test_grid_control_names_since_as_the_source_dates_it(functions, day, label):
    data, html = functions
    data = copy.deepcopy(data)
    data["sources"][0]["published"] = day
    next(row for row in next(i for i in data["institutes"] if i["id"] == "z")["functions"] if row["code"] == "testing")["since"] = day
    assert any("coded control/name differs" in e for e in check_page.functions_structure(html, data))
    for old, new in (("Zulu, Testing: Active", "Zulu, Testing: Active since " + label), ("Zulu, Advice: Assigned", "Zulu, Advice: Assigned " + label),
                     ("Alpha, Research: Active", "Alpha, Research: Active since " + label)):
        html = html.replace(f'aria-label="{old}"', f'aria-label="{new}"')
    html = html.replace('aria-label="Alpha, Testing: Active"', 'aria-label="Alpha, Testing: Active since ' + label + ', assigned ' + label + '"')
    for row in next(i for i in data["institutes"] if i["id"] == "a")["functions"]:
        if row["value"] in ("activity", "both"):
            row["since"] = day
    assert check_page.functions_structure(html, data) == []


@pytest.mark.parametrize("day, label", [(None, "Active since 1999"), ("2022", "Active since 1999, assigned 2022"),
                                        ("2022-06", "Active since 1999, assigned Jun 2022"), ("2022-06-14", "Active since 1999, assigned 14 Jun 2022")])
def test_grid_control_names_its_status_line_from_bound_sources(functions, day, label):
    """A grid cell's name is its status line (round 6): the earliest dated live work, then the earliest dated assigning text, each as
    its own bound source dates it; one entry gives its own date."""
    data, html = functions
    data = copy.deepcopy(data)
    data["sources"].append({"id": "mandate", "published": day, "excerpts": [data["sources"][0]["excerpts"].pop(1)]})
    institute = next(i for i in data["institutes"] if i["id"] == "a")
    next(c for c in institute["claims"] if c["id"] == "am")["source_ids"] = ["s", "mandate"]
    data["sources"][0]["published"] = "1999"
    row = next(row for row in institute["functions"] if row["code"] == "testing")
    row["since"] = "1999"
    assert check_page.expected_evidence_status(row, check_page.function_quotes(data)) == label.replace(",", "")
    for old, new in (("Alpha, Testing: Active", "Alpha, Testing: " + label), ("Alpha, Research: Active", "Alpha, Research: Active since 1999"),
                     ("Zulu, Testing: Active", "Zulu, Testing: Active since 1999"), ("Zulu, Advice: Assigned", "Zulu, Advice: Assigned 1999")):
        html = html.replace(f'aria-label="{old}"', f'aria-label="{new}"')
    assert check_page.functions_structure(html, data) == []
    assert any("coded control/name differs" in e for e in check_page.functions_structure(html.replace("Testing: Active since 1999", "Testing: Active since 2000"), data))


def test_functions_structure_rejects_an_unmarked_summary(functions):
    data, html = functions
    plain = re.sub(r'<span class="fn-(?:name|count)">([^<]*)</span>', r"\1", html)
    assert plain != html
    assert "Functions summary must mark each function name (.fn-name) and its count (.fn-count)" in check_page.functions_structure(plain, data)



@pytest.mark.parametrize("old, new", [
    ('<span class="fn-name">advice</span>', "advice"),
    ('<span class="fn-count"> (1)</span> and', " (1) and"),
])
def test_functions_structure_rejects_one_unmarked_name_or_count(functions, old, new):
    data, html = functions
    assert old in html
    assert "Functions summary must mark each function name (.fn-name) and its count (.fn-count)" in check_page.functions_structure(html.replace(old, new, 1), data)


def test_functions_structure_rejects_a_missing_vocabulary_column(functions):
    from bs4 import BeautifulSoup

    data, html = functions
    soup = BeautifulSoup(html, "html.parser")
    for cell in soup.select('.fn-table [data-code="incidents"]'):
        cell.decompose()
    soup.select_one('th[scope="colgroup"][colspan="3"]')["colspan"] = "2"
    soup.select_one('colgroup[span="3"]')["span"] = "2"
    assert "Functions columns/order differ" in check_page.functions_structure(str(soup), data)


def test_functions_desktop_missing_function_uses_uncoded_value(functions):
    data, html = functions
    data = copy.deepcopy(data)
    institute = next(i for i in data["institutes"] if i["id"] == "a")
    institute["functions"] = [row for row in institute["functions"] if row["code"] != "advice"]
    assert check_page.functions_structure(html, data) == []


def test_function_rows_order_by_year_then_name_then_id(functions):
    data, _ = functions
    data = copy.deepcopy(data)
    data["jurisdictions"] += [
        {"id": "BB", "name": "Beta", "status": "established", "status_since": "2024-12-31"},
        {"id": "CC", "name": "Later", "status": "established", "status_since": "2025"},
    ]
    data["institutes"] += [{"id": "b2", "jurisdiction_id": "BB"}, {"id": "b1", "jurisdiction_id": "BB"}, {"id": "c", "jurisdiction_id": "CC"}]
    assert [i["id"] for i in check_page.function_rows(data)] == ["b1", "b2", "z", "c", "a"]


@pytest.mark.parametrize(("old", "new", "finding"), [
    ('data-value="activity"', 'data-value="mandate"', "value counts"),
    ('<colgroup span="2"></colgroup>', '<colgroup span="3"></colgroup>', "column groups"),
    ('aria-label="Zulu, Testing: Active"', 'aria-label="ZI, Testing: Active"', "coded control/name"),
    ('aria-label="Alpha, Testing: Active"', 'aria-label="Alpha, Testing: active"', "coded control/name"),
    ('aria-description="Testing: Tests models."', 'aria-description="Wrong test."', "function label/test"),
    ('aria-description="Zulu Institute"', 'aria-description="Wrong institute"', "row name/institute tip"),
    ('aria-description="Zulu Institute"', 'aria-description="Zulu Institute (planned)"', "status word in row tip"),
    ('<th scope="rowgroup">', '<th scope="rowgroup" colspan="5">', "group scope/span"),
    ('<td class="fn-column" data-code="research" aria-hidden="true"></td>', '', "block band columns/order"),
    ('>Zulu</a>', '>Zulu (2 of 5)</a>', "row name/institute tip"),
    (f'href="{check_page.state_href("ZZ")}">Zulu', 'href="#c-zz">Zulu', "row name does not lead to its state page"),
    ('Proposed</th>', 'Pending</th>', "status blocks"),
    ('Proposed</th>', 'Planned</th>', "status blocks"),
    ('<table class="fn-table">', '<h3>Proposed</h3><table class="fn-table">', "labels contain a status word"),
    ('<table class="fn-table">', '<div class="fn-phone-block"><h3>Proposed</h3></div><table class="fn-table">', "labels contain a status word"),
    ('<li data-value="not_coded">not yet coded</li>', '', "legend differs"),
    ('<tr data-institute="z">', '<tr data-institute="a">', "rows/order"),
    ('fn-mark fn-activity', 'fn-mark fn-both', "mark differs"),
    ('<span class="fn-name">testing</span>', '<span class="fn-name">Zulu Institute</span>', "summary facts"),
    ('<div id="functions-table">', '<div id="functions-table"><p>It does this (active).</p>', "status word alone in parentheses"),
    ('<div id="functions-table">', '<div id="functions-table"><p class="fn-blank">Old caveat.</p>', "obsolete lede or blank"),
    ("Blank: not found in public texts, which may not cover all of an institute's work", 'Blank: no public text found', "legend differs"),
    ("Blank: not found in public texts, which may not cover all of an institute's work", 'Blank: it may still be done', "legend differs"),
    ('Functions may still be added, merged or renamed.', '', "provisional line"),
    ('We record quoted public texts.', 'We record quoted public texts. Functions may still be added, merged or renamed.', "caveat on the list repeated"),
    ('<tbody>', '<tbody><tr class="fn-detail-row"><td>We tested model X.</td></tr>', "quote was pre-rendered"),
])
def test_functions_structure_rejects_mutations(functions, old, new, finding):
    data, html = functions
    assert old in html
    assert any(finding in e for e in check_page.functions_structure(html.replace(old, new), data))


@pytest.mark.parametrize("suffix", ["planned", "proposed", "exploring", "announced", "PLANNED"])
def test_functions_status_suffix_is_hidden_in_both_forms(functions, functions_phone, suffix):
    data, desktop = functions
    data = copy.deepcopy(data)
    for institute in data["institutes"]:
        institute["name"] += f" ({suffix})"
    # The hand-written displays still contain the full institute name, without the recorded suffix.
    assert check_page.functions_structure(desktop, data) == []
    assert check_page.functions_phone_structure(functions_phone[1], data) == []


@pytest.mark.parametrize(("name", "shown"), [
    ("Institute (ISI) (Proposed)", "Institute (ISI)"),
    ("Institute (ISI)", "Institute (ISI)"),
    ("Institute (planned research)", "Institute (planned research)"),
    ("Institute (planned) branch", "Institute (planned) branch"),
    ("Institute announced", "Institute announced"),
])
def test_function_display_name_preserves_everything_except_trailing_status(name, shown):
    assert check_page.function_display_name({"name": name, "short_name": "Short", "acronym": "I"}) == shown


def test_function_quote_oracle_uses_original_indices_and_requires_one_binding(functions):
    data, _ = functions
    assert check_page.function_quotes(data)["c"]["excerpt"]["text"] == "We tested model X."
    broken = copy.deepcopy(data)
    broken["sources"][0]["excerpts"][0]["supports"] = ["/institutes/1/claims/0/text"]
    with pytest.raises(ValueError, match="expected one bound quote, got 0"):
        check_page.function_quotes(broken)
    broken = copy.deepcopy(data)
    broken["sources"][0]["excerpts"] *= 2
    with pytest.raises(ValueError, match="expected one bound quote, got 2"):
        check_page.function_quotes(broken)


@pytest.mark.parametrize(("values", "expected"), [
    ([15, 13, 12, 11], "Most common: a (15 of the 15 institutes listed), b (13) and c (12)."),
    ([15, 13, 12, 12], "Most common: a (15 of the 15 institutes listed) and b (13)."),
    ([15, 12, 12, 12], "Most common: a (15 of the 15 institutes listed)."),
    ([12, 12, 12, 12], "Most common: a, b, c and d (each 12 of the 15 institutes listed)."),
    ([12, 12, 12, 0], "Most common: a (12 of the 15 institutes listed), b (12) and c (12)."),
    ([0, 1, 1, 2], "Most common: d (2 of the 15 institutes listed), b (1) and c (1)."),
    ([0, 0, 0, 0], ""),
])
def test_function_summary_keeps_vocabulary_order_and_whole_ties(values, expected):
    vocab = {code: {"short": code} for code in "abcd"}
    assert check_page.function_summary(vocab, dict(zip(vocab, values)), 15) == expected


# B. Hand-worked group endpoints: a 60px lean over 60*sqrt(3) height, with a 1px head rule.
def test_functions_structure_keeps_a_group_coded_nowhere(functions):
    """A group with uncoded and not-found functions stays visible and is absent from the summary."""
    data, html = functions
    data = copy.deepcopy(data)
    next(r for r in data["institutes"][1]["functions"] if r["code"] == "advice")["value"] = "not_coded"
    mandate = '<td data-code="advice" data-value="mandate" class="fn-group-start"><button type="button" class="fn-cell" aria-label="Zulu, Advice: Assigned" aria-expanded="false" aria-controls="detail-z"><span class="fn-mark fn-mandate" aria-hidden="true"></span></button></td>'
    assert mandate in html
    html = (html.replace(mandate, '<td data-code="advice" data-value="not_coded" class="fn-group-start"><span class="vh">not yet coded</span></td>')
            .replace('<td data-code="advice">1</td>', '<td data-code="advice">0</td>')
            .replace('<span class="fn-count"> (2 of the 2 institutes listed)</span>, <span class="fn-name">advice</span><span class="fn-count"> (1)</span> and',
                     '<span class="fn-count"> (2 of the 2 institutes listed)</span> and'))
    assert check_page.functions_structure(html, data) == []


def test_function_rows_put_an_undated_status_last_in_its_block(functions):
    """A record without status_since (an edge the card-grid gate exercises) sorts after the dated ones, never fails."""
    data, _ = functions
    data = copy.deepcopy(data)
    for j in data["jurisdictions"]:
        j.setdefault("status_since", "2024-01-01")
    data["jurisdictions"][0].pop("status_since")
    assert [i["id"] for i in check_page.function_rows(data)] == ["z", "a"]


@pytest.mark.parametrize(("text", "expected"), [
    ("The institute is doing it (active).", ["(active)"]),
    ("The government gives it the function (ASSIGNED).", ["(ASSIGNED)"]),
    ("It does it ( active ) and is tasked with it (assigned).", ["( active )", "(assigned)"]),
    ("Active: it does the work. Assigned: the law gives it the function.", []),
    ("It has a role (assigned by law) and staff (active since at least 2024).", []),
    ("(active)", []),
    ("A heading. (Assigned).", []),
    ("(active)\nA separate sentence.", []),
])
def test_function_copy_parenthesised_status_rule(text, expected):
    from scripts.reader_text import status_parentheses

    assert status_parentheses(text) == expected


def test_function_copy_reader_rule_covers_prose_and_masks_evidence():
    from scripts.reader_text import check_reader_text

    data = {
        "dataset": {
            "definition": "It does the work (active).",
            "vocabularies": {"function": {"testing": {"definition": "The law assigns it (assigned)."}}},
        },
        "jurisdictions": [{"id": "AA", "claims": [
            {"text": 'It reports "We do it (active)." and is tasked with it (assigned).'},
        ]}],
        "sources": [{"title": "Doing it (active)", "excerpts": [
            {"text": "We do it (assigned).", "gloss": "A translated description (active)."},
        ]}],
    }
    errors = [error for error in check_reader_text(data) if "parenthesised status" in error]
    assert errors == [
        "/dataset/definition: reword parenthesised status '(active)' as a plain sentence",
        "/dataset/vocabularies/function/testing/definition: reword parenthesised status '(assigned)' as a plain sentence",
        "/jurisdictions/0/claims/0/text: reword parenthesised status '(assigned)' as a plain sentence",
        "/sources/0/excerpts/0/gloss: reword parenthesised status '(active)' as a plain sentence",
    ]


def test_function_copy_status_rule_reads_only_fn_copy_strings():
    from scripts.reader_text import functions_copy_errors

    html = r'''<script>
    var other = "Elsewhere it does work (active).";
    var FN_COPY = {
      intro: "Which of {count} functions it does (active).",
      how: 'The institute does it (assigned).',
      escaped: "It does work \u0028active\u0029.",
      label: "(assigned)",
      plain: "Active: a public text reports the institute doing it."
    };
    </script>'''
    assert functions_copy_errors(html) == [
        "FN_COPY.intro: reword parenthesised status '(active)' as a plain sentence",
        "FN_COPY.how: reword parenthesised status '(assigned)' as a plain sentence",
        "FN_COPY.escaped: reword parenthesised status '(active)' as a plain sentence",
    ]
    assert functions_copy_errors('<p>Elsewhere it does work (active).</p>') == []


@pytest.fixture
def functions_phone(functions):
    """Hand-written phone projection: all five values, two unanimous not-found codes and two status blocks."""
    data, _ = functions
    html = '''<section aria-labelledby="functions"><h2 id="functions">Functions</h2><div id="functions-table">
    <div class="fn-phone"><div class="fn-phone-head"><span></span><span><span class="fn-group-label fn-label-full">Science</span><span class="fn-group-label fn-label-short">Science</span></span><span><span class="fn-group-label fn-label-full">Policy</span><span class="fn-group-label fn-label-short">Policy</span></span></div>
    <div class="fn-phone-block"><h3>Established</h3><ul role="list"><li data-institute="z"><div class="row-head">
    <button type="button" class="fn-phone-row" aria-label="Zulu, Zulu Institute: show functions" aria-expanded="false" aria-controls="fn-phone-detail-z"></button><span class="fn-phone-country"><a class="row-name" href="{Z}">Zulu</a></span><span class="fn-pips" aria-hidden="true"><span class="fn-mark fn-activity fn-pip" aria-hidden="true"></span><span class="fn-mark fn-not_found fn-pip" aria-hidden="true"></span></span><span class="fn-pips" aria-hidden="true"><span class="fn-mark fn-mandate fn-pip" aria-hidden="true"></span><span class="fn-mark fn-not_found fn-pip" aria-hidden="true"></span><span class="fn-mark fn-not_found fn-pip" aria-hidden="true"></span></span></div>
    </li></ul></div>
    <div class="fn-phone-block"><h3>Proposed</h3><ul role="list"><li data-institute="a"><div class="row-head">
    <button type="button" class="fn-phone-row" aria-label="Alpha, Alpha Institute: show functions" aria-expanded="false" aria-controls="fn-phone-detail-a"></button><span class="fn-phone-country"><a class="row-name" href="{A}">Alpha</a></span><span class="fn-pips" aria-hidden="true"><span class="fn-mark fn-activity fn-pip" aria-hidden="true"></span><span class="fn-mark fn-activity fn-pip" aria-hidden="true"></span></span><span class="fn-pips" aria-hidden="true"><span class="fn-mark fn-not_coded fn-pip" aria-hidden="true"></span><span class="fn-mark fn-not_found fn-pip" aria-hidden="true"></span><span class="fn-mark fn-not_found fn-pip" aria-hidden="true"></span></span></div>
    </li></ul></div></div>
    <ul class="fn-legend fn-phone-only" role="list"><li data-value="activity"><span class="fn-mark fn-activity fn-pip" aria-hidden="true"></span>Active</li><li data-value="mandate"><span class="fn-mark fn-mandate fn-pip" aria-hidden="true"></span>Assigned</li><li data-value="not_found"><span class="fn-mark fn-not_found fn-pip" aria-hidden="true"></span>Not found in public texts, which may not cover all of an institute's work</li><li data-value="not_coded"><span class="fn-mark fn-not_coded fn-pip" aria-hidden="true"></span>not yet coded</li></ul>
    </div></section>'''.replace('{Z}', check_page.state_href("ZZ")).replace('{A}', check_page.state_href("AA"))
    return data, html


def test_functions_phone_structure_accepts_groups_values_and_row_order(functions_phone):
    data, html = functions_phone
    assert check_page.functions_phone_structure(html, data) == []


def test_function_group_labels_keep_unknown_names():
    import json
    import subprocess

    expected = {"Testing and science": "Testing and science", "Rules": "Rules and standards", "Informing government": "Informing government", "Ecosystem": "Ecosystem and adoption",
                "Other and new": "Other and new", "constructor": "constructor", "__proto__": "__proto__"}
    source = (Path(__file__).resolve().parents[1] / "site/index.html").read_text()
    helpers = source[source.index("  var FN_GROUP_LABELS ="):source.index("  function fnCoded(")]
    result = subprocess.run(["node", "-e", helpers + "console.log(JSON.stringify(" + json.dumps(list(expected)) + ".map(fnGroupName)));"],
                            capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == list(expected.values())
    assert [check_page.fn_group_name(group) for group in expected] == list(expected.values())


@pytest.mark.parametrize("first, second, first_label, second_label", [
    ("Testing and science", "Rules", "Testing and science", "Rules and standards"),
    ("Informing government", "Ecosystem", "Informing government", "Ecosystem and adoption"),
])
def test_function_group_labels_in_desktop_and_phone_heads(functions, functions_phone, first, second, first_label, second_label):
    for (data, html), check in ((functions, check_page.functions_structure), (functions_phone, check_page.functions_phone_structure)):
        data = copy.deepcopy(data)
        for entry in data["dataset"]["vocabularies"]["function"].values():
            entry["group"] = {"Science": first, "Policy": second}.get(entry["group"], entry["group"])
        html = html.replace(">Science<", ">" + first_label + "<").replace(">Policy<", ">" + second_label + "<")
        for label in (first_label, second_label):  # the phone head's short form prints "&" for "and"
            html = html.replace('fn-label-short">' + label + "<", 'fn-label-short">' + label.replace(" and ", "\u00a0& ") + "<")
        assert check(html, data) == []
        assert any("groups/order" in error or "group heads/order" in error for error in check(html.replace(">" + first_label + "<", ">Wrong group<"), data))


def test_evidence_renderer_status_lines_and_entries():
    """The one evidence renderer (round 6): a status line's word and dates (one entry dates the line and carries no date itself,
    item 36); entries in generated order, a kind label above each group where both stand, three recent reports of work and the
    earlier ones behind one counted fold, each entry's date its line's key, and the lead marked for the hover."""
    import subprocess

    source = (Path(__file__).resolve().parents[1] / 'site/index.html').read_text()
    renderer = source[source.index('  // One evidence renderer (owner, 17 Dec 2026'):source.index("  // The functions fold table (owner, 16, 17")]
    renderer += source[source.index('  // A date once (owner, 16 Dec 2026, item 36'):source.index('  function fnEntry(')]
    renderer += source[source.index('  // A short view (a hover card'):source.index("  // A state page's card reads the row's own opened evidence")]
    renderer += source[source.index('  var FN_EARLIER'):source.index('  // Testing and access, one home')]
    renderer += source[source.index('  function separated('):source.index('\n  }\n', source.index('  function separated(')) + 4]
    dates = source[source.index('  var MON ='):source.index('  // A date inside running text')]
    script = """
const assert=require('node:assert/strict');
function el(tag,cls='',text='') {
  const node={tag,className:cls||'',children:[],dataset:{},attrs:{},open:false,text:text||'',
    setAttribute(k,v){this.attrs[k]=v;},
    appendChild(n){if(n.tag==='#fragment')this.children.push(...n.children);else this.children.push(n);return n;},
    get textContent(){return this.text+this.children.map(n=>n.textContent).join('');},
    set textContent(t){this.children=[];this.text=t;},
    querySelectorAll(sel){return walk(this).filter(n=>n.className.split(' ').includes(sel.slice(1)));}};
  node.classList={add(...xs){node.className=[node.className,...xs].filter(Boolean).join(' ');},contains(x){return node.className.split(' ').includes(x);}};
  return node;
}
function walk(node){return node.children.flatMap(n=>[n,...walk(n)]);}
const document={createTextNode:t=>el('#text','',t),createDocumentFragment:()=>el('#fragment')};
const sepGap=()=>el('span','sep-gap',' '), STATE_WORDS={read:'Checked: '}, EU_ROLE={both:'Active',activity:'Active',mandate:'Assigned',not_found:'Not found',not_coded:'Not yet coded'};
const fnCoded=value=>['mandate','activity','both'].includes(value), fnMark=value=>el('span','fn-mark fn-pip fn-'+value);
const fnEntry=(id,cite,preview,undated)=>el('div','entry','['+id+']'), FOLD_MIN=2, foldOpen=(total,open)=>total-open>=FOLD_MIN?open:total;
const ENTRY_DAYS={},CLAIM_INDEX={a:{claim:{basis:'activity'},excerpts:[{source:{published:'2024-11-20'}}]},m:{claim:{basis:'mandate'},excerpts:[{source:{}}]},
  m2:{claim:{basis:'mandate'},excerpts:[{source:{published:'2022-06-15'}}]},m3:{claim:{basis:'mandate'},excerpts:[{source:{published:'2024-03'}}]},
  expired:{claim:{basis:'activity',expired:true},excerpts:[{source:{published:'2020'}}]}};
DATES
RENDERER
const said=node=>node.textContent.replace(/\\s+/g,' ').trim();
for(const [row,status] of [
  [{value:'mandate',claim_ids:['m2']},'Assigned 15 Jun 2022'],
  [{value:'mandate',claim_ids:['m3']},'Assigned Mar 2024'],
  [{value:'mandate',claim_ids:['m']},'Assigned'],
  [{value:'activity',claim_ids:['a'],since:'2024-11-20'},'Active since 20 Nov 2024'],
  [{value:'both',claim_ids:['m2','m3','a'],since:'2024-11-20',assigned:'2022-06-15'},'Active since 20 Nov 2024 assigned 15 Jun 2022'],
  [{value:'both',claim_ids:['m2','a'],since:null,assigned:'2022-06-15'},'Active assigned 15 Jun 2022'],
  [{value:'both',claim_ids:['m2','expired'],assigned:'2022-06-15'},'Active 15 Jun 2022'],
  [{value:'not_found',claim_ids:[]},'Not found']
]) {
  assert.equal(said(evStatus(row)),status);
  const lines=evEntries(row,null).filter(l=>l.node.className.includes('ev-entry')).map(l=>l.node);
  const only=!!evOnlyDate(row);
  lines.forEach(line=>{const day=CLAIM_INDEX[line.children[1].dataset.claim].excerpts[0].source.published; assert.equal(line.children[0].textContent,only||!day?'':fmtDate(day));});
}
// A short view leaves out the date its status line gives, and only that date.
for(const [lead,assigned,shown] of [['m2','2022-06-15',''],['m3','2022-06-15','Mar 2024'],['a','2022-06-15',''],['expired','2022-06-15','2020']]) {
  const row={value:'both',claim_ids:['m2','m3','a','expired'],since:'2024-11-20',assigned,lead};
  assert.equal(evEntryLine(row,lead,null,true).children[0].textContent,shown);
  assert.equal(evEntryLine(row,lead,null,false).children[0].textContent,fmtDate(CLAIM_INDEX[lead].excerpts[0].source.published));
}
assert.equal(evStatusText({value:'both',claim_ids:['m2','a'],since:'2024-11-20',assigned:'2022-06-15'}),'Active since 20 Nov 2024, assigned 15 Jun 2022');
// One list, newest first, whatever an entry's kind: a month after the days it holds, undated last, ties in the row's own order.
const published={m:'2024-05-01',a1:'2025-03-09',a2:'2025-03',m2:'2023',a3:'2025-03-09',a4:'2024-06',a5:undefined};
Object.keys(published).forEach(id=>CLAIM_INDEX[id]={claim:{basis:id[0]==='m'?'mandate':'activity',expired:id==='a4'},excerpts:[{source:{published:published[id]}}]});
for(const [ids,want] of [[['m','a1'],['a1','m']],[['m','m2','a2','a1'],['a1','a2','m','m2']],[['m','m2','a5','a2','a4','a3','a1'],['a3','a1','a2','a4','m','m2','a5']]]) {
  const out=evEntries({value:'both',claim_ids:ids,since:'2025',lead:'m'},null).map(l=>l.node), folding=ids.length-3>=2; // a fold hides two entries or more, never one
  const entries=nodes=>nodes.filter(n=>n.className.includes('ev-entry')).map(n=>n.children[1].dataset.claim), folds=out.filter(n=>n.className.includes('fn-earlier'));
  assert.deepEqual(entries(out),folding?want.slice(0,3):want);
  assert.equal(out.length,entries(out).length+folds.length); // no label between the entries
  assert.deepEqual(walk({children:out}).filter(n=>n.className.includes('ev-lead')).map(n=>n.children[1].dataset.claim),['m']);
  assert.equal(folds.length,folding?1:0);
  if(folding) {
    const fold=folds[0]; assert.equal(fold.tag,'details'); assert.equal(fold.open,false); assert.equal(out.at(-1),fold);
    assert.equal(fold.children[0].textContent,'Show earlier entries ('+(ids.length-3)+')');
    assert.deepEqual(entries(fold.children.slice(1)),want.slice(3));
  }
}
""".replace('DATES', dates).replace('RENDERER', renderer)
    result = subprocess.run(['node', '-'], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr[-2000:]


def test_only_the_renderer_makes_evidence_markup():
    """One renderer for every view (owner, 17 Dec 2026, answers 70 to 73): the elements that carry a function's evidence (status
    lines, blocks, lines, entries, the earlier fold) are made only inside it. A state page's hover card for a cell with
    no block writes that cell's own word as its status line; everything else it shows is cloned from the saved rows."""
    import re

    source = (Path(__file__).resolve().parents[1] / "site/index.html").read_text()
    renderer = (source.index("  // One evidence renderer (owner, 17 Dec 2026"), source.index("  // The functions fold table (owner, 16, 17"))
    card = (source.index("  function stateCellCard("), source.index("  function bindArrow("))
    evidence = {"ev-status", "ev-word", "ev-actor", "ev-head", "ev-line", "ev-entry", "fn-claim", "fn-earlier"}  # not the layout boxes (ev-tray, ev-lines)
    made = [(m.start(), set(" ".join(re.findall(r'"([^"]*)"', m.group(2))).split() if m.group(2) else m.group(1).split()) & evidence)
            for m in re.finditer(r'el\("[a-z0-9]+", "([^"]*)"|classList\.add\(("[^)]*)\)', source)]
    outside = [(source.count("\n", 0, at) + 1, sorted(classes)) for at, classes in made
               if classes and not renderer[0] <= at < renderer[1] and not (card[0] <= at < card[1] and classes <= {"ev-status", "ev-word"})]
    assert outside == []
    assert {"ev-line", "fn-claim", "ev-status"} <= set().union(*(classes for at, classes in made if renderer[0] <= at < renderer[1]))


def test_function_entries_use_bound_dates_card_citations_and_assignment_marker():
    """The bound source may follow another citation; preview and opened entries share this renderer."""
    import subprocess

    source = (Path(__file__).resolve().parents[1] / 'site/index.html').read_text()
    helpers = source[source.index('  function sepGap('):source.index('  // One footer for full records')]
    helpers += source[source.index('  function quoteOnSourceLine('):source.index('  function shownLead(')]
    helpers += source[source.index('  function claimBlock('):source.index('  // Keep the generated finding')]
    helpers += source[source.index('  // A date once (owner, 16 Dec 2026, item 36'):source.index('  // The main grid\'s cell card (evCard)')]
    helpers += source[source.index('  var MON ='):source.index('  // A date inside running text')]
    helpers += source[source.index('  function dated('):source.index('  function nonbreakingDates(')]
    helpers += source[source.index('  function citations('):source.index('  // None-identified entries')] + and_join(source)
    helpers += source[source.index('  function fieldCitations('):source.index('  // The Status row value')]
    script = """
const assert=require('node:assert/strict');
let STATE_PAGES=false;
function el(tag,cls='',text='') {
  const node={tag,className:cls||'',children:[],dataset:{},attrs:{},open:false,
    setAttribute(k,v){this.attrs[k]=v;},
    appendChild(n){if(n.tag==='#fragment')this.children.push(...n.children);else this.children.push(n);return n;},
    insertBefore(n,before){this.children.splice(this.children.indexOf(before),0,n);},
    set textContent(t){this.children=[];this.text=t;},
    get textContent(){return (this.text||'')+this.children.map(n=>n.textContent).join('');},
    get childNodes(){return this.children;}, get firstChild(){return this.children[0];},
    querySelector(selector){return walk(this).find(n=>selector==='summary'?n.tag==='summary':n.className.split(' ').includes(selector.slice(1)));}};
  node.textContent=text;
  node.classList={add(...xs){node.className=[node.className,...xs].filter(Boolean).join(' ');}};
  return node;
}
function walk(node){return node.children.flatMap(n=>[n,...walk(n)]);}
const document={createTextNode:t=>el('#text','',t),createDocumentFragment:()=>el('#fragment')};
const claimSentence=(c,t)=>{const line=el('span','claim-text running-text');line.appendChild(document.createTextNode(t));return line;}, claimFields=()=>['text'];
const quoteLanguages=()=>[], quoteLabel=()=> 'Quote', QUOTE_LABEL='Quote', hostOf=url=>new URL(url).hostname;
const rereadTail=(node,s)=>{assert.equal(s.excerpts.length,1);if(s.excerpts[0].failed){node.appendChild(sepGap());node.appendChild(el('span','reread-tail','Source offline'));return true;}return false;};
const sourceHref=s=>s.url, linkedHost=s=>hostOf(sourceHref(s));
const archiveCopy=(node,s)=>{if(s.archive_url){node.appendChild(sepGap());node.appendChild(el('span','archive-copy','archived copy'));}};
const S={other:{id:'other',publisher:'Other Publisher',title:'Other source',url:'https://example.org/other',published:'1999'},
  bound:{id:'bound',publisher:'Bound Publisher',title:'Original title',title_en:'Source title',url:'https://example.org/bound',archive_url:'https://example.org/archive'},
  later:{id:'later',publisher:'Later Publisher',title:'Later assignment',url:'https://example.org/later',published:'2025'}};
const ENTRY_DAYS={},CLAIM_INDEX={a:{claim:{id:'a',basis:'activity',text:'It ran tests.',source_ids:['other','bound','later'],citations:{text:['other','bound','other']}},excerpts:[{source:S.bound,excerpt:{text:'Quote',failed:true}}]},
  m:{claim:{id:'m',basis:'mandate',text:'It shall test.',source_ids:['other','bound'],citations:{text:['other','bound']}},excerpts:[{source:S.bound,excerpt:{text:'Task',failed:true}}]},
  m2:{claim:{id:'m2',basis:'mandate'},excerpts:[{source:S.later,excerpt:{text:'Later task'}}]}};
HELPERS
const order=['later','other','bound'], cite=citations(S,order.slice(),true);
// Every view gives an entry's date as its source does (round 6, one date form).
for(const [published,label,state] of [['2024-11-20','20 Nov 2024',false],['2024-11','Nov 2024',false],['2024','2024',false],[null,null,false],['2024-11-20','20 Nov 2024',true],['2024-11','Nov 2024',true]]) {
  S.bound.published=published; STATE_PAGES=state;
  for(const id of ['a','m']) for(const preview of [false,true]) {
    const entry=fnEntry(id,cite,preview), parts=entry.children.filter(n=>n.className==='meta-item').map(n=>n.children[0]);
    assert.deepEqual(parts.map(n=>n.className),[...(label?['date-text fn-entry-date']:[]),'claim-text running-text']);
    if(label)assert.equal(parts[0].textContent,label);
    const sentence=parts.at(-1);
    assert.equal(sentence.textContent,CLAIM_INDEX[id].claim.text+'2,32,3'); // no status label: the heading says it
    const marks=sentence.children.at(-1);
    assert.deepEqual(marks.children.map(n=>[n.className,n.textContent]),[['cite-group','2,3'],['cite-fallback','2,3']]);
    assert.equal(marks.children[0].attrs['aria-label'],'Sources 2 and 3');
    assert.equal(walk(sentence).filter(n=>n.className==='fn-assigned').length,0);
    assert.equal(sentence.children.at(-1).className,'cites');
    assert.deepEqual(entry.children.map(n=>n.className),[...(label?['meta-item','sep-gap']:[]),'meta-item','sep-gap','reread-tail','sep-gap','archive-copy',...(preview?[]:['','quote quote-inline'])]); // a control, not a like item: a space, no middle dot
    const links=walk(sentence).filter(n=>n.className==='cn');
    assert.deepEqual(links.map(n=>[n.textContent,n.href,n.attrs['aria-label'],n.dataset.tip]),[
      ['2',S.other.url,'Source 2: Other source','Other source (Other Publisher)'],['3',S.bound.url,'Source 3: Source title','Source title (Bound Publisher)']]);
    assert.equal(walk(entry).filter(n=>n.className==='reread-tail').length,1);
    assert.equal(walk(entry).filter(n=>n.className==='archive-copy').length,1);
    if(preview){assert.equal(walk(entry).filter(n=>n.tag==='details').length,0);continue;}
    const fold=entry.children.at(-1);
    assert.equal(fold.tag,'details');assert.equal(fold.open,false);assert.equal(fold.dataset.quoteClaim,id);
    assert.equal(fold.children.length,1);assert.equal(fold.children[0].textContent,'Quote');
    assert.equal(fold.children[0].attrs['aria-label'],'Quote');
  }
}
// A different failed quotation on the same source must not add this entry's notice.
S.bound.excerpts=[{failed:true}];CLAIM_INDEX.a.excerpts[0].excerpt.failed=false;
assert.equal(walk(fnEntry('a',cite)).filter(n=>n.className==='reread-tail').length,0);
// Other claim callers keep their citation and quote output without the entry option.
const normal=claimBlock(CLAIM_INDEX.a.claim,()=>el('span','cites','1'));
assert.equal(normal.children[0].textContent,'It ran tests.1');
assert.equal(normal.children[1].className,'quote');
""".replace('HELPERS', helpers)
    result = subprocess.run(['node', '-'], input=script, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("old", "new", "finding"), [
    ('fn-label-full">Science<', 'fn-label-full">Policy<', "group heads/order"),
    ('<h3>Proposed</h3>', '<h3>Planned</h3>', "blocks/order"),
    ('data-institute="z"', 'data-institute="a"', "rows/order"),
    ('Zulu, Zulu Institute: show functions', 'Zulu: 2 functions with a public text', "row control/name"),
    ('Zulu, Zulu Institute: show functions', 'Zulu, Zulu Institute: proposed', "status words"),
    ('>Zulu</a>', '>Wrong country</a>', "country label"),
    ('>Zulu</a>', '>Zulu (2)</a>', "counts or status words"),
    ('class="fn-mark fn-not_found fn-pip"', 'class="fn-mark fn-activity fn-pip"', "pip mark differs"),
    ('class="fn-mark fn-activity fn-pip"', 'class="fn-mark fn-both fn-pip"', "pip mark differs"),
    ('class="fn-mark fn-activity fn-pip"', 'class="fn-mark fn-activity fn-mandate fn-pip"', "pip mark differs"),
    ("Not found in public texts, which may not cover all of an institute's work</li>", 'No public text found</li>', "legend label/mark"),
    ("Not found in public texts, which may not cover all of an institute's work</li>", 'It may still be done</li>', "legend label/mark"),
])
def test_functions_phone_structure_rejects_mutations(functions_phone, old, new, finding):
    data, html = functions_phone
    assert old in html
    assert any(finding in error for error in check_page.functions_phone_structure(html.replace(old, new), data))


@pytest.mark.parametrize(("selector", "change", "finding"), [
    (':scope > .row-head > .fn-pips', "reverse", "pip count/order"),
    (':scope > .row-head > .fn-pips', "remove", "pip groups/order"),
    (':scope > .row-head > .fn-pips', "duplicate", "pip groups/order"),
    (':scope > .row-head > .fn-pips > .fn-pip', "reverse", "pip mark differs"),
    (':scope > .row-head > .fn-pips > .fn-pip', "remove", "pip count/order"),
    (':scope > .row-head > .fn-pips > .fn-pip', "duplicate", "pip count/order"),
])
def test_functions_phone_structure_checks_pip_positions_and_counts(functions_phone, selector, change, finding):
    from bs4 import BeautifulSoup

    data, html = functions_phone
    soup = BeautifulSoup(html, "html.parser")
    row = soup.select_one('li[data-institute="z"]')
    # First two groups, or the two Science pips: their positions and shapes differ in this fixture.
    first, second, *_ = row.select(selector)
    if change == "reverse":
        first.insert_before(second.extract())
    elif change == "remove":
        first.decompose()
    else:
        first.insert_after(copy.deepcopy(first))
    assert any(finding in error for error in check_page.functions_phone_structure(str(soup), data))


@pytest.fixture
def functions_both(functions, functions_phone):
    """The saved page contains both hand-written projections with one shared set of caveats."""
    from bs4 import BeautifulSoup

    data, html = functions
    soup = BeautifulSoup(html, "html.parser")
    phone = BeautifulSoup(functions_phone[1], "html.parser")
    box = soup.select_one('#functions-table')
    for selector in ('.fn-phone', '.fn-legend'):
        box.select_one('.section-foot').insert_before(phone.select_one(selector).extract())
    return data, str(soup)


def test_functions_saved_forms_accept_both_and_scope_legends(functions_both):
    data, html = functions_both
    for check in (check_page.functions_forms_structure, check_page.functions_structure, check_page.functions_phone_structure):
        assert check(html, data) == []


def test_functions_phone_structure_rejects_wrong_block_without_reordering(functions_phone):
    from bs4 import BeautifulSoup

    data, html = functions_phone
    soup = BeautifulSoup(html, "html.parser")
    row = soup.select_one('li[data-institute="z"]').extract()
    soup.select('.fn-phone-block > ul')[1].insert(0, row)
    assert any("block membership" in error for error in check_page.functions_phone_structure(str(soup), data))


def test_functions_phone_missing_function_uses_uncoded_value(functions_phone):
    data, html = functions_phone
    data = copy.deepcopy(data)
    institute = next(i for i in data["institutes"] if i["id"] == "a")
    institute["functions"] = [row for row in institute["functions"] if row["code"] != "advice"]
    assert check_page.functions_phone_structure(html, data) == []


def test_functions_phone_model_keeps_unanimous_not_found_columns_and_groups(functions_phone):
    data, _ = functions_phone
    data = copy.deepcopy(data)
    for institute in data["institutes"]:
        for row in institute["functions"]:
            if row["code"] == "advice":
                row["value"] = "not_found"
    groups = [
        {"name": "Science", "codes": ["testing", "research"]},
        {"name": "Policy", "codes": ["advice", "foresight", "incidents"]},
    ]
    model = check_page.function_phone_model(data)
    assert model["groups"] == groups
    for row in model["rows"]:
        assert [function["code"] for function in row["functions"]] == ["testing", "research", "advice", "foresight", "incidents"]
        assert all(function["value"] == "not_found" for function in row["functions"] if function["group"] == "Policy")
    next(row for row in data["institutes"][0]["functions"] if row["code"] == "advice")["value"] = "not_coded"
    assert check_page.function_phone_model(data)["groups"] == groups


def test_functions_phone_structure_rejects_a_missing_not_found_pip(functions_phone):
    from bs4 import BeautifulSoup

    data, html = functions_phone
    soup = BeautifulSoup(html, "html.parser")
    # The third Policy pip represents incidents, even though every institute is not-found for it.
    for row in soup.select('.fn-phone li[data-institute]'):
        row.select(':scope > .row-head > .fn-pips')[1].select(':scope > .fn-pip')[2].decompose()
    assert any("phone pip count/order differs" in error for error in check_page.functions_phone_structure(str(soup), data))
