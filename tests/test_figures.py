"""Two-significant-figure rounding and the counts-row median, with hand-worked expectations."""

import copy
from decimal import Decimal

import pytest
from bs4 import BeautifulSoup

from scripts.check_page import MEDIAN_CEILING, check_figures_row, check_two_significant_figures, expected_staff_total, half_up_two, page_currency, short_amount, two_figures
from scripts.display import allocation_year, funding_label, median, median_bound, money, round2, staff_figure, summary_figures


@pytest.mark.parametrize(
    ("value", "qualifier", "expected"),
    [
        (8_149_876, None, 8_100_000),
        (8_150_000, None, 8_200_000),  # half up
        (640_000, None, 640_000),
        (70_028_600, None, 70_000_000),
        (31, None, 31),
        (125, "at_least", 120),  # a lower bound never rounds up
        (125, "at_most", 130),  # an upper bound never rounds down
        (121, "more_than", 120),
        (121, "less_than", 130),
        (124, "nearly", 130),  # "nearly 124" is below 124, so it never rounds down
        (0, None, 0),
    ],
)
def test_round2(value, qualifier, expected):
    assert round2(value, qualifier) == expected


@pytest.mark.parametrize(
    ("value", "text"),
    [(70_000_000, "70m"), (8_100_000, "8.1m"), (8_000_000, "8.0m"), (6_000_000, "6.0m"), (10_000_000, "10m"), (640_000, "640k"), (6_400, "6.4k"), (6_000, "6.0k"), (1_200_000_000, "1.2bn"), (1_000_000_000, "1.0bn"), (31, "31")],
)
def test_money_text(value, text):
    assert money(value) == text


def test_staff_figure_keeps_qualifier_and_rounds_to_two_figures():
    assert [staff_figure(200, "about"), staff_figure(125, "at_least"), staff_figure(31, "exact"), staff_figure(1234)] == ["~200", "~120+", "31", "~1,200"]


@pytest.mark.parametrize(("total", "qualifier"), [(200, "about"), (125, "at_least"), (31, "exact"), (1234, None), (1250, "at_most"), (1234, "about"), (34, "exact")])
def test_gate_oracle_agrees_with_the_producer_on_staff_text(total, qualifier):
    assert expected_staff_total({"total": total, "total_qualifier": qualifier}) == staff_figure(total, qualifier)
    assert staff_figure(1250, "at_most") == "up to ~1,300"


def test_median_odd_and_even():
    assert median([5, 1, 3]) == Decimal(3)
    assert median([34, 31, 38, 200]) == Decimal(36)  # mean of 34 and 38
    assert median([7]) == Decimal(7)
    with pytest.raises(ValueError):
        median([])


def institute(name, jurisdiction, eur=None, staff=None, kind="state"):
    funding = {"x": {"currency": "EUR", "annual_amount": eur, "eur_per_year_est": eur}} if eur is not None else {}
    people = {"s": {"total": staff, "display": {"total": str(staff)}}} if staff is not None else {}
    return {"id": name, "jurisdiction_id": jurisdiction, "status": "established", "display": {
        "funding_records": funding, "budget": "x" if funding else None, "comparison_funding": "x" if funding else None,
        "staff_records": people, "total_staff": "s" if people else None}}


def budget_cards(data):
    """Supply the budget values that the no-budget count reads, for this fixture's states."""
    jurisdictions = {j["id"]: j for j in data["jurisdictions"]}
    cards = []
    for institute in data["institutes"]:
        jid = institute["jurisdiction_id"]
        if institute["status"] != "established" or jurisdictions[jid]["kind"] == "supranational":
            continue
        display = institute["display"]
        record = display["funding_records"].get(display["budget"])
        value = record["display"]["value"] if record else "Not published"
        cards.append(f'<article class="card" data-j="{jid}"><div class="row" data-track="9"><div class="v">{page_currency(value)}</div></div></article>')
    return "".join(cards)


def figures_row(budget, budget_top, staff, staff_top, data):
    """Two median inputs in states A and B (B highest), with the cards used by the no-budget count."""
    def fig(figure, text):
        return f'<div class="figure"><b>{page_currency(figure)}</b><span>{page_currency(text)}</span></div>'
    return BeautifulSoup('<div id="figures">' + fig(budget, f"median annual budget of 2 institutes. <em>B highest at {budget_top}.</em>") + fig(staff, f"median staff of 2 institutes. <em>B highest at {staff_top}.</em>") + fig("0 of 2", 'established institutes publish no <span class="info-glue">budget.<button type="button" class="info" id="figures-scope" data-tip="Counts cover the 2 established state institutes.">i</button></span>') + '</div>' + budget_cards(data), "html.parser")


def counts(rows):
    data = {"dataset": {"exchange_rates": [{"currency": "USD", "eur_per_unit": 1}]}, "jurisdictions": [{"id": j, "kind": "state"} for j in "ABCDE"] + [{"id": "EU", "kind": "supranational"}], "institutes": rows}
    return summary_figures(data)


def test_counts_odd_n_names_the_middle_and_the_highest():
    result = counts([institute("a", "A", 70_028_600), institute("b", "B", 8_849_690), institute("c", "C", 4_252_700)])
    assert result["budget"] == {"n": 3, "median": "EUR 8.8m", "highest": "~EUR 70m", "highest_jurisdiction_id": "A"}


def test_counts_even_n_averages_the_middle_pair():
    result = counts([institute("a", "A", 70_028_600), institute("b", "B", 8_849_690), institute("c", "C", 6_334_220), institute("d", "D", 4_252_700)])
    # (8,849,690 + 6,334,220) / 2 = 7,591,955
    assert result["budget"]["median"] == "EUR 7.6m" and result["budget"]["n"] == 4


def test_staff_counts_exclude_the_eu_and_state_median_is_rounded():
    rows = [institute("a", "A", staff=200), institute("b", "B", staff=34), institute("c", "C", staff=31), institute("d", "D", staff=38), institute("eu", "EU", staff=125)]
    assert counts(rows)["headcount"] == {"n": 4, "median": "36", "highest": "200", "highest_jurisdiction_id": "A"}


def test_budget_counts_exclude_the_eu():
    rows = [institute("a", "A", 70_000_000), institute("b", "B", 8_000_000), institute("eu", "EU", 90_000_000)]
    assert counts(rows)["budget"] == {"n": 2, "median": "EUR 39m", "highest": "EUR 70m", "highest_jurisdiction_id": "A"}


def test_highest_budget_keeps_its_bound_and_large_staff_median_has_no_exponent():
    top = institute("a", "A", 8_849_690)
    top["display"]["funding_records"]["x"]["amount_qualifier"] = "at_most"
    result = counts([top, institute("b", "B", 4_000_000)])
    assert result["budget"]["highest"] == "up to ~EUR 8.9m"
    from scripts.check_page import half_up_two
    assert format(int(half_up_two(150)), ",") == "150"


def test_fewer_than_two_gives_no_tile():
    assert counts([institute("a", "A", 5_000_000)]) == {"budget": None, "headcount": None}


@pytest.mark.parametrize("text", ["EUR 70m", "~EUR 8.1m (USD 9.1m)", "EUR 640k", "36", "31", "~200", "120+", "EUR 1.2bn", "€0–80m a year", "0–250 people"])
def test_gate_accepts_two_figures(text):
    assert two_figures(text)


@pytest.mark.parametrize("text", ["EUR 8.15m", "EUR 641k", "12.875", "1,234", "~EUR 70.03m", "KRW 3.975bn"])
def test_gate_rejects_three_or_more_figures(text):
    assert not two_figures(text)


def test_rounded_native_figures_are_marked_and_exact_ones_are_not():
    base = {"kind": "one_off", "currency": "KRW", "commitment": "adopted"}
    def shown(amount, **extra):
        return funding_label({**base, "amount": amount, **extra}, annual=False, context=False)[0]

    assert shown(3_975_000_000) == "~KRW 4.0bn"
    assert shown(13_500_000, currency="EUR") == "~EUR 14m"
    assert shown(8_800_000_000) == "KRW 8.8bn"
    assert shown(9_000_000, amount_qualifier="at_most") == "up to KRW 9.0m"
    assert shown(9_150_000, amount_qualifier="at_most") == "up to ~KRW 9.2m"
    converted = {**base, "currency": "USD", "annual_amount": 10_000_000, "eur_per_year_est": 8_849_690, "kind": "annual"}
    assert funding_label(converted, annual=True, rates={"USD": 0.884969})[0] == "~EUR 8.8m (USD 10m)"
    converted["annual_amount"] = 12_875_000
    assert funding_label(converted, annual=True, rates={"USD": 0.884969})[0] == "~EUR 11m (~USD 13m)"


def test_two_figure_gate_fails_when_a_selector_matches_nothing():
    errors = check_two_significant_figures(BeautifulSoup("<p>nothing here</p>", "html.parser"))
    assert errors and all("matches no node" in e for e in errors)


@pytest.mark.parametrize("kind,bad", [("budget", "~EUR 8.15m"), ("staff", "1,234")])
def test_two_figure_gate_reads_each_chart_and_requires_figures(kind, bad):
    soup = BeautifulSoup(page_currency('''<div class="fund-list" data-kind="budget"><div class="fund-budget"><div class="fund-value"><span class="fund-figure"><strong><abbr aria-description="A year, 2026, adopted.">~EUR 8.2m</abbr></strong><span class="cites">123</span></span></div></div></div>
      <div class="fund-list" data-kind="staff"><div class="fund-staff"><div class="fund-value"><span class="fund-figure"><strong><abbr aria-description="As at 12 Nov 2026, about.">~1,200</abbr></strong></span></div></div></div>
      <table><tbody id="world-rows"><tr><td data-col="budget"><span class="budget-amount">EUR 8.2m</span></td><td data-col="staff">~1,200</td></tr></tbody></table>
      <div class="fund-budget-summary"><div class="fund-value"><strong>~EUR 8.2m (USD 9.1m)</strong></div></div>
      <div class="fund-staff-summary"><div class="fund-value"><strong>~1,200</strong></div><p class="fund-context">30 technical; as of 2026</p></div>
      <p class="funding-native"><span class="budget-amount">USD 9.1m</span></p>'''), "html.parser")
    assert check_two_significant_figures(soup) == []
    figure = soup.select_one(f'.fund-list[data-kind="{kind}"] strong')
    figure.string = page_currency(bad)
    assert any("more than two significant figures" in e and page_currency(bad) in e for e in check_two_significant_figures(soup))
    figure.clear()
    assert any("matches no node" in e and kind in e for e in check_two_significant_figures(soup))
    figure.decompose()
    assert any("matches no node" in e and kind in e for e in check_two_significant_figures(soup))


@pytest.mark.parametrize("currency,amount,qualifier,expected", [
    ("EUR", 9_000_000, None, "EUR 9.0m"),
    ("EUR", 9_150_000, None, "~EUR 9.2m"),
    ("USD", 9_000_000, None, "~EUR 9.0m"),
    ("EUR", 9_000_000, "about", "about EUR 9.0m"),
    ("EUR", 9_150_000, "about", "about EUR 9.2m"),
    ("USD", 9_150_000, "about", "about EUR 9.2m"),
    ("EUR", 9_000_000, "at_most", "up to EUR 9.0m"),
])
def test_annual_markers_and_highest_summary(currency, amount, qualifier, expected):
    record = {
        "currency": currency,
        "annual_amount": amount,
        "eur_per_year_est": amount,
        "amount_qualifier": qualifier,
    }
    assert funding_label(record, annual=True, rates={"USD": 1})[0].split(" (")[0] == expected
    top = institute("a", "A", amount)
    top["display"]["funding_records"]["x"].update(record)
    summary = counts([top, institute("b", "B", 1_000_000)])["budget"]
    expected_highest = expected[0].lower() + expected[1:] if qualifier else expected
    assert summary["highest"] == expected_highest


@pytest.mark.parametrize("staff,expected", [([1, 2], "1.5"), ([1, 1], "1"), ([0, 1], "0.5"), ([1200, 1400], "1,300")])
def test_staff_median_gate_and_truncation_mutation(staff, expected):
    from scripts.check_page import check_figures_row

    rows = [institute("a", "A", 1_000_000, staff[0]), institute("b", "B", 1_000_000, staff[1])]
    for row in rows:
        row["display"]["funding_records"]["x"]["display"] = {"value": "EUR 1.0m"}
    data = {"institutes": rows, "jurisdictions": [{"id": key, "name": key, "kind": "state"} for key in "AB"]}
    soup = figures_row("EUR 1.0m", "EUR 1.0m", expected, staff[1], data)
    assert counts(rows)["headcount"]["median"] == expected
    assert check_figures_row(soup, data) == []
    tile = soup.select("#figures > .figure b")[1]  # Exactly three figures in this fixture; the second is staff.
    tile.string = "1" if expected == "1.5" else "99"
    errors = check_figures_row(soup, data)
    assert any("staff median figure" in error and "differs from the data median" in error for error in errors)
    assert not any("matched 0" in error for error in errors), errors
    tile.string = expected
    assert check_figures_row(soup, data) == []
    tile.string = "~" + expected
    errors = check_figures_row(soup, data)
    assert any("staff median figure" in error and "carries ~" in error for error in errors)
    assert not any("matched 0" in error for error in errors), errors
    tile.string = expected


@pytest.mark.parametrize(
    "currency,amount,qualifier,figure",
    [
        ("EUR", 9_000_000, None, "EUR 9m"),
        ("EUR", 9_150_000, None, "~EUR 9.2m"),
        ("USD", 9_000_000, None, "~EUR 9m"),
        ("EUR", 9_150_000, "about", "about EUR 9.2m"),
        ("USD", 9_000_000, "about", "about EUR 9m"),
        ("EUR", 1_249_999, None, "~EUR 1.2m"),
        ("EUR", 1_299_999, "at_least", "at least ~EUR 1.2m"),
        ("EUR", 1_200_001, "at_most", "up to ~EUR 1.3m"),
    ],
)
def test_funding_gate_approximation_marker_mutation(currency, amount, qualifier, figure):
    from scripts.check_page import check_funding_bars

    class Node:
        def __init__(self, soup):
            self.soup = soup

        def locator(self, selector):
            return Node(self.soup.select_one(selector))

        def count(self):
            return int(self.soup is not None)

        def get_attribute(self, name):
            return self.soup.get(name)

        def inner_text(self):
            return self.soup.get_text(" ", strip=True)

        def evaluate_all(self, expression):
            # This fixture checks amount text; the width oracle has separate numerical mutants.
            return [] if self.soup is None else [{"institute": "a", "track": 160, "width": record["eur_per_year_est"] / 10_000_000 * 160,
                                                  "minimum": 0, "stated_value": record["eur_per_year_est"], "stated_scale": 10_000_000}]

    chart_figure = figure.replace("about ", "~").replace("at least ", "") + ("+" if qualifier == "at_least" else "")
    soup = BeautifulSoup(page_currency('<div class="fund-budget-head"><span class="fund-scale">EUR 0–10m a year</span></div><div class="fund-staff-head"><span class="fund-scale">0–50 people</span></div>'
                         f'<div id="fund-rows"><div class="fund-list" data-kind="budget"><li class="fund-item" data-j="A" data-institute="a" data-funding-id="x"><div class="fund-budget"><div class="fund-value"><strong>{chart_figure}</strong></div><div class="bar-value"></div></div></li></div><details class="fund-detail" data-institute="a"><div class="fund-budget-summary"><strong>{figure}</strong></div></details></div>'), "html.parser")
    record = {
        "id": "x",
        "currency": currency,
        "annual_amount": amount,
        "eur_per_year_est": amount,
        "amount_qualifier": qualifier,
        "commitment": "adopted",
    }
    from scripts.published import annual_eur_estimate

    record["eur_per_year_est"] = annual_eur_estimate(record, {"USD": 1})
    data = {
        "dataset": {"exchange_rates": [{"currency": "USD", "eur_per_unit": 1}]},
        "jurisdictions": [{"id": "A", "status": "established"}],
        "institutes": [{"id": "a", "jurisdiction_id": "A", "status": "established", "funding": [record]}],
    }
    if currency != "EUR":
        from scripts.check_page import short_amount, half_up_two

        stated = short_amount(half_up_two(amount))
        mark = "~" if half_up_two(amount) != amount else ""
        figure += f" ({mark}USD {stated})"
        soup.select_one(".fund-budget-summary strong").string = page_currency(figure)
    assert check_funding_bars(Node(soup), data, {"A": "x"}) == []
    figure = chart_figure
    strong = soup.select_one(".fund-budget strong")
    strong.string = page_currency(figure.replace("~EUR", "EUR") if "~EUR" in figure else figure.replace("EUR", "~EUR"))
    assert check_funding_bars(Node(soup), data, {"A": "x"}) == ["A: comparison approximation marker differs from selected record"]
    strong.string = page_currency(figure)
    assert check_funding_bars(Node(soup), data, {"A": "x"}) == []
    for kind, old in [("budget", page_currency("0 to EUR 10m a year")), ("staff", "0 to 50 people")]:
        scale = soup.select_one(f".fund-{kind}-head .fund-scale")
        correct = scale.get_text()
        scale.string = old
        assert any(f"funding {kind}: head must state" in error for error in check_funding_bars(Node(soup), data, {"A": "x"}))
        scale.string = correct


@pytest.mark.parametrize(
    "amount,qualifier,expected",
    [
        (1_249_999, None, "~EUR 1.2m"),
        (1_299_999, None, "~EUR 1.3m"),
        (1_299_999, "at_least", "at least ~EUR 1.2m"),
        (1_200_001, "at_most", "up to ~EUR 1.3m"),
        (1_300_000, "at_least", "at least EUR 1.3m"),
        (1_200_000, "at_most", "up to EUR 1.2m"),
    ],
)
def test_annual_display_rounds_primary_amount_once(amount, qualifier, expected):
    from scripts.published import annual_eur_estimate

    record = {
        "kind": "annual",
        "currency": "EUR",
        "amount": amount,
        "annual_amount": amount,
        "amount_qualifier": qualifier,
    }
    record["eur_per_year_est"] = annual_eur_estimate(record, {})
    assert funding_label(record, annual=False)[0] == expected
    assert funding_label(record, annual=True)[0] == expected
    from scripts.display import derive_display
    from test_display import document, funding

    data = document()
    data["institutes"][0]["funding"] = [funding("budget", **record)]
    shown = derive_display(data)["institutes"][0]["funding"][0]["display"]
    assert shown["value"] == shown["native_value"] == expected


@pytest.mark.parametrize(
    "amount,qualifier,raw,exported,expected",
    [
        (2_499_998, None, "1249999.0", 1_250_000, "~EUR 1.2m (~USD 2.5m)"),
        (
            2_599_998,
            "at_least",
            "1299999.0",
            1_299_990,  # a lower bound exports rounded down, never up to 1.3m
            "at least ~EUR 1.2m (~USD 2.5m)",
        ),
        (2_400_002, "at_most", "1200001.0", 1_200_010, "up to ~EUR 1.3m (~USD 2.5m)"),
    ],
)
def test_converted_boundary_uses_raw_product(
    amount, qualifier, raw, exported, expected
):
    from scripts.published import annual_eur_amount, annual_eur_estimate
    from scripts.display import derive_display
    from test_display import document, funding

    data = document()
    data["dataset"]["exchange_rates"] = [{"currency": "USD", "eur_per_unit": 0.5}]
    record = funding(
        "budget",
        amount=amount,
        annual_amount=amount,
        currency="USD",
        amount_qualifier=qualifier,
    )
    assert annual_eur_amount(record, {"USD": 0.5}) == Decimal(raw)
    record["eur_per_year_est"] = annual_eur_estimate(record, {"USD": 0.5})
    assert record["eur_per_year_est"] == exported
    data["institutes"][0]["funding"] = [record]
    shown = derive_display(data)["institutes"][0]["funding"][0]["display"]
    assert shown["value"] == expected
    assert (
        shown["native_value"]
        == {
            None: "~USD 2.5m",
            "at_least": "at least ~USD 2.5m",
            "at_most": "up to ~USD 2.5m",
        }[qualifier]
    )


def test_annual_display_requires_primary_inputs():
    with pytest.raises(ValueError, match="annual_amount"):
        funding_label({"eur_per_year_est": 1_250_000}, annual=True)
    with pytest.raises(ValueError, match="exchange rate"):
        funding_label({"annual_amount": 2_499_998, "currency": "USD"}, annual=True)


def test_summary_median_avoids_export_double_rounding():
    rows = [institute("a", "A", 1_250_000, 31), institute("b", "B", 1_250_000, 31)]
    for row in rows:
        row["display"]["funding_records"]["x"]["annual_amount"] = 1_249_999
    assert counts(rows)["budget"]["median"] == "EUR 1.2m"

    from scripts.check_page import check_figures_row

    for row in rows:
        row["display"]["funding_records"]["x"]["display"] = {"value": "~EUR 1.2m"}
    data = {
        "institutes": rows,
        "jurisdictions": [{"id": key, "name": key, "kind": "state"} for key in "AB"],
    }
    html = str(figures_row("EUR 1.2m", "~EUR 1.2m", "31", "31", data))
    assert check_figures_row(BeautifulSoup(html, "html.parser"), data) == []
    broken = html.replace(page_currency("<b>EUR 1.2m</b>"), page_currency("<b>EUR 1.3m</b>"))
    errors = check_figures_row(BeautifulSoup(broken, "html.parser"), data)
    assert any(
        "budget median figure" in e
        for e in errors
    )
    assert not any("matched 0" in e for e in errors), errors
    assert check_figures_row(BeautifulSoup(html, "html.parser"), data) == []


def test_figures_note_names_institutes_in_neither_number():
    from scripts.check_page import check_figures_row

    rows = [institute("a", "A", 1_000_000, 10), institute("b", "B", 2_000_000, 20), institute("c", "C", None, None)]
    for row in rows[:2]:
        row["display"]["funding_records"]["x"]["display"] = {"value": "EUR 1.0m"}
    rows[2]["display"].update(budget="y", funding_records={"y": {"kind": "one_off", "commitment": "adopted", "display": {"value": "EUR 1.0m one-off"}}})
    data = {"institutes": rows, "jurisdictions": [{"id": key, "name": key, "kind": "state"} for key in "ABC"]}
    note = "Counts cover the 3 established state institutes. C's budget is a one-off amount, so it counts neither in the budget median nor among those with no budget."
    html = str(figures_row("EUR 1.5m", "EUR 1.0m", "15", "20", data)).replace("0 of 2", "0 of 3").replace("Counts cover the 2 established state institutes.", note)
    assert [e for e in check_figures_row(BeautifulSoup(html, "html.parser"), data) if "figures row" in e] == []
    assert check_figures_row(BeautifulSoup(html, "html.parser"), data) == []
    stale = html.replace(note, "Counts cover the 3 established state institutes.")
    errors = check_figures_row(BeautifulSoup(stale, "html.parser"), data)
    assert any("(i) reading" in e and note in e for e in errors)
    assert not any("matched 0" in e for e in errors), errors


@pytest.mark.parametrize("value", [8_000_000, 8_020_000, 5_990_000, 10_000_000, 95_000, 1_000_000_000, 640_000, 9_950_000])
def test_gate_oracle_agrees_with_the_producer_on_amount_text(value):
    assert short_amount(half_up_two(value)) == money(round2(value))


def test_budget_median_over_a_bound_keeps_it_and_rounds_towards_it():
    # Hand-worked: 5,993,970 / 8,020,000 / 8,849,690 (up to) / 70,028,600; median of four = (8,020,000 + 8,849,690) / 2 = 8,434,845.
    rows = [institute("au", "A", 5_993_970), institute("kr", "B", 8_020_000), institute("us", "C", 8_849_690), institute("gb", "D", 70_028_600)]
    assert counts(rows)["budget"]["median"] == "EUR 8.4m"  # no bound: half up
    rows[2]["display"]["funding_records"]["x"]["amount_qualifier"] = "at_most"
    assert counts(rows)["budget"]["median"] == "up to EUR 8.5m"  # an upper bound rounds up
    rows[2]["display"]["funding_records"]["x"]["amount_qualifier"] = "about"
    assert counts(rows)["budget"]["median"] == "EUR 8.4m"  # about is not a bound
    # The gate expects the same text and rejects the unbounded one.
    rows[2]["display"]["funding_records"]["x"]["amount_qualifier"] = "at_most"
    for row in rows:
        row["display"]["funding_records"]["x"]["display"] = {"value": "EUR 1.0m"}
    data = {"institutes": rows, "jurisdictions": [{"id": key, "name": key, "kind": "state"} for key in "ABCD"]}
    # A ceiling carries the tooltip that says why it can sit above its bar (site/index.html MEDIAN_CEILING).
    tipped = lambda budget, tip=True: f'<abbr class="g" data-exp="{MEDIAN_CEILING}">{page_currency(budget)}</abbr>' if tip and budget.startswith("up to") else page_currency(budget)  # noqa: E731
    figures = lambda budget, tip=True: BeautifulSoup(  # noqa: E731
        '<div id="figures"><div class="figure"><b>' + tipped(budget, tip) + '</b><span>median annual budget of 4 institutes. D EUR 1.0m.</span></div>'
        '<div class="figure"><b>0</b><span>x</span></div><div class="figure"><b>0 of 0</b><span>established institutes publish no budget.</span></div></div>' + budget_cards(data),
        "html.parser",
    )
    def budget_errors(soup):
        errors = check_figures_row(soup, data)
        assert not any("matched 0" in e for e in errors), errors
        return [e for e in errors if e.startswith("budget median")]
    assert budget_errors(figures("up to EUR 8.5m")) == []
    assert budget_errors(figures("up to EUR 8.5m", tip=False)) == [page_currency(f"budget median 'up to EUR 8.5m' is a ceiling but lacks the tooltip {MEDIAN_CEILING!r}")]
    assert budget_errors(figures("EUR 8.4m")) == [page_currency("budget median figure 'EUR 8.4m' differs from the data median 'up to EUR 8.5m'")]
    # A lower bound rounds down.
    rows[2]["display"]["funding_records"]["x"].update(amount_qualifier="at_least", annual_amount=8_920_000, eur_per_year_est=8_920_000)
    # (8,020,000 + 8,920,000) / 2 = 8,470,000: half up 8.5m, floor 8.4m.
    assert counts(rows)["budget"]["median"] == "at least EUR 8.4m"
    assert budget_errors(figures("at least EUR 8.4m")) == []
    assert budget_errors(figures("EUR 8.5m")) == [page_currency("budget median figure 'EUR 8.5m' differs from the data median 'at least EUR 8.4m'")]


def test_median_bound_needs_one_direction():
    assert [median_bound(set()), median_bound({None, "about"}), median_bound({None, "at_most"}), median_bound({"nearly"}), median_bound({"at_least"}), median_bound({None, "more_than"})] == [None, None, "at_most", "at_most", "at_least", "at_least"]
    with pytest.raises(ValueError, match="mixes upper and lower bounds"):
        median_bound({"at_most", "at_least"})


@pytest.mark.parametrize(
    ("period", "start", "end", "expected"),
    [
        ("2025-26 to 2028-29", "2026-07-01", "2027-06-30", "2026-27"),
        ("2026/27 to 2029/30", "2026-04-01", "2027-03-31", "2026/27"),
        ("2025 to 2028", "2026-01-01", "2026-12-31", "2026"),
    ],
)
def test_current_year_allocation_names_its_own_year(period, start, end, expected):
    assert allocation_year({"start": start, "end": end}, period) == expected
    record = {"currency": "EUR", "kind": "multi_year", "amount": 40_000_000, "annual_amount": 10_500_000, "eur_per_year_est": 10_500_000,
              "period": period, "commitment": "announced", "annual_basis_code": "allocation_current_year", "annual_period": {"start": start, "end": end}}
    assert funding_label(record, annual=True, context=False)[1] == ["a year", f"{expected} allocation", "announced"]
    assert funding_label(record, annual=False, context=False)[1] == ["multi-year", period, "announced"]  # the whole amount keeps its period
    record["period"] = period + " (announced)"  # a commitment stated only in the hidden period label is still shown
    assert funding_label(record, annual=True, context=False)[1] == ["a year", f"{expected} allocation", "announced"]
    assert funding_label(record, annual=False, context=False)[1] == ["multi-year", period + " (announced)"]


def test_figures_note_counts_established_state_institutes():
    from scripts.check_page import check_figures_row

    rows = [institute("a", "A", 1_000_000, 31), institute("b", "B", 1_000_000, 31)]
    for row in rows:
        row["display"]["funding_records"]["x"]["display"] = {"value": "EUR 1.0m"}
    data = {"institutes": rows, "jurisdictions": [{"id": key, "name": key, "kind": "state"} for key in "AB"]}
    html = str(figures_row("EUR 1.0m", "EUR 1.0m", "31", "31", data))
    assert check_figures_row(BeautifulSoup(html, "html.parser"), data) == []
    wrong = html.replace("the 2 established", "the 11 established")
    errors = check_figures_row(BeautifulSoup(wrong, "html.parser"), data)
    assert any("does not end with one (i)" in e for e in errors)
    assert not any("matched 0" in e for e in errors), errors
    missing = BeautifulSoup(html, "html.parser")
    missing.select_one("#figures-scope").decompose()
    errors = check_figures_row(missing, data)
    assert any("does not end with one (i)" in e for e in errors)
    assert not any("matched 0" in e for e in errors), errors
    moved = BeautifulSoup(html, "html.parser")
    mark = moved.select_one("#figures-scope").extract()
    moved.select("#figures > .figure")[1].insert(0, mark)  # in the staff figure, not at the end of the row
    errors = check_figures_row(moved, data)
    assert any("does not end with one (i)" in e for e in errors)
    assert not any("matched 0" in e for e in errors), errors
    rows[1]["status"] = "planned"  # a planned institute's budget in the medians would make the note false
    errors = check_figures_row(BeautifulSoup(html.replace("0 of 2", "0 of 1").replace("the 2 established", "the 1 established"), "html.parser"), data)
    assert any("not established (b)" in e for e in errors)
    assert not any("matched 0" in e for e in errors), errors


def test_figures_note_layout_mutations():
    from scripts.check_page import figures_note_layout_errors

    assert figures_note_layout_errors({"visible": True}) == []
    assert figures_note_layout_errors(None) == ["figures row: counts (i) missing"]
    assert any("not visible" in e for e in figures_note_layout_errors({"visible": False}))


def test_first_output_line_guards():
    from scripts.check_page import expected_first_output_line, first_output_data_errors, first_output_part_errors

    line = 'First known work of Test: "Report".'
    first = {"id": "a-first-output", "event": "first_output", "short": "First known work of Test.", "description": line,
             "date": "2025-01-02", "output_lineage": "report"}
    other = {"id": "a-launch", "event": "launched", "short": "Launched."}
    output = {"lineage": "report", "title": "Report", "attribution": "own_publication", "source_ids": [],
              "date": "2024-12-01", "credit": {"date": "2025-01-02"}}
    data = {"jurisdictions": [{"id": "A", "timeline": [other, first]}],
            "institutes": [{"jurisdiction_id": "A", "name": "Test Institute", "short_name": "Test", "outputs": [output]}]}

    for kind in ("published_work", "joint_testing", "none"):
        output["qualifies_as"] = kind
        assert expected_first_output_line(data, "A", first) == line
        assert first_output_data_errors(data) == []
    assert first_output_part_errors([line], [first], data, "A") == []
    assert first_output_part_errors(["Launched.", line], [other, first], data, "A") == []
    assert first_output_part_errors([line[:-1]], [first], data, "A")
    assert first_output_part_errors(["Launched.", "Wrong work."], [other, first], data, "A")
    assert first_output_part_errors(["Launched."], [other, first], data, "A")
    assert first_output_part_errors(["Something else."], [other], data, "A") == []
    first["short"] = line  # the 12-word short never carries the work
    assert first_output_data_errors(data)
    first["short"] = "First known work of Test."
    first["description"] = 'First known work of Test: "Wrong title".'
    assert first_output_data_errors(data)
    assert first_output_part_errors([first["description"]], [first], data, "A")
    assert first_output_part_errors([line], [first], data, "A")
    first["description"] = line
    data["sources"] = [{"id": sid, "output_lineage": "report", "output_role": "document", "title": "Report", "title_en": f"English {sid}"}
                       for sid in ("one", "two")]
    output["source_ids"] = ["one", "two"]
    assert expected_first_output_line(data, "A", first) == ""  # conflicting translations: no line is right
    assert first_output_data_errors(data)
    data["sources"], output["source_ids"] = [], []
    first["output_lineage"] = "missing"
    assert first_output_data_errors(data)
    assert first_output_part_errors([line], [first], data, "A")


@pytest.mark.parametrize("size,all_contributors,ending", [
    (1, True, '"English title?"'),
    (2, True, '"English title?" and "Report b".'),
    (2, False, '"English title?" and "Report b".'),
    (3, True, '"English title?" and two more.'),
    (11, False, '"English title?" and 10 more.'),
])
def test_first_output_oracle_titles_and_plural(size, all_contributors, ending):
    from scripts.check_page import expected_first_output_line

    works = [{"lineage": chr(ord("a") + n), "date": "2024", "credit": {"date": "2025"}, "title": f"Report {chr(ord('a') + n)}",
              "attribution": "named_contributor", "source_ids": ["source"]} for n in range(size)]
    if not all_contributors:
        works[-1]["attribution"] = "own_publication"
    later = {**works[0], "lineage": "later", "credit": {"date": "2026"}}
    data = {"institutes": [{"jurisdiction_id": "A", "name": "Test Institute", "outputs": [later, *reversed(works)]}],
            "sources": [{"id": "source", "output_lineage": "a", "output_role": "document", "title": "Report a", "title_en": "English title?"}]}
    first = {"date": "2025", "output_lineage": "a"}
    relation = "with Test Institute as a contributor" if all_contributors else "of Test Institute"
    assert expected_first_output_line(data, "A", first) == f'First known {"work" if size == 1 else "works"} {relation}: {ending}'
    for field, value in (("id", "unlinked"), ("output_role", "announcement"), ("output_lineage", "other"), ("title", "Different title"), ("title_en", "")):
        changed = copy.deepcopy(data)
        changed["sources"][0][field] = value
        assert '"Report a"' in expected_first_output_line(changed, "A", first)
