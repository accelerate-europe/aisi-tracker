"""First content contract: the saved rendering, the authored version, and one row per jurisdiction.

Expectations come from the authored data only (never from display fields or the page itself)."""

from collections import Counter


def test_saved_page_is_prerendered_at_the_authored_version(saved_soup, authored):
    assert saved_soup.select_one("html[data-prerendered]") is not None
    expected_version = f"v{authored['dataset']['version']}"
    assert [link.get_text(strip=True) for link in saved_soup.select('#updated a[href="#changes"]')] == [expected_version]


def test_every_jurisdiction_has_its_row(saved_soup, authored):
    # One world-table row for every state and territory, and one for the EU, a supranational body, in a table body of its own.
    def tabled(select):
        return Counter(j["id"] for j in authored["jurisdictions"] if select(j["kind"] == "supranational"))

    rows = Counter(row["data-j"] for row in saved_soup.select("#world-rows tr[data-j], #world-rest tr[data-j]"))
    assert rows == tabled(lambda union: not union)
    assert Counter(row["data-j"] for row in saved_soup.select("#world-eu tr[data-j]")) == tabled(lambda union: union)
