"""Derive display selections and citations from published facts and evidence.

Input excerpt supports must already be resolved RFC 6901 pointers. Source lists
are never evidence fallbacks. This layer copies its input and performs no I/O.
"""

import copy
import json
import datetime as dt
import re
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP

if __package__:
    from .published import credit_date, first_output_works, output_titles_en, output_work_links, output_work_text
else:
    from published import credit_date, first_output_works, output_titles_en, output_work_links, output_work_text

if __package__:  # one home for the rule heading: method.html headings and the page's "Full rules on" links
    from .method_copy import rule_label
    from .summaries import BASIS_WORDS, ROLE_WORDS, card_date, language_words
else:
    from method_copy import rule_label
    from summaries import BASIS_WORDS, ROLE_WORDS, card_date, language_words

if __package__:
    from .agent_files import credits, state_page, state_pages_listed
    from .claim_checks import agreement_days, state_reported
    from .published import INTERVAL_KEYS, RATIO_FIELDS, announcement, annual_eur_amount, annual_estimate, bound_rounding, budget_ratios, comparable_funding, component_indices, date_bounds, first_designation, milestones, naming_act, significant, status_basis
    from .row_checks import row_display
    from . import summaries
else:
    from agent_files import credits, state_page, state_pages_listed
    from claim_checks import agreement_days, state_reported
    from published import INTERVAL_KEYS, RATIO_FIELDS, announcement, annual_eur_amount, annual_estimate, bound_rounding, budget_ratios, comparable_funding, component_indices, date_bounds, first_designation, milestones, naming_act, significant, status_basis
    from row_checks import row_display
    import summaries  # type: ignore[no-redef]


# Population and region sources apply to every entry: Method names them once, entries do not list them.
GENERIC_FIELDS = ("population", "region")
# Claims and functions appear on cards, so their sources belong in the card lists.
DOWNLOAD_ONLY_FIELDS = {
    "testing_capacity": "Off the card: drawn in Testing and access, with its own source list.",
    "model_access": "Off the card: drawn in Testing and access, with its own source list.",
    "staffing_model": "Staffing model stays in downloads and the API.",
    "gdp": "GDP stays in downloads and the API.",
    **{
        field: "Per-resident figures appear only in Funding, with its own numbering."
        if field == "eur_per_person_est" else "GDP shares and ratio inputs stay in downloads and the API."
        for field in RATIO_FIELDS
    },
}
# The one list of fields the page does not draw (on the card, or at all), each with its reason. tests/test_shown_fields.py
# fails on a schema field that no reader reads and this list does not name. Bare keys cover every occurrence and also keep
# their citations out of the card's marker; dotted schema paths cover only that branch and change no citation.
NON_DISPLAY_FIELDS = {
    "id": "Stable record key for links and downloads.",
    "lineage": "Stable output key for credit checks and downloads.",
    "source_ids": "Citation bindings; the page draws source links.",
    "identifier_source_ids": "Evidence for identifiers, in downloads and the API.",
    "wikidata": "External identifier for downloads and the API.",
    "ror": "External identifier for downloads and the API.",
    "ror_id": "External identifier for downloads and the API.",
    "iso2": "State code for links and downloads.",
    "iso3": "State code for downloads and the API.",
    "m49": "Statistical code for downloads and the API.",
    "citations": "Generated evidence bindings; the page draws citation markers.",
    "display": "Generated for the page from the fields above; its own fields are not checked one by one.",
    "check": "Review bookkeeping; the page draws only its last_checked date, that date's basis, the method and, on a state's page, why_none.",
    "page": "The state page's own address, for links from other sites and agents; the page links to it by its path.",
    **DOWNLOAD_ONLY_FIELDS,
    "dataset.method_summary_status": "Release bookkeeping: pending reader copy, read by the release checks.",
    "dataset.shared_claims[].metric": "Binding metadata for the shared-claims checks; the page draws the bound values.",
    "dataset.shared_claims[].unit": "Binding metadata for the shared-claims checks; the page draws the bound values.",
    "dataset.vocabularies.development.*.replaced_by": "Retired-code mapping for the data checks.",
    "dataset.vocabularies.function.*.replaced_by": "Retired-code mapping for the data checks.",
    "dataset.vocabularies.source_origin": "Download vocabulary; the page does not draw source origins.",
    "dataset.vocabularies.timeline_event": "Download vocabulary; the page words events itself.",
    "institutes[].agreements[].domestic_interagency": "Consistency-check flag, always false in published records.",
    "institutes[].agreements[].peer_institute_id": "Cross-reference for the consistency checks.",
    "institutes[].identifier_notes": "Search log of identifier lookups, downloads only.",
    "institutes[].functions[].newest": "The newest live work, downloads only; every view of a function shows its lead entry instead.",
    "jurisdictions[].identifier_notes": "Search log of identifier lookups, downloads only.",
    "institutes[].outputs[].attribution": "Credit coding behind Evaluation work; the page draws the derived credit.",
    "institutes[].outputs[].attribution_note": "Audit note on the credit coding, downloads only.",
    "institutes[].outputs[].qualification_note": "Audit note on the Evaluation work qualification, downloads only.",
    "institutes[].outputs[].functions_note": "Audit note on an output that shows no function, downloads only.",
    "institutes[].outputs[].topics_note": "Audit note on an output with three topics, downloads only.",
    "dataset.vocabularies.topic.*.definition": "Read when a topic is chosen and in the downloads; the Publications page shows the label.",
    "dataset.vocabularies.topic.*.source_heading": "Where a topic comes from, downloads only.",
    "jurisdictions[].region.subregion_id": "M49 code for downloads; the page groups by its own regions.",
    "jurisdictions[].related_bodies[].counts_as_aisi": "Classification flag for the checks and downloads.",
    "sources[].instrument_status_checked": "Verification date for the release checks.",
    "sources[].output_role": "Reviewed source role for the credit checks.",
    "sources[].snapshot": "Private-copy metadata, dropped from the page data.",
    "institutes[].funding[].funding_source": "Not drawn yet; open owner question (1 Dec 2026).",
    "institutes[].funding[].annual_basis": "Not drawn yet; open owner question (1 Dec 2026).",
    "institutes[].people[].background": "Not drawn yet; open owner question (1 Dec 2026).",
    "institutes[].people[].title_status": "Not drawn yet; open owner question (1 Dec 2026).",
    "jurisdictions[].closest_body.gap": "Not drawn yet; open owner question (1 Dec 2026).",
}


def funding_selection(records, as_of):
    """One Budget choice: annual comparison, else latest committed own funding,
    else latest own proposal, and a one-off amount only when nothing else
    qualifies (it is never a year's budget: budget_not_compared). Equal dates
    keep permanent record ID order, the tie-break that dataset.method's Budget
    display rule leaves to the code."""
    comparison = comparable_funding(records, as_of)
    candidates = [
        n
        for n, row in enumerate(records)
        if row.get("coverage") == "whole_institute"
        and row.get("kind") in ("one_off", "multi_year", "annual")
        and row.get("amount") is not None
        and row.get("currency")
        and row.get("commitment") in ("adopted", "announced", "proposed")
        and (not row.get("decision_date") or row["decision_date"] <= as_of)
    ]
    candidates.sort(key=lambda n: records[n]["id"])
    candidates.sort(key=lambda n: funding_date(records[n]), reverse=True)
    candidates.sort(key=lambda n: records[n]["commitment"] == "proposed")
    candidates.sort(key=lambda n: records[n]["kind"] == "one_off")
    return comparison, comparison if comparison is not None else next(
        iter(candidates), None
    )


def funding_date(record):
    return record.get("decision_date") or (record.get("annual_period") or {}).get(
        "end", ""
    )


def staff_selection(records):
    """Latest total, latest technical, then description; equal dates use IDs."""
    ordered = sorted(range(len(records)), key=lambda n: records[n]["id"])
    ordered.sort(key=lambda n: records[n].get("as_of", ""), reverse=True)
    total = next((n for n in ordered if records[n].get("total") is not None), None)
    technical = next(
        (n for n in ordered if records[n].get("technical") is not None), None
    )
    staff = (
        total
        if total is not None
        else technical
        if technical is not None
        else next(iter(ordered), None)
    )
    return staff, total, technical


SOURCE_FIGURES, OUR_FIGURES = 3, 2  # significant figures shown (dataset.method currency-rounding)


def rounded(value, qualifier=None, *, ours):
    """The one rounding rule for every budget and staff figure the page shows (dataset.method currency-rounding): a
    figure the record states at three significant figures, our own figure (a conversion, a yearly average, a ratio or
    a typical range) at two. Returns the rounded value and the figures its text must show: three where rounding changed
    a stated figure (26,999,545 shows as "27.0m", 26.999545 as "27.0"), else None (money's own form: "8.0m", "50m", "5").

    Qualifiers that state a bound round the way that keeps the bound true: "1,234+" shows as "1,230+", "up to 1,235" as "1,240"."""
    exact = Decimal(str(value))
    figures = OUR_FIGURES if ours else SOURCE_FIGURES
    result = significant(exact, figures, bound_rounding(qualifier))
    return result, SOURCE_FIGURES if not ours and Decimal(str(result)) != exact else None


def money(value, figures=None):
    """Short text for a rounded amount: 640k, 8.1m, 1.2bn; a single-digit multiple keeps its second figure ("8.0m").
    With `figures`, at least that many significant figures show at any size ("27.0m", "27.0"). Pads, never rounds."""
    number, suffix, least = Decimal(str(value)), "", figures or 0
    if value == int(value):
        for size, name in ((1_000_000_000, "bn"), (1_000_000, "m"), (1_000, "k")):
            if value >= size:
                number, suffix, least = number / size, name, max(least, OUR_FIGURES)
                break
    number = number.normalize()
    if number and len(number.as_tuple().digits) < least:
        number = number.quantize(Decimal(1).scaleb(min(0, number.adjusted() - least + 1)))
    return format(number, "f" if suffix else ",f") + suffix  # "1000bn", as before; grouping only for an unsuffixed amount


def amount_text(value, qualifier=None, *, ours):
    """A budget amount rounded by the one rule and written short."""
    return money(*rounded(value, qualifier, ours=ours))


def median(values):
    """Middle value; the mean of the two middle values when the count is even."""
    ordered = sorted(Decimal(str(v)) for v in values)
    if not ordered:
        raise ValueError("median of no values")
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def hedge(prefix, marker):
    """A stated qualifier replaces the estimate mark: one hedge per figure."""
    return prefix or marker


def our_estimate(record):
    """~ marks only figures we calculated: a currency conversion or a per-year mean of a multi-year amount, never rounding
    (dataset.method currency-rounding)."""
    return record.get("currency") != "EUR" or record.get("annual_basis_code") == "period_mean" or recorded_estimate(record)


def recorded_estimate(record):
    """A figure recorded as our estimate (figure_source our_estimate, such as our sum of stated parts) is ours in its own
    currency too: two significant figures with ~ (owner, 8 Dec 2026)."""
    return record.get("figure_source") == "our_estimate"


SUMMED_AMOUNT = "our sum of yearly figures"


def summed_amount(record):
    """An amount no source states, recorded as our sum of the record's yearly rows (amount_basis sum_of_annual_profile), is
    ours: two significant figures with ~ (owner, 8 Dec 2026). Only the amount: each yearly figure stays the source's."""
    return record.get("amount_basis") == "sum_of_annual_profile"


def staff_figure(value, qualifier=None):
    """A staff count the record states, at three significant figures with its stated qualifier: "about 243", "125+", "up to 1,240"."""
    number = format(rounded(value, qualifier, ours=False)[0], ",")
    return number + "+" if qualifier == "at_least" else AMOUNT_PREFIX.get(qualifier, "") + number


COMMITMENT_WORDS = {"adopted": "adopted", "announced": "announced", "proposed": "proposed"}  # a code reaches the reader only through its words
# Period-label wording that already states a commitment, so the qualifier line does not repeat it.
COMMITMENT_STATED = {
    "adopted": r"\b(?:adopted|enacted|as passed by)\b",  # a budget "as passed by the Bundestag" is the adopted one
    "announced": r"\bannounced\b",
    "proposed": r"\b(?:propos\w*|request\w*)\b",
}


# A qualifier belongs to its figure, so it stays lower case ("up to 1,300" staff) and replaces ~.
AMOUNT_PREFIX = {
    "about": "about ",
    "at_most": "up to ",
    "at_least": "at least ",
    "nearly": "nearly ",
    "more_than": "more than ",
    "less_than": "less than ",
}


def original_amount(record, annual):
    """The stated-currency annual figure beside its EUR conversion: " (USD 9.1m)". A yearly average of a multi-year
    amount is our estimate in its own currency too, so its bracket carries ~ (" (~GBP 90m)"), unless a stated qualifier
    already hedges the figure (one hedge per figure; dataset.method currency-rounding)."""
    currency, stated = record.get("currency"), record.get("annual_amount")
    if not annual or not currency or currency == "EUR" or stated is None:
        return ""
    bound = record.get("amount_qualifier")
    ours = record.get("annual_basis_code") == "period_mean" or recorded_estimate(record)
    marker = "~" if ours and not AMOUNT_PREFIX.get(bound) else ""
    return f" ({marker}{currency} {amount_text(stated, bound, ours=ours)})"


def display_annual_amount(record, rates):
    """Annual labels need primary inputs; missing inputs must not fall back to rounded exports."""
    amount = annual_eur_amount(record, rates)
    if amount is None:
        raise ValueError("annual display needs annual_amount")
    return amount


def allocation_year(annual_period, period=""):
    """The year of one allocation: "2026" for a calendar year, "2026-27" for a fiscal year, written "2026/27" when the period label is."""
    start, end = annual_period["start"][:4], annual_period["end"][:4]
    if start == end:
        return start
    separator = "/" if re.search(r"\d{4}/\d{2}\b", period) else "-"
    return f"{start}{separator}{end[2:]}"


# The source's own term for a one-off allocation whose source names the fiscal year of its appropriation (schema
# funding.appropriation): a reader word, as "no yearly figure" and "multi-year" are.
APPROPRIATION_TERMS = {"supplementary_budget": "Supplementary budget"}


def appropriation_term(record):
    """"Supplementary budget" for a marked one-off allocation, "" otherwise."""
    marker = record.get("appropriation")
    return APPROPRIATION_TERMS[marker["term"]] if marker else ""


def funding_label(record, annual=None, context=True, *, rates=None):
    """Structured amount and caveats; never extract facts from description prose."""
    value, parts = funding_parts(record, annual, context, rates=rates)
    return value, [text for _, text in parts]


# At most two qualifiers beside a Budget value in a card or table cell (owner, 9 Dec 2026, "Yes, max two"). Never the
# column's own unit ("a year") or what ~ already says (a yearly average, our estimate); then, by priority: the note that
# there is no euro rate (owner, 4 Dec 2026) and a non-primary source type (Figure grades), which every cell must show,
# then what keeps the figure out of the comparison (one-off, multi-year), since a one-off sum must not read as a year's
# budget (owner, 9 Dec 2026); then "proposed", since a proposal is not a budget; the period, any other commitment. They
# show in their usual order; the opened record keeps them all. A one-off sum's cell reads its budget_lead above it
# (dataset.method one-off-amounts), so its kind is not a qualifier there and does not take a place from "proposed";
# the source's own term for a marked allocation ("supplementary budget") is, as the lead does not say it (owner, 13 Dec 2026).
CELL_QUALIFIERS = 2
CELL_PRIORITY = ("no_rate", "source", "kind", "proposal", "period", "commitment")
NO_RATE_NOTE = "no ECB euro rate"


# Why a shown Budget has no bar in the Funding chart, one rule for the card, map record and table cell, the chart's
# Not compared line and the figures note. A one-off sum is never converted to a yearly figure, so it comes first: its
# cell reads its budget_lead with the sum on the line beneath, never as a yearly figure. None when the Budget is the
# compared figure or there is no Budget.
NOT_COMPARED_REASONS = ("one_off", "no_rate", "proposal", "other")
# A one-off amount that is an institute's Budget (dataset.method one-off-amounts) reads "No yearly figure": the Annual
# budget field always answers the yearly question (owner, 13 Dec 2026). The line beneath gives the sum, with the source's
# own term and fiscal year as its qualifiers where the record's appropriation names them.
NO_YEARLY_FIGURE = "No yearly figure"


def budget_lead(record, reason):
    """The words that stand in a one-off Budget's place: None unless the Budget is a one-off amount (budget_not_compared)."""
    if reason != "one_off":
        return None
    return NO_YEARLY_FIGURE


def budget_not_compared(record, compared, rated):
    if record is None or compared:
        return None
    if record.get("kind") == "one_off":
        return "one_off"
    if not rated:
        return "no_rate"
    return "proposal" if record.get("commitment") == "proposed" else "other"


def cell_qualifiers(record, annual, rated, *, rates=None):
    value, parts = funding_parts(record, annual, True, rates=rates)
    if record.get("currency") and not rated:
        parts = [("no_rate", NO_RATE_NOTE), *parts]
    marked = value.startswith("~")
    kept = [(role, text) for role, text in parts
            if role in CELL_PRIORITY and not (role == "source" and record.get("figure_source") == "our_estimate" and marked)
            and not (role == "kind" and record.get("kind") == "one_off" and not record.get("appropriation"))]
    # A marked one-off allocation's fiscal year belongs with the source's term beneath its lead ("supplementary budget",
    # FY2025), so it ranks next after the two notes every cell must show (no euro rate, a non-primary source).
    def rank(part):
        return 1.5 if part[0] == "period" and record.get("appropriation") else CELL_PRIORITY.index(part[0])
    chosen = sorted(kept, key=rank)[:CELL_QUALIFIERS]
    return [text for role, text in kept if (role, text) in chosen]


def funding_parts(record, annual=None, context=True, *, rates=None):
    """The amount and its qualifiers, each with its role: unit, kind, mean, period, commitment or source."""
    annual = annual_estimate(record) if annual is None else annual
    amount = display_annual_amount(record, rates or {}) if annual else record.get("amount")
    bound = record.get("amount_qualifier")
    # Otherwise the figure the record states. A summed amount is ours; a yearly figure from its rows is the source's.
    ours = recorded_estimate(record) or (our_estimate(record) if annual else summed_amount(record))
    marker = "~" if ours else ""
    prefix = AMOUNT_PREFIX.get(record.get("amount_qualifier"), "")
    value = (
        hedge(prefix, marker)
        + ("EUR " if annual else (record.get("currency") or "") + " ")
        + amount_text(amount, bound, ours=ours)
        + original_amount(record, annual)
        if amount is not None
        else prefix + "Not published"
    )
    qualifiers = []
    per_year = "a financial year" if "financial year" in (record.get("period") or "").lower() else "a year"
    if annual:
        qualifiers.append(("unit", per_year))
        if record.get("annual_basis_code") == "period_mean":
            qualifiers.append(("mean", "average over period"))
    elif record.get("kind") == "annual":
        qualifiers.append(("unit", per_year))
    else:
        qualifiers.append(("kind", appropriation_term(record).lower() or {"one_off": NO_YEARLY_FIGURE.lower(), "multi_year": "multi-year"}.get(record.get("kind"), "")))
    # A marked one-off allocation names its kind above, so its period reads as the fiscal year alone ("FY2025").
    period = record["appropriation"]["fiscal_year"] if record.get("appropriation") else record.get("period") or ""
    if annual and record.get("annual_basis_code") == "allocation_current_year" and record.get("annual_period"):
        # The figure is one year's allocation, not the whole profile's period, whose label is then not shown.
        qualifiers.append(("period", allocation_year(record["annual_period"], period) + " allocation"))
        period = ""
    elif period and not re.fullmatch(
        r"(?:per|a|each) (?:financial )?year|annual(?:ly)?", period, re.I
    ):
        # A period label that states the proposal ("2027 budget proposal") is the proposal's qualifier in a cell.
        proposal = record.get("commitment") == "proposed" and re.search(COMMITMENT_STATED.get("proposed", r"(?!)"), period, re.I)
        qualifiers.append(("proposal" if proposal else "period", period))
    if not annual and summed_amount(record):  # the reason for ~, as "average over period" is a yearly average's
        qualifiers.append(("sum", SUMMED_AMOUNT))
    # The commitment is shown unless the shown period label already states it ("2027 budget proposal", "FY2026 enacted").
    if record.get("commitment") in COMMITMENT_STATED and not re.search(
        COMMITMENT_STATED[record["commitment"]], period, re.I
    ):
        qualifiers.append(("proposal" if record["commitment"] == "proposed" else "commitment", COMMITMENT_WORDS[record["commitment"]]))
    # Figure source type, in plain words, only when the figure is not from a primary source.
    if context:
        qualifiers.append(("source", figure_source(record)))
    return value, [(role, text) for role, text in qualifiers if text]


def ratio_citations(funding, fc, jurisdiction, jn, cited, union, rates, path):
    """Evidence for the generated budget ratios: the compared figure's, then the denominators' sources.

    The exchange-rate evidence enters the share of GDP only when the budget and GDP currencies differ."""
    population = jurisdiction.get("population") or {}
    gdp = jurisdiction.get("gdp") or {}
    gdp_ids = union(cited(f"/jurisdictions/{jn}/gdp"), gdp.get("source_ids", []))
    if gdp.get("currency") == funding.get("currency"):
        share = union(fc["annual_amount"], cited(f"{path}/currency"), gdp_ids)
    else:
        rate = next((r for r in rates if r["currency"] == gdp.get("currency")), None)
        share = union(fc["eur_per_year_est"], gdp_ids, rate["citations"]["eur_per_unit"] if rate else [])
    denominators = funding.get("ratio_denominators", {})
    return {
        "eur_per_person_est": union(fc["eur_per_year_est"], population.get("source_ids", []))
        if funding.get("eur_per_person_est") is not None
        else [],
        "share_of_gdp_est": share if funding.get("share_of_gdp_est") is not None else [],
        "ratio_denominators": union(
            population.get("source_ids", []) if "population" in denominators else [],
            gdp_ids if "gdp" in denominators else [],
        ),
    }


def per_person_label(record, jurisdiction, rates):
    """The compared figure per person at two significant figures, from unrounded inputs, keeping the amount's qualifier.

    "~EUR 1.0 per person", "up to EUR 0.026 per person"; None without a population. A division is always our figure, so
    it carries ~ unless a stated qualifier hedges it, a euro budget's too (dataset.method currency-rounding; owner,
    11 Dec 2026); a zero budget's exact 0 carries none."""
    value = budget_ratios(record, jurisdiction, rates)["eur_per_person"]
    if value is None:
        return None
    bound = record.get("amount_qualifier")
    if value:
        rounded = value.quantize(Decimal(1).scaleb(value.adjusted() - 1), rounding=bound_rounding(bound))
        if rounded.adjusted() != value.adjusted():  # 9.96 rounds to 10.0: keep two figures
            rounded = rounded.quantize(Decimal(1).scaleb(rounded.adjusted() - 1))
    else:
        rounded = value
    marker = "~" if value else ""
    prefix = AMOUNT_PREFIX.get(bound, "")
    return f"{hedge(prefix, marker)}EUR {format(rounded, ',f')} per person"


FIGURE_SOURCE = {"secondary_sources": "secondary sources", "press_report": "press report", "our_estimate": "our estimate"}
MEDIUM_FIGURE = "indirect or secondary"  # medium: primary but indirect, or several consistent secondary sources


def figure_source(record) -> str:
    """The plain source-type label of a budget or staff figure; empty for a primary (high-confidence) figure."""
    if record.get("confidence") == "medium":
        return MEDIUM_FIGURE
    if record.get("confidence") == "low":
        return FIGURE_SOURCE[record["figure_source"]]
    return ""


UPPER_BOUNDS, LOWER_BOUNDS = {"at_most", "less_than"}, {"at_least", "more_than"}  # "nearly" rounds to nearest, as "about" (dataset.method currency-rounding)


def median_bound(qualifiers):
    """The bound the counts-row median keeps (dataset.method budget-ratios): "at_most" when any input is an upper bound, "at_least" for a lower bound, else None.

    A median over upper bounds is itself an upper bound and rounds up; over lower bounds, a lower bound rounding down. With both no bound holds, and there is no rule for it."""
    upper, lower = bool(qualifiers & UPPER_BOUNDS), bool(qualifiers & LOWER_BOUNDS)
    if upper and lower:
        raise ValueError("median budget mixes upper and lower bounds; dataset.method has no rule for it")
    return "at_most" if upper else "at_least" if lower else None


def budget_end(row):
    """A typical-range end for a budget (dataset.method budget-ratios): whole millions of euros, a bound rounding the way that keeps it true."""
    return Decimal(str(row[0])).scaleb(-6).quantize(Decimal(1), rounding=bound_rounding(row[4]))


def staff_end(row):
    """A typical-range end for staff: our figure, at two significant figures."""
    return rounded(row[0], row[4], ours=True)[0]


OUTLIER_FACTOR = 3  # dataset.method budget-ratios: a figure more than three times the median, or below a third of it, is left out of the range


def typical_and_outliers(rows):
    """Split figures, ascending, by the outlier rule (dataset.method budget-ratios): a figure more than OUTLIER_FACTOR times the
    median of every figure, or below that median divided by it, is an outlier; a figure exactly at either bound stays in."""
    middle = median(Decimal(str(r[0])) for r in rows)
    out = [r for r in rows if Decimal(str(r[0])) > OUTLIER_FACTOR * middle or Decimal(str(r[0])) * OUTLIER_FACTOR < middle]
    return [r for r in rows if r not in out], out


def summary_figures(data):
    """The counts row's budget and staff figures, from the sets the page already charts: the typical range over every
    published value the outlier rule keeps (no bound word), the outliers it leaves out, the highest, every published value
    in ascending order, and the median (downloads only)."""
    jurisdictions = {j["id"]: j for j in data.get("jurisdictions", [])}
    rates = {r["currency"]: r["eur_per_unit"] for r in data.get("dataset", {}).get("exchange_rates", [])}

    def summary(rows, text, end, typical):
        # rows: (value, jurisdiction id, institute id, shown text of that value, qualifier)
        if len(rows) < 3:  # no typical range from fewer than three figures
            return None
        rows = sorted(rows, key=lambda r: (r[0], r[2]))
        kept, outliers = typical_and_outliers(rows)
        if len(kept) < 2:  # nor when the outlier rule leaves fewer than two; the gate reports it on the live page (check_figures_row)
            return None
        low, high = end(kept[0]), end(kept[-1])
        if low >= high:  # bound rounding can meet or cross the ends
            raise ValueError(f"typical range ends {low} and {high} meet or cross; dataset.method has no rule for it")
        # The median is ours (~) when the count is even (our mean of two) or its middle figure is ours (a conversion);
        # an odd count's stated middle figure is the source's. A stated bound replaces ~ (dataset.method currency-rounding).
        middle = text(median(r[0] for r in rows))
        ours = len(rows) % 2 == 0 or rows[len(rows) // 2][3].startswith("~")
        hedged = any(middle.startswith(prefix) for prefix in AMOUNT_PREFIX.values())
        return {
            "n": len(rows),
            "typical": typical.format(low=low, high=high),
            "median": "~" + middle if ours and not hedged else middle,
            "highest": rows[-1][3],
            "highest_jurisdiction_id": rows[-1][1],
            "published": [{"jurisdiction_id": r[1], "value": r[3]} for r in rows],
            "outliers": [{"jurisdiction_id": r[1], "value": r[3]} for r in outliers],
        }

    budgets, staff, bounds = [], [], set()
    for institute in data.get("institutes", []):
        # The EU is not a state, so it is in none of the counts.
        if jurisdictions.get(institute["jurisdiction_id"], {}).get("kind") == "supranational":
            continue
        shown = institute["display"]
        record = shown["funding_records"].get(shown["comparison_funding"])
        if record and record.get("eur_per_year_est") is not None:
            value = display_annual_amount(record, rates)
            text = funding_label(record, annual=True, rates=rates)[0].split(" (")[0]
            budgets.append((value, institute["jurisdiction_id"], institute["id"], text, record.get("amount_qualifier")))
            bounds.add(record.get("amount_qualifier"))
        record = shown["staff_records"].get(shown["total_staff"])
        if record and record.get("total") is not None:
            staff.append(
                (
                    record["total"],
                    institute["jurisdiction_id"],
                    institute["id"],
                    record["display"]["total"],
                    record.get("total_qualifier"),
                )
            )
    bound = median_bound(bounds)
    return {
        "budget": summary(budgets, lambda v: AMOUNT_PREFIX.get(bound, "") + "EUR " + amount_text(v, bound, ours=True), budget_end, "EUR {low}–{high}m"),
        "headcount": summary(staff, lambda v: format(rounded(v, ours=True)[0], ","), staff_end, "{low:,}–{high:,}"),
    }


def record_sources(record, skip=(*GENERIC_FIELDS, "check")):
    """All catalogue links, kept separate from field evidence.

    The generic population and region fields are skipped on the record itself only, never in nested records, as are their
    field citations. So is the search log (check): its sources back a search, not a fact about the record, and the page
    cites none of them. A record's citations for display are the generated union of the others, so they add nothing."""
    if isinstance(record, list):
        return [sid for item in record for sid in record_sources(item, ())]
    if isinstance(record, dict):
        return [
            sid
            for key, item in record.items()
            if key not in ("display", *skip, *DOWNLOAD_ONLY_FIELDS)
            for sid in (
                item
                if key == "source_ids"
                else [
                    sid
                    for field, ids in item.items()
                    if field not in DOWNLOAD_ONLY_FIELDS and field not in skip and field != "display"
                    for sid in ids
                ]
                if key == "citations"
                else record_sources(item, ())
            )
        ]
    return []


def first_sentence(text):
    text = str(text or "").strip()
    for match in re.finditer(r"[.!?][\"')\]]*(?=\s|$)", text):
        sentence = text[: match.end()]
        bare = re.sub(r"[\"')\]]+$", "", sentence)
        if re.search(
            r"\b(?:Mr|Mrs|Ms|Dr|Prof|St|e\.g|i\.e)\.$", bare, re.I
        ) or re.search(r"\b(?:[A-Za-z]\.)+$", bare):
            continue
        return sentence
    return text


def news_timeline_text(record, owner, parties):
    if record.get("event") == "first_output":  # generated: the description names the works (owner, 1 Dec 2026, item 10)
        return record["description"]
    return (record.get("short") or "").strip() or first_sentence(record.get("description"))


def news_agreement_text(record, owner, pair):
    if record["state"] == "pledged":
        return f"Pledge announced by {record['counterparty']}."
    if record.get("participation") == "named_implementer":
        # The governments are the parties and the institutes are included. No field records the kind of text (an MOU, a
        # joint statement, a statement of intent without legal effect), so "agree on cooperation", never "agreement";
        # the EU is no government, so a pair with it reads "Both sides" (owner, 1 Dec 2026).
        verb = {"signed": "agree on", "announced": "announce"}[record["state"]]
        if pair:
            subject = "Both sides" if "EU" in pair["states"] else "The two governments"
            return f"{subject} {verb} cooperation that includes their institutes."
        if record.get("counterparty_type") == "government":
            subject = "Both sides" if owner.get("jurisdiction_id") == "EU" else "The two governments"
        else:
            government = "The European Commission" if owner.get("jurisdiction_id") == "EU" else "The government"
            subject = f"{government} and {record['counterparty']}"
        return f"{subject} {verb} cooperation that includes the institute."
    return f"Agreement {record['state']} with {record['counterparty']}."


# One row per kind, in method order. Selection, wording and citations are shared
# by the News collector and the events download's news_kind classification.
NEWS_KINDS = (
    {"kind": "status", "owners": "jurisdictions", "origin": "timeline", "date": "date",
     "where": {"event": {"commitment", "proposed", "designated", "launched", "first_output", "exploration_started", "withdrawn", "closed"}},
     "text": news_timeline_text, "fields": ("description", "short", "date", "event"), "owner_fields": ()},
    {"kind": "mandate_or_name", "owners": "jurisdictions", "origin": "timeline", "date": "date",
     "where": {"event": {"mandate_changed", "named"}},
     "text": news_timeline_text, "fields": ("description", "short", "date", "event"), "owner_fields": ()},
    {"kind": "budget", "owners": "institutes", "origin": "funding", "date": "decision_date",
     "where": {"commitment": {"announced", "adopted"}, "coverage": {"whole_institute", "component"}},
     "text": lambda r, i, p: f"Budget {COMMITMENT_WORDS[r['commitment']]}: {funding_label(r, annual=False, context=False)[0]}.",  # owner, 1 Dec 2026
     "fields": ("amount", "currency", "amount_qualifier", "commitment", "coverage", "decision_date"), "owner_fields": ()},
    {"kind": "agreement", "owners": "institutes", "origin": "agreements", "date": "date", "where": {},
     "text": news_agreement_text,
     "fields": ("state", "counterparty", "date", "participation"), "owner_fields": ()},
    # A chamber's adopted text that names the body (owner, 12 Dec 2026): news only, it never moves the status.
    {"kind": "parliament_step", "owners": "jurisdictions", "origin": "timeline", "date": "date",
     "where": {"event": {"parliament_step"}},
     "text": news_timeline_text, "fields": ("description", "short", "date", "event"), "owner_fields": ()},
)


LINE_FIELDS = ("items", "texts", "pairs", "line_source_ids", "line_links", "line_kinds")


def fold_budget_into_status(group, union, announced_in):
    """One act, one line (NEWS_RULE, "One act, one line"): a funding record whose announced_in names a timeline event
    reports the act that event's line reports, so the event's line carries it and the budget line goes. Only the
    authored link folds, never a shared source or wording, so nothing drops by inference; announced_in_errors keeps
    the link to an event of the same state and date, and so in the same group."""
    keep = [announced_in.get(item) not in group["items"] for item in group["items"]]
    if all(keep):
        return
    for field in LINE_FIELDS:
        group[field] = [value for value, kept in zip(group[field], keep) if kept]
    group["source_ids"] = union(*group["line_source_ids"])


def news_matches(rule, record):
    return bool(record.get(rule["date"])) and all(record.get(field) in values for field, values in rule["where"].items())


def news_selection(data):
    """The record identities ("origin:owner:record") that have a News line, every date included; an eligible budget
    record folded into its act's status line has none."""
    union = lambda *lists: list(dict.fromkeys(sid for line in lists for sid in line))  # noqa: E731
    return {item for group in recent_developments(data.get("jurisdictions", []), union, data.get("institutes", []),
                                                   data.get("dataset", {}).get("shared_claims", []), limit=None)
            for item in group["items"]}


def news_kind(origin, record):
    """News eligibility for every dated events-download row."""
    return next((rule["kind"] for rule in NEWS_KINDS if rule["origin"] == origin and news_matches(rule, record)), "")


NEWS_ROWS = 10  # the page's Developments entries
NEWS_RULE = "docs/research-passes.md#news-lines"
NEWS_MAX_WORDS = 40  # a shown line's hard limit, counted on the text the page shows


def recent_developments(jurisdictions, union, institutes=(), shared_claims=(), *, limit=NEWS_ROWS, sources=()):
    """Per-state groups covering limit page entries, plus their pair counterparts.

    limit=None exposes the full selection for audits. The feed keeps both sides.
    line_links: per line, the quoted work titles it links (published.output_work_links); the page cites the rest.
    """
    groups, announced_in = {}, {}

    def add(jurisdiction, record, day, item_id, text, source_ids, pair, links, kind, *, timeline=False):
        # Partial dates, and dates an act only precedes (date_basis), identify individual records, never an inferred shared day.
        latest = record.get("date_basis") == "latest"
        key = (jurisdiction["id"], day, None if len(day) == 10 and not latest else item_id)
        if key not in groups:
            groups[key] = {
                "jurisdiction": jurisdiction["id"],
                "name": jurisdiction.get("name", jurisdiction["id"]),
                "date": day,
                "events": [],
                "items": [],
                "texts": [],
                "pairs": [],
                "line_source_ids": [],
                "line_links": [],
                "line_kinds": [],
                "source_ids": [],
                "order": record["id"] if timeline else item_id,
                **({"latest": True} if latest else {}),
            }
        group = groups[key]
        if timeline:
            group["events"].append(record["id"])
        group["items"].append(item_id)
        group["texts"].append(text)
        group["pairs"].append(pair)
        group["line_source_ids"].append(source_ids)
        group["line_links"].append(links)
        group["line_kinds"].append(kind)
        group["source_ids"] = union(group["source_ids"], source_ids)

    by_source = {source["id"]: source for source in sources}

    def first_output_links(jurisdiction, record, cited):
        # The generated first-output line quotes the works first_output_works names (published.py builds its text;
        # the event is never authored, so it has no news line of its own).
        if record.get("event") != "first_output":
            return []
        for institute in institutes:
            works = first_output_works(institute) if institute["jurisdiction_id"] == jurisdiction["id"] else []
            if works and credit_date(works[0]) == record["date"] and record.get("output_lineage") in {w["lineage"] for w in works}:
                return output_work_links(works, by_source, cited)
        return []

    def cited(record, *fields):
        return union(*(record.get("citations", {}).get(field, []) for field in fields))

    by_institute = {i["id"]: i for i in institutes}
    by_jurisdiction = {j["id"]: j for j in jurisdictions}
    pairs = {}
    for claim in shared_claims:
        if claim["kind"] == "agreement":
            # Registry target order is the authored order of the states in the label.
            parties = [(target[1]["id"], target[3]["id"]) for target in claim["targets"]]
            # A pair counts only when both parties and their states are in the data (a pruned fixture may hold one).
            if not all(iid in by_institute and by_institute[iid]["jurisdiction_id"] in by_jurisdiction for iid, _ in parties):
                continue
            states = [by_institute[iid]["jurisdiction_id"] for iid, _ in parties]
            pair = {"id": claim["id"], "states": states, "names": [by_jurisdiction[jid]["name"] for jid in states]}
            for party in parties:
                pairs[party] = pair
    owners = {"jurisdictions": jurisdictions, "institutes": institutes}
    for rule in NEWS_KINDS:
        origin = rule["origin"]
        for owner in sorted(owners[rule["owners"]], key=lambda r: r["id"]):
            if rule["owners"] == "institutes" and owner["jurisdiction_id"] not in by_jurisdiction:
                continue  # an institute whose state is not in the data (a pruned fixture) has no News row
            jurisdiction = owner if rule["owners"] == "jurisdictions" else by_jurisdiction[owner["jurisdiction_id"]]
            for record in sorted(owner.get(origin, []), key=lambda r: r["id"]):
                if not news_matches(rule, record):
                    continue
                pair = pairs.get((owner["id"], record["id"])) if origin == "agreements" else None
                source_ids = cited(record, "news") if "news" in record else union(cited(record, *rule["fields"]), cited(owner, *rule["owner_fields"]))
                if origin == "funding" and record.get("announced_in"):
                    announced_in[f"funding:{owner['id']}:{record['id']}"] = f"timeline:{jurisdiction['id']}:{record['announced_in']}"
                text = record["news"] if "news" in record else rule["text"](record, owner, pair)
                links = first_output_links(jurisdiction, record, source_ids) if origin == "timeline" else []
                add(jurisdiction, record, record[rule["date"]], f"{origin}:{owner['id']}:{record['id']}",
                    text, source_ids, pair, links, rule["kind"], timeline=origin == "timeline")
    for group in groups.values():
        fold_budget_into_status(group, union, announced_in)
    # The first line follows kind, owner and record order above. Keep its bare
    # record ID as the tie-break even when the partial-date feed ID is scoped.
    ordered = sorted(groups.values(), key=lambda g: (g["jurisdiction"], g["items"][0].split(":", 2)[2], g["items"]))
    ordered.sort(key=lambda g: g["date"], reverse=True)
    for group in ordered:
        group["citations"] = {"display": list(group["source_ids"])}
    if limit is None:
        return ordered
    selected, seen_pairs, count = [], set(), 0
    for group in ordered:
        ids = {p["id"] for p in group["pairs"] if p}
        if count < limit:
            selected.append(group)
            if any(p is None for p in group["pairs"]) or ids - seen_pairs:
                count += 1
            seen_pairs.update(ids)
        elif ids & seen_pairs:
            # A pair in the tenth row still has a per-state feed item for its mirror.
            selected.append(group)
    return selected


def latest_developments(jurisdictions, union, institutes=(), shared_claims=(), sources=()):
    """Each state's newest Developments group or newer credited outputs, in the same shape.

    Dates compare lexically, as in Developments; developments win equal dates.
    Outputs sharing the newest credit date have one line each, ordered by lineage
    with institute ID breaking ties. Citation unions use the caller's source order.
    """
    latest = {}
    for group in recent_developments(jurisdictions, union, institutes, shared_claims, limit=None, sources=sources):
        latest.setdefault(group["jurisdiction"], group)
    by_source = {source["id"]: source for source in sources}
    for jurisdiction in jurisdictions:
        jid = jurisdiction["id"]
        works = [(institute, output) for institute in institutes if institute["jurisdiction_id"] == jid
                 for output in institute.get("outputs", [])]
        if not works:
            continue
        day = max(credit_date(output) for _, output in works)
        if jid in latest and latest[jid]["date"] >= day:
            continue
        newest = sorted(((institute, output) for institute, output in works if credit_date(output) == day),
                        key=lambda pair: (pair[1]["lineage"], pair[0]["id"]))
        items, texts, line_source_ids, line_links = [], [], [], []
        for institute, output in newest:
            items.append(f"outputs:{institute['id']}:{output['lineage']}")
            _, text = output_work_text(institute, [output], by_source, "New")
            texts.append(text)
            line_source_ids.append(list(output["source_ids"]))
            line_links.append(output_work_links([output], by_source, output["source_ids"]))
        source_ids = union(*line_source_ids)
        latest[jid] = {
            "jurisdiction": jid,
            "name": jurisdiction.get("name", jid),
            "date": day,
            "events": [],
            "items": items,
            "texts": texts,
            "pairs": [None] * len(items),
            "line_source_ids": line_source_ids,
            "line_links": line_links,
            "source_ids": source_ids,
            "order": items[0],
            "citations": {"display": list(source_ids)},
        }
    return latest


NEWS_TOKEN = re.compile(r"[A-Z][A-Z0-9-]{2,}")


def news_token_expanded(text, match):
    """An initialism in parentheses immediately after its expansion in this line."""
    if not text[:match.start()].endswith(" (") or text[match.end():match.end() + 1] != ")":
        return False
    phrase = re.search(r"[A-Za-z0-9', -]+$", text[:match.start() - 2])
    words = re.findall(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)*", phrase.group()) if phrase else []
    token = match.group().replace("-", "")
    linking = {"and", "for", "of", "the", "to", "in", "on"}
    # The expansion may be a suffix of the preceding clause. Uppercase words
    # contribute all their letters, as in AI Safety Institute (AISI).
    for start in range(len(words) - 1):
        expansion = words[start:]
        for significant in (expansion, [word for word in expansion if word.lower() not in linking]):
            initials = "".join(word if word.isupper() else word[0].upper() for word in significant)
            if initials.replace("-", "") == token:
                return True
    return False


def news_abbreviation_errors(text, glossary, currencies, jurisdiction):
    errors = []
    # Quoted titles and source words retain their own abbreviations.
    text = re.sub(r'"[^"]*"', " ", text)
    # Whole glossary terms the page marks (glossify's boundaries; mixed-case keys such as KRiBSI included) explain
    # every token inside them; a key embedded in a longer word is not a whole term.
    covered = []
    for key, value in glossary.items():
        if (value.get(jurisdiction) if isinstance(value, dict) else value):
            covered += [m.span(1) for m in re.finditer(r"(?<![A-Za-z0-9-])(" + re.escape(key) + r")(?![A-Za-z0-9-])", text)]
    for match in NEWS_TOKEN.finditer(text):
        token = match.group()
        if any(start <= match.start() and match.end() <= end for start, end in covered):
            continue
        expansion = glossary.get(token)
        if isinstance(expansion, dict):
            expansion = expansion.get(jurisdiction)
        # A glossary key embedded in another word cannot be marked by glossify.
        if re.search(r"[A-Za-z0-9-]$", text[:match.start()]) or re.match(r"[A-Za-z0-9-]", text[match.end():]):
            expansion = None
        if token not in currencies and not expansion and not news_token_expanded(text, match):
            errors.append(f"unexplained News abbreviation {token!r}")
    return errors


def announced_in_errors(institutes, jurisdictions):
    """A funding record's announced_in names an event of its own state's timeline dated on its full-day decision_date: the link
    says one act, so a dangling or mismatched one is refused rather than left to fold nothing or the wrong line."""
    timelines = {j["id"]: {e["id"]: e for e in j.get("timeline", [])} for j in jurisdictions}
    errors = []
    for institute in institutes:
        for record in institute.get("funding", []):
            if not (event_id := record.get("announced_in")):
                continue
            where = f"funding:{institute['id']}:{record['id']}"
            event = timelines.get(institute["jurisdiction_id"], {}).get(event_id)
            if event is None:
                errors.append(f"{where}: announced_in {event_id!r} names no timeline event of {institute['jurisdiction_id']} ({NEWS_RULE})")
            elif not re.fullmatch(r"\d{4}-\d{2}-\d{2}", record.get("decision_date") or ""):
                errors.append(f"{where}: announced_in needs a full decision_date: a partial date keeps its own News line, "
                              f"so the link could not fold it ({NEWS_RULE})")
            elif event.get("date") != record.get("decision_date"):
                errors.append(f"{where}: announced_in {event_id!r} is dated {event.get('date')}, the decision_date "
                              f"{record.get('decision_date')}; the link says one act on one date ({NEWS_RULE})")
    return errors


def same_act_errors(groups, records):
    """One act, one line (NEWS_RULE, "One act, one line"): two lines of one state on one date whose records share a
    source say the same act twice, unless:
    - they are agreements with different counterparties (one release announcing several agreements);
    - they are timeline events with different event codes (a designation and a launch on the same day are two status facts);
    - a funding record links the other line's event through announced_in (the fold has already merged them).
    The remedy for one act is announced_in, never a silent drop. Authored news does not exempt a pair: Norway's three
    authored lines for one vote were the case this answers; two true acts outside the exemptions need a new one."""
    def linked(funding, event):
        return (funding.startswith("funding:") and event.startswith("timeline:")
                and records.get(funding, {}).get("announced_in") == event.split(":", 2)[2])
    errors = []
    for group in groups:
        items = group["items"]
        for n, first in enumerate(items):
            for second in items[n + 1:]:
                a, b = records.get(first, {}), records.get(second, {})
                if not set(a.get("source_ids", [])) & set(b.get("source_ids", [])):
                    continue
                origins = {first.split(":", 1)[0], second.split(":", 1)[0]}
                if origins == {"agreements"} and a.get("counterparty") != b.get("counterparty"):
                    continue
                if origins == {"timeline"} and a.get("event") != b.get("event"):
                    continue
                if linked(first, second) or linked(second, first):
                    continue
                errors.append(f"{first} and {second}: two News lines for {group['jurisdiction']} on {group['date']} cite the "
                              f"same source; one act is said once ({NEWS_RULE})")
    return errors


def check_news_lines(data):
    """Check every eligible line, including those outside the current page/feed window."""
    jurisdictions, institutes = data.get("jurisdictions", []), data.get("institutes", [])
    records = {f"{origin}:{owner['id']}:{record['id']}": record
               for owners, origins in ((jurisdictions, ("timeline",)), (institutes, ("funding", "agreements")))
               for owner in owners for origin in origins for record in owner.get(origin, [])}
    # All recorded currency codes, including EUR when it occurs only in the rates.
    def currencies_in(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "currency" and isinstance(child, str):
                    yield child
                else:
                    yield from currencies_in(child)
        elif isinstance(value, list):
            for child in value:
                yield from currencies_in(child)

    currencies = set(currencies_in(data))
    glossary = data.get("dataset", {}).get("glossary", {})
    by_institute = {i["id"]: i for i in institutes}
    pair_institutes = {claim["id"]: [target[1]["id"] for target in claim["targets"]]
                       for claim in data.get("dataset", {}).get("shared_claims", []) if claim["kind"] == "agreement"}
    errors = []
    for identity, record in records.items():
        if "news" in record:
            text = record["news"]
            if not isinstance(text, str) or not text.strip() or text != text.strip() or len(text.splitlines()) != 1 or first_sentence(text) != text:
                errors.append(f"{identity}: news must be one nonblank sentence on one line")
    groups = recent_developments(jurisdictions, lambda *groups: [], institutes, data.get("dataset", {}).get("shared_claims", []), limit=None)
    errors.extend(same_act_errors(groups, records))
    errors.extend(announced_in_errors(institutes, jurisdictions))
    for group in groups:
        for identity, text, pair in zip(group["items"], group["texts"], group["pairs"], strict=True):
            if not isinstance(text, str):
                continue  # the schema and sentence check name malformed authored news
            errors.extend(f"{identity}: {error}" for error in news_abbreviation_errors(text, glossary, currencies, group["jurisdiction"]))
            # Timeline short/description is authored copy too; only budget and
            # agreement templates generate prose that must never repeat names.
            if "news" in records[identity] or identity.startswith("timeline:"):
                continue
            names = set(pair["names"] if pair else [group["name"]])
            owners = pair_institutes[pair["id"]] if pair else [identity.split(":", 2)[1]]
            names.update(by_institute[iid]["short_name"] for iid in owners if by_institute[iid].get("short_name"))
            for name in sorted(names):
                if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", text, re.I):
                    errors.append(f"{identity}: generated News line repeats state or institute name {name!r}")
    return errors



def check_output_titles(data):
    """Every output names one English title or none: two document sources translating its title differently are an
    error, wherever the output shows (the Developments line, Publications, the feed), so no consumer falls back silently."""
    sources = {source["id"]: source for source in data.get("sources", [])}
    return [f"{institute['id']}: output {output['lineage']} has conflicting English titles {english}"
            for institute in data.get("institutes", []) for output in institute.get("outputs", [])
            if len(english := output_titles_en(output, sources)) > 1]


def check_news_required(data):
    """Shown Developments and each state's Latest need authored news, except generated output lines.

    First-output events and newer credited outputs use generated wording. Older developments
    outside both selections may keep their template or timeline short. Every shown line,
    generated or authored, and every generated line, shown or not, stays within NEWS_MAX_WORDS words.
    method_checks checks quote bindings.
    """
    jurisdictions, institutes = data.get("jurisdictions", []), data.get("institutes", [])
    owners = {"timeline": {j["id"]: j for j in jurisdictions}, "funding": {i["id"]: i for i in institutes}, "agreements": {i["id"]: i for i in institutes}}
    shared = data.get("dataset", {}).get("shared_claims", [])
    shown = recent_developments(jurisdictions, lambda *groups: [], institutes, shared)
    latest = latest_developments(jurisdictions, lambda *groups: [], institutes, shared, data.get("sources", []))
    seen = {tuple(group["items"]) for group in shown}
    errors = []
    checked = [(group, "Developments") for group in shown]
    checked += [(group, "its state's map record as Latest") for group in latest.values() if tuple(group["items"]) not in seen]
    for group, where in checked:
        for identity, text in zip(group["items"], group["texts"], strict=True):
            origin, owner, record_id = identity.split(":", 2)
            if origin != "outputs":
                record = next(r for r in owners[origin][owner].get(origin, []) if r["id"] == record_id)
                if "news" not in record and not (origin == "timeline" and record["event"] == "first_output"):
                    errors.append(f"{identity}: shown in {where} without an authored news line bound to a quote; write one ({NEWS_RULE})")
            if len(words := text.split()) > NEWS_MAX_WORDS:
                errors.append(f"{identity}: News line has {len(words)} words, over the limit of {NEWS_MAX_WORDS}; shorten it ({NEWS_RULE})")
    # A generated line has no author to shorten it when it comes into view, so every one is held to the limit now:
    # each first-output line and each credited output's Latest line, shown or not.
    by_source = {source["id"]: source for source in data.get("sources", [])}
    generated = [(f"timeline:{j['id']}:{e['id']}", e["description"]) for j in jurisdictions for e in j.get("timeline", [])
                 if e.get("event") == "first_output" and isinstance(e.get("description"), str)]
    generated += [(f"outputs:{i['id']}:{o['lineage']}", output_work_text(i, [o], by_source, "New")[1])
                  for i in institutes for o in i.get("outputs", []) if o.get("credit")]
    for identity, text in generated:
        if len(words := text.split()) > NEWS_MAX_WORDS and not any(e.startswith(f"{identity}: News line") for e in errors):
            errors.append(f"{identity}: generated News line has {len(words)} words, over the limit of {NEWS_MAX_WORDS}; shorten its wording ({NEWS_RULE})")
    return errors

MONTH_DAYS = Decimal("30.4375")  # average Gregorian month
# The card's Status qualifier names the act by its instrument (owner, 17 Dec 2026, answer 72): a decision is not an announcement.
# Every instrument a commitment or proposed step uses must be here; status_word_errors refuses one that is not.
STATUS_SINCE_WORD = {"speech": "announced", "press_release": "announced", "strategy": "announced", "decision": "decided",
                     "budget_proposal": "proposed", "draft_policy": "proposed"}


def status_word_errors(data):
    """Commitment and proposed steps whose instrument has no Status qualifier word."""
    return [f"{j['id']}/{e['id']}: no Status qualifier word for instrument {e['instrument']!r} (display.STATUS_SINCE_WORD)"
            for j in data.get("jurisdictions", []) for e in j.get("timeline", [])
            if e["event"] in ("commitment", "proposed") and e.get("instrument") not in STATUS_SINCE_WORD]


def interval_amount(span):
    """The amount of an exact interval: under 60 days in days, otherwise about N months (days / 30.4375, half up); None for a range."""
    if span is None or span["days_min"] != span["days_max"]:
        return None
    count = abs(span["days_min"])
    if count < 60:
        return f"{count} day" if count == 1 else f"{count} days"
    return f"about {int((Decimal(count) / MONTH_DAYS).quantize(Decimal(1), ROUND_HALF_UP))} months"


def interval_phrase(span, milestone):
    """Card wording for an exact interval only; a range stays in the downloads.

    milestone names the subject and event: "it was established". Signed: a negative interval reads "before".
    """
    amount = interval_amount(span)
    if amount is None:
        return None
    days = span["days_min"]
    if not days:
        return f"on the same day as {milestone}"
    return f"{amount} {'before' if days < 0 else 'after'} {milestone}"


def announced_qualifier(day, word, span):
    """The Status qualifier: "Decided 24 Jan 2024, 28 days earlier" (the word from the instrument); the interval only when exact, the line only for an exact date."""
    if not day or len(day) != 10:
        return None
    text = f"{word.capitalize()} {card_date(day)}"
    amount = interval_amount(span)
    if amount is None:
        return text
    days = span["days_min"]
    return f"{text}, " + ("the same day" if not days else f"{amount} {'earlier' if days > 0 else 'later'}")


def institute_names(data):
    """One Naming rule for page identities, publication order and feed titles."""
    bases = {i["id"]: re.sub(r" \((planned|proposed)\)$", "", i["name"]) for i in data.get("institutes", [])}
    counts = Counter(name.casefold() for name in bases.values())
    states = {j["id"]: j for j in data.get("jurisdictions", [])}  # a state's name is read only where two institutes share a name
    return {
        i["id"]: {"base": bases[i["id"]], "display": bases[i["id"]] + (
            f" ({states[i['jurisdiction_id']]['name']})" if counts[bases[i["id"]].casefold()] > 1 else ""
        )}
        for i in data.get("institutes", [])
    }


def work_source(output, sources):
    """The source a credited work's title links to, wherever the work is listed (the page, the state pages, publications.html
    and both feeds): its own document whose title the entry shows, else its first own document, else its first source, which
    may be an index or a notice. `sources` is by id."""
    cited = [sources[sid] for sid in output["source_ids"]]
    own = [s for s in cited if s.get("output_role") == "document" and s.get("output_lineage") == output["lineage"]]
    return ([s for s in own if s.get("title") == output["title"]] or own or cited)[0]


def publication_rows(data):
    """All credited outputs; work_source gives the title's destination, the first source whose own title it is gives
    its language, and the output's own document its English title (published.output_titles_en, as in the Developments line).

    Name: the institute's display name; for a named contribution, its co_authors, else its first source's publisher (the linked copy may be a repository's), then ", with " and
    the institute's short form, unless that publisher is the institute itself (owner, 3 Dec 2026).

    Order: unpadded credit date descending, then institute display name, title, institute ID and lineage
    lexically ascending. The last two keys make same-name, same-title ties independent of input order.
    """
    names = institute_names(data)
    sources = {s["id"]: s for s in data.get("sources", [])}
    rows = []
    for institute in data.get("institutes", []):
        display = names[institute["id"]]["display"]
        own = {n.casefold() for n in (institute["name"], names[institute["id"]]["base"], display,
                                      institute.get("short_name"), institute.get("name_local")) if n}
        for output in institute.get("outputs", []):
            if not output.get("credit"):
                continue
            source = sources[output["source_ids"][0]]
            english = output_titles_en(output, sources)  # validation refuses conflicting translations
            # The title's language is that of a cited source whose own title it is; an English report title cited
            # through a Korean announcement has none recorded, and the page's English stands.
            titled = [sources[sid] for sid in output["source_ids"] if sources.get(sid, {}).get("title") == output["title"]]
            others = output.get("co_authors", [])
            publisher = " and ".join(filter(None, [", ".join(others[:-1]), *others[-1:]])) or source.get("publisher")
            name = (f"{publisher}, with {institute.get('short_name') or display}"
                    if output.get("attribution") == "named_contributor" and publisher and publisher.casefold() not in own
                    else display)
            rows.append({"institute_id": institute["id"], "lineage": output["lineage"],
                         "name": name, "date": output["credit"]["date"],
                         # The date is that of an earlier version than the document the entry links to; a credit of another day is no day of publication.
                         **({"first_published": True} if output.get("date_basis") and output["credit"]["date"] == output["date"] else {}),
                         "title": output["title"], "title_en": english[0] if len(english) == 1 else None,
                         "url": work_source(output, sources)["url"], "language": titled[0].get("language") if titled else None})
    rows.sort(key=lambda row: (names[row["institute_id"]]["display"], row["title"], row["institute_id"], row["lineage"]))
    rows.sort(key=lambda row: row["date"], reverse=True)
    return rows


def institute_place(institute, jurisdiction):
    """An institute among others from many countries: its short form, with the country in brackets where the name does not say it."""
    name = institute.get("short_name") or re.sub(r" \((planned|proposed)\)$", "", institute["name"])
    return name if jurisdiction["kind"] == "supranational" or jurisdiction["name"] in name else f"{name} ({jurisdiction['name']})"


def publication_works(data):
    """Every credited work once, by lineage, with all the institutes it credits; newest first.

    One credit leads: the earliest, then a credit as the work's author or publisher before one as a named contributor, then
    the institute's id, which no renaming moves. It gives the work its date, title, link, kind, topics (the same on every credit; claim_checks.check_topics) and feed id; the other credits
    add their institute only. The link is work_source's; `language` is that of the linked source, `title_language` that of the title where a source records it. A work named for its publisher (publication_rows) keeps it: "OpenAI, with UK AISI (United Kingdom)".
    """
    institutes = {i["id"]: i for i in data.get("institutes", [])}
    states = {j["id"]: j for j in data.get("jurisdictions", [])}
    outputs = {(i["id"], o["lineage"]): o for i in data.get("institutes", []) for o in i.get("outputs", [])}
    sources = {s["id"]: s for s in data.get("sources", [])}
    offline = {s["url"]: s["archive_url"] for s in sources.values()  # as sourceHref in site/index.html
               if s.get("archive_url") and any(e.get("reread", {}).get("state") == "source_gone" for e in s.get("excerpts", []))}
    credits_of = {}
    for row in publication_rows(data):
        credits_of.setdefault(row["lineage"], []).append(row)
    works = []
    for lineage, rows in credits_of.items():
        contributed = lambda row: outputs[row["institute_id"], row["lineage"]].get("attribution") == "named_contributor"  # noqa: E731
        lead, *others = sorted(rows, key=lambda row: (row["date"], contributed(row), row["institute_id"]))
        credited = [{"id": row["institute_id"], "name": institute_place(institutes[row["institute_id"]], states[institutes[row["institute_id"]]["jurisdiction_id"]])}
                    for row in (lead, *others)]
        credited[1:] = sorted(credited[1:], key=lambda c: (c["name"].casefold(), c["id"]))
        names = ", ".join(c["name"] for c in credited)
        publisher, contribution, _ = lead["name"].rpartition(", with ")
        output = outputs[lead["institute_id"], lineage]
        linked = work_source(output, sources)
        works.append({**lead, "url": offline.get(linked["url"], linked["url"]), "language": linked.get("language"), "title_language": lead["language"],
                      "type": output["type"], "institutes": credited, "topics": [topic for topic in output.get("topics", []) if topic != "none"],
                      "name": f"{publisher}, with {names}" if contribution else names})
    works.sort(key=lambda work: (work["title_en"] or work["title"], work["lineage"]))
    works.sort(key=lambda work: work["date"], reverse=True)
    return works


def recent_publications(data):
    """The Publications selection (principles in site/index.html), preserving recorded date precision.

    A partial date enters the fold only if its whole range is within 30 days before the earliest
    possible day of the newest credit. The first five are kept even across a longer publication gap.
    """
    rows = publication_rows(data)
    if not rows:
        return []
    newest, _ = date_bounds(rows[0]["date"], None)
    cutoff = newest - dt.timedelta(days=30)
    return rows[:5] + [row for row in rows[5:] if cutoff <= date_bounds(row["date"], None)[0]
                      and date_bounds(row["date"], None)[1] <= newest]


def catalogue_union(sources):
    """A union of source ids in the catalogue's order, the order every renderer cites in."""
    source_order = {s["id"]: n for n, s in enumerate(sources)}

    def union(*groups):
        return sorted(
            {sid for group in groups for sid in group},
            key=lambda sid: (source_order.get(sid, len(source_order)), sid),
        )

    return union


NEWS_LINES = ("items", "texts", "pairs", "line_source_ids", "line_links", "line_kinds")  # a Developments group's parallel lists


def state_news(group, union, in_timeline):
    """A Developments group as News on a state's page gives it: without its agreement lines, which stand under Partners, and
    without the acts the page's Timeline gives (in_timeline: their ids), or None when it holds nothing else."""
    kept = [n for n, (kind, item) in enumerate(zip(group["line_kinds"], group["items"], strict=True)) if kind != "agreement" and item.rpartition(":")[2] not in in_timeline]
    if len(kept) == len(group["line_kinds"]):
        return group
    if not kept:
        return None
    lines = {key: [group[key][n] for n in kept] for key in NEWS_LINES}
    cited = union(*lines["line_source_ids"])
    return {**group, **lines, "source_ids": cited, "citations": {"display": list(cited)}}


SETUP_STEPS = ("exploration_started", "proposed", "commitment", "designated", "launched", "withdrawn", "closed", "mandate_changed", "named",
               "partner_call", "parliament_step")  # a first output stays in Outputs; a plan for a related body is no step of this one


def named_kinds(jurisdiction, institutes):
    """What each of the state's `named` events is, read from the institutes' name histories (owner, 16 Dec 2026, item 29): a
    later name is a rename; a first name dated before the institute was set up is its predecessor's; a first name from set-up on is
    the institute's own first name. The page labels the step from this; the data keeps the one code."""
    setup = min((e["date"] for e in jurisdiction.get("timeline", []) if e["event"] == "designated"), default=None)
    dates = {e["id"]: e["date"] for e in jurisdiction.get("timeline", []) if e["event"] == "named"}  # other events that give a name keep their own label
    kinds = {}
    for institute in institutes:
        for n, name in enumerate(institute.get("names", [])):
            if name.get("event") in dates:
                kinds[name["event"]] = "renamed" if n else "predecessor" if setup and dates[name["event"]] < setup else "first_name"
    return kinds


def setup_steps(jurisdiction, union, institutes=()):
    """A state's set-up steps, oldest first (on one day, SETUP_STEPS order, then authored order), each with its line and the sources bound to it.
    Steps on the same day that share a source say one thing to a reader ("Established" and "Started work" from one release), so
    they are one step (never one dated "by", which is a day of its own): the step whose event comes first in SETUP_STEPS (a designation before a launch) gives its label, line
    and By:, never another event's actor, and the step cites all of them (owner, 15 Dec 2026). News leaves them all out (state_page_lists)."""
    steps, kinds = [], named_kinds(jurisdiction, institutes)
    timeline = [e for e in jurisdiction.get("timeline", []) if e["event"] in SETUP_STEPS]
    for e in sorted(timeline, key=lambda e: (e["date"], SETUP_STEPS.index(e["event"]))):
        cited = union(*(e.get("citations", {}).get(field, []) for field in ("short", "description", "date", "event")))
        # Every step of the day that shares a source with this event joins it, the earliest (highest-ranked) leading, so a
        # source that bridges two steps makes them one.
        same = [s for s in steps if s["date"] == e["date"] and not s.get("latest") and e.get("date_basis") != "latest" and set(s["sources"]) & set(e["source_ids"])]
        if not same:
            steps.append({"id": e["id"], "date": e["date"], "event": e["event"], **({"named": kinds[e["id"]]} if e["id"] in kinds else {}), **({"latest": True} if e.get("date_basis") == "latest" else {}),
                          "text": e.get("short") or first_sentence(e.get("description")),
                          "cited": cited, "sources": list(e["source_ids"]), "also": [],
                          **({"by": e["by"], "by_cited": e.get("citations", {}).get("by", [])} if "by" in e else {})})
            continue
        lead = same[0]
        for other in same[1:]:
            lead["cited"] = union(lead["cited"], other["cited"])
            lead["sources"] += other["sources"]
            lead["also"] += [other["id"], *other["also"]]
            steps.remove(other)
        lead["cited"] = union(lead["cited"], cited)
        lead["sources"] += e["source_ids"]
        lead["also"].append(e["id"])
    # Every step carries the status in effect after it, the main page legend's mark (owner, 16 Dec 2026, items 10 and 24): the
    # status after the timeline up to the step's latest event, by the derivation's own rule (status_basis), withdrawals and
    # closures included; a step before any status shows the None identified ring.
    events = jurisdiction.get("timeline", [])
    after = {e["id"]: (n, status_basis(events[: n + 1])[0]) for n, e in enumerate(events)}
    for step in steps:
        del step["sources"]
        actor_once(step, union)
        step["status"] = max(after[i] for i in (step["id"], *step["also"]))[1]  # after the step's latest event in the authored order
    return steps


LEAD_IN_END = re.compile(r"[:\uff1a]\s*$")  # a span that ends in a colon introduces what follows it


def lead_in_anchors(sources):
    """Quotes cut from lists (owner, 16 Dec 2026, item 8): per source and excerpt index, the anchor that is the list's lead-in, so the
    page quotes "lead-in […] item" as one quote, the original likewise, and keeps "Under the heading" for real headings. A lead-in
    is a heading or provision anchor (those precede the excerpt in the same copy) from the same copy, ending in a colon, translated
    exactly when the excerpt is and in its language. Lead-ins that end otherwise stay headings until the data names them."""
    found = {}
    for source in sources:
        for n, excerpt in enumerate(source.get("excerpts", [])):
            for k, anchor in enumerate(excerpt.get("anchors", [])):
                if (anchor["kind"] in ("heading", "provision") and "source_id" not in anchor and LEAD_IN_END.search(anchor["text"])
                        and bool(anchor.get("gloss")) == bool(excerpt.get("gloss"))
                        and anchor.get("language", source.get("language")) == excerpt.get("language", source.get("language"))):
                    found.setdefault(source["id"], {})[str(n)] = k
    return found


def actor_once(step, union):
    """Actor once (owner, 16 Dec 2026, items 11 and 30): a step's line names who acted, in short form, so the timeline shows no
    By:; the full names stay in the record's `by` for its sources and the downloads, and their citations join the line."""
    if "by" in step:
        step["cited"] = union(step["cited"], step.pop("by_cited"))
        del step["by"]


def dated_lines(lines, union, *, newest_first=False):
    """Dated lines (next_step, national_framework, ai_office_links) as the page draws them; newest first where asked, authored order breaking a tie."""
    ordered = sorted(lines, key=lambda line: line["date"], reverse=newest_first)
    return [{"id": line["id"], "date": line["date"], "text": line["text"], **({"opening": True} if line.get("opening") else {}),
             "cited": union(*(line.get("citations", {}).get(field, []) for field in ("date", "text")))} for line in ordered]


AGREEMENT_GROUPS = {"government": "countries", "institute": "countries", "developer": "developers"}  # any other counterparty: "others"


def agreement_partners(institute, pairs, published=None):
    """An institute's agreements by partner, in the groups of its state's page: a state (named through the registered pair of
    both sides' records), an AI developer or another organisation. Partners and their lines run newest first, undated
    last; ties by name, then record ID. An agreement whose own date no source gives has `latest`, the date by which its
    state was reached (state_reported; published: source ID to date)."""
    groups = {}
    for record in institute.get("agreements", []):
        group = AGREEMENT_GROUPS.get(record["counterparty_type"], "others")
        name = pairs.get((institute["id"], record["id"]), record["counterparty"]) if group == "countries" else record["counterparty"]
        citations = record.get("citations", {})
        shown = "scope" if record.get("scope") else "news"  # cite the line the page shows, never one it does not
        cited = list(dict.fromkeys(sid for field in ("counterparty", shown, "state", "date") for sid in citations.get(field, [])))
        # A line names its counterpart where the group's name does not (owner, 16 Dec 2026, item 42): a state's ministry or institute
        # under Countries; a developer or organisation is the group's name already.
        groups.setdefault(group, {}).setdefault(name, []).append(
            {"id": record["id"], "with": record["counterparty"] if record["counterparty"] != name else "",
             "text": record.get("scope") or record.get("news") or "", "state": record["state"], "date": record.get("date") or "",
             **({} if record.get("date") else {"latest": state_reported(record, published or {}) or ""}),
             **({"date_basis": record["date_basis"]} if "date_basis" in record else {}), "cited": cited})
    out = {}
    for group, partners in groups.items():
        rows = [{"name": name, "lines": sorted(sorted(lines, key=lambda line: line["id"]), key=lambda line: line["date"], reverse=True)} for name, lines in partners.items()]
        out[group] = sorted(sorted(rows, key=lambda row: row["name"]), key=lambda row: row["lines"][0]["date"], reverse=True)
    return out


def entry_dates(data):
    """The days of the function entries that their source does not date: claim_checks.agreement_days, where that day is not
    the day its source was published. Every view dates an entry by this map, else by its source."""
    published = {source["id"]: source.get("published") for source in data.get("sources", [])}
    days = {}
    for institute in data.get("institutes", []):
        cited = {(collection, record["id"]): record.get("citations", {}) for collection in ("claims", "agreements") for record in institute.get(collection, []) if "id" in record}
        of = lambda collection, record_id, field: cited[collection, record_id].get(field, [])  # noqa: B023, E731
        days |= {claim_id: day for claim_id, day in agreement_days(institute, of).items()
                 if [day] != [published.get(sid) for sid in of("claims", claim_id, "text")]}
    return dict(sorted(days.items()))


def role_examples(published):
    """For each state whose national bodies were searched, by function: another established national institute that is active in it, as the
    example beside how many have the role, with its newest credited work that shows the function. EU member states first, then the newest
    work, then the state's name; none where the state's own institute has the role."""
    states = {j["id"]: j for j in published.get("jurisdictions", [])}
    works, shows = {(row["institute_id"], row["lineage"]): row for row in publication_rows(published)}, {}
    candidates = {}
    for institute in published.get("institutes", []):
        state = states[institute["jurisdiction_id"]]
        peer = state["status"] == "established" and state.get("kind") != "supranational"
        for row in institute.get("functions", []):
            shows[institute["jurisdiction_id"], row["code"]] = row["value"] in ("mandate", "activity", "both")  # a planned institute's roles too
            if peer and row["value"] in ("activity", "both"):
                own = [works[institute["id"], o["lineage"]] for o in institute.get("outputs", []) if row["code"] in o.get("functions", []) and o.get("credit")]
                work = next(iter(sorted(sorted(own, key=lambda w: (w["title"], w["lineage"])), key=lambda w: w["date"], reverse=True)), None)
                candidates.setdefault(row["code"], []).append((state, {"institute_id": institute["id"], **({"work": work} if work else {})}))
    for found in candidates.values():
        found.sort(key=lambda pair: pair[0]["name"])
        found.sort(key=lambda pair: pair[1].get("work", {}).get("date", ""), reverse=True)
        found.sort(key=lambda pair: not pair[0].get("eu_member"))
    return {j["id"]: {cell["code"]: example for cell in j["function_coverage"]["cells"] if not shows.get((j["id"], cell["code"]))
                      if (example := next((one for state, one in candidates.get(cell["code"], []) if state["id"] != j["id"]), None))}
            for j in states.values() if j.get("function_coverage")}


def state_page_lists(published):
    """What a state's page lists in full and the long page only in part, by jurisdiction id: every Developments group
    (recent_developments without its row limit; a line shared by two states is a group under each) and every credited
    output (publication_rows without the Publications fold), each newest first, in the shapes the page's own lists use;
    the institute's agreements by partner; the state's set-up steps and the next dated step; its national framework
    lines outside the EU; the institute's dated links with the EU AI Office, newest first; an example of another institute for each
    function (role_examples); and the
    languages searched for a state without an institute (Method, None identified entries). An agreement stands under Partners and networks only, so the
    Developments groups leave it out (owner, 15 Dec 2026).
    The build hands them to the state-page render (scripts/prerender.py); they are no part of the downloads."""
    dataset = published.get("dataset", {})
    institutes = {i["id"]: i["jurisdiction_id"] for i in published.get("institutes", [])}
    names = {j["id"]: j["name"] for j in published.get("jurisdictions", [])}
    union = catalogue_union(published.get("sources", []))
    lists = {}

    def of(jurisdiction):
        return lists.setdefault(jurisdiction, {"developments": [], "publications": [], "partners": {}, "steps": []})

    for jurisdiction in published.get("jurisdictions", []):
        if not jurisdiction.get("institute_id") and (searches := jurisdiction.get("check", {}).get("searches")):
            of(jurisdiction["id"])["search_languages"] = language_words([s["language"] for s in searches])
        if steps := setup_steps(jurisdiction, union, [i for i in published.get("institutes", []) if i["jurisdiction_id"] == jurisdiction["id"]]):
            of(jurisdiction["id"])["steps"] = steps
        if "next_step" in jurisdiction:
            of(jurisdiction["id"])["next"] = dated_lines([jurisdiction["next_step"]], union)[0]
        if jurisdiction.get("national_framework"):
            of(jurisdiction["id"])["framework"] = dated_lines(jurisdiction["national_framework"], union)
    for jurisdiction, examples in role_examples(published).items():
        of(jurisdiction)["examples"] = examples
    in_timeline = {j["id"]: {event for step in lists.get(j["id"], {}).get("steps", []) for event in (step["id"], *step["also"])}
                   for j in published.get("jurisdictions", []) if j["status"] != "none_identified"}
    for institute in published.get("institutes", []):
        if institute.get("ai_office_links"):
            of(institute["jurisdiction_id"])["ai_office"] = dated_lines(institute["ai_office_links"], union, newest_first=True)

    for group in recent_developments(published.get("jurisdictions", []), union, published.get("institutes", []),
                                     dataset.get("shared_claims", []), limit=None, sources=published.get("sources", [])):
        # News leaves out the acts the page's Timeline already gives (owner, 16 Dec 2026, item 50), as a whole group or one line of it: a
        # reader meets an event once. A page with no qualifying step towards an AISI draws no Timeline.
        if set(group["events"]) <= in_timeline.get(group["jurisdiction"], set()):
            continue
        if kept := state_news(group, union, in_timeline.get(group["jurisdiction"], set())):
            of(group["jurisdiction"])["developments"].append(kept)
    for row in publication_rows(published):
        of(institutes[row["institute_id"]])["publications"].append(row)
    # Each listed Outputs entry by the sources only it cites, so a News line that names the work can refer back to its entry
    # (owner, 16 Dec 2026, item 28); a source two entries share names neither.
    owners = {}  # per state: source id -> the listed entries (institute, lineage) that cite it
    for institute in published.get("institutes", []):
        listed = {row["lineage"] for row in lists.get(institute["jurisdiction_id"], {}).get("publications", []) if row["institute_id"] == institute["id"]}
        for output in institute.get("outputs", []):
            if output.get("lineage") in listed:
                for source_id in output.get("source_ids", []):
                    owners.setdefault(institute["jurisdiction_id"], {}).setdefault(source_id, set()).add((institute["id"], output["lineage"]))
    for jurisdiction, by_source in owners.items():
        if sole := {source_id: next(iter(entries))[1] for source_id, entries in by_source.items() if len(entries) == 1}:
            of(jurisdiction)["output_sources"] = sole
    pairs = {}
    for claim in dataset.get("shared_claims", []):
        if claim["kind"] == "agreement":
            parties = [(target[1]["id"], target[3]["id"]) for target in claim["targets"]]
            for party in parties:
                other = next((iid for iid, _ in parties if iid != party[0]), None)
                if other in institutes:
                    pairs[party] = names[institutes[other]]
    dates = {source["id"]: source.get("published") for source in published.get("sources", [])}
    for institute in published.get("institutes", []):
        if partners := agreement_partners(institute, pairs, dates):
            of(institute["jurisdiction_id"])["partners"] = partners
    return lists


def derive_display(published_data):
    """Return citations and selections for every renderer from one evidence map."""
    data = copy.deepcopy(published_data)
    evidence = {}
    for source in data.get("sources", []):
        for excerpt in source.get("excerpts", []):
            for pointer in excerpt["supports"]:
                if not isinstance(pointer, str) or not pointer.startswith("/"):
                    raise ValueError(
                        "derive_display requires resolved excerpt pointers"
                    )
                # Index ancestors once; field lookup then includes exact and
                # descendant bindings without scanning every excerpt again.
                parts = pointer.split("/")
                for end in range(2, len(parts) + 1):
                    evidence.setdefault("/".join(parts[:end]), set()).add(source["id"])

    union = catalogue_union(data.get("sources", []))

    def cited(path):
        return union(evidence.get(path, ()))

    def walk(record, path=""):
        if isinstance(record, list):
            for n, value in enumerate(record):
                walk(value, f"{path}/{n}")
        elif isinstance(record, dict):
            fields = [k for k in record if k not in ("citations", "display")]
            for key in fields:
                walk(record[key], f"{path}/{key.replace('~', '~0').replace('/', '~1')}")
            if "source_ids" in record:
                citations = {
                    key: cited(f"{path}/{key.replace('~', '~0').replace('/', '~1')}")
                    for key in fields
                    if key not in ("source_ids", "identifier_source_ids")
                }
                citations["display"] = union(
                    *(
                        ids
                        for key, ids in citations.items()
                        if key not in NON_DISPLAY_FIELDS
                    )
                )
                record["citations"] = citations

    walk(data)
    jurisdictions = {
        j["id"]: (n, j) for n, j in enumerate(data.get("jurisdictions", []))
    }
    institutes = {i["id"]: i for i in data.get("institutes", [])}
    institute_index = {i["id"]: n for n, i in enumerate(data.get("institutes", []))}
    rates = data.get("dataset", {}).get("exchange_rates", [])
    rate_values = {r["currency"]: r["eur_per_unit"] for r in rates}
    for n, rate in enumerate(rates):
        rate.setdefault("citations", {})["eur_per_unit"] = cited(
            f"/dataset/exchange_rates/{n}/units_per_eur"
        )

    # A cell cites its sources as one list; each body in it still carries the sources that give that body the task, which
    # for a body linked to a claim are the claim's.
    for n, jurisdiction in enumerate(data.get("jurisdictions", [])):
        claim_at = {c.get("id"): m for m, c in enumerate(jurisdiction.get("claims", []))}
        for k, cell in enumerate(jurisdiction.get("function_coverage", {}).get("cells", [])):
            if "pending_law" in cell:
                cell["pending_law"]["citations"] = {"note": cited(f"/jurisdictions/{n}/function_coverage/cells/{k}/pending_law/note")}
            for group, b, body in [(group, b, body) for group in ("bodies", "sector_bodies") for b, body in enumerate(cell.get(group, []))]:
                body["citations"] = {field: cited(f"/jurisdictions/{n}/function_coverage/cells/{k}/{group}/{b}/{field}") for field in ("name", "note") if field in body}
                if "claim_id" in body:
                    body["citations"]["name"] = cited(f"/jurisdictions/{n}/claims/{claim_at[body['claim_id']]}/text")

    for n, institute in enumerate(data.get("institutes", [])):
        path = f"/institutes/{n}"
        citations = institute.setdefault("citations", {})
        citations["form"] = union(
            *(
                cited(f"{path}/{key}")
                for key in ("legal_form", "host", "legal_basis", "placement")
            )
        )
        citations["mandate"] = union(
            cited(f"{path}/mandate"), cited(f"{path}/mandate_short")
        )
        citations["inst"] = union(
            *(
                cited(f"{path}/{key}")
                for key in ("name", "short_name", "name_local", "acronym", "names")
            )
        )
        citations["institute"] = list(citations["inst"])
        jn, jurisdiction = jurisdictions[institute["jurisdiction_id"]]
        events = jurisdiction.get("timeline", [])
        designation = first_designation(events)
        # Interval citations: the dates of every record that could be either milestone.
        as_of = data.get("dataset", {}).get("as_of")
        found = milestones(institute, events, as_of)
        # Generated dates cite the timeline event they are read from.
        announced = announcement(events, as_of)
        citations["announced"] = (
            cited(f"/jurisdictions/{jn}/timeline/{announced}/date")
            if announced is not None
            else []
        )
        citations["established"] = (
            cited(f"/jurisdictions/{jn}/timeline/{designation}/date")
            if designation is not None
            else []
        )
        for name in institute.get("names", []):
            act = naming_act(events, name)
            name["citations"]["from"] = cited(f"/jurisdictions/{jn}/timeline/{act}/date")
        milestone_ids = {
            name: union(*(cited(f"/jurisdictions/{jn}/timeline/{k}/date") for k in found[name][1]))
            for name in ("announced", "established")
        }
        milestone_ids["first_qualifying_activity"] = union(
            *(
                cited(f"{path}/outputs/{k}/credit/{field}")
                for k in found["first_qualifying_activity"][1]
                for field in ("institute_id", "date")
            )
        )
        spans = institute.get("intervals") or {}
        for key in INTERVAL_KEYS:
            start, end = key.split("_to_")
            citations[key] = (
                union(milestone_ids[start], milestone_ids[end])
                if spans.get(key) is not None
                else []
            )
        for activity in institute.get("operating", []):
            ids = list(activity["source_ids"])
            activity["citations"] = {"date": ids, "kind": ids, "display": ids}
        for event in events:
            if event["event"] == "first_output":
                ids = list(event["source_ids"])
                event["citations"] = {
                    key: ids
                    for key in ("event", "date", "short", "description", "display")
                }
        funding_rows = institute.get("funding", [])

        def amount_sources(index, field, seen=()):
            if index in seen:
                raise ValueError("funding: cyclic sum_of citation dependency")
            row = funding_rows[index]
            direct = cited(f"{path}/funding/{index}/{field}")
            if "sum_of" in row:
                return union(
                    direct,
                    *(
                        amount_sources(child, field, (*seen, index))
                        for child in component_indices(funding_rows, index)
                    ),
                )
            if (
                field == "annual_amount"
                and row.get("annual_basis_code") == "period_mean"
            ):
                return union(
                    direct,
                    *(
                        cited(f"{path}/funding/{index}/{key}")
                        for key in ("amount", "years", "period")
                    ),
                )
            if (
                field == "annual_amount"
                and row.get("annual_basis_code") == "allocation_current_year"
            ):
                return union(
                    direct,
                    *(
                        cited(f"{path}/funding/{index}/annual_profile/{pn}/amount")
                        for pn, allocation in enumerate(row.get("annual_profile", []))
                        if allocation["start"]
                        <= data["dataset"]["as_of"]
                        <= allocation["end"]
                    ),
                )
            return direct

        for fn, funding in enumerate(funding_rows):
            funding["display"] = {"annual_estimate": annual_estimate(funding)}
            fc = funding.setdefault("citations", {})
            rate = next(
                (r for r in rates if r["currency"] == funding.get("currency")), None
            )
            for field in ("amount", "annual_amount"):
                fc[field] = amount_sources(fn, field)
            if funding.get(
                "annual_basis_code"
            ) == "allocation_current_year" and funding.get("annual_profile"):
                fc["annual_period"] = union(
                    *(
                        cited(f"{path}/funding/{fn}/annual_profile/{pn}/{key}")
                        for pn, allocation in enumerate(funding["annual_profile"])
                        if allocation["start"]
                        <= data["dataset"]["as_of"]
                        <= allocation["end"]
                        for key in ("start", "end")
                    )
                )
            fc["eur_per_year_est"] = (
                union(
                    fc["annual_amount"],
                    cited(f"{path}/funding/{fn}/currency"),
                    rate["citations"]["eur_per_unit"]
                    if rate and funding.get("currency") != "EUR"
                    else [],
                )
                if funding.get("eur_per_year_est") is not None
                else []
            )
            if "eur_per_person_est" in funding:
                fc.update(ratio_citations(funding, fc, jurisdiction, jn, cited, union, rates, f"{path}/funding/{fn}"))
        comparison, budget = funding_selection(
            institute.get("funding", []), data["dataset"]["as_of"]
        )
        staff, total, technical = staff_selection(institute.get("staff", []))
        funding_ids = sorted((row["id"] for row in funding_rows))
        funding_by_id = {row["id"]: row for row in funding_rows}
        funding_ids.sort(
            key=lambda identity: funding_date(funding_by_id[identity]), reverse=True
        )
        staff_rows = institute.get("staff", [])
        for row in staff_rows:
            row["display"] = {
                "total": staff_figure(row["total"], row.get("total_qualifier"))
                if row.get("total") is not None
                else None,
                "technical": staff_figure(row["technical"], row.get("technical_qualifier"))
                if row.get("technical") is not None
                else None,
                "target": staff_figure(row["target"])
                if row.get("target") is not None
                else None,
            }
        staff_by_id = {row["id"]: row for row in staff_rows}
        staff_ids = sorted(staff_by_id)
        staff_ids.sort(
            key=lambda identity: staff_by_id[identity].get("as_of", ""), reverse=True
        )
        operating = institute.get("operating")
        if operating is not None:
            items = sorted(
                operating,
                key=lambda item: (item["date"], item.get("kind", ""), item["lineage"]),
            )
            first = next(iter(items), None)
            operating = {
                "since": first["date"] if first else None,
                "first_lineage": first["lineage"] if first else None,
                "items": items,
            }
        known = None
        phrase = interval_phrase(
            spans.get("established_to_first_qualifying_activity"), "it was established"
        )
        first_activity = found["first_qualifying_activity"][0]
        if phrase and operating:
            day = first_activity[0].isoformat()
            item = next((x for x in operating["items"] if x["date"] == day), None)
            if item is not None:
                known = {"kind": item["kind"], "lineage": item["lineage"], "text": phrase}
        # Under Status only while its date is the establishment: no closure has reset it.
        since = None
        if found["announced"][1] and found["established"][1] and not any(e["event"] == "closed" for e in events):
            words = {STATUS_SINCE_WORD[events[k]["instrument"]] for k in found["announced"][1]}
            since = announced_qualifier(
                institute.get("announced"),
                words.pop() if len(words) == 1 else "announced",
                spans.get("announced_to_established"),
            )
        institute["display"] = {
            "intervals": {"status_since": since, "known_activity": known},
            "comparison_funding": funding_rows[comparison]["id"]
            if comparison is not None
            else None,
            "budget": funding_rows[budget]["id"] if budget is not None else None,
            "staff": staff_rows[staff]["id"] if staff is not None else None,
            "total_staff": staff_rows[total]["id"] if total is not None else None,
            "technical_staff": staff_rows[technical]["id"]
            if technical is not None
            else None,
            "funding_records": funding_by_id,
            "funding_ids": funding_ids,
            "staff_records": staff_by_id,
            "staff_ids": staff_ids,
            "related_funding_ids": [
                identity
                for identity in funding_ids
                if funding_by_id[identity].get("coverage") == "not_institute_specific"
            ],
            "operating": operating,
        }
        rows = row_display(institute, data.get("dataset", {}).get("vocabularies", {}))
        if rows is not None:
            institute["display"]["rows"] = rows

    for jn, jurisdiction in jurisdictions.values():
        path = f"/jurisdictions/{jn}"
        citations = jurisdiction.setdefault("citations", {})
        events = jurisdiction.get("timeline", [])
        _, _, basis = status_basis(events)
        status_ids = (
            union(
                *(
                    cited(f"{path}/timeline/{basis}/{key}")
                    for key in ("date", "event", "withdraws")
                )
            )
            if basis is not None
            else []
        )
        citations["since"] = (
            cited(f"{path}/timeline/{basis}/date")
            if basis is not None and jurisdiction.get("status_since")
            else []
        )
        citations["status_since"] = list(citations["since"])
        citations["status"] = status_ids
        citations["finding"] = cited(f"{path}/summary")
        institute = institutes.get(jurisdiction.get("institute_id"))
        if not citations["finding"]:
            # A generated summary (a migrated record) has no excerpt of its own: it cites the leaves its pattern words.
            roots = {"jurisdiction": path, "institute": f"/institutes/{institute_index.get(jurisdiction.get('institute_id'))}"}
            citations["finding"] = union(*(cited(f"{roots[owner]}/{leaf}")
                                           for owner, leaf in summaries.summary_leaves(jurisdiction, institute, basis)))
        citations["inst"] = institute["citations"]["inst"] if institute else []
        if institute:
            institute["citations"]["status"] = list(citations["status"])
        population = jurisdiction.get("population", {}).get("value")
        jurisdiction["display"] = {
            "small_state": population is not None and population < 10_000_000,
            "advisory": any(
                e["date"] == jurisdiction.get("status_since")
                and e.get("instrument") == "advisory_report"
                for e in jurisdiction.get("timeline", [])
            ),
        }

    def refresh_display(record):
        if isinstance(record, list):
            for child in record:
                refresh_display(child)
        elif isinstance(record, dict):
            for key, child in record.items():
                if key not in ("citations", "display"):
                    refresh_display(child)
            if "citations" in record:
                citations = record["citations"]
                citations["display"] = union(
                    *(
                        ids
                        for key, ids in citations.items()
                        if key not in NON_DISPLAY_FIELDS
                        and (
                            key != "eur_per_year_est"
                            or record.get("display", {}).get("annual_estimate", False)
                        )
                    )
                )

    refresh_display(data)
    for institute in data.get("institutes", []):
        institute["display"]["source_links"] = union(record_sources(institute))
        for row in institute.get("funding", []):
            comparison = institute["display"]["comparison_funding"] == row["id"]
            value, qualifiers = funding_label(
                row,
                annual=comparison,
                rates=rate_values,
            )
            native_value, native_qualifiers = funding_label(
                row, annual=False, context=False
            )
            rated = row.get("currency") == "EUR" or row.get("currency") in rate_values
            fields = (
                ["eur_per_year_est", "annual_basis_code"]
                if comparison
                else ["amount", "currency"]
            )
            fields += ["amount_qualifier", "period", "commitment", "kind", "confidence"]
            if comparison and row.get("eur_per_person_est") is not None:
                row["display"]["per_person"] = per_person_label(
                    row, jurisdictions[institute["jurisdiction_id"]][1], rate_values
                )
            row["display"].update(
                value=value,
                qualifiers=qualifiers,
                cell_qualifiers=cell_qualifiers(row, comparison, rated, rates=rate_values),
                native_value=native_value,
                native_qualifiers=native_qualifiers,
                budget_citations=union(
                    *(row["citations"].get(field, []) for field in fields)
                ),
            )
            # A migrated record's undisclosed funding has a generated description, which is no source statement.
            if row.get("kind") == "none_disclosed" and row.get("description") in summaries.UNDISCLOSED_FUNDING.values():
                row["display"]["generated_description"] = True
        shown = institute["display"]["funding_records"].get(institute["display"]["budget"] or "")
        institute["display"]["budget_not_compared"] = budget_not_compared(
            shown,
            shown is not None and shown["id"] == institute["display"]["comparison_funding"],
            shown is not None and (shown.get("currency") == "EUR" or shown.get("currency") in rate_values),
        )
        institute["display"]["budget_lead"] = budget_lead(shown, institute["display"]["budget_not_compared"])
    for jurisdiction in data.get("jurisdictions", []):
        jurisdiction["display"]["source_links"] = union(record_sources(jurisdiction))
        # A related body's or closest candidate's own sources, for the marker after its entry (catalogue links, not field evidence).
        for body in [*jurisdiction.get("related_bodies", []), *([jurisdiction["closest_body"]] if "closest_body" in jurisdiction else [])]:
            body["display"] = {"source_links": union(body.get("source_ids", []))}
    for overview in data.get("dataset", {}).get("other_overviews", []):
        overview["display"] = {"source_links": list(overview["source_ids"])}
    metadata = data.setdefault("dataset", {})
    changes = sorted(
        data.get("changelog", []),
        key=lambda row: (
            row["date"],
            tuple(int(part) for part in row["version"].split(".")),
        ),
        reverse=True,
    )
    metadata["display"] = {
        "developments": recent_developments(data.get("jurisdictions", []), union, data.get("institutes", []), metadata.get("shared_claims", []), sources=data.get("sources", [])),
        "publications": recent_publications(data),
        "institute_names": institute_names(data),
        "maintainers": sorted(
            metadata.get("maintainers", []),
            key=lambda person: (person["name"], person.get("affiliation", "")),
        ),
        "credits": credits(metadata),
        "changelog": changes,
        "latest_change": next(iter(changes), None),
        "counts": summary_figures(data),
        "rule_labels": {rule["id"]: rule_label(rule) for rule in metadata.get("method", [])},
        "authority_roles": dict(ROLE_WORDS),  # one set of AI Act role words: summary pattern 4 and the page's AI Act lines
        "designation_bases": dict(BASIS_WORDS),  # and one set of words for how an authority was designated
        "lead_ins": lead_in_anchors(data.get("sources", [])),
        "entry_dates": entry_dates(data),
        "generic_sources": union(
            [
                sid
                for j in data.get("jurisdictions", [])
                for field in GENERIC_FIELDS
                for sid in (j.get(field) or {}).get("source_ids", [])
            ]
        ),
    }
    latest = latest_developments(data.get("jurisdictions", []), union, data.get("institutes", []), metadata.get("shared_claims", []), data.get("sources", []))
    for jurisdiction in data.get("jurisdictions", []):
        jurisdiction["display"]["latest_development"] = latest.get(jurisdiction["id"])
    return data


# "check" lists what a record's check keeps; functions carries the coding date the Functions note prints. "top" lists
# the top-level keys left out, and "changelog" what each entry of dataset.display.changelog and latest_change loses.
# "state_only" lists the record fields only the static state pages draw (the build's state render, renderStates, reads
# them; the main page never does), by record kind, with "timeline" for a jurisdiction's timeline events and
# "without_card" for a jurisdiction the main page has no card for (has_card), whose notes only its own page draws, and
# "without_bodies" for one whose card names no related bodies (draws_bodies), whose claims on what those bodies do go too.
# "bodies" lists what every body named in a record loses, wherever the record names it (BODY_FIELDS). One rule: the main
# page's data holds only what the main page draws, so the excerpt bindings into a field left out go with it, and so does a
# source that then supports nothing the page shows. The state's own page has them all, and the card counts them (more_sources).
PAGE_DATA_DROPPED = {"check": ("last_checked", "last_searched", "last_checked_basis", "method", "functions", "why_none", "governance_source_ids"), "sources": ("snapshot", "access_note"), "records": (),
                     "top": ("changelog",), "changelog": ("changes",),
                     "state_only": {"jurisdictions": ("function_coverage", "national_framework", "next_step"),
                                    "institutes": ("ai_act_role", "ai_office_links", "board", "eu_position", "function_notes", "publication_rule"),
                                    "timeline": ("by",), "without_card": ("notes",), "without_bodies": ("related_bodies",), "bodies": ("designation_note", "website")}}
BODY_FIELDS = ("related_bodies", "national_partners", "reports_to")


def state_only_selector(selector: list | str, without_card: frozenset = frozenset(), without_bodies: frozenset = frozenset()) -> bool:
    """Whether an excerpt's supports selector points into a field only the state pages draw (PAGE_DATA_DROPPED["state_only"]).
    The selector is authored (a list) or published (a JSON pointer, which is what page_data receives); without_card holds the
    positions, as the pointers write them, of the jurisdictions the main page has no card for, without_bodies those whose card
    names no related bodies."""
    if isinstance(selector, str):
        selector = [part.replace("~1", "/").replace("~0", "~") for part in selector.split("/")[1:]]
    fields = PAGE_DATA_DROPPED["state_only"]
    if len(selector) < 3 or selector[0] not in ("jurisdictions", "institutes"):
        return False
    if selector[2] in fields[selector[0]]:
        return True
    if selector[0] == "jurisdictions" and (selector[1] in without_card and selector[2] in fields["without_card"]
                                            or selector[1] in without_bodies and selector[2] in fields["without_bodies"]):
        return True
    if selector[2] in BODY_FIELDS and selector[-1] in fields["bodies"]:
        return True
    return selector[0] == "jurisdictions" and selector[2] == "timeline" and len(selector) > 4 and selector[4] in fields["timeline"]


def has_card(j: dict) -> bool:
    """Whether the long page has a card for this jurisdiction."""
    return j["kind"] == "supranational" or j["europe_scope"] or j["status"] != "none_identified"


def draws_bodies(j: dict) -> bool:
    """Whether the jurisdiction's card names its related bodies: a None identified state's does (negativeCard in site/index.html)."""
    return has_card(j) and j["status"] == "none_identified"


def body_claim(claim: dict) -> bool:
    """A claim on what a related body does, which is drawn with the body and nowhere else."""
    return claim.get("kind") == "function" and "body_id" in claim


def left_out_sources(record: dict, kept: dict) -> set[str]:
    """The sources of a record that only the parts its main-page form leaves out cite: neither a kept part's nor an entry of
    the record's own list that no part cites."""
    whole = ("source_ids", "citations", "display")
    cited = lambda r, fields: {sid for f in fields if f in r for sid in [*record_sources({f: r[f]}, ()), *r.get("citations", {}).get(f, [])]}  # noqa: E731
    fields = [f for f in record if f not in whole]
    return cited(record, fields) - cited(kept, [f for f in kept if f not in whole])


def page_data(published: dict, build_mark: str | None = None, *, state_render: bool = False) -> str:
    """data/page.json, what the page script loads: aisi.json without the fields it never reads (the fields only the
    state pages draw, PAGE_DATA_DROPPED["state_only"], and the excerpt bindings into them, an excerpt left with none
    going too; state_render keeps them, for the build's state render, which scripts/prerender.py serves this in place
    of page.json; a state's or an
    institute's research log in check, except last_checked, last_searched, last_checked_basis, method, functions and why_none with its governance_source_ids; a source's private-copy metadata,
    snapshot and access_note; the top-level changelog, which dataset.display.changelog repeats newest first, and each
    entry's changes there and in latest_change, as Version history shows the version, date and summary only),
    minified. Functions, closest-body activity, claims and excerpt anchors stay for
    the cards and their quotes on open. Each jurisdiction gains two page-only keys: card (whether the long page
    has its card) and page_path (its relative page address); its claims with several sources gain own_source; a record whose card lists fewer sources than its own page gains more_sources, their number;
    and the file gains state_pages_listed and source_counts, the dataset's own totals, as sources holds only what the page cites. The build mark
    (content_mark of the file without it) is its last key. aisi.json stays the public download; the page fetches
    this file by a URL carrying the same mark."""
    page = {k: v for k, v in published.items() if k not in PAGE_DATA_DROPPED["top"]}
    keep = PAGE_DATA_DROPPED["check"]

    def entry(change: dict | None) -> dict | None:
        return change and {k: v for k, v in change.items() if k not in PAGE_DATA_DROPPED["changelog"]}

    shown_changes = published.get("dataset", {}).get("display")
    if shown_changes and "changelog" in shown_changes:
        display = shown_changes | {"changelog": [entry(c) for c in shown_changes["changelog"]], "latest_change": entry(shown_changes.get("latest_change"))}
        page["dataset"] = published["dataset"] | {"display": display}

    state_only = {} if state_render else PAGE_DATA_DROPPED["state_only"]

    def event(e: dict) -> dict:
        kept = {k: v for k, v in e.items() if k not in state_only["timeline"]}
        if "citations" in e:
            kept["citations"] = {k: v for k, v in e["citations"].items() if k not in state_only["timeline"]}
        return kept

    def body(value):
        """A named body, or the list or group of bodies a field holds, without the fields only the state pages draw."""
        if isinstance(value, dict):
            return {k: body(v) for k, v in value.items() if k not in state_only["bodies"]}
        return [body(v) for v in value] if isinstance(value, list) else value

    def shown(record: dict, kind: str) -> dict:
        dropped = set(state_only.get(kind, ()))
        if state_only and kind == "jurisdictions" and not has_card(record):
            dropped |= set(state_only["without_card"])
        if state_only and kind == "jurisdictions" and not draws_bodies(record):
            dropped |= set(state_only["without_bodies"])
        kept = {k: v for k, v in record.items() if k not in PAGE_DATA_DROPPED["records"] and k not in dropped}
        if state_only:
            kept |= {k: body(kept[k]) for k in BODY_FIELDS if k in kept}
        if state_only and "timeline" in record:
            kept["timeline"] = [event(e) for e in record["timeline"]]
        if kind == "jurisdictions" and "claims" in record:
            # the source of a claim's own quote, which the page puts before the AI Act's (claim_checks.check_clause_quotes)
            kept["claims"] = [c | {"own_source": c["source_ids"][0]} if len(c["source_ids"]) > 1 else c for c in record["claims"]
                              if not state_only or draws_bodies(record) or not body_claim(c)]
        if "check" in record:
            # governance_source_ids only beside why_none, the reason the page cites to them
            kept["check"] = {k: record["check"][k] for k in keep if k in record["check"] and (k != "governance_source_ids" or "why_none" in record["check"])}
        if state_only and (gone := left_out_sources(record, kept)):
            stay = lambda ids: [sid for sid in ids if sid not in gone]  # noqa: E731
            kept |= {"source_ids": stay(kept["source_ids"])} if "source_ids" in kept else {}
            kept |= {"citations": {f: stay(ids) for f, ids in kept["citations"].items() if f not in dropped}} if "citations" in kept else {}
            if "source_links" in kept.get("display", {}):
                kept["display"] = kept["display"] | {"source_links": stay(kept["display"]["source_links"])}
        return kept

    if "institutes" in published:
        page["institutes"] = [shown(i, "institutes") for i in published["institutes"]]
    def status_step(j: dict) -> dict:
        """The act that set the status of a state without an institute, whose summary is the status alone (owner, 18 Dec 2026,
        answer 76): its card reads that act's own short line, taken from the timeline here, so one record gives both."""
        if j["status"] == "none_identified" or j.get("institute_id"):
            return {}
        _, _, basis = status_basis(j.get("timeline", []))
        if basis is None or not (event := j["timeline"][basis]).get("short"):
            return {}
        cited = event.get("citations", {})
        return {"status_step": {"text": event["short"], "citations": {"text": cited.get("short") or cited.get("description", [])}}}
    def advised_by(j: dict) -> dict:
        """Who gave the advice a status rests on, where the event names them (a title or body without its article, as `by` is written)."""
        by = [e["by"] for e in j.get("timeline", []) if e["date"] == j.get("status_since") and e.get("instrument") == "advisory_report" and e.get("by")]
        return {"advised_by": by[0]} if by else {}
    page["jurisdictions"] = [shown(j, "jurisdictions") | {"card": has_card(j), "page_path": state_page(j["id"])} | status_step(j) | advised_by(j)
                             for j in published["jurisdictions"]]
    without_card = frozenset(str(n) for n, j in enumerate(published["jurisdictions"]) if not has_card(j))
    if state_only:
        links = lambda file: {r["id"]: r.get("display", {}).get("source_links", []) for r in [*file.get("jurisdictions", []), *file.get("institutes", [])]}  # noqa: E731
        whole, shorter = links(published), links(page)
        for j in page["jurisdictions"]:
            ids = [j["id"], *([j["institute_id"]] if j.get("institute_id") in whole else [])]
            if more := len({sid for i in ids for sid in whole[i]} - {sid for i in ids for sid in shorter[i]}):
                j["more_sources"] = more
    page["source_counts"] = {"all": len(published["sources"]), "primary": sum(s.get("type") == "primary" for s in published["sources"])}
    without_bodies = frozenset(str(n) for n, j in enumerate(published["jurisdictions"]) if not draws_bodies(j))
    claim_at = {}  # a kept claim's place in the page's list, by its published pointer; None for one left out
    for n, j in enumerate(published["jurisdictions"]) if state_only else ():
        kept_ids = iter(range(len(j.get("claims", []))))
        for k, claim in enumerate(j.get("claims", [])):
            claim_at[str(n), str(k)] = None if str(n) in without_bodies and body_claim(claim) else str(next(kept_ids))

    def binding(pointer: str) -> str | None:
        """An excerpt's pointer as the page's records stand, or None into a part left out."""
        if state_only_selector(pointer, without_card, without_bodies):
            return None
        parts = pointer.split("/")
        if parts[1] == "jurisdictions" and len(parts) > 4 and parts[3] == "claims":
            if (place := claim_at[parts[2], parts[4]]) is None:
                return None
            parts[4] = place
        return "/".join(parts)

    page["state_pages_listed"] = state_pages_listed()  # whether the page links to the state pages; their own palette needs page_path either way
    def source(s: dict) -> dict:
        kept = {k: v for k, v in s.items() if k not in PAGE_DATA_DROPPED["sources"]}
        if state_only and "excerpts" in s:
            excerpts = [e | {"supports": [x for x in map(binding, e["supports"]) if x is not None]} for e in s["excerpts"]]
            kept["excerpts"] = [e for e in excerpts if e["supports"]]
        return kept

    def strings(value):
        if isinstance(value, str):
            yield value
        elif isinstance(value, (dict, list)):
            for item in value.values() if isinstance(value, dict) else value:
                yield from strings(item)

    cited = set(strings({k: v for k, v in page.items() if k != "sources"})) if state_only else ()
    page["sources"] = [kept for s in published["sources"] if (kept := source(s)).get("excerpts") or not state_only or s["id"] in cited]
    lead_ins = page.get("dataset", {}).get("display", {}).get("lead_ins")
    if state_only and lead_ins is not None:
        # keyed by a quote's position in its source, which the drop above shifts
        page["dataset"] = page["dataset"] | {"display": page["dataset"]["display"] | {"lead_ins": lead_in_anchors(page["sources"])}}
    if build_mark is not None:
        page["build_mark"] = build_mark
    return json.dumps(page, ensure_ascii=False, separators=(",", ":"))
