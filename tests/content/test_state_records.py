"""The state pages' records against the data: the checks run in the gate over every page (check_page.check_state_records);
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


def key_faults(soup, jid, data):
    record = next(j for j in data["jurisdictions"] if j["id"] == jid)
    institute = next((i for i in data["institutes"] if i["id"] == record.get("institute_id")), None)
    return check_page.state_key_faults(soup, record, institute, check_page.expected_leadership(data), data, Counter())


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


def test_record_checks_with_nothing_to_test_are_faults(tmp_path, published):
    """A site whose state pages lost the markup the checks read."""
    page = tmp_path / check_page.state_page("GB")
    page.parent.mkdir(parents=True)
    page.write_text('<div class="state-head"></div>', encoding="utf-8")
    faults = check_page.check_state_records(tmp_path, published)
    untested = [case for case in check_page.STATE_CASES if f"state pages: no {case} was tested on any page" in faults]
    # Two cases are counted from the data, before the page is read: there the page's own fault stands. The page's head is there, if empty.
    assert {*check_page.STATE_CASES} - {*untested} <= {"status qualifier", "status interval", "text on the head"}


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


def key_value(soup, label):
    return soup.select_one(f'.state-key > .row[data-row="{label}"] > .v')


def says(label, text):
    def change(soup):
        key_value(soup, label).string = text
    return change


def drops(selector):
    def change(soup):
        soup.select_one(selector).decompose()
    return change


def swap_rows(soup):
    first, second = soup.select(".state-key > .row")[:2]
    first.insert_before(second.extract())


def unmarked_confidence(soup):
    mark = soup.select_one(".state-status abbr.conf")
    mark["class"] = ["g"]


def confidence_in_the_value(soup):
    soup.select_one(".state-status .value-line").append(" · medium confidence")


def text_after_qualifiers(soup):
    soup.select_one(".state-status .qualified").insert_after(" and more")


def other_partner(soup):
    soup.select_one(".partner-line .partner-name").string = "Another body, something else"


def another_form(soup):
    value = key_value(soup, "Form")
    text = next(t for t in value.find_all(string=True) if "Unit in a government agency" in t)
    text.replace_with(text.replace("Unit in a government agency", "University centre"))


def another_mandate(soup):
    value = key_value(soup, "Mandate")
    max((t for t in value.find_all(string=True) if not t.find_parent(class_="cites")), key=len).replace_with("Advising on procurement.")


def unexpected_qualifier(soup):
    line = BeautifulSoup('<span class="small qualifiers"><span class="meta-item"><abbr class="conf" aria-description="x">low confidence</abbr></span></span>', "html.parser")
    soup.select_one(".state-status .qualified").append(line)


def unwrapped_qualifier(soup):
    line = BeautifulSoup('<span class="small qualifiers"><abbr class="conf" aria-description="x">low confidence</abbr></span>', "html.parser")
    soup.select_one(".state-status .qualified").append(line)


def text_inside_after_qualifiers(soup):
    soup.select_one(".state-status .qualifiers").insert_after(" and more")


def one_partner_source_fewer(soup):
    group = next(line for line in soup.select("#partners .partner-line") if len({a["data-source-id"] for a in line.select("a.cn")}) > 1)
    gone = group.select_one("a.cn")["data-source-id"]
    for mark in group.select(f'a.cn[data-source-id="{gone}"]'):
        mark.decompose()


def partner_source(soup):
    soup.select_one("#partners .partner-line a.cn")["data-source-id"] = "gb-cabinet-office"


KEY_FAULTS = [
    ("GB", "institute name", says("Institute", "AI Security Institute"), "names its institute"),
    ("GB", "row gone", drops('.state-key > .row[data-row="Head"]'), "the head's rows are"),
    ("GB", "rows in another order", swap_rows, "the head's rows are"),
    ("KR", "form without its legal basis", says("Form", "Unit in a ministry"), "Form reads"),
    ("NO", "form without its host's name", says("Form", "Unit in a government agency"), "expected 'Unit in a government agency (Digdir)'"),
    ("JP", "another legal form", another_form, "Form reads"),
    ("GB", "another mandate", another_mandate, "Mandate reads"),
    ("IN", "a qualifier the data does not give", unexpected_qualifier, "the status is qualified by"),
    ("IN", "a qualifier outside the list", unwrapped_qualifier, "text outside its qualifiers"),
    ("NO", "text after the qualifiers, inside", text_inside_after_qualifiers, "text follows a qualifier line"),
    ("GB", "how a partner works gone", drops("#partners .partner-line .running-text"), "a partner line reads"),
    ("US", "how partners work gone", drops("#partners .partner-line .running-text"), "a partner line reads"),
    ("GB", "one source of a partner gone", one_partner_source_fewer, "its record"),
    ("GB", "another head", says("Head", "Somebody Else, Director"), "Head: shows"),
    ("GB", "another superior", says("Reports to", "Another ministry"), "Reports to: shows"),
    ("GB", "another board", says("Board", "Another board"), "Board reads"),
    ("NO", "other partners", drops(".state-key .partners .meta-item, .state-key .partners li, .state-key .partners > *"), "Partners: shows"),
    ("ES", "a fact not published left out", says("Not published", "Staff"), "the Not published row names"),
    ("ES", "no row for facts not published", drops('.state-key > .row[data-row="Not published"]'), "the head's rows are"),
    ("GB", "a value without a source", drops('.state-key > .row[data-row="Mandate"] .cites'), "Mandate has no source"),
    ("GB", "an empty value", says("Mandate", ""), "a label or its value is empty"),
    ("FR", "members gone", drops(".state-key .members"), "members stand in Form"),
    ("DE", "a member gone", drops(".state-key .members > li"), "member lines, expected"),
    ("GB", "status interval gone", drops(".state-status .qualifiers"), "Status interval"),
    ("NO", "confidence gone", drops(".state-status .qualifiers"), "the status is qualified by"),
    ("NO", "confidence without its definition", unmarked_confidence, "without its definition: 'medium confidence'"),
    ("NO", "confidence inside the value", confidence_in_the_value, "a value holds its own qualifier"),
    ("NO", "text after the qualifiers", text_after_qualifiers, "text follows a qualifier line"),
    ("ES", "status source gone", drops(".state-status .cites"), "not the sources of its date"),
    ("GB", "another partner", other_partner, "a partner line reads"),
    ("GB", "a partner's source", partner_source, "its record"),
    ("GB", "a partner gone", drops("#partners .partner-line"), "domestic partners, expected"),
    ("JP", "no word on a cyber agency", drops("#partners [data-part=partners] > p.small"), "stands 0 times, expected 1"),
]


@pytest.mark.parametrize("jid, change, message", [case[:1] + case[2:] for case in KEY_FAULTS], ids=[case[1] for case in KEY_FAULTS])
def test_a_fault_in_a_state_pages_head_is_seen(jid, change, message, pages, published):
    soup = pages(jid)
    assert key_faults(soup, jid, published) == []
    change(soup)
    found = key_faults(soup, jid, published)
    assert any(message in fault for fault in found), found[:5]


def test_a_row_for_what_does_not_apply_is_seen(pages, published):
    """Kenya's Head, Reports to and Partners do not apply; its page leaves the rows out."""
    soup = pages("KE")
    assert key_faults(soup, "KE", published) == []
    soup.select_one(".state-key").append(BeautifulSoup('<div class="row" data-row="Head"><div class="k">Head</div><div class="v">Not applicable</div></div>', "html.parser"))
    assert any("the head's rows are" in fault for fault in key_faults(soup, "KE", published))


def body_faults(soup, jid, data):
    record = next(j for j in data["jurisdictions"] if j["id"] == jid)
    institute = next((i for i in data["institutes"] if i["id"] == record.get("institute_id")), None)
    tested = Counter()
    faults = check_page.state_body_faults(soup, record, data, tested) + check_page.check_note_faults(soup, record, tested)
    faults += check_page.state_quote_faults(soup, institute, data, tested) + check_page.state_funding_faults(soup, institute, data, tested)
    return faults + (check_page.state_former_name_faults(soup, record, data, tested) if institute else [])


def rewords(selector, text="Something else."):
    def change(soup):
        node = soup.select_one(selector)
        max((t for t in node.find_all(string=True) if not t.find_parent(class_="cites")), key=len).replace_with(text)
    return change


def relabels(selector, name, value):
    def change(soup):
        soup.select_one(selector)[name] = value
    return change


def adds(selector, markup):
    def change(soup):
        soup.select_one(selector).append(BeautifulSoup(markup, "html.parser"))
    return change


def closest_moved(soup):
    soup.select_one("#bodies .card").insert(0, soup.select_one("#why .body-group.closest").extract())


def groups_swapped(soup):
    first, second = soup.select("#bodies .body-group")[:2]
    first.insert_before(second.extract())


def sections_swapped(soup):
    soup.select_one("#coverage").insert_before(soup.select_one("#bodies").extract())


def unfolded(soup):
    fold = soup.select_one("#bodies details.more")
    fold.replace_with(fold.select_one("ul").extract())


def first_bodies_folded(soup):
    """As many bodies in the fold, but the first ones."""
    fold = soup.select_one("#bodies details.more")
    shown = fold.find_previous_sibling("ul")
    for li in shown.select(":scope > li")[::-1]:
        fold.ul.insert(0, li.extract())
    for li in fold.ul.select(":scope > li")[3:]:
        shown.append(li.extract())
    shown.insert_before(fold.extract())


def quotes_swapped(soup):
    first, second = soup.select("#does details.quote")[:2]
    place = first.parent
    second.parent.append(first.extract())
    place.append(second.extract())


def stage_first(soup):
    stage = soup.select_one("#why .closest li > .stage-line")
    stage.parent.select_one(":scope > .claim").insert_before(stage.extract())


def lead_among_the_bodies(soup):
    lead = next(c for c in soup.select("#why .claim") if not c.find_parent(class_="body-group"))
    soup.select_one("#why .body-group.closest").append(lead.extract())


def record_elsewhere(soup):
    record = soup.select_one('#funding [data-group="Related funding"] .funding-record')
    soup.select_one('#funding [data-group="Own funding"]').append(record.extract())



FOLDED = "a state whose list of bodies folds"  # which one that is changes with the data
TRANSLATED = "a state whose bodies have a translated quotation"
CHOSEN = {FOLDED: "#bodies details.more > ul", TRANSLATED: "#bodies .claim .quote-original"}
BODY_FAULTS = [
    ("KZ", "closest body gone", drops("#why .body-group.closest"), "bodies stand in"),
    ("KZ", "closest body elsewhere", closest_moved, "does not stand in What we found"),
    ("LU", "groups in another order", groups_swapped, "bodies stand in"),
    ("IT", "sections in another order", sections_swapped, "the sections stand in"),
    ("KZ", "another reason", rewords(".closest-reason"), "reason does not say"),
    ("KZ", "reason gone", drops(".closest-reason"), "does not follow its recorded gap"),
    ("PL", "source of a named body gone", drops("#why p.running-text .cites"), "lacks citation marks"),
    ("KZ", "label gone", drops("#why .closest > .gl"), "label is missing"),
    ("KZ", "label too many", adds("#bodies .body-group", '<p class="gl">Other bodies</p>'), "one too many"),
    ("LU", "proposed authorities called named", rewords(".authority-note", "Named to enforce the EU AI Act; that role alone does not count as an AI security institute."), "the line under AI Act authorities"),
    ("CY", "designated authorities called proposed", rewords(".authority-note", "Proposed to enforce the EU AI Act; that role alone would not count as an AI security institute."), "the line under AI Act authorities"),
    ("CY", "an authority gone", drops("#coverage .authority-roles .authority"), "not one body on the line"),
    ("KZ", "another body", rewords("#bodies .body-name"), "a body is named"),
    ("IT", "another link", relabels("#bodies .body-name a", "href", "https://example.org/"), "does not link to its recorded site"),
    ("VN", "another role", rewords("#bodies .det"), "Something else."),
    ("VN", "a body without sources", drops("#bodies .cites"), "its record"),
    (FOLDED, "bodies not folded", unfolded, "of them folded, expected"),
    (FOLDED, "the first bodies folded", first_bodies_folded, "of them folded, expected"),
    ("SI", "a body gone", drops("#bodies .body-group > ul:not(.authority-roles) > li"), "group lists"),
    ("MZ", "stage gone", drops(".stage-line"), "We found no sign that the proposal"),
    ("MZ", "stage before the claims", stage_first, "We found no sign that the proposal"),
    ("PL", "a claim gone", drops("#why .closest .claim"), "once each"),
    ("PL", "the finding's claim among the bodies", lead_among_the_bodies, "among the bodies"),
    ("CY", "another claim", rewords("#bodies .claim-text"), "sentence"),
    ("CY", "a claim without sources", drops("#bodies .claim-text .cites"), "citations"),
    ("CY", "a claim without its quote", drops("#bodies .claim details.quote"), "missing or mismatched quote disclosure"),
    ("KZ", "no warning on an expired claim", drops("#why .claim > .reread"), "expired role lacks its re-read warning"),
    ("AT", "another check note", rewords("#how > p:not(.gl, .how-dates)"), "not the record's notes"),
    ("KR", "another check date", rewords("#how > p"), "How we checked: the check line must open"),
    ("ZM", "a written note without sources", drops("#why .found-note .cites"), "does not cite the sources of the record's notes"),
    ("GR", "the development's quotation gone", drops("#why details.quote"), "not of its developments"),
    ("CY", "another quotation", rewords("#bodies .quote-text"), "a quoted text differs"),
    (TRANSLATED, "another original", rewords("#bodies .claim .quote-original"), "original differs"),
    ("PL", "anchor line gone", drops(".quote-anchor"), "a quoted text differs"),
    ("KZ", "no re-read line in a quote", drops(".quote-excerpt .reread"), "re-read line does not follow"),
    ("GB", "another quotation in functions", rewords("#does .quote-text"), "a quoted text differs"),
    ("GB", "a quotation in functions gone", drops("#does details.quote"), "Functions holds the quotes of"),
    ("GB", "quotations in each other's entries", quotes_swapped, "stands in another claim's entry"),
    ("NO", "a group of funding under another heading", rewords('#funding [data-group="Related funding"] > h3', "Own funding"), "is headed otherwise"),
    ("GB", "a funding record gone", drops("#funding .funding-record"), "records, not the institute's"),
    ("NO", "a record in another group", record_elsewhere, "stands under 'Own funding'"),
    ("NO", "another amount", rewords('#funding [data-group="Related funding"] .budget-amount', "€1m"), "amount shown as"),
    ("NO", "an amount without its rate", drops('#funding [data-group="Related funding"] .funding-native .cites'), "does not cite the amount and exchange-rate sources"),
    ("US", "a former name as if current", rewords('.state-key > .row[data-row="Mandate"] .v', "CAISI leads the work."), "former name used without marking it"),
]


@pytest.mark.parametrize("jid, change, message", [case[:1] + case[2:] for case in BODY_FAULTS], ids=[case[1] for case in BODY_FAULTS])
def test_a_fault_in_bodies_claims_or_funding_is_seen(jid, change, message, pages, published):
    if jid in CHOSEN:
        jid = next(j["id"] for j in published["jurisdictions"] if j["status"] == "none_identified" and pages(j["id"]).select_one(CHOSEN[jid]))
    soup = pages(jid)
    assert body_faults(soup, jid, published) == []
    change(soup)
    found = body_faults(soup, jid, published)
    assert any(message in fault for fault in found), found[:5]
