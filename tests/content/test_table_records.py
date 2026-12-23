"""The table of all states against the data, the EU's row included: the words and sources of its values, and the
note on the EU. Each rule is tried with one fault planted in the saved page."""

import copy

import pytest
from bs4 import BeautifulSoup

from scripts import check_page


def drops(selector):
    return lambda soup: soup.select_one(selector).decompose()


def another_source(soup):
    soup.select_one('tr[data-j="GB"] [data-col="budget"] a.cn')["data-source-id"] = "another"


def words(selector, old, new):
    def change(soup):
        node = next(t for t in soup.select_one(selector).find_all(string=True) if old in t)
        node.replace_with(node.replace(old, new))
    return change


def numbers_swapped(soup):
    first, second = soup.select('tr[data-j="KR"] [data-col="staff"] a.cn')[:2]
    first.string, second.string = second.get_text(), first.get_text()


def note_under_a_heading(soup):
    soup.select_one("#world").insert_after(soup.select_one("#eu-scope").extract())


def note_twice(soup):
    soup.select_one("#world").insert_after(BeautifulSoup(str(soup.select_one("#eu-scope")), "html.parser"))


TABLE_FAULTS = [
    ("a budget's sources", check_page.check_table_records, drops('tr[data-j="GB"] [data-col="budget"] .cites'), "GB: budget cites []"),
    ("another source", check_page.check_table_records, another_source, "GB: budget cites"),
    ("a date's sources", check_page.check_table_records, drops('tr[data-j="NL"] [data-col="since"] .cites'), "NL: since cites []"),
    ("staff sources of the EU", check_page.check_table_records, drops('#world-eu [data-col="staff"] .cites'), "EU: staff cites []"),
    ("another date", check_page.check_table_records, words('tr[data-j="NL"] [data-col="since"]', "Jun", "Jul"), "NL: since reads"),
    ("another staff number", check_page.check_table_records, words('#world-eu [data-col="staff"]', "140", "150"), "EU: staff reads"),
    ("a press report unsaid", check_page.check_table_records, words('tr[data-j="KR"] [data-col="staff"]', "press report", ""), "KR: staff reads"),
    ("numbers out of order", check_page.check_table_records, numbers_swapped, "KR: a mark's sources are numbered"),
    ("a link to another site", check_page.check_table_records, lambda soup: soup.select_one('tr[data-j="GB"] [data-col="inst"] a:not(.cn)').__setitem__("href", "https://a.example/"), "GB: the institute links to"),
    ("a row gone", check_page.check_table_records, drops('tr[data-j="FR"]'), "FR has no row"),
    ("the EU's note gone", check_page.check_state_counts, drops("#eu-scope"), "lacks its (i)"),
    ("the EU's note elsewhere", check_page.check_state_counts, note_under_a_heading, "lacks its (i)"),
    ("the EU's note twice", check_page.check_state_counts, note_twice, "lacks its (i)"),
]


@pytest.mark.parametrize("check, change, message", [case[1:] for case in TABLE_FAULTS], ids=[case[0] for case in TABLE_FAULTS])
def test_a_fault_in_the_table_is_seen(check, change, message, saved_soup, published):
    assert not any(message in fault for fault in check(saved_soup, published))
    soup = copy.copy(saved_soup)
    change(soup)
    assert any(message in fault for fault in check(soup, published))


def test_every_row_gives_its_record_and_the_sources(saved_soup, published):
    assert check_page.check_table_records(saved_soup, published) == []


def test_a_later_staff_total_left_out_is_seen(saved_soup, published):
    data = copy.deepcopy(published)
    institute = next(i for i in data["institutes"] if i["jurisdiction_id"] == "JP")
    institute["display"]["staff"] = next(r["id"] for r in institute["staff"] if r["id"] != institute["display"]["staff"])
    assert any("JP: staff shows" in fault for fault in check_page.check_table_records(saved_soup, data))


def test_a_source_the_export_left_out_of_a_budget_is_seen(saved_soup, published):
    """The page follows the export's own list; the check reads the record's fields."""
    data, soup = copy.deepcopy(published), copy.copy(saved_soup)
    institute = next(i for i in data["institutes"] if i["jurisdiction_id"] == "GB")
    record = institute["display"]["funding_records"][institute["display"]["budget"]]
    left_out = record["display"]["budget_citations"].pop()
    for mark in soup.select(f'tr[data-j="GB"] [data-col="budget"] a.cn[data-source-id="{left_out}"]'):
        mark.decompose()
    assert any("GB: budget cites" in fault for fault in check_page.check_table_records(soup, data))
