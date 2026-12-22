"""The lead lines above a state's functions (owner, 18 Dec 2026): a partition of the functions without a national body,
and where an institute's own and other functions stand (owner, 21 Dec 2026)."""

import json
import subprocess
from pathlib import Path

from bs4 import BeautifulSoup
import pytest

from scripts.check_page import agreement_date_faults, function_place_faults, gap_partition_faults

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"
VOCAB = {c: {"label": f"Label {c}"} for c in "abcdefgh"}


def sentences(office: dict):
    """[kind, text, codes] per line, for the functions no national body is named for."""
    page = PAGE.read_text()
    source = page[page.index("  function gapSentences("):page.index("  function gapLine(")]
    source += page[page.index("  function roleFound("):page.index("  // An institute's Functions lists")]
    script = source + f"""
const office = {json.dumps(office)};
console.log(JSON.stringify(gapSentences(Object.keys(office), c => roleFound(office[c])).map(l => [l.group, l.text, l.codes.join("")])));"""
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def test_each_function_without_a_national_body_stands_in_one_line():
    assert sentences({"a": "not_found", "b": "activity", "c": "not_found"}) == [
        ["office", "In 1 of them, the EU AI Office has a role: ", "b"],
        ["none", "In the other 2, no role was found for the EU AI Office either: ", "ac"],
    ]
    assert sentences({"a": "both", "b": "both"}) == [["office", "In both, the EU AI Office has a role: ", "ab"]]
    assert sentences({"a": "mandate"}) == [["office", "There, the EU AI Office has a role: ", "a"]]


def test_not_yet_coded_is_told_apart_and_never_as_a_finding():
    assert sentences({"a": "not_found", "b": "not_coded", "c": "both", "d": "not_found"}) == [
        ["office", "In 1 of them, the EU AI Office has a role: ", "c"],
        ["none", "In 2 more, no role was found for the EU AI Office either: ", "ad"],
        ["uncoded", "In the other one, the EU AI Office's role is not yet coded: ", "b"],
    ]


def table(rows, lines, count=""):
    """rows: code -> words per column (other, office), None for no column; lines: (kind, text, codes)."""
    cells = "".join(f'<details class="fn-fold" data-code="{code}"><summary class="fn-fold-line">' + "".join(
        f'<span class="fn-fold-cell" data-col="{col}"><span class="fn-fold-word">{word}</span></span>' for col, word in zip(("other", "office"), words) if word) + "</summary></details>"
        for code, words in rows.items())
    said = "".join(f'<p class="fn-gaps" data-lead="{kind}" data-codes="{" ".join(codes)}">{text}: {"".join(f"<span>Label {c}</span>" for c in codes)}.</p>' for kind, text, codes in lines)
    return BeautifulSoup(f'<main><section id="coverage"><p class="coverage-count">{count}</p>{said}<div class="fn-fold-table">{cells}</div></section></main>', "html.parser")


ROWS = {"a": ("No body named", "Active"), "b": ("No body named", "Not found"), "c": ("No body named", "Not found"), "d": ("Active", "Not found")}
LINES = [("office", "In 1 of them, the EU AI Office has a role", "a"), ("none", "In the other 2, no role was found for the EU AI Office either", "bc")]


def changed(n, *line):
    return [*LINES[:n], line, *LINES[n + 1:]]


@pytest.mark.parametrize(("lines", "fault"), [
    (LINES, None),
    (LINES[:1], "the function lead lines give"),  # two functions left out
    (changed(0, "office", LINES[0][1], "ab"), "the function lead lines give"),  # one in two lines
    (changed(1, "uncoded", LINES[1][1], "bc"), "the function lead lines give"),  # a finding told as not yet coded
    (changed(0, "office", "In 2 of them, the EU AI Office has a role", "a"), "the office line counts 2"),
])
def test_the_lines_are_checked_against_the_table(lines, fault):
    faults = gap_partition_faults(table(ROWS, lines), VOCAB)
    assert faults == [] if fault is None else faults and fault in faults[0]


def test_the_count_line_says_where_the_office_has_a_role_too():
    rows = {"a": ("Assigned", "Active"), "b": ("No body named", "Not found")}
    lines = [("none", "There, no role was found for the EU AI Office either", "b")]
    assert gap_partition_faults(table(rows, lines, "1 is assigned. The EU AI Office also has a role in it. For the other 1, no national body is named."), VOCAB) == []
    assert "also covers 0, the table 1" in gap_partition_faults(table(rows, lines, "1 is assigned."), VOCAB)[0]


def test_an_institute_page_has_no_lead_lines():
    assert gap_partition_faults(BeautifulSoup('<main><p class="fn-gaps">In 1</p></main>', "html.parser"), VOCAB)


OFFICE = {"functions": [{"code": "b", "value": "not_found"}]}
INSTITUTE = {"functions": [{"code": "a", "value": "both"}, {"code": "b", "value": "not_found"}]}


def place(does, framework):
    def rows(codes):
        return "".join(f'<div class="fn-fold" data-code="{c}"></div>' for c in codes)

    return BeautifulSoup(f'<main><section id="does"><div class="fn-fold-table">{rows(does)}</div></section><section id="framework"><div class="fn-fold-table">{rows(framework)}</div></section></main>', "html.parser")


@pytest.mark.parametrize(("member", "does", "framework", "count"), [
    (True, "a", "b", 0), (False, "a", "", 0),
    (True, "ab", "b", 1),  # a function without an entry in the institute's own list
    (True, "a", "ab", 1),  # the institute's own function among the others
    (True, "a", "", 1), (False, "a", "b", 1),  # the table missing, and drawn outside the EU
])
def test_each_function_stands_once_in_its_place(member, does, framework, count):
    assert len(function_place_faults(place(does, framework), {"eu_member": member}, INSTITUTE, OFFICE)) == count


@pytest.mark.parametrize(("cells", "rows", "count"), [
    ([{"code": "b"}], "b", 0), ([{"code": "b"}], "", 1),
    ([], "", 0), ([], "b", 1),  # a function nobody was searched for has no row
])
def test_outside_the_eu_searched_functions_stand_in_national_framework(cells, rows, count):
    soup = place("a", rows)
    soup.select_one("#framework")["id"] = "national"
    assert len(function_place_faults(soup, {"eu_member": False, "function_coverage": {"cells": cells}}, INSTITUTE, OFFICE)) == count


def test_an_eu_member_has_no_row_for_a_function_neither_column_searched():
    uncoded = {"functions": [{"code": "b", "value": "not_coded"}]}
    assert function_place_faults(place("a", ""), {"eu_member": True}, INSTITUTE, uncoded) == []
    assert len(function_place_faults(place("a", "b"), {"eu_member": True}, INSTITUTE, uncoded)) == 1


def test_each_agreement_says_what_its_own_date_is():
    line = '<div class="partner-line"><p class="partner-name">{}</p><p class="running-text"><span class="value-line">Tests models.</span> <span class="qualifiers">{} 5 May 2026<span class="cites">1</span></span></p></div>'
    institute = {"agreements": [{"counterparty": "A", "scope": "Tests models.", "state": "signed", "date": "2026-05-05", "date_basis": "announced"},
                                {"counterparty": "B", "scope": "Tests models.", "state": "signed", "date": "2026-05-05"}]}

    def faults(first, second, extra=""):
        return agreement_date_faults(BeautifulSoup(f'<main><section id="partners">{line.format("A", first)}{line.format("B", second)}{extra}</section></main>', "html.parser"), institute)
    assert faults("Announced", "Signed") == []
    assert len(faults("Signed", "Announced")) == 2  # one text, one date: only the two words are swapped
    assert len(faults("Signed", "Signed", "<p>Announced 5 May 2026</p>")) == 1  # said elsewhere
    assert len(faults("Signed", "Announced", "<button>A</button><button>B</button>")) == 2  # a button that controls no line names none
