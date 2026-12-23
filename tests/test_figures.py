"""Figure rounding (three significant figures for a figure the record states, two for ours) and the counts-row median, with hand-worked expectations."""

import copy
from decimal import Decimal

import pytest
from bs4 import BeautifulSoup

from scripts.check_page import check_figures_row, check_significant_figures, expected_staff_total, figure_text, half_up, page_currency, within_figures
from scripts.display import AMOUNT_PREFIX, allocation_year, amount_text, funding_label, median, median_bound, money, per_person_label, rounded, staff_figure, summary_figures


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
        (124, "nearly", 120),  # "nearly" is no bound: to nearest, as "about" (hub, 11 Dec 2026)
        (0, None, 0),
    ],
)
def test_our_figures_round_to_two(value, qualifier, expected):
    assert rounded(value, qualifier, ours=True)[0] == expected


@pytest.mark.parametrize(
    ("value", "qualifier", "expected", "figures"),
    [
        (13_500_000, None, 13_500_000, None),  # France: shown as stated
        (204_600_000, None, 205_000_000, 3),  # India
        (3_975_000_000, None, 3_980_000_000, 3),  # Korea: half up
        (26_999_545, None, 27_000_000, 3),  # Canada: the rounding's zero is a figure, "27.0m"
        (243, None, 243, None),  # staff under 1,000 stay exact
        (1_234, "at_least", 1_230, 3),  # a lower bound never rounds up
        (1_235, "at_most", 1_240, 3),  # an upper bound never rounds down
        (1_241, "nearly", 1_240, 3),  # to nearest
        (0, None, 0, None),
    ],
)
def test_source_figures_round_to_three(value, qualifier, expected, figures):
    assert rounded(value, qualifier, ours=False) == (expected, figures)


@pytest.mark.parametrize(
    ("value", "text"),
    [(70_000_000, "70m"), (8_100_000, "8.1m"), (8_000_000, "8.0m"), (6_000_000, "6.0m"), (10_000_000, "10m"), (640_000, "640k"), (6_400, "6.4k"), (6_000, "6.0k"), (1_200_000_000, "1.2bn"), (1_000_000_000, "1.0bn"), (31, "31")],
)
def test_money_text(value, text):
    assert money(value) == text


@pytest.mark.parametrize(
    ("value", "ours", "text"),
    [(13_500_000, False, "13.5m"), (204_600_000, False, "205m"), (29_800_000, False, "29.8m"), (20_100_000_000, False, "20.1bn"), (3_975_000_000, False, "3.98bn"),
     (26_999_545, False, "27.0m"), (26.999545, False, "27.0"), (2.499, False, "2.50"), (9.999, False, "10.0"), (999.96, False, "1.00k"), (99_996_000, False, "100m"), (68_473_000, False, "68.5m"), (50_000_000, False, "50m"), (8_000_000, False, "8.0m"), (13_500_000, True, "14m"), (26_999_545, True, "27m")],
)
def test_amount_text_follows_the_owner_results(value, ours, text):
    assert amount_text(value, ours=ours) == text  # owner, 8 Dec 2026: "CAD 27.0m", "EUR 68.5m", "INR 205m", "KRW 3.98bn"


def test_staff_figure_keeps_qualifier_and_rounds_to_three_figures():
    assert [staff_figure(243), staff_figure(109), staff_figure(200, "about"), staff_figure(125, "at_least"), staff_figure(31, "exact"), staff_figure(1234)] == ["243", "109", "about 200", "125+", "31", "1,230"]


@pytest.mark.parametrize(("total", "qualifier"), [(200, "about"), (125, "at_least"), (31, "exact"), (1234, None), (1235, "at_most"), (1234, "about"), (1239, "at_least"), (34, "exact"), (243, None)])
def test_gate_oracle_agrees_with_the_producer_on_staff_text(total, qualifier):
    assert expected_staff_total({"total": total, "total_qualifier": qualifier}) == staff_figure(total, qualifier)
    assert staff_figure(1235, "at_most") == "up to 1,240"


@pytest.mark.parametrize("qualifier", [*AMOUNT_PREFIX, None, "exact"])
@pytest.mark.parametrize("currency,amount", [("EUR", 1250), ("USD", 1200), ("USD", 1250)])
def test_figures_use_one_hedge(qualifier, currency, amount):
    record = {"currency": currency, "amount": amount, "annual_amount": amount, "amount_qualifier": qualifier}
    labels = [
        (funding_label(record, annual=True, rates={"USD": 0.5})[0].split(" (")[0], currency != "EUR"),
        (per_person_label(record, {"population": {"value": 1000}}, {"USD": 0.5}), True),  # a division is always ours
    ]
    for label, ours in labels:  # ~ marks only our figures (a conversion, a division), and a stated qualifier replaces it
        if qualifier in AMOUNT_PREFIX:
            assert label.startswith(AMOUNT_PREFIX[qualifier]) and "~" not in label
        else:
            assert label.startswith("~") == ours
    native = funding_label(record, annual=False)[0]
    staff = staff_figure(amount, qualifier)
    assert "~" not in native and "~" not in staff  # rounding alone never marks a figure
    if qualifier in AMOUNT_PREFIX:
        assert native.startswith(AMOUNT_PREFIX[qualifier])
        assert staff.endswith("+") if qualifier == "at_least" else staff.startswith(AMOUNT_PREFIX[qualifier])


def test_median_odd_and_even():
    assert median([5, 1, 3]) == Decimal(3)
    assert median([34, 31, 38, 200]) == Decimal(36)  # mean of 34 and 38
    assert median([7]) == Decimal(7)
    with pytest.raises(ValueError):
        median([])


def institute(name, jurisdiction, eur=None, staff=None, kind="state", qualifier=None, staff_qualifier=None):
    funding = {"x": {"currency": "EUR", "annual_amount": eur, "eur_per_year_est": eur, "amount_qualifier": qualifier}} if eur is not None else {}
    for record in funding.values():
        record["display"] = {"value": funding_label(record, annual=True)[0]}
    people = {"s": {"total": staff, "total_qualifier": staff_qualifier, "display": {"total": staff_figure(staff, staff_qualifier)}}} if staff is not None else {}
    return {"id": name, "jurisdiction_id": jurisdiction, "status": "established", "display": {
        "funding_records": funding, "budget": "x" if funding else None, "comparison_funding": "x" if funding else None,
        "staff_records": people, "total_staff": "s" if people else None}}


NAMES = {"AU": "Australia", "CA": "Canada", "JP": "Japan", "KR": "South Korea", "US": "United States", "GB": "United Kingdom", "FR": "France", "EU": "European Union"}


def live_rows():
    """Shaped like the live data of 4 Dec 2026: five compared budgets, the US one a ceiling; five staff totals; Japan's budget shown but not compared; France with neither."""
    jp = institute("jp", "JP", staff=31, staff_qualifier="exact")
    jp["display"].update(budget="y", funding_records={"y": {"kind": "annual", "commitment": "adopted", "currency": "EUR", "display": {"value": "~EUR 52m"}}})
    return [
        institute("gb", "GB", 105_042_959, 243, staff_qualifier="exact"),
        institute("fr", "FR"),
        institute("us", "US", 8_849_690, 34, qualifier="at_most", staff_qualifier="exact"),
        institute("ca", "CA", 6_334_220),
        jp,
        institute("kr", "KR", 8_019_547, 38, staff_qualifier="exact"),
        institute("au", "AU", 5_993_971, 29, staff_qualifier="exact"),
    ]


def live_data(rows=None):
    rows = live_rows() if rows is None else rows
    return {"dataset": {"exchange_rates": []}, "institutes": rows, "jurisdictions": [{"id": key, "name": name, "kind": "supranational" if key == "EU" else "state"} for key, name in NAMES.items()]}


# Hand-worked from live_rows (euro amounts the records state, so three figures and no ~): the UK is the one figure more than three
# times the median (budget median 8,019,547, staff 34), so budgets run 5,993,971 to 8,849,690 (a ceiling, so up): EUR 6-9m; staff 29 to 38.
BUDGET_RULE = " The typical range leaves out budgets more than three times the median or below a third of it; those are listed separately."
STAFF_RULE = " The typical range leaves out staff figures more than three times the median or below a third of it; those are listed separately."
BUDGET_NOTE = ("Published by 5 of the 7 established state institutes: Australia EUR 5.99m, Canada EUR 6.33m, Korea EUR 8.02m, US up to EUR 8.85m, UK EUR 105m."
               + BUDGET_RULE + " Japan's budget is an amount for another period, so it is not compared.")
STAFF_NOTE = "Published by 5 of the 7 established state institutes: Australia 29, Japan 31, US 34, Korea 38, UK 243." + STAFF_RULE


def figures_row(budget="EUR 6–9m", staff="29–38", budget_note=BUDGET_NOTE, staff_note=STAFF_NOTE, budget_top="UK EUR 105m.", staff_top="UK 243."):
    """The row as the page builds it: the outliers after the caption, each in its own <em>, the last one and the (i) in one
    unbreakable box; with no outlier (an empty list) the (i) joins the caption's last word."""
    def tile(figure, noun, ident, note, top):
        tops = [top] if isinstance(top, str) else top
        button = f'<button type="button" class="info" id="{ident}" data-tip="{page_currency(note)}">i</button>'
        if not tops:
            caption = f'typical {noun}, where <span class="info-glue">published.{button}</span>'
        else:
            caption = (f"typical {noun}, where published. " + "".join(f"<em>{page_currency(t)}</em> " for t in tops[:-1])
                       + f'<span class="info-glue"><em>{page_currency(tops[-1])}</em>{button}</span>')
        return f'<div class="figure"><b>{page_currency(figure)}</b><span>{caption}</span></div>'
    return BeautifulSoup('<div id="figures">' + tile(budget, "annual budget", "figures-scope", budget_note, budget_top) + tile(staff, "staff", "staff-scope", staff_note, staff_top) + "</div>", "html.parser")


def counts(rows):
    data = {"dataset": {"exchange_rates": [{"currency": "USD", "eur_per_unit": 1}]}, "jurisdictions": [{"id": j, "kind": "state"} for j in "ABCDEF"] + [{"id": "EU", "kind": "supranational"}], "institutes": rows}
    return summary_figures(data)


def test_counts_odd_n_names_the_range_the_middle_and_the_outlier():
    result = counts([institute("a", "A", 70_028_600), institute("b", "B", 8_849_690), institute("c", "C", 4_252_700)])
    # Median 8,849,690: 70,028,600 is more than three times it, so the range is 4,252,700 to 8,849,690, half up 4 and 9 million.
    # Each value is the record's own (three figures; 70,028,600 rounds to 70.0m); the median is ours (two figures).
    assert result["budget"] == {"n": 3, "typical": "EUR 4–9m", "median": "EUR 8.8m", "highest": "EUR 70.0m", "highest_jurisdiction_id": "A",
                                "published": [{"jurisdiction_id": "C", "value": "EUR 4.25m"}, {"jurisdiction_id": "B", "value": "EUR 8.85m"}, {"jurisdiction_id": "A", "value": "EUR 70.0m"}],
                                "outliers": [{"jurisdiction_id": "A", "value": "EUR 70.0m"}]}


def test_counts_even_n_averages_the_middle_pair():
    result = counts([institute("a", "A", 70_028_600), institute("b", "B", 8_849_690), institute("c", "C", 6_334_220), institute("d", "D", 4_252_700)])
    # (8,849,690 + 6,334,220) / 2 = 7,591,955, our mean of two, so ~ (owner, 11 Dec 2026)
    assert result["budget"]["median"] == "~EUR 7.6m" and result["budget"]["n"] == 4


def test_counts_odd_n_median_is_ours_when_its_middle_figure_is_a_conversion():
    rows = [institute("a", "A", 70_028_600), institute("b", "B", 8_849_690), institute("c", "C", 4_252_700)]
    rows[1]["display"]["funding_records"]["x"]["currency"] = "USD"  # the middle figure is converted at 1 EUR per USD
    assert counts(rows)["budget"]["median"] == "~EUR 8.8m"


def test_staff_counts_exclude_the_eu_and_state_median_is_rounded():
    rows = [institute("a", "A", staff=200), institute("b", "B", staff=34), institute("c", "C", staff=31), institute("d", "D", staff=38), institute("eu", "EU", staff=125)]
    assert counts(rows)["headcount"] == {"n": 4, "typical": "31–38", "median": "~36", "highest": "200", "highest_jurisdiction_id": "A",
                                         "published": [{"jurisdiction_id": j, "value": v} for j, v in (("C", "31"), ("B", "34"), ("D", "38"), ("A", "200"))],
                                         "outliers": [{"jurisdiction_id": "A", "value": "200"}]}


def test_budget_counts_exclude_the_eu():
    rows = [institute("a", "A", 70_000_000), institute("b", "B", 8_000_000), institute("c", "C", 5_000_000), institute("eu", "EU", 90_000_000)]
    assert counts(rows)["budget"]["n"] == 3 and counts(rows)["budget"]["highest_jurisdiction_id"] == "A"


def test_live_shaped_counts_give_the_approved_figures():
    """Owner copy, 4 Dec 2026: "€6–9m" and "29–38"; the US ceiling rounds up and keeps its "up to" only in the list."""
    result = summary_figures(live_data())
    assert result["budget"]["typical"] == "EUR 6–9m" and result["headcount"]["typical"] == "29–38"
    assert [(p["jurisdiction_id"], p["value"]) for p in result["budget"]["published"]] == [("AU", "EUR 5.99m"), ("CA", "EUR 6.33m"), ("KR", "EUR 8.02m"), ("US", "up to EUR 8.85m"), ("GB", "EUR 105m")]
    assert [(p["jurisdiction_id"], p["value"]) for p in result["headcount"]["published"]] == [("AU", "29"), ("JP", "31"), ("US", "34"), ("KR", "38"), ("GB", "243")]
    assert (result["budget"]["highest"], result["headcount"]["highest"]) == ("EUR 105m", "243")


@pytest.mark.parametrize(("eur", "qualifier", "high"), [(8_499_999, None, "8"), (8_500_000, None, "9"), (8_100_000, "at_most", "9"), (8_900_000, "at_least", "8")])
def test_budget_range_end_rounds_to_whole_millions_keeping_a_bound(eur, qualifier, high):
    rows = [institute("a", "A", 5_993_971), institute("b", "B", eur, qualifier=qualifier), institute("c", "C", 90_000_000)]
    assert counts(rows)["budget"]["typical"] == f"EUR 6–{high}m"


@pytest.mark.parametrize("low", [(6_100_000, None), (6_100_000, "at_most")])  # equal ends; a ceiling rounding up past the next value (EUR 7-6m)
def test_range_whose_ends_meet_or_cross_fails(low):
    rows = [institute("a", "A", low[0], qualifier=low[1]), institute("b", "B", 6_300_000), institute("c", "C", 90_000_000)]
    with pytest.raises(ValueError, match="meet or cross"):
        counts(rows)
    data = live_data(rows)
    for row in rows:
        row["jurisdiction_id"] = {"A": "AU", "B": "CA", "C": "GB"}[row["jurisdiction_id"]]
    assert any("meet or cross" in e for e in check_figures_row(figures_row(), data))


def test_highest_budget_keeps_its_bound_and_large_staff_median_has_no_exponent():
    top = institute("a", "A", 8_849_690, qualifier="at_most")
    result = counts([top, institute("b", "B", 4_000_000), institute("c", "C", 2_000_000)])
    assert result["budget"]["highest"] == "up to EUR 8.85m"
    assert format(int(half_up(150)), ",") == "150"


def test_live_shaped_counts_leave_out_the_uk_only():
    # Budgets: median 8,019,547 (Korea), so the band is 2,673,182 to 24,058,641; only the UK's 105,042,959 is outside.
    # Staff: median 34, band 11.33 to 102; only the UK's 243 is outside (owner, 12 Dec 2026).
    result = summary_figures(live_data())
    assert result["budget"]["outliers"] == [{"jurisdiction_id": "GB", "value": "EUR 105m"}]
    assert result["headcount"]["outliers"] == [{"jurisdiction_id": "GB", "value": "243"}]


def test_no_outlier_gives_the_full_range():
    # Median 8,000,000; 12,000,000 is 1.5 times it and 5,993,971 above a third of it, so nothing is left out.
    result = counts([institute("a", "A", 12_000_000, 40), institute("b", "B", 8_000_000, 34), institute("c", "C", 5_993_971, 29)])
    assert (result["budget"]["typical"], result["budget"]["outliers"]) == ("EUR 6–12m", [])
    assert (result["headcount"]["typical"], result["headcount"]["outliers"]) == ("29–40", [])


def test_a_figure_exactly_three_times_the_median_or_a_third_of_it_stays_in():
    # Median 5,000,000: 15,000,000 is exactly three times it; staff median 30: 10 is exactly a third of it.
    result = counts([institute("a", "A", 15_000_000, 10), institute("b", "B", 5_000_000, 30), institute("c", "C", 4_252_700, 31)])
    assert (result["budget"]["typical"], result["budget"]["outliers"]) == ("EUR 4–15m", [])
    assert (result["headcount"]["typical"], result["headcount"]["outliers"]) == ("10–31", [])


def test_a_low_outlier_is_left_out_and_listed():
    # Median (5,993,971 + 8,000,000) / 2 = 6,996,985.5; a third of it is 2,332,328.5, so 1,000,000 is left out.
    # Staff median (29 + 34) / 2 = 31.5; a third is 10.5, so 4 is left out.
    rows = [institute("a", "A", 1_000_000, 4), institute("b", "B", 5_993_971, 29), institute("c", "C", 8_000_000, 34), institute("d", "D", 8_849_690, 38)]
    result = counts(rows)
    assert (result["budget"]["typical"], result["budget"]["outliers"]) == ("EUR 6–9m", [{"jurisdiction_id": "A", "value": "EUR 1.0m"}])
    assert (result["headcount"]["typical"], result["headcount"]["outliers"]) == ("29–38", [{"jurisdiction_id": "A", "value": "4"}])
    assert result["budget"]["median"] == "~EUR 7.0m" and result["budget"]["n"] == 4  # the median is over every figure, as before


@pytest.mark.parametrize(("values", "typical", "outliers"), [
    # Median 7,000,000 (band 2,333,333 to 21,000,000): one low and one high figure out.
    ((1_000_000, 5_993_971, 7_000_000, 8_000_000, 90_000_000), "EUR 6–8m", [("A", "EUR 1.0m"), ("E", "EUR 90m")]),
    # Median (8,000,000 + 12,000,000) / 2 = 10,000,000 (band to 30,000,000): 40m and 90m out, in ascending order.
    ((5_993_971, 8_000_000, 12_000_000, 40_000_000, 90_000_000, 7_000_000), "EUR 6–12m", [("D", "EUR 40m"), ("E", "EUR 90m")]),
])
def test_two_outliers_are_left_out_and_listed_in_ascending_order(values, typical, outliers):
    rows = [institute(f"i{n}", jid, eur) for n, (jid, eur) in enumerate(zip("ABCDEF", values))]
    result = counts(rows)["budget"]
    assert (result["typical"], [(o["jurisdiction_id"], o["value"]) for o in result["outliers"]]) == (typical, outliers)
    assert result["n"] == len(values)


def test_a_range_with_fewer_than_two_figures_left_gives_no_tile():
    # Median 10,000,000: 1,000,000 and 90,000,000 are both out, leaving one figure, so no range; the gate reports it.
    rows = [institute("a", "A", 1_000_000), institute("b", "B", 10_000_000), institute("c", "C", 90_000_000)]
    assert counts(rows)["budget"] is None
    data = live_data(rows)
    for row in rows:
        row["jurisdiction_id"] = {"A": "AU", "B": "CA", "C": "GB"}[row["jurisdiction_id"]]
    assert any("keeps fewer than two figures" in e for e in check_figures_row(figures_row(), data))


def test_fewer_than_three_gives_no_tile():
    assert counts([institute("a", "A", 5_000_000, 10), institute("b", "B", 7_000_000, 20)]) == {"budget": None, "headcount": None}


@pytest.mark.parametrize("text", ["EUR 70m", "~EUR 8.1m (USD 9.15m)", "EUR 640k", "36", "31", "~200", "120+", "EUR 1.2bn", "€0–80m a year", "0–250 people",
                                  "EUR 8.15m", "EUR 641k", "243", "1,230", "KRW 3.98bn", "CAD 27.0m", "~€110m (£90.0m)", "~US$9.1m"])
def test_gate_accepts_three_figures_stated_and_two_of_ours(text):
    assert within_figures(page_currency(text))


@pytest.mark.parametrize("text", ["EUR 8.155m", "12.875", "1,234", "KRW 3.975bn", "~EUR 8.15m", "~EUR 70.03m", "~€6.04m", "~US$9.15m", "~243"])
def test_gate_rejects_more_figures(text):
    assert not within_figures(page_currency(text))


def test_stated_figures_are_rounded_without_a_mark_and_conversions_are_marked():
    base = {"kind": "one_off", "currency": "KRW", "commitment": "adopted"}
    def shown(amount, **extra):
        return funding_label({**base, "amount": amount, **extra}, annual=False, context=False)[0]

    assert shown(3_975_000_000) == "KRW 3.98bn"  # rounding alone never marks a figure
    assert shown(13_500_000, currency="EUR") == "EUR 13.5m"
    assert shown(20_100_000_000) == "KRW 20.1bn"
    assert shown(8_800_000_000) == "KRW 8.8bn"
    assert shown(9_000_000, amount_qualifier="at_most") == "up to KRW 9.0m"
    assert shown(9_150_000, amount_qualifier="at_most") == "up to KRW 9.15m"
    assert shown(9_151_000, amount_qualifier="at_most") == "up to KRW 9.16m"
    converted = {**base, "currency": "USD", "annual_amount": 10_000_000, "eur_per_year_est": 8_849_690, "kind": "annual"}
    assert funding_label(converted, annual=True, rates={"USD": 0.884969})[0] == "~EUR 8.8m (USD 10m)"
    converted["annual_amount"] = 12_875_000  # the conversion is ours (two figures), the bracket the source's (three)
    assert funding_label(converted, annual=True, rates={"USD": 0.884969})[0] == "~EUR 11m (USD 12.9m)"
    averaged = {**converted, "amount": 25_750_000, "years": 2, "annual_basis_code": "period_mean"}  # a yearly average is ours in its own currency too
    assert funding_label(averaged, annual=True, rates={"USD": 0.884969})[0] == "~EUR 11m (~USD 13m)"


def test_a_figure_recorded_as_our_estimate_is_ours_in_its_own_currency():
    """Owner, 8 Dec 2026: Korea's sum of KRW 8.9bn and 3.975bn (figure_source our_estimate) shows "(~KRW 13bn)"."""
    from scripts.check_page import expected_native_funding_value

    record = {"kind": "annual", "currency": "KRW", "amount": 12_875_000_000, "annual_amount": 12_875_000_000, "commitment": "adopted",
              "confidence": "low", "figure_source": "our_estimate"}
    assert funding_label(record, annual=True, context=False, rates={"KRW": 0.000621})[0] == "~EUR 8.0m (~KRW 13bn)"
    assert funding_label(record, annual=False, context=False)[0] == "~KRW 13bn" == expected_native_funding_value(record)
    assert funding_label({**record, "amount_qualifier": "at_most"}, annual=False, context=False)[0] == "up to KRW 13bn"  # one hedge
    assert funding_label({**record, "currency": "EUR"}, annual=False, context=False)[0] == "~EUR 13bn"
    stated = {**record, "figure_source": None, "confidence": "high"}
    assert funding_label(stated, annual=True, context=False, rates={"KRW": 0.000621})[0] == "~EUR 8.0m (KRW 12.9bn)"


def test_an_amount_summed_from_yearly_rows_is_ours_and_its_yearly_figure_stays_stated():
    """Owner, 8 Dec 2026: Canada's CAD 26,999,545, our sum of five stated yearly rows, reads "~CAD 27m" with its reason;
    the yearly 6m it is compared by is a stated row, "(CAD 6.0m)"."""
    from scripts.check_page import expected_native_funding_value

    record = {"kind": "multi_year", "currency": "CAD", "amount": 26_999_545, "amount_basis": "sum_of_annual_profile", "years": 5,
              "period": "2024-25 to 2028-29", "commitment": "announced", "confidence": "high", "annual_amount": 6_000_000,
              "annual_basis_code": "allocation_current_year"}
    value, qualifiers = funding_label(record, annual=False, context=False)
    assert value == "~CAD 27m" == expected_native_funding_value(record)
    assert "our sum of yearly figures" in qualifiers
    assert funding_label({**record, "amount_basis": None}, annual=False, context=False)[0] == "CAD 27.0m"  # stated: three figures
    value, qualifiers = funding_label(record, annual=True, rates={"CAD": 0.63})
    assert value.endswith(" (CAD 6.0m)") and "our sum of yearly figures" not in qualifiers


def test_figures_gate_fails_when_a_selector_matches_nothing():
    errors = check_significant_figures(BeautifulSoup("<p>nothing here</p>", "html.parser"))
    assert errors and all("matches no node" in e for e in errors)


@pytest.mark.parametrize("kind,bad", [("budget", "~EUR 8.15m"), ("staff", "1,234")])
def test_figures_gate_reads_each_chart_and_requires_figures(kind, bad):
    soup = BeautifulSoup(page_currency('''<div class="fund-list" data-kind="budget"><div class="fund-budget"><div class="fund-value"><span class="fund-figure"><strong><abbr aria-description="A year, 2026, adopted.">~EUR 8.2m</abbr></strong><span class="cites">123</span></span></div></div></div>
      <div class="fund-list" data-kind="staff"><div class="fund-staff"><div class="fund-value"><span class="fund-figure"><strong><abbr aria-description="Staff (12 Nov 2026), about.">~1,200</abbr></strong></span></div></div></div>
      <table><tbody id="world-rows"><tr><td data-col="budget"><span class="budget-amount">EUR 8.2m</span></td><td data-col="staff">~1,200</td></tr></tbody></table>
      <div class="fund-budget-summary"><div class="fund-value"><strong>~EUR 8.2m (USD 9.1m)</strong></div></div>
      <div class="fund-staff-summary"><div class="fund-value"><strong>~1,200</strong></div><p class="fund-context">30 in technical roles (2026)</p></div>
      <p class="funding-native"><span class="budget-amount">USD 9.1m</span></p>'''), "html.parser")
    assert check_significant_figures(soup) == []
    figure = soup.select_one(f'.fund-list[data-kind="{kind}"] strong')
    figure.string = page_currency(bad)
    assert any("more significant figures than the rule allows" in e and page_currency(bad) in e for e in check_significant_figures(soup))
    figure.clear()
    assert any("matches no node" in e and kind in e for e in check_significant_figures(soup))
    figure.decompose()
    assert any("matches no node" in e and kind in e for e in check_significant_figures(soup))


@pytest.mark.parametrize("currency,amount,qualifier,expected", [
    ("EUR", 9_000_000, None, "EUR 9.0m"),
    ("EUR", 9_150_000, None, "EUR 9.15m"),
    ("USD", 9_000_000, None, "~EUR 9.0m"),
    ("EUR", 9_000_000, "about", "about EUR 9.0m"),
    ("EUR", 9_150_000, "about", "about EUR 9.15m"),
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
    summary = counts([top, institute("b", "B", 1_000_000), institute("c", "C", 3_000_000)])["budget"]
    expected_highest = expected[0].lower() + expected[1:] if qualifier else expected
    assert summary["highest"] == expected_highest


@pytest.mark.parametrize(
    "currency,amount,qualifier,figure",
    [
        ("EUR", 9_000_000, None, "EUR 9m"),
        ("EUR", 9_150_000, None, "EUR 9.15m"),
        ("USD", 9_000_000, None, "~EUR 9m"),
        ("USD", 9_000_000, "exact", "~EUR 9m"),  # exact is no hedge: the conversion keeps its ~
        ("EUR", 9_150_000, "about", "about EUR 9.15m"),
        ("USD", 9_000_000, "about", "about EUR 9m"),
        ("USD", 9_150_000, "about", "about EUR 9.2m"),  # a conversion is ours: two figures, though the qualifier replaces ~
        ("EUR", 1_249_999, None, "EUR 1.25m"),
        ("EUR", 1_299_999, "at_least", "at least EUR 1.29m"),
        ("EUR", 1_200_001, "at_most", "up to EUR 1.21m"),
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

    chart_figure = figure.replace("at least ", "") + ("+" if qualifier == "at_least" else "")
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
        stated = figure_text(amount, qualifier)  # the source's amount: three figures
        figure += f" (USD {stated})"
        soup.select_one(".fund-budget-summary strong").string = page_currency(figure)
    assert check_funding_bars(Node(soup), data, {"A": "x"}) == []
    figure = chart_figure
    strong = soup.select_one(".fund-budget strong")
    strong.string = page_currency(figure.replace("~EUR", "EUR") if "~EUR" in figure else figure.replace("EUR", "~EUR"))
    assert check_funding_bars(Node(soup), data, {"A": "x"}) == ["A: comparison estimate marker differs from selected record"]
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
        (1_249_999, None, "EUR 1.25m"),
        (1_299_999, None, "EUR 1.30m"),  # rounding made the zero, so it is shown
        (1_299_999, "at_least", "at least EUR 1.29m"),
        (1_200_001, "at_most", "up to EUR 1.21m"),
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
        (2_499_998, None, "1249999.0", 1_250_000, "~EUR 1.2m (USD 2.50m)"),
        (
            2_599_998,
            "at_least",
            "1299999.0",
            1_299_990,  # a lower bound exports rounded down, never up to 1.3m
            "at least EUR 1.2m (USD 2.59m)",
        ),
        (2_400_002, "at_most", "1200001.0", 1_200_010, "up to EUR 1.3m (USD 2.41m)"),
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
            None: "USD 2.50m",
            "at_least": "at least USD 2.59m",
            "at_most": "up to USD 2.41m",
        }[qualifier]
    )


def test_annual_display_requires_primary_inputs():
    with pytest.raises(ValueError, match="annual_amount"):
        funding_label({"eur_per_year_est": 1_250_000}, annual=True)
    with pytest.raises(ValueError, match="exchange rate"):
        funding_label({"annual_amount": 2_499_998, "currency": "USD"}, annual=True)


def test_summary_median_avoids_export_double_rounding():
    rows = [institute("a", "A", 1_250_000, 31), institute("b", "B", 1_250_000, 31), institute("c", "C", 450_000, 20), institute("d", "D", 3_000_000, 40)]  # all within the outlier bounds
    for row in rows[:2]:
        row["display"]["funding_records"]["x"]["annual_amount"] = 1_249_999
    assert counts(rows)["budget"]["median"] == "~EUR 1.2m"


@pytest.mark.parametrize("value", [8_000_000, 8_020_000, 5_990_000, 10_000_000, 95_000, 1_000_000_000, 640_000, 9_950_000, 9.999, 99.96, 999.96, 26.999545, 2.499, 9_996_000, 10**12, 1_234_567_890_123])
def test_gate_oracle_agrees_with_the_producer_on_amount_text(value):
    for ours in (True, False):
        assert figure_text(value, ours=ours) == amount_text(value, ours=ours)


def test_budget_median_over_a_bound_keeps_it_and_rounds_towards_it():
    # Hand-worked: 5,993,970 / 8,020,000 / 8,849,690 (up to) / 70,028,600; median of four = (8,020,000 + 8,849,690) / 2 = 8,434,845.
    rows = [institute("au", "A", 5_993_970), institute("kr", "B", 8_020_000), institute("us", "C", 8_849_690), institute("gb", "D", 70_028_600)]
    assert counts(rows)["budget"]["median"] == "~EUR 8.4m"  # no bound: half up; an even count's median is ours
    rows[2]["display"]["funding_records"]["x"]["amount_qualifier"] = "at_most"
    assert counts(rows)["budget"]["median"] == "up to EUR 8.5m"  # an upper bound rounds up
    rows[2]["display"]["funding_records"]["x"]["amount_qualifier"] = "about"
    assert counts(rows)["budget"]["median"] == "~EUR 8.4m"  # about is not a bound
    # A lower bound rounds down.
    rows[2]["display"]["funding_records"]["x"].update(amount_qualifier="at_least", annual_amount=8_920_000, eur_per_year_est=8_920_000)
    # (8,020,000 + 8,920,000) / 2 = 8,470,000: half up 8.5m, floor 8.4m.
    assert counts(rows)["budget"]["median"] == "at least EUR 8.4m"


def test_median_bound_needs_one_direction():
    assert [median_bound(set()), median_bound({None, "about"}), median_bound({None, "at_most"}), median_bound({"nearly"}), median_bound({"at_least"}), median_bound({None, "more_than"})] == [None, None, "at_most", None, "at_least", "at_least"]  # "nearly" is no bound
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


def gate_errors(soup, data=None):
    errors = check_figures_row(soup, live_data() if data is None else data)
    assert not any("matched 0" in e for e in errors), errors
    return errors


def test_figures_row_gate_accepts_the_hand_worked_row():
    assert gate_errors(figures_row()) == []


def outlier_rows(gb_eur, gb_staff, au_eur=5_993_971, au_staff=29):
    rows = live_rows()
    for row, eur, staff in ((next(r for r in rows if r["id"] == "gb"), gb_eur, gb_staff), (next(r for r in rows if r["id"] == "au"), au_eur, au_staff)):
        new = institute(row["id"], row["jurisdiction_id"], eur, staff, staff_qualifier="exact")
        row["display"] = new["display"]
    return live_data(rows)


def test_figures_row_gate_with_no_outlier():
    # The UK at 12,000,000 and 40 staff: budget median 8,019,547 and staff median 34, nothing more than three times either.
    data = outlier_rows(12_000_000, 40)
    listed = "; those are listed separately."  # nothing is listed, so the note gives the rule alone
    budget_note = BUDGET_NOTE.replace("US up to EUR 8.85m, UK EUR 105m.", "US up to EUR 8.85m, UK EUR 12m.").replace(listed, ".")
    staff_note = STAFF_NOTE.replace("Korea 38, UK 243.", "Korea 38, UK 40.").replace(listed, ".")
    row = dict(budget="EUR 6–12m", staff="29–40", budget_note=budget_note, staff_note=staff_note, budget_top=[], staff_top=[])
    assert gate_errors(figures_row(**row), data) == []
    errors = gate_errors(figures_row(**{**row, "budget_top": "UK EUR 12m."}), data)  # a figure inside the range named as left out
    assert any("budget figure text" in e for e in errors), errors


def test_figures_row_gate_with_a_low_and_a_high_outlier():
    # Australia at 1,000,000 and 4 staff, below a third of the medians (8,019,547 / 3 = 2,673,182; 34 / 3 = 11.3); the UK above three times them.
    data = outlier_rows(105_042_959, 243, 1_000_000, 4)
    budget_note = BUDGET_NOTE.replace("Australia EUR 5.99m, Canada EUR 6.33m", "Australia EUR 1.0m, Canada EUR 6.33m")
    staff_note = STAFF_NOTE.replace("Australia 29, Japan 31", "Australia 4, Japan 31")
    row = dict(budget="EUR 6–9m", staff="31–38", budget_note=budget_note, staff_note=staff_note,
               budget_top=["Australia EUR 1.0m,", "UK EUR 105m."], staff_top=["Australia 4,", "UK 243."])
    assert gate_errors(figures_row(**row), data) == []
    errors = gate_errors(figures_row(**{**row, "budget_top": "UK EUR 105m."}), data)  # the low outlier not listed
    assert any("budget figure text" in e for e in errors), errors
    errors = gate_errors(figures_row(**{**row, "budget": "EUR 1–9m"}), data)  # the low outlier kept in the range
    assert any("differs from the data's typical range" in e for e in errors), errors


@pytest.mark.parametrize(("change", "message"), [
    ({"budget": "EUR 6–8m"}, "differs from the data's typical range"),  # the US ceiling rounded down
    ({"budget": "EUR 6.0–8.9m"}, "differs from the data's typical range"),
    ({"budget": "EUR 6–110m"}, "differs from the data's typical range"),  # the highest is not in the range
    ({"budget": "up to EUR 6–9m"}, "carries a bound word"),
    ({"staff": "~29–38"}, "carries a bound word"),
    ({"staff": "29–34"}, "differs from the data's typical range"),
    ({"budget_top": "UK highest at ~EUR 105m."}, "budget figure text"),
    ({"staff_top": "US 34."}, "staff figure text"),
    ({"budget_note": BUDGET_NOTE.replace("US up to EUR 8.85m", "US ~EUR 8.85m")}, "budget figure does not carry one (i)"),  # the ceiling keeps "up to" in the list
    ({"budget_note": BUDGET_NOTE.split(" Japan")[0]}, "budget figure does not carry one (i)"),  # Japan's sentence kept
    ({"budget_note": BUDGET_NOTE.replace("of the 7", "of the 11")}, "budget figure does not carry one (i)"),
    ({"staff_note": STAFF_NOTE.replace("Japan 31, US 34", "US 34, Japan 31")}, "staff figure does not carry one (i)"),  # ascending order
])
def test_figures_row_gate_mutations(change, message):
    errors = gate_errors(figures_row(**change))
    assert any(message in e for e in errors), errors


def test_figures_row_gate_places_each_info_at_the_end_of_its_caption():
    soup = figures_row()
    soup.select_one("#staff-scope").decompose()
    assert any("staff figure does not carry one (i)" in e for e in gate_errors(soup))
    soup = figures_row()
    mark = soup.select_one("#figures-scope").extract()
    soup.select_one("#figures > .figure .info-glue").insert_before(mark)  # after "where published.", not at the caption's end (owner, 9 Dec 2026)
    assert any("budget figure does not carry one (i)" in e for e in gate_errors(soup))
    soup = figures_row()
    soup.select("#figures > .figure")[0].select_one("em").decompose()
    assert any("budget" in e for e in gate_errors(soup))


def test_figures_row_gate_counts_tiles_and_established_inputs():
    soup = figures_row()
    soup.select_one("#figures").append(BeautifulSoup('<div class="figure"><b>5 of 11</b><span>established institutes publish no budget.</span></div>', "html.parser"))
    assert gate_errors(soup) == ["figures row has 3 figures, expected budget and staff"]
    rows = live_rows()
    next(r for r in rows if r["id"] == "ca")["status"] = "planned"
    errors = gate_errors(figures_row(budget_note=BUDGET_NOTE.replace("of the 7", "of the 6")), live_data(rows))
    assert any("not established (ca)" in e for e in errors), errors


@pytest.mark.parametrize(("left", "sentence"), [
    ([("JP", "annual", "adopted")], " Japan's budget is an amount for another period, so it is not compared."),
    ([("JP", "one_off", "adopted"), ("FR", "one_off", "adopted")], " The budgets of France and Japan are amounts with no yearly figure, so they are not compared."),
    ([("JP", "annual", "proposed"), ("FR", "one_off", "adopted")], " The budgets of France and Japan are not compared."),
    # A one-off sum comes first, even as a proposal without a euro rate: its cell reads No yearly figure.
    ([("JP", "one_off", "proposed", "KES")], " Japan's budget is an amount with no yearly figure, so it is not compared."),
    ([("JP", "annual", "proposed", "KES")], " Japan's budget is an amount without a euro rate, so it is not compared."),
])
def test_figures_row_gate_names_budgets_shown_but_not_compared(left, sentence):
    rows = [r for r in live_rows() if r["jurisdiction_id"] not in ("JP", "FR")]
    for jid, kind, commitment, *currency in sorted(left, key=lambda x: x[0]):
        row = institute(jid.lower(), jid, staff=31 if jid == "JP" else None, staff_qualifier="exact")
        row["display"].update(budget="y", funding_records={"y": {"kind": kind, "commitment": commitment, "currency": (currency or ["EUR"])[0], "display": {"value": "EUR 1.0m"}}})
        rows.append(row)
    note = BUDGET_NOTE.split(" Japan")[0].replace("of the 7", f"of the {len(rows)}") + sentence
    assert gate_errors(figures_row(budget_note=note, staff_note=STAFF_NOTE.replace("of the 7", f"of the {len(rows)}")), live_data(rows)) == []


def test_figures_note_layout_mutations():
    from scripts.check_page import figures_note_layout_errors

    assert figures_note_layout_errors([{"visible": True}, {"visible": True}]) == []
    assert figures_note_layout_errors([None, {"visible": True}]) == ["figures row: (i) figures-scope missing"]
    assert figures_note_layout_errors([{"visible": True}, {"visible": False}]) == ["figures row: (i) staff-scope is not visible"]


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
    relation = "to which the Test Institute contributed" if all_contributors else "of Test Institute"
    assert expected_first_output_line(data, "A", first) == f'{"Work" if all_contributors else "First known work"}{"" if size == 1 else "s"} {relation}: {ending}'
    for field, value in (("id", "unlinked"), ("output_role", "announcement"), ("output_lineage", "other"), ("title", "Different title"), ("title_en", "")):
        changed = copy.deepcopy(data)
        changed["sources"][0][field] = value
        assert '"Report a"' in expected_first_output_line(changed, "A", first)
