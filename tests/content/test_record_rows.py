"""Record rows on the saved page (test strategy D2, family 3): the Testing and access groups, the Set-up groups and
the table's status lines, against the data. The Head, Reports to and Partners rows stand on the state pages (test_state_records.py).

The checks are check_page.py's own, with their expectations from the data; here they read the saved, pre-rendered
page once instead of the hydrated page in the browser gate. Their parity on both pages, today and with planted
defects, was shown before the browser copy went."""

import pytest

from scripts import check_page

FAMILY = {
    "access groups": lambda html, data: check_page.check_access_groups(check_page.BeautifulSoup(html, "html.parser"), data),
    "set-up groups": lambda html, data: check_page.check_setup_groups(check_page.BeautifulSoup(html, "html.parser"), data),
    "status lines": lambda html, data: check_page.check_status_lines(html, data),
}


@pytest.mark.parametrize("name", FAMILY)
def test_record_rows_match_the_data(name, saved_html, published):
    found = FAMILY[name](saved_html, published)
    assert found == [], f"{name}: {found[:5]}"
