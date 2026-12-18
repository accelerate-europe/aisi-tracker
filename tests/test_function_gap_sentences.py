"""The lead lines above a state's functions (owner, 18 Dec 2026): a partition of the functions without a role, from the cells."""

import json
import subprocess
from pathlib import Path

from bs4 import BeautifulSoup
import pytest

from scripts.check_page import gap_partition_faults

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"
VOCAB = {c: {"label": f"Label {c}"} for c in "abcdefgh"}


def sentences(own: dict, other: dict | None, office: dict | None, name: str | None = None):
    """[kind, text, codes] per line; a code missing from other was left out of that search."""
    page = PAGE.read_text()
    source = page[page.index("  function gapSentences("):page.index("  function gapLine(")]
    source += page[page.index("  function roleFound("):page.index("  function stateFunctions(")]
    script = source + f"""
const own = {json.dumps(own)}, other = {json.dumps(other)}, office = {json.dumps(office)};
console.log(JSON.stringify(gapSentences(Object.keys(own), c => roleFound(own[c]), other && (c => other[c] || null), office && (c => roleFound(office[c])), {json.dumps(name)})
  .map(l => [l.group, l.text, l.codes.join("")])));"""
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def test_each_gap_stands_in_one_line_from_covered_to_uncovered():
    own = dict.fromkeys("abcdefg", "not_found") | {"h": "mandate"}
    other = {"a": "mandate", "b": "both", "c": "activity", "d": "not_found", "e": "not_found", "h": "mandate"}  # f and g lie outside the search
    office = {"a": "both", "b": "not_found", "c": "not_found", "d": "activity", "e": "not_found", "f": "not_found", "g": "mandate", "h": "both"}
    assert sentences(own, other, office, "X") == [
        ["assigned", "No role found for X in 7 of these 8 functions. In 2 of them, the task is assigned to other national bodies in official texts (the EU AI Office has a role in 1 of these too): ", "ab"],
        ["active", "In 1 more, other national bodies have active work: ", "c"],
        ["office", "In 2 more, the EU AI Office has a role: ", "dg"],
        ["none", "In 1 more, no role was found for other national bodies or the EU AI Office either: ", "e"],
        ["unsearched", "In the other one, no role was found for the EU AI Office either, and other national bodies were not searched: ", "f"],
    ]


def test_a_page_without_the_other_bodies_column_names_only_what_was_searched():
    assert sentences({"a": "not_found", "b": "not_found", "c": "mandate"}, None, {"a": "not_found", "b": "both", "c": "both"}, "X") == [
        ["office", "No role found for X in 2 of these 3 functions. In 1 of them, the EU AI Office has a role: ", "b"],
        ["none", "In the other one, no role was found for the EU AI Office either: ", "a"],
    ]
    assert sentences({"a": "not_found", "b": "mandate"}, None, None, "X") == [["none", "No role found for X in 1 of these 2 functions: ", "a"]]


def test_a_page_without_an_institute_goes_on_from_its_count_line():
    assert sentences({"a": "not_found", "b": "not_found", "c": "not_found", "d": "mandate"}, None, {"a": "not_found", "b": "activity", "c": "not_found", "d": "both"}) == [
        ["office", "In 1 of them, the EU AI Office has a role: ", "b"],
        ["none", "In the other 2, no role was found for the EU AI Office either: ", "ac"],
    ]
    assert sentences({"a": "not_found", "b": "not_found"}, None, {"a": "both", "b": "both"}) == [["office", "In both, the EU AI Office has a role: ", "ab"]]


def test_not_yet_coded_is_told_apart_and_never_as_a_finding():
    assert sentences({"a": "mandate"}, None, {"a": "not_coded"}, "X") == []
    assert sentences({"a": "not_coded", "b": "not_found", "c": "mandate"}, None, {"a": "not_found", "b": "not_coded", "c": "both"}, "X") == [
        ["uncoded", "No role found for X in 1 of these 3 functions. There, the EU AI Office's role is not yet coded: ", "b"],
        ["own-uncoded", "Not yet coded for X in 1 function: ", "a"],
    ]


def table(rows, lines, count=""):
    """rows: code -> words per column (institute, other, office), None for no column; lines: (kind, text, codes)."""
    cells = "".join(f'<details class="fn-fold" data-code="{code}"><summary class="fn-fold-line">' + "".join(
        f'<span class="fn-fold-cell" data-col="{col}"><span class="fn-fold-word">{word}</span></span>' for col, word in zip(("institute", "other", "office"), words) if word) + "</summary></details>"
        for code, words in rows.items())
    said = "".join(f'<p class="fn-gaps" data-lead="{kind}" data-codes="{" ".join(codes)}">{text}: {"".join(f"<span>Label {c}</span>" for c in codes)}.</p>' for kind, text, codes in lines)
    opening = f'<p class="coverage-count">{count}</p>' if count else ""  # only a page without an institute has it
    return BeautifulSoup(f'<main>{opening}{said}<div class="fn-fold-table">{cells}</div></main>', "html.parser")


ROWS = {"a": ("No role found", "Active", "Active"), "b": ("No role found", "No body named", "Assigned"), "c": ("No role found", "Not searched", "No role found"), "d": ("Active", "Active", "Active")}
RECORD = {"function_coverage": {"cells": [{"code": "a", "bodies": [{"basis": "both"}]}, {"code": "b", "bodies": []}, {"code": "d", "bodies": [{"basis": "activity"}]}]}}
LINES = [("assigned", "No role found for X in 3 of these 4 functions. In 1 of them, the task is assigned to other national bodies in official texts (the EU AI Office has a role there too)", "a"),
         ("office", "In 1 more, the EU AI Office has a role", "b"),
         ("unsearched", "In the other one, no role was found for the EU AI Office either, and other national bodies were not searched", "c")]


def changed(n, *line):
    return [*LINES[:n], line, *LINES[n + 1:]]


@pytest.mark.parametrize(("lines", "fault"), [
    (LINES, None),
    (LINES[:2], "the function lead lines give"),  # a function left out
    (changed(1, "office", LINES[1][1], "ab"), "the function lead lines give"),  # one in two lines
    (changed(2, "none", LINES[2][1], "c"), "the function lead lines give"),  # not searched told as a finding
    (changed(1, "office", "In 2 more, the EU AI Office has a role", "b"), "the office line counts 2"),
    (changed(0, "assigned", LINES[0][1].replace(" (the EU AI Office has a role there too)", ""), "a"), "covers 0 of its functions too, the table 1"),
    (changed(0, "assigned", LINES[0][1].replace("in 3 of", "in 2 of"), "a"), "the opening count reads 2 of 4"),
])
def test_the_lines_are_checked_against_the_table(lines, fault):
    faults = gap_partition_faults(table(ROWS, lines), RECORD, VOCAB)
    assert faults == [] if fault is None else faults and fault in faults[0]


def test_the_count_line_says_where_the_office_has_a_role_too():
    rows = {"a": (None, "Assigned", "Active"), "b": (None, "No body named", "No role found")}
    lines = [("none", "There, no role was found for the EU AI Office either", "b")]
    assert gap_partition_faults(table(rows, lines, "1 is assigned. The EU AI Office also has a role in it. For the other 1, no national body is named."), RECORD, VOCAB) == []
    assert "also covers 0, the table 1" in gap_partition_faults(table(rows, lines, "1 is assigned."), RECORD, VOCAB)[0]
