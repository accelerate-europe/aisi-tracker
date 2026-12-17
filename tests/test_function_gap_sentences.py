"""The gaps first, above the functions (owner, 16 Dec 2026, item 38): generated from the cells, no links."""

import json
import subprocess
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"
VOCAB = {c: {"label": c.capitalize()} for c in "abcdef"}


def sentences(national: dict, office: dict, name: str | None = None):
    page = PAGE.read_text()
    source = page[page.index("  function gapSentences("):page.index("  function gapLine(")]
    source += page[page.index("  function roleFound("):page.index("  function stateFunctions(")]
    script = source + f"""
const n = {json.dumps(national)}, o = {json.dumps(office)};
console.log(JSON.stringify(gapSentences(Object.keys(n), {json.dumps(VOCAB)}, c => roleFound(n[c]), c => roleFound(o[c]){", " + json.dumps(name) if name else ""})));"""
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def test_institute_page_names_the_double_gap_first_then_the_office_only_functions():
    national = {"a": "not_found", "b": "not_found", "c": "mandate", "d": "not_found", "e": "not_coded", "f": "activity"}
    office = {"a": "not_found", "b": "both", "c": "not_found", "d": "not_found", "e": "not_found", "f": "mandate"}
    assert sentences(national, office, "AISI Deutschland") == [
        ["No role found for AISI Deutschland or the EU AI Office in 2 functions: ", ["A", "D"]],
        ["The EU AI Office has a role in 1 function where no role was found for AISI Deutschland: ", ["B"]],
    ]


def test_a_page_without_an_institute_counts_against_all_its_functions():
    national = {"a": "not_found", "b": "not_found", "c": "mandate"}
    office = {"a": "not_found", "b": "activity", "c": "not_coded"}
    assert sentences(national, office) == [
        ["No national body or EU AI Office role found for 1 of these 3 functions: ", ["A"]],
        ["The EU AI Office has a role in 1 function where no national body is named: ", ["B"]],
    ]


def test_no_gap_no_sentence_and_not_yet_coded_counts_in_neither():
    assert sentences({"a": "mandate", "b": "not_coded"}, {"a": "not_found", "b": "not_found"}, "X") == []
    assert sentences({"a": "mandate"}, {"a": "not_coded"}, "X") == []


def test_a_gap_whose_office_role_is_not_yet_coded_gets_its_own_line():
    """Every function without a national role is accounted for (owner, 17 Dec 2026, Gemini B 3)."""
    assert sentences({"a": "not_found"}, {"a": "not_coded"}, "X") == [["The EU AI Office's role is not yet coded for 1 function: ", ["A"]]]
    national = {"a": "not_found", "b": "not_found", "c": "not_found"}
    office = {"a": "not_coded", "b": "not_coded", "c": "activity"}
    assert sentences(national, office) == [
        ["The EU AI Office has a role in 1 function where no national body is named: ", ["C"]],
        ["The EU AI Office's role is not yet coded for 2 functions: ", ["A", "B"]],
    ]
