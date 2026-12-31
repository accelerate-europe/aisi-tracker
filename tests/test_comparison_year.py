"""The year of the budget comparison follows the exchange rates on record, not the calendar (dataset.method, annual-funding)."""
import copy
import json

import pytest

from conftest import ROOT
from scripts import build, published

JANUARY = "2027-01-04"


def rates(year):
    return [{"currency": "USD", "units_per_eur": 1.25, "period": {"start": f"{year}-01-01", "end": f"{year}-12-31"}}]


@pytest.mark.parametrize("as_of, rate_year, day", [
    ("2026-10-18", 2025, "2026-10-18"),
    ("2026-12-31", 2025, "2026-12-31"),
    (JANUARY, 2025, "2026-12-31"),
    (JANUARY, 2026, JANUARY),
    ("2027-12-31", 2026, "2027-12-31"),
])
def test_comparison_date_is_held_until_the_new_rates(as_of, rate_year, day):
    assert published.comparison_date({"dataset": {"as_of": as_of, "exchange_rates": rates(rate_year)}}) == day


def test_partial_record_without_rates_keeps_the_data_date():
    assert published.comparison_date({"dataset": {"as_of": JANUARY, "exchange_rates": []}}) == JANUARY
    assert published.comparison_date({"dataset": {}}) is None


def test_reminder_only_while_the_comparison_lags():
    lagging = {"dataset": {"as_of": JANUARY, "exchange_rates": rates(2025)}}
    warning, = build.comparison_year_warnings(lagging)
    assert "still for 2026" in warning and "average rates for 2025" in warning and "averages for 2026" in warning
    for as_of, year in (("2026-12-31", 2025), (JANUARY, 2026)):
        assert build.comparison_year_warnings({"dataset": {"as_of": as_of, "exchange_rates": rates(year)}}) == []


def test_rates_more_than_one_year_behind_stay_an_error(dataset):
    dataset["dataset"]["as_of"] = JANUARY
    assert build.check_exchange_rates(dataset) == []
    for rate in dataset["dataset"]["exchange_rates"]:
        rate["period"] = {"start": "2024-01-01", "end": "2024-12-31"}
    assert any("period must be calendar 2026" in error and "or 2025" in error for error in build.check_exchange_rates(dataset))


def budget(identity, start, end, **fields):
    return {"id": identity, "kind": "annual", "annual_amount": 100, "eur_per_year_est": 80, "annual_basis": "Stated.", "currency": "USD", "coverage": "whole_institute",
            "commitment": "adopted", "annual_period": {"start": start, "end": end}, **fields}


def test_a_january_decision_waits_for_the_new_comparison_year():
    """Hand-worked: a US act of January 2027 for the fiscal year from October 2026 overlaps 2026, yet was not known on its last day."""
    old = budget("a-2026", "2025-10-01", "2026-09-30", decision_date="2026-01-23")
    new = budget("b-2027", "2026-10-01", "2027-09-30", decision_date="2027-01-20")
    held, moved = (published.comparison_date({"dataset": {"as_of": "2027-01-25", "exchange_rates": rates(y)}}) for y in (2025, 2026))
    assert published.comparable_funding([old, new], held) == 0
    assert published.comparable_funding([old, new], moved) == 1


def test_current_allocation_follows_the_comparison():
    funding = {"annual_profile": [{"start": f"{y}-01-01", "end": f"{y}-12-31", "amount": y} for y in (2026, 2027)]}
    for year, index in ((2025, 0), (2026, 1)):
        assert published.current_allocation(funding, published.comparison_date({"dataset": {"as_of": JANUARY, "exchange_rates": rates(year)}})) == index


def test_real_comparison_is_the_same_on_both_sides_of_the_year():
    """With the rates on record unchanged, the first days of the next year give the budgets of its last day."""
    data = json.loads((ROOT / "data/aisi.json").read_text(encoding="utf-8"))
    year = int(data["dataset"]["exchange_rates"][0]["period"]["end"][:4]) + 1
    last, first = (published.publish(copy.deepcopy(data), as_of=day, rereads={}) for day in (f"{year}-12-31", f"{year + 1}-01-04"))
    assert last["dataset"]["display"]["comparison_year"] == first["dataset"]["display"]["comparison_year"] == year
    assert last["dataset"]["display"]["counts"] == first["dataset"]["display"]["counts"]
    for before, after in zip(last["institutes"], first["institutes"], strict=True):
        assert before.get("funding") == after.get("funding"), before["id"]
        for key in ("comparison_funding", "budget", "budget_not_compared", "funding_records"):
            assert before["display"].get(key) == after["display"].get(key), (before["id"], key)


def test_allocation_and_its_citations_follow_the_same_day():
    """While the comparison is held, a fiscal year that turns in the new year moves neither the amount nor the sources cited for it."""
    data = json.loads((ROOT / "data/aisi.json").read_text(encoding="utf-8"))
    year = int(data["dataset"]["exchange_rates"][0]["period"]["end"][:4]) + 1
    # Today both fiscal years rest on the same sources, so only the year in use keeps its quotations here.
    ahead = {row["id"] for i in data["institutes"] for f in i.get("funding", []) for row in f.get("annual_profile", []) if row["start"] > f"{year}-12-31"}
    for excerpt in (e for source in data["sources"] for e in source.get("excerpts", [])):
        excerpt["supports"] = [path for path in excerpt.get("supports", []) if not any(isinstance(step, dict) and step.get("id") in ahead for step in path)]
    last, later = (published.publish(copy.deepcopy(data), as_of=day, rereads={}) for day in (f"{year}-12-31", f"{year + 1}-07-15"))
    pairs = [(before, after) for one, other in zip(last["institutes"], later["institutes"], strict=True)
             for before, after in zip(one.get("funding", []), other.get("funding", []), strict=True) if before.get("annual_basis_code") == "allocation_current_year"]
    assert pairs
    for before, after in pairs:
        for field in ("annual_amount", "annual_period"):
            assert before[field] == after[field], before["id"]
            assert before["citations"][field] == after["citations"][field], before["id"]
        assert before["citations"]["annual_amount"], before["id"]
