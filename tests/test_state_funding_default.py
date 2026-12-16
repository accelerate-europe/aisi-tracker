"""One current figure by default on a state's page (owner, 16 Dec 2026, item 40): the chart's choice, never a hand pick."""

import json
import subprocess
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"


def current(institute: dict, kind: str) -> list[str]:
    page = PAGE.read_text()
    source = page[page.index("  function selectedRecord("):page.index("  // Staff counts arrive as text")]
    source += page[page.index("  function comparedStaff("):page.index("  // The records behind an institute's Budget or Staff")]
    source += page[page.index("  function currentRecords("):page.index("  function foldOtherRecords(")]
    script = source + f"\nconsole.log(JSON.stringify(currentRecords({json.dumps(institute)}, {json.dumps(kind)})));"
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def institute(**display) -> dict:
    records = {
        "sum": {"coverage": "whole_institute", "sum_of": ["part-a", "part-b"]},
        "part-a": {"coverage": "component"}, "part-b": {"coverage": "component"},
        "related": {"coverage": "not_institute_specific"}, "none": {"coverage": "whole_institute"},
    }
    staff = {"total": {"id": "total", "as_of": "2026-01", "total": 40}, "latest": {"id": "latest", "as_of": "2026-06", "total": None}}
    base = {"budget": None, "funding_ids": ["related", "none"], "funding_records": records,
            "total_staff": None, "staff": None, "staff_records": staff}
    return {"display": base | display}


def test_budget_shows_the_charted_record_with_the_parts_it_sums():
    assert current(institute(budget="sum"), "budget") == ["sum", "part-a", "part-b"]
    assert current(institute(budget="part-a"), "budget") == ["part-a"]


def test_without_a_charted_figure_the_institutes_own_latest_record_shows():
    # funding_ids run newest first: related funding for another body is newer, yet the institute's own record shows
    assert current(institute(), "budget") == ["none"]
    assert current(institute(funding_ids=["related"]), "budget") == ["related"]
    assert current(institute(funding_ids=[]), "budget") == []


def test_staff_shows_the_compared_total_else_the_latest_record():
    assert current(institute(total_staff="total", staff="latest"), "staff") == ["total"]
    assert current(institute(staff="latest"), "staff") == ["latest"]
    assert current(institute(), "staff") == []
