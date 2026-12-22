"""The state pages' records against the data: the checks run in the gate over every page (check_page.check_state_pages);
here each rule is shown to see its fault, on a built page changed in one place."""

import copy
from collections import Counter

import pytest
from bs4 import BeautifulSoup

from scripts import check_page


@pytest.fixture(scope="module")
def pages(site):
    read = {}

    def page(jid):
        if jid not in read:
            read[jid] = BeautifulSoup((site / check_page.state_page(jid)).read_text(encoding="utf-8"), "html.parser")
        return copy.copy(read[jid])

    return page


def source_faults(soup, jid, data):
    record = next(j for j in data["jurisdictions"] if j["id"] == jid)
    institute = next((i for i in data["institutes"] if i["id"] == record.get("institute_id")), None)
    return check_page.state_source_faults(soup, record, institute, data, Counter())


def entry(soup, having=""):
    return next(li for li in soup.select(".state-sources li[data-source-id]") if not having or li.select_one(having))


def renumber(soup):
    soup.select_one("a.cn").string = "2"


def other_target(soup):
    soup.select_one("a.cn")["href"] = "https://example.org/"


def number_outside_the_list(soup):
    soup.select_one("a.cn")["data-source-id"] = "no-such-source"


def unknown_source(soup):
    """The entry and its numbers agree on a source that the data does not have."""
    sid = entry(soup)["data-source-id"]
    for node in soup.select(f'[data-source-id="{sid}"]'):
        node["data-source-id"] = "no-such-source"


def swap_first_uses(soup):
    """The list and the numbers still agree; only the order down the page is wrong."""
    first, second = soup.select(".state-sources li[data-source-id]")[:2]
    ids = {first["data-source-id"]: "2", second["data-source-id"]: "1"}
    second.extract()
    first.insert_before(second)
    for marker in soup.select("a.cn"):
        marker.string = ids.get(marker["data-source-id"], marker.get_text())


def text_after_citation(soup):
    soup.select_one(".state-status .cites").insert_after(" more")


def repeat_entry(soup):
    entry(soup).insert_after(copy.copy(entry(soup)))


def other_title(soup):
    entry(soup).a.string = "Another title"


def other_address(soup):
    entry(soup).a["href"] = "https://example.org/"


def drop_archived_copy(soup):
    entry(soup, ".archive-copy").select_one(".archive-copy").decompose()


def drop_reread_line(soup):
    entry(soup, ".reread").select_one(".reread").decompose()


def wrong_fold_count(soup):
    soup.select_one(".state-sources > details.srcs > summary").string = "3 more sources"


SOURCE_FAULTS = [
    ("GB", renumber, "is not the place of"),
    ("GB", number_outside_the_list, "is not the place of"),
    ("GB", unknown_source, "source list no-such-source: URL does not match data"),
    ("GB", other_target, "does not link to"),
    ("GB", swap_first_uses, "out of order: 2 comes where 1 is due"),
    ("NO", text_after_citation, "not at the end of its value: 'more' follows"),
    ("GB", repeat_entry, "the source list repeats"),
    ("GB", other_title, "title 'Another title'"),
    ("GB", other_address, "URL does not match data"),
    ("GB", drop_archived_copy, "lacks its archived copy link"),
    ("GB", drop_reread_line, "re-read line missing"),
    ("GB", wrong_fold_count, "the source fold says '3 more sources'"),
]


@pytest.mark.parametrize("jid, change, message", SOURCE_FAULTS, ids=[change.__name__ for _, change, _ in SOURCE_FAULTS])
def test_a_fault_in_a_state_pages_sources_is_seen(jid, change, message, pages, published):
    soup = pages(jid)
    before = source_faults(soup, jid, published)
    change(soup)
    found = [fault for fault in source_faults(soup, jid, published) if fault not in before]
    assert any(message in fault for fault in found), found[:5]


def test_an_empty_citation_group_does_not_count_as_tested(pages, published):
    soup, tested = pages("GB"), Counter()
    for group in soup.select(".cites"):
        group.clear()
    check_page.check_citation_ends(soup, tested=tested)
    assert not tested["citation end"]


def test_a_generic_source_in_a_state_pages_list_is_seen(pages, published):
    soup, own = pages("GB"), next(j for j in published["jurisdictions"] if j["id"] == "GB")
    institute = next(i for i in published["institutes"] if i["id"] == own["institute_id"])
    cited = {*check_page.entry_sources(own), *check_page.entry_sources(institute)}
    generic = next(sid for j in published["jurisdictions"] for field in check_page.GENERIC_FIELDS
                   for sid in (j.get(field) or {}).get("source_ids", []) if sid not in cited)
    entry(soup)["data-source-id"] = generic
    assert any(f"repeats the generic sources ['{generic}']" in fault for fault in source_faults(soup, "GB", published))


def test_text_no_page_may_show_is_seen(pages):
    soup = pages("GB")
    assert check_page.page_text_faults(soup) == []
    soup.h1.insert_after(BeautifulSoup("<p>undefined</p>", "html.parser"))
    assert check_page.page_text_faults(soup) == ["invalid rendered text: undefined"]
