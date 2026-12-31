"""Validate data/aisi.json and build dist/: the page plus JSON, CSV, datapackage.json and the per-record API.

Run from the repo root: uv run --locked scripts/build.py [--out DIR]
Exits non-zero on any schema or consistency error, so a broken dataset never ships.
Outputs are written to a temporary folder beside the output directory first and only replace it
when everything succeeded. No mode writes a tracked file except --update-readme, which sets the version and date in dataset.citation from
the last release on development versions, otherwise dataset.version and as_of, and regenerates the README citation, current-count and definition blocks, CITATION.cff and
.zenodo.json; --check writes nothing at all unless --report-dir is given.
"""

import argparse
import csv
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

# Validation must not write into the checkout, including bytecode caches; set before any import below.
sys.dont_write_bytecode = True

from jsonschema import Draft202012Validator  # noqa: E402

if __package__:
    from .display import PAGE_DATA_DROPPED as PAGE_DATA_DROPPED, check_news_lines, check_news_required, check_output_titles, news_kind, news_selection, page_data as page_data, status_word_errors
    from . import published as fact_pipeline
    from .references import authored_schema, excerpt_identity, materialise_references, pointer_ancestors, span_language
    from .published import INTERVAL_KEYS, NO_ECB_RATE, budget_ratios, comparable_funding, comparison_date, annual_eur_estimate as annual_eur_estimate, known_activity as known_activity, output_activity_kind as output_activity_kind, publish, prepared_facts, timeline_status as timeline_status, eur_per_unit as eur_per_unit, significant as significant
    from .shared_claims import check_shared_claims, shared_claim_coverage  # type: ignore[import-not-found]
    from .method_copy import METHOD_TITLE, full_method_page, page_heading
    from .state_pages import SCRIPT as STATE_SCRIPT, state_script
    from .publications_page import publications_page
    from .row_checks import with_aside
    from .wordmark import fill_wordmarks
    from .method_checks import check_method_rules, UNQUOTED_REPORT, primary_source_warnings, unquoted_claims, unquoted_report, unquoted_warnings, search_log_notes, reader_text_warnings, reader_text_report  # type: ignore[import-not-found]
    from .reader_text import READER_TEXT_REPORT  # type: ignore[import-not-found]
    from .source_origins import source_origin_report, write_source_origin_report
    from .claim_checks import undated_faults
    from .function_gaps import function_gaps, report_lines as function_gap_lines
    from . import rereads
    from .versioning import dated_data, effective_date, parse_version, require_release
    from .agent_files import LICENSES, build_stamp, doi_url, api_files, api_landing_html, api_root, citation_cff, zenodo_json, head_links, share_tags, image_alt_text, json_ld_script, llms_txt, robots_txt, sitemap_xml, feed_xml, FEED_PATH, orientation_html, definition_markdown, public_url_errors, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, publications_feed_xml
    from .release_checks import check_metadata, check_readme_licence, check_readme_doi, check_markdown, generated_block, generated_citation, generated_counts, check_launch_wording, write_citation, check_instrument_status_dates, instrument_status_warnings, dates_after_as_of, check_changelog_entry, write_release_citation
else:  # Direct script execution.
    from display import PAGE_DATA_DROPPED as PAGE_DATA_DROPPED, check_news_lines, check_news_required, check_output_titles, news_kind, news_selection, page_data as page_data, status_word_errors
    import published as fact_pipeline
    from references import authored_schema, excerpt_identity, materialise_references, pointer_ancestors, span_language
    from published import INTERVAL_KEYS, NO_ECB_RATE, budget_ratios, comparable_funding, comparison_date, annual_eur_estimate as annual_eur_estimate, known_activity as known_activity, output_activity_kind as output_activity_kind, publish, prepared_facts, timeline_status as timeline_status, eur_per_unit as eur_per_unit, significant as significant
    from shared_claims import check_shared_claims, shared_claim_coverage
    from method_copy import METHOD_TITLE, full_method_page, page_heading
    from state_pages import SCRIPT as STATE_SCRIPT, state_script
    from publications_page import publications_page
    from row_checks import with_aside  # type: ignore[no-redef]
    from wordmark import fill_wordmarks
    from method_checks import check_method_rules, UNQUOTED_REPORT, primary_source_warnings, unquoted_claims, unquoted_report, unquoted_warnings, search_log_notes, reader_text_warnings, reader_text_report
    from reader_text import READER_TEXT_REPORT  # type: ignore[import-not-found, no-redef]
    from source_origins import source_origin_report, write_source_origin_report
    from claim_checks import undated_faults
    from function_gaps import function_gaps, report_lines as function_gap_lines
    import rereads  # type: ignore[no-redef]
    from versioning import dated_data, effective_date, parse_version, require_release
    from agent_files import LICENSES, build_stamp, doi_url, api_files, api_landing_html, api_root, citation_cff, zenodo_json, head_links, share_tags, image_alt_text, json_ld_script, llms_txt, robots_txt, sitemap_xml, feed_xml, FEED_PATH, orientation_html, definition_markdown, public_url_errors, PUBLICATIONS_FEED_PATH, PUBLICATIONS_PATH, publications_feed_xml
    from release_checks import check_metadata, check_readme_licence, check_readme_doi, check_markdown, generated_block, generated_citation, generated_counts, check_launch_wording, write_citation, check_instrument_status_dates, instrument_status_warnings, dates_after_as_of, check_changelog_entry, write_release_citation

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "aisi.json"
SCHEMA = ROOT / "schema" / "aisi.schema.json"
SITE = ROOT / "site" / "index.html"
# Title and description of every published data file, in download order; the page lists files from datapackage.json.
FILES = {
    "jurisdictions": ("States and territories", "status, dates and region of every state and territory, and the EU"),
    "institutes": ("Institutes", "host, form, mandate and website of each institute"),
    "events": ("All events", "dated government acts, agreements, outputs and network milestones"),
    "news": ("Developments", "developments with dates, states, institutes, kinds and sources"),
    "timeline": ("Status timeline", "the dated government acts that set each status"),
    "funding": ("Funding", "published funding amounts, periods and annual EUR estimates"),
    "exchange_rates": ("Exchange rates", "the ECB rates used for the EUR figures"),
    "staff": ("Staff", "headcounts, technical staff and targets, dated"),
    "people": ("Leadership", "heads and leads of each institute"),
    "national_partners": ("National partners", "national partner bodies and their work with each institute"),
    "functions": ("Functions", "function codes and values for each institute, with supporting claims; codes are provisional"),
    "claims": ("Claims", "quoted claims on states and institutes: one sentence, its code and its sources"),
    "outputs": ("Publications", "publications, tools and datasets credited to each institute"),
    "agreements": ("Agreements", "commitments made with AI developers, governments and other institutes"),
    "known_activity": ("Evaluation work", "the earliest technical work and joint testing of each institute"),
    "network_milestones": ("Network milestones", "founding, meetings and renaming of the international network"),
    "related_bodies": ("Related bodies", "AI Act authorities and other bodies not counted as institutes"),
    "closest_bodies": ("Closest candidates", "for states with none identified, the nearest body and what it lacks"),
    "sources": ("Sources", "every source with publisher, date and archive link"),
    "source_excerpts": ("Source excerpts", "the quoted passages and the values they support"),
    "aisi": ("Full dataset", "every record with its sources, confidence and check dates"),
    "aisi-schema": ("Schema", "field definitions and validation rules"),
    "shared-claim-coverage": ("Consistency checks", "repeated figures and the checks that compare them"),
}
DIST = ROOT / "dist"
ROSTER = ROOT / "data" / "reference" / "roster.csv"

# The 32 states of europe_scope, whose population comes from Eurostat: EU-27, Iceland, Liechtenstein, Norway, UK, Switzerland.
EUROPE = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB CH".split())



def fail(errors: list[str]) -> None:
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    sys.exit(1)


def export_dataset(data: dict, *, strict: bool | None = None, as_of: str | None = None, rereads: dict | None = None) -> dict:
    """Materialise all facts, reference positions and display decisions once."""
    return publish(data, strict=strict, as_of=as_of, rereads=rereads)


def walk_dates(obj, path: str = ""):
    """Yield (path, value) for every string field whose name marks it as a date."""
    date_keys = {"as_of", "published", "accessed", "last_checked", "date", "status_since", "established", "announced", "from", "since", "until", "decision_date", "credited_from", "instrument_status_checked"}
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}/{k}"
            if k == "status_definitions":
                continue
            if k in date_keys and isinstance(v, str):
                yield p, v
            else:
                yield from walk_dates(v, p)
    elif isinstance(obj, list):
        for n, v in enumerate(obj):
            yield from walk_dates(v, f"{path}/{n}")


def valid_partial_date(s: str) -> bool:
    fmt = {4: "%Y", 7: "%Y-%m", 10: "%Y-%m-%d"}.get(len(s))
    try:
        return bool(fmt) and dt.datetime.strptime(s, fmt) is not None
    except ValueError:
        return False


# A quotation the page shows begins where a reader can follow it: not with the tail of a clause ("(INESIA), l'État ...",
# reader pass B, 17 Dec 2026) or a closing mark. A name the cut leaves out comes back as a definition anchor.
CLIPPED_START = re.compile(r"\s*(?:\([^()]{1,60}\)\s*[,;:]|[),;:\]])")


def check_excerpts(d: dict) -> list[str]:
    errors = []
    sources = {s["id"]: s for s in d["sources"]}
    for source in d["sources"]:
        for excerpt in source.get("excerpts", []):
            where = f"source {source['id']} excerpt {excerpt_identity(excerpt)}"
            for text in (excerpt["text"], excerpt.get("gloss", "")):
                if CLIPPED_START.match(text):
                    errors.append(f"{where}: quotation starts inside a clause ({text[:30]!r}); start it at its sentence or clause, "
                                  "and give a name the cut leaves out as a definition anchor")
            if not source.get("language"):
                errors.append(f"{where}: source language is required for an excerpt")
            elif span_language(excerpt, source, sources).split("-")[0] != "en" and not excerpt.get("gloss", "").strip():
                errors.append(f"{where}: non-English excerpt needs an English gloss")
            anchors = excerpt.get("anchors", [])
            groups = ["other" if "source_id" in a else "lead" if a["kind"] in {"heading", "provision"} else "link" for a in anchors]
            if len(groups) != len(set(groups)):
                errors.append(
                    f"{where}: anchors are at most one same-copy heading or provision, one same-copy definition or membership, "
                    "and one other-copy definition or membership; for a longer chain widen the excerpt, or the claim waits"
                )
            for anchor in anchors:
                sid = anchor.get("source_id", source["id"])
                if "source_id" in anchor:
                    if anchor["kind"] not in {"definition", "membership"}:
                        errors.append(f"{where}: an other-copy anchor must be a definition or membership; keep a heading or provision in the excerpt's copy")
                    if sid == source["id"]:
                        errors.append(f"{where}: anchor source_id names its own source; leave source_id out")
                    if sid not in sources:
                        errors.append(f"{where}: anchor source_id {sid!r} is unknown; cite a source in the dataset")
                    elif not (sources[sid].get("snapshot") or {}).get("sha256"):
                        errors.append(f"{where}: anchor source {sid!r} needs snapshot.sha256; save its cited copy")
                language = span_language(anchor, source, sources)
                if sid in sources and not sources[sid].get("language"):
                    errors.append(f"{where}: anchor source {sid!r} needs a language")
                elif language and language.split("-")[0] != "en" and not anchor.get("gloss", "").strip():
                    errors.append(f"{where}: non-English anchor needs an English gloss (source {sid})")
            for pointer in excerpt["supports"]:
                try:
                    nodes = pointer_ancestors(d, pointer)
                except (ValueError, KeyError, IndexError) as exc:
                    errors.append(f"{where}: pointer {pointer!r} does not resolve ({exc})")
                    continue
                for anchor in anchors:
                    if "source_id" in anchor and not any(
                        isinstance(node, dict) and anchor["source_id"] in node.get("source_ids", []) for node in nodes
                    ):
                        errors.append(f"{where}: pointer {pointer!r} does not cite anchor source {anchor['source_id']!r}; add it to the claim's or an ancestor's source_ids")
                # Identifier citations are separate from evidence for status and other claims.
                tokens = pointer[1:].split("/")
                if (
                    len(tokens) == 3
                    and tokens[0] == "jurisdictions"
                    and tokens[2] == "related_bodies"
                ):
                    errors.append(
                        f"{where}: pointer {pointer!r} must identify an individual related body"
                    )
                    continue
                if len(tokens) >= 4 and tokens[0] == "jurisdictions" and tokens[2] == "related_bodies" and not nodes[4].get("source_ids"):
                    errors.append(f"{where}: pointer {pointer!r} related body needs its own source_ids")
                    continue
                field = tokens[2] if len(tokens) >= 3 and tokens[0] in {"jurisdictions", "institutes"} else ""
                citation_key = "identifier_source_ids" if field in {"iso3", "m49", "wikidata", "identifier_notes", "identifier_source_ids"} else "source_ids"
                cited = next((node for node in reversed(nodes) if isinstance(node, dict) and citation_key in node), None)
                if cited is None or source["id"] not in cited[citation_key]:
                    errors.append(f"{where}: pointer {pointer!r} nearest cited record does not cite this source")
    return errors


def check_funding_totals(d: dict, complete: bool = False) -> list[str]:
    """Validate comparison metadata and derived sums, not chart selection."""
    errors = []
    confidence = {"low": 0, "medium": 1, "high": 2}
    for institute in d["institutes"]:
        records = institute.get("funding", [])
        for index, total in enumerate(records):
            where = f"{institute['id']} funding[{index}]"
            annual = total["kind"] in {"annual", "multi_year"} and total.get("annual_amount") is not None
            if complete and annual and not total.get("coverage"):
                errors.append(f"{where}: annual comparison needs coverage")
            period = total.get("annual_period")
            if period and period["start"] > period["end"]:
                errors.append(f"{where}: invalid annual period")
            if annual and total.get("coverage") == "whole_institute" and not period:
                errors.append(f"{where}: whole-institute comparison needs annual_period")
            if "sum_of" not in total:
                continue
            try:
                indices = fact_pipeline.component_indices(records, index)
            except ValueError as exc:
                errors.append(f"{where}: {exc}")
                continue
            components = [records[n] for n in indices]
            if total.get("coverage") != "whole_institute" or any(c.get("coverage") != "component" for c in components):
                errors.append(f"{where}: sum needs whole-institute total and component records")
            if not period or any(c.get(key) != total.get(key) for c in components for key in ("currency", "annual_period", "commitment")):
                errors.append(f"{where}: sum components must share currency, period and commitment")
            if total["confidence"] != min((c["confidence"] for c in components), key=confidence.get):
                errors.append(f"{where}: total must retain the lowest component confidence")
            if set(total["source_ids"]) != {sid for c in components for sid in c["source_ids"]}:
                errors.append(f"{where}: total must cite the component source union")
    return errors


def check_figure_sources(d: dict) -> list[str]:
    """A low-confidence budget or staff figure names its source type; no other figure does; a calculated sum is our estimate."""
    errors = []
    for institute in d["institutes"]:
        for kind in ("funding", "staff"):
            for record in institute.get(kind, []):
                where = f"{institute['id']} {kind} {record.get('id', '?')}"
                if (record["confidence"] == "low") != ("figure_source" in record):
                    errors.append(f"{where}: figure_source is required for low confidence and only then")
                elif "sum_of" in record and record["confidence"] == "low" and record["figure_source"] != "our_estimate":
                    errors.append(f"{where}: a low-confidence sum of components is our_estimate")
    return errors


def check_amount_bases(d: dict) -> list[str]:
    """A summed amount (amount_basis sum_of_annual_profile) is exactly the sum of its stated yearly rows, unbounded."""
    errors = []
    for institute in d["institutes"]:
        for record in institute.get("funding", []):
            if record.get("amount_basis") != "sum_of_annual_profile":
                continue
            rows = record.get("annual_profile") or []
            if "sum_of" in record or "amount_qualifier" in record or not rows or Decimal(str(record.get("amount"))) != sum(Decimal(str(r["amount"])) for r in rows):
                errors.append(f"{institute['id']} funding {record.get('id', '?')}: amount_basis sum_of_annual_profile needs an unqualified amount equal to the sum of its annual_profile rows")
    return errors


def check_exchange_rates(d: dict) -> list[str]:
    """One cited period and basis, covering funding currencies, with positive primary conversion inputs."""
    errors = []
    entries = d["dataset"].get("exchange_rates", [])
    rates = {r["currency"]: r for r in entries}
    if len(rates) != len(entries):
        errors.append("exchange_rates: duplicate currency")
    currencies = {f["currency"] for i in d["institutes"] for f in i.get("funding", []) if f.get("currency")}
    missing = (currencies - {"EUR"} - NO_ECB_RATE) - rates.keys()
    if missing:
        errors.append(f"exchange_rates: missing currencies {sorted(missing)}")
    if NO_ECB_RATE & rates.keys():
        errors.append(f"exchange_rates: {sorted(NO_ECB_RATE & rates.keys())} listed as having no ECB rate but given a rate row")
    signatures = {(r["period"]["start"], r["period"]["end"], r["basis"], tuple(sorted(r["source_ids"]))) for r in entries}
    if len(signatures) > 1:
        errors.append("exchange_rates: all entries must use one period, basis and source set")
    sources = {s["id"]: s for s in d["sources"]}
    for r in entries:
        where = f"exchange_rates {r['currency']}"
        start, end = r["period"]["start"], r["period"]["end"]
        if not (len(start) == len(end) == 10 and valid_partial_date(start) and valid_partial_date(end) and start <= end <= d["dataset"]["as_of"]):
            errors.append(f"{where}: invalid or future period")
        if not r["basis"].strip():
            errors.append(f"{where}: basis must not be blank")
        if not all(sources.get(s, {}).get("type") == "primary" for s in r["source_ids"]):
            errors.append(f"{where}: rates need primary sources")
        if any(not Decimal(str(r[k])).is_finite() or r[k] <= 0 for k in ("units_per_eur",)):
            errors.append(f"{where}: rates must be finite and positive")
    # The ECB publishes a year's annual average only in the next January. Until the new averages are recorded the
    # comparison stays with the year before (published.comparison_date); comparison_year_warnings is the reminder.
    latest = int(d["dataset"]["as_of"][:4]) - 1
    year = next((y for y in (latest, latest - 1) if any(r["period"]["end"] == f"{y}-12-31" for r in entries)), latest)
    if any(r["period"] != {"start": f"{year}-01-01", "end": f"{year}-12-31"} for r in entries):
        errors.append(f"exchange_rates: period must be calendar {latest}, the latest complete year before as_of, or {latest - 1} until the ECB has published the averages for {latest}")
    for rule in d["dataset"].get("method", []):
        text = rule["text"]
        if "annual-average" in text and f"annual-average rates for {year}" not in text:
            errors.append(f"exchange_rates: dataset.method/{rule['id']} must say 'annual-average rates for {year}', the rate period")
    if "EUR" in rates:
        errors.append("exchange_rates: EUR is the base and has no row")
    return errors


def comparison_year_warnings(d: dict) -> list[str]:
    """The reminder to look for the ECB's new averages while the budget comparison is held in the year before the data date's."""
    as_of, day = d["dataset"]["as_of"], comparison_date(d)
    if day is None or day[:4] >= as_of[:4]:
        return []
    return [f"exchange_rates: the data date is {as_of}, but the budget comparison is still for {day[:4]}, with the ECB's average rates for {int(day[:4]) - 1}; "
            f"look for the averages for {int(as_of[:4]) - 1} and move the comparison on once they are out (rule annual-funding)"]


def check_budget_ratio_inputs(d: dict) -> list[str]:
    """A state's compared (charted) budget must yield both ratios: the population and GDP it divides by are recorded and usable (rule budget-ratios)."""
    rates = {row["currency"]: eur_per_unit(row["units_per_eur"]) for row in d["dataset"].get("exchange_rates", [])}
    jurisdictions = {j["id"]: j for j in d["jurisdictions"]}
    errors = []
    for institute in sorted(d["institutes"], key=lambda i: i["id"]):
        jurisdiction = jurisdictions.get(institute["jurisdiction_id"])
        if not jurisdiction or jurisdiction.get("kind") != "state":
            continue
        n = comparable_funding(institute.get("funding", []), comparison_date(d))
        if n is None:
            continue
        try:
            ratios = budget_ratios(institute["funding"][n], jurisdiction, rates)
        except ValueError:  # a budget currency without a rate: check_exchange_rates names it
            continue
        where = f"institute {institute['id']} compared funding {institute['funding'][n]['id']}"
        if ratios["eur_per_person"] is None:
            errors.append(f"{where}: no budget per person; jurisdiction {jurisdiction['id']} needs a positive population")
        if ratios["share_of_gdp"] is None:
            errors.append(f"{where}: no share of GDP; jurisdiction {jurisdiction['id']} needs a positive gdp in the budget currency, EUR or a currency in dataset.exchange_rates")
    return errors


# The glossary's AISI is the tracker's own term for every institute (dataset.glossary), not one body's name.
TRACKER_TERMS = {"AISI"}
NAMED_ACRONYM = re.compile(r"^(.*\S)\s+\(([^()]+)\)$")


def glossary_base(expansion: str) -> str:
    """A glossary expansion's name: up to its first ';', '(' or sentence end, as the page's glossify reads it."""
    return re.split(r"[;(]|\.(?=\s|$)", expansion)[0].strip()


def check_glossary_names(d: dict) -> list[str]:
    """A body named in a record by a glossary acronym carries the glossary's English name, so the two cannot drift.

    The acronym is the record's acronym field or a trailing "(ACR)" on its English or original name; a reports_to
    entry's bodies are joined with '; '. Rule none-identified: the English name is the body's own, where it publishes
    one, else our faithful translation, and the glossary and the record give the same one."""
    glossary = d["dataset"].get("glossary", {})
    bodies = []
    for j in d["jurisdictions"]:
        for body in j.get("related_bodies", []):
            bodies.append((j["id"], f"jurisdiction {j['id']} related body {body.get('id')}", body.get("name_en") or body["name"], body["name"], None))
    for i in d["institutes"]:
        jid = i["jurisdiction_id"]
        bodies.append((jid, f"institute {i['id']} name", i["name"], None, i.get("acronym")))
        for entry in (i.get("national_partners") or {}).get("entries", []):
            bodies.append((jid, f"institute {i['id']} partner {entry['id']}", entry.get("name_en") or entry["name"], entry["name"], entry.get("acronym")))
        reports = i.get("reports_to") or {}
        if reports.get("name"):
            english, original = (reports.get("name_en") or reports["name"]).split("; "), reports["name"].split("; ")
            for n, part in enumerate(english):
                bodies.append((jid, f"institute {i['id']} reports_to", part, original[n] if len(original) == len(english) else None, None))
    errors = []
    for jid, where, english, original, acronym in bodies:
        name, match = english, NAMED_ACRONYM.match(english)
        if match and match.group(2) in glossary:
            name, acronym = match.group(1), acronym or match.group(2)
        elif not acronym and original and (match := NAMED_ACRONYM.match(original)) and match.group(2) in glossary:
            acronym = match.group(2)
        if not acronym or acronym not in glossary or acronym in TRACKER_TERMS:
            continue
        expansion = glossary[acronym]
        if isinstance(expansion, dict):
            if jid not in expansion:
                continue
            expansion = expansion[jid]
        if glossary_base(expansion).casefold() != name.casefold():
            errors.append(f"{where}: {acronym} is named {name!r}, the glossary {glossary_base(expansion)!r}; give both the body's own English name (rule none-identified)")
    return errors


def check_consistency(d: dict, require_roster: bool = False, complete: bool = False, *, strict: bool | None = None, materialised: bool = False, authored: dict | None = None, as_of: str | None = None) -> list[str]:
    """Checks JSON Schema cannot express: unique ids, references, links in both directions, scope."""
    metadata_input = authored if authored is not None else d
    try:
        if as_of is None:
            as_of = effective_date(metadata_input, rereads.load(DATA.with_name("rereads.json")))
        d = dated_data(d, as_of)
    except (ValueError, KeyError, TypeError) as exc:
        return [str(exc)]
    errors = check_exchange_rates(d)
    if strict is None:
        strict = fact_pipeline.AUTHORING_STRICT
    authored = d if authored is None else dated_data(authored, as_of)
    legacy = not strict and all("status" in j for j in authored["jurisdictions"])
    try:
        if not materialised:
            d = materialise_references(d) if legacy else prepared_facts(d, strict=strict)
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
        return errors + [f"authored facts or references: {exc}"]
    src_ids = [s["id"] for s in d["sources"]]
    jur = {j["id"]: j for j in d["jurisdictions"]}
    inst = {i["id"]: i for i in d["institutes"]}
    for name, ids in (("source", src_ids), ("jurisdiction", [j["id"] for j in d["jurisdictions"]]), ("institute", [i["id"] for i in d["institutes"]])):
        dupes = sorted({x for x in ids if ids.count(x) > 1})
        if dupes:
            errors.append(f"duplicate {name} ids: {dupes}")
    known = set(src_ids)
    src_type = {s["id"]: s["type"] for s in d["sources"]}
    used = set()

    def refs(where: str, ids: list[str]) -> None:
        for sid in ids:
            used.add(sid)
            if sid not in known:
                errors.append(f"{where}: unknown source id '{sid}'")

    for p, v in walk_dates(d):
        if not valid_partial_date(v):
            errors.append(f"{p}: '{v}' is not a real date")

    jids = {j["id"] for j in d["jurisdictions"]}
    for term, ex in d["dataset"].get("glossary", {}).items():
        if isinstance(ex, dict) and set(ex) - jids:
            errors.append(f"glossary '{term}': unknown jurisdiction ids {sorted(set(ex) - jids)}")
    errors += check_glossary_names(d)
    for n, ov in enumerate(d["dataset"].get("other_overviews", [])):
        refs(f"dataset.other_overviews[{n}]", ov["source_ids"])
    for n, rate in enumerate(d["dataset"].get("exchange_rates", [])):
        refs(f"dataset.exchange_rates[{n}]", rate["source_ids"])
    milestones = d["dataset"].get("network_milestones", [])
    if len({m["id"] for m in milestones}) != len(milestones):
        errors.append("duplicate network milestone ids")
    for milestone in milestones:
        refs(f"network milestone {milestone['id']}", milestone["source_ids"])
        if milestone["body"] not in d["dataset"]["vocabularies"]["membership_body"]:
            errors.append(f"network milestone {milestone['id']}: unknown membership body")
    wikidata = [
        record["wikidata"]
        for collection in ("jurisdictions", "institutes")
        for record in d[collection]
        if record.get("wikidata") is not None
    ]
    if len(wikidata) != len(set(wikidata)):
        errors.append("duplicate wikidata identifiers across jurisdictions and institutes")
    for collection in ("jurisdictions", "institutes"):
        for key in ("iso3", "m49"):
            values = [r[key] for r in d[collection] if r.get(key) is not None]
            if len(values) != len(set(values)):
                errors.append(f"{collection}: duplicate {key} identifiers")
        for record in d[collection]:
            refs(f"{collection} {record['id']} identifiers", record.get("identifier_source_ids", []))
            for claim in record.get("claims", []):
                refs(f"{collection} {record['id']} claim {claim.get('id')}", claim["source_ids"])
            check = record["check"]
            refs(f"{collection} {record['id']} independent sources", check.get("independent_source_ids", []))
            refs(f"{collection} {record['id']} governance sources", check.get("governance_source_ids", []))
            refs(f"{collection} {record['id']} status note sources", record.get("status_note_source_ids", []))
            for query in check.get("searches", []):
                refs(f"{collection} {record['id']} search", query.get("source_ids", []))
            if check.get("explicit_absence"):
                refs(f"{collection} {record['id']} explicit absence", [check["explicit_absence"]["source_id"]])
            if any(record.get(k) is not None for k in ("iso3", "m49", "wikidata")) and not record.get("identifier_source_ids"):
                errors.append(f"{collection} {record['id']}: non-null identifiers need identifier_source_ids")
    if not (legacy and not materialised):  # legacy input: checked on the prepared facts below
        errors += check_budget_ratio_inputs(d)
    for j in d["jurisdictions"]:
        refs(f"jurisdiction {j['id']}", j["source_ids"])
        if "closest_body" in j:
            refs(f"jurisdiction {j['id']} closest_body", j["closest_body"]["source_ids"])
        for n, body in enumerate(j.get("related_bodies", [])):
            refs(f"jurisdiction {j['id']} related_bodies[{n}]", body.get("source_ids", []))
        if "population" in j:
            refs(f"jurisdiction {j['id']} population", j["population"]["source_ids"])
        if "gdp" in j:
            refs(f"jurisdiction {j['id']} gdp", j["gdp"]["source_ids"])
        if "region" in j:
            refs(f"jurisdiction {j['id']} region", j["region"]["source_ids"])
        for n, ms in enumerate(j.get("memberships", [])):
            refs(f"jurisdiction {j['id']} memberships[{n}]", ms["source_ids"])
            if ms["body"] not in d["dataset"]["vocabularies"]["membership_body"]:
                errors.append(f"jurisdiction {j['id']}: membership body '{ms['body']}' is not in dataset.vocabularies.membership_body")
        iid = j.get("institute_id")
        if iid:
            i = inst.get(iid)
            if not i:
                errors.append(f"jurisdiction {j['id']}: unknown institute '{iid}'")
            elif i["jurisdiction_id"] != j["id"]:
                errors.append(f"jurisdiction {j['id']}: institute '{iid}' belongs to {i['jurisdiction_id']}")
        if j["status"] != "none_identified":
            if j["check"]["method"] != "individual":
                errors.append(f"jurisdiction {j['id']}: a positive status needs an individual check")
            if not any(src_type.get(s) == "primary" for s in j["source_ids"]):
                errors.append(f"jurisdiction {j['id']}: a positive status needs at least one primary source")
        if j["status"] in ("established", "planned", "proposed") and not iid:
            errors.append(f"jurisdiction {j['id']}: status '{j['status']}' needs an institute record")
    for i in d["institutes"]:
        refs(f"institute {i['id']}", i["source_ids"])
        j = jur.get(i["jurisdiction_id"])
        if not j:
            errors.append(f"institute {i['id']}: unknown jurisdiction '{i['jurisdiction_id']}'")
        elif j.get("institute_id") != i["id"]:
            errors.append(f"institute {i['id']}: jurisdiction {j['id']} does not link back to it")
        for k in ("funding", "staff", "people", "names", "outputs"):
            for n, item in enumerate(i.get(k, [])):
                refs(f"institute {i['id']} {k}[{n}]", item.get("source_ids", []))
        for n, funding in enumerate(i.get("funding", [])):
            for allocation in funding.get("annual_profile", []):
                refs(f"institute {i['id']} annual profile", allocation["source_ids"])
            if funding.get("annual_amount") is not None and (not funding.get("currency") or not funding.get("annual_basis", "").strip()):
                errors.append(f"institute {i['id']} funding[{n}]: annual_amount needs currency and a non-empty annual_basis")
        for n, name in enumerate(i.get("names", [])):
            for previous in i["names"][:n]:
                precision = min(len(name["from"]), len(previous["from"]))
                if name["from"][:precision] < previous["from"][:precision]:
                    errors.append(f"institute {i['id']}: names not in date order at index {n}")
                    break
    europe = {j["id"] for j in d["jurisdictions"] if j["europe_scope"]}
    if europe != EUROPE:
        errors.append(f"europe_scope set differs from the 32 states: missing {sorted(EUROPE - europe)}, extra {sorted(europe - EUROPE)}")
    for jid in europe & set(jur):
        j = jur[jid]
        if j["kind"] != "state" or "population" not in j or "eu_member" not in j:
            errors.append(f"jurisdiction {jid}: europe_scope states need kind 'state', a population and eu_member")
    if require_roster:
        rows = {r["id"]: r for r in csv.DictReader(ROSTER.open(encoding="utf-8"))}
        roster = set(rows)
        have = {j["id"] for j in d["jurisdictions"] if j["kind"] != "supranational"}
        for jid in roster & have:
            reg, r = jur[jid].get("region", {}), rows[jid]
            if (reg.get("id"), reg.get("subregion_id")) != (r["m49_region_id"], r["m49_subregion_id"]):
                errors.append(f"jurisdiction {jid}: region differs from the roster (M49 {r['m49_region_id']}/{r['m49_subregion_id']})")
        if roster - have:
            errors.append(f"roster jurisdictions missing: {sorted(roster - have)}")
        if have - roster:
            errors.append(f"jurisdictions not in the roster: {sorted(have - roster)}")
    events = set(d["dataset"]["vocabularies"].get("timeline_event", {}))
    for j in d["jurisdictions"]:
        tl = j.get("timeline", [])
        ids = [e["id"] for e in tl]
        if len(ids) != len(set(ids)):
            errors.append(f"jurisdiction {j['id']}: duplicate timeline event ids")
        for n, e in enumerate(tl):
            refs(f"jurisdiction {j['id']} timeline[{n}]", e["source_ids"])
            if e["event"] not in events:
                errors.append(f"jurisdiction {j['id']}: timeline event '{e['event']}' is not in dataset.vocabularies.timeline_event")
            if e["event"] == "withdrawn":
                target = next((x for x in tl[:n] if x["id"] == e.get("withdraws")), None)
                if target is None or target["event"] == "withdrawn":
                    errors.append(f"jurisdiction {j['id']}: withdrawn event {e['id']} must name an earlier event that is not itself a withdrawal")
            for prev in tl[:n]:
                k = min(len(e["date"]), len(prev["date"]))
                if e["date"][:k] < prev["date"][:k]:
                    errors.append(f"jurisdiction {j['id']}: timeline not in date order at {e['id']} (before {prev['id']})")
                    break
        for cell in j.get("function_coverage", {}).get("cells", []):
            refs(f"jurisdiction {j['id']} function_coverage.cells[{cell['code']}]", cell["source_ids"])
        if "next_step" in j:
            refs(f"jurisdiction {j['id']} next_step", j["next_step"]["source_ids"])
        for n, line in enumerate(j.get("national_framework", [])):
            refs(f"jurisdiction {j['id']} national_framework[{n}]", line["source_ids"])
    for i in d["institutes"]:
        for k in ("legal_basis", "placement"):
            if i.get(k):
                refs(f"institute {i['id']} {k}", i[k]["source_ids"])
        for n, a in enumerate(i.get("agreements", [])):
            refs(f"institute {i['id']} agreements[{n}]", a["source_ids"])
        for k in ("head", "reports_to", "national_partners"):
            if i.get(k):
                refs(f"institute {i['id']} {k}", i[k].get("source_ids", []))
        for n, e in enumerate(i.get("national_partners", {}).get("entries", [])):
            refs(f"institute {i['id']} national_partners.entries[{n}]", e["source_ids"])
        for k in ("board", "publication_rule", "ai_act_role", "eu_position"):
            if k in i:
                refs(f"institute {i['id']} {k}", i[k]["source_ids"])
        for n, line in enumerate(i.get("ai_office_links", [])):
            refs(f"institute {i['id']} ai_office_links[{n}]", line["source_ids"])
        for n, line in enumerate(i.get("function_notes", [])):
            refs(f"institute {i['id']} function_notes[{n}]", line["source_ids"])
        for key, span in (i.get("intervals") or {}).items():
            if span is not None and span["days_min"] > span["days_max"]:
                errors.append(f"institute {i['id']}: intervals.{key} days_min exceeds days_max")
        testing, access = i.get("testing_capacity", {}), i.get("model_access", {})
        refs(f"institute {i['id']} testing_capacity", testing.get("source_ids", []))
        for mode in testing.get("modes", []):
            refs(f"institute {i['id']} testing_capacity.modes {mode['code']}", mode["source_ids"])
        for key in ("access_events", "developer_agreements"):
            for item in access.get(key, []):
                refs(f"institute {i['id']} model_access.{key} {item['id']}", item["source_ids"])
        if access.get("legal_power"):
            refs(f"institute {i['id']} model_access.legal_power", access["legal_power"]["source_ids"])
        refs(f"institute {i['id']} model_access", access.get("source_ids", []))
        refs(f"institute {i['id']} staffing_model", i.get("staffing_model", {}).get("source_ids", []))
    if complete:
        for j in d["jurisdictions"]:
            if "status_confidence" not in j:
                errors.append(f"jurisdiction {j['id']}: status_confidence missing")
            if j["status"] != "none_identified":
                if not j.get("timeline"):
                    errors.append(f"jurisdiction {j['id']}: timeline missing")
                inst = next((i for i in d["institutes"] if i["id"] == j.get("institute_id")), None)
                required_fields: tuple[str, ...] = ("mandate_short", "placement")
                if inst and inst["status"] == "established":
                    required_fields += ("legal_basis",)
                for k in required_fields:
                    if inst and not inst.get(k):
                        errors.append(f"institute {inst['id']}: {k} missing")
    seen_urls: dict[str, str] = {}
    for src in d["sources"]:
        u = src["url"].rstrip("/")
        if u in seen_urls:
            errors.append(f"sources {seen_urls[u]} and {src['id']} share the URL {src['url']}; cite one record")
        seen_urls.setdefault(u, src["id"])
    unused = sorted(known - used)
    if unused:
        errors.append(f"sources never cited: {unused}")
    errors.extend(check_metadata(metadata_input))
    errors.extend(check_instrument_status_dates(d))
    if not parse_version(d["dataset"]["version"]).development and d["changelog"] and d["changelog"][-1]["version"] != d["dataset"]["version"]:
        errors.append(f"latest changelog version {d['changelog'][-1]['version']} differs from dataset.version {d['dataset']['version']}")
    errors.extend(check_funding_totals(d, complete or require_roster))
    errors.extend(check_figure_sources(d))
    errors.extend(check_amount_bases(d))
    errors.extend(check_excerpts(materialise_references(authored) if legacy else d))
    origins = {"EU"} | {j["id"] for j in d["jurisdictions"]} | set(d["dataset"]["vocabularies"].get("source_origin", {}))
    for source in d["sources"]:
        if source.get("origin") is not None and source["origin"] not in origins:
            errors.append(f"{source['id']}: unknown source origin {source['origin']}")
    errors.extend(check_method_rules(d, authored=authored))
    errors.extend(check_shared_claims(materialise_references(authored) if legacy else d))
    errors.extend(check_news_lines(d))
    errors.extend(check_news_required(d))
    errors.extend(check_output_titles(d))
    errors.extend(status_word_errors(d))
    if legacy and not materialised:
        # Transitional snapshots are validated before removing stored copies.
        # This adapter disappears from production when fact_pipeline.AUTHORING_STRICT is true.
        try:
            prepared = prepared_facts(authored, strict=False)
            errors += check_budget_ratio_inputs(prepared)
            for institute in prepared["institutes"]:
                for activity in institute.get("operating", []):
                    refs(f"{institute['id']} generated operating", activity["source_ids"])
            for jurisdiction in prepared["jurisdictions"]:
                for event in jurisdiction.get("timeline", []):
                    if event["event"] == "first_output":
                        refs(f"{jurisdiction['id']} generated first_output", event["source_ids"])
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
            errors.append(f"legacy fact migration: {exc}")
    return errors


def join(xs) -> str:
    return "; ".join(xs)


def val(x):
    return "" if x is None else x


def interval_bound(institute: dict, key: str, end: str):
    span = (institute.get("intervals") or {}).get(key)
    return "" if span is None else span[f"days_{end}"]


def flag_columns(i: dict) -> dict:
    """institutes.csv columns for testing_capacity, model_access and staffing_model; access events, agreements and the legal power stay in aisi.json."""
    testing, access, staffing = i.get("testing_capacity", {}), i.get("model_access", {}), i.get("staffing_model", {})
    modes = testing.get("modes", [])
    power = access.get("legal_power", {})
    parts = [*access.get("access_events", []), *([power] if power else []), *access.get("developer_agreements", [])]

    def searches(flag):
        return join([f"{s['date']} ({s['language']}): {s['query']}" for s in flag.get("searches", [])])

    return {
        "testing_capacity": join([m["code"] for m in modes]) if modes else testing.get("state", ""),
        "testing_capacity_source_ids": join(list(dict.fromkeys([*testing.get("source_ids", []), *(sid for m in modes for sid in m["source_ids"])]))),
        "testing_capacity_notes": testing.get("notes", ""),
        "testing_capacity_searches": searches(testing),
        "model_access": access.get("value", ""),
        "model_access_latest_event": access.get("latest_event", ""),
        "model_access_events": join([f"{e['date']} {e['developer']} {e['model']} ({e['kind']})" for e in access.get("access_events", [])]),
        "model_access_legal_power": f"{power['act']}, {power['provision']}" if power else "",
        "model_access_agreement_ids": join([a["agreement_id"] for a in access.get("developer_agreements", [])]),
        "model_access_source_ids": join(list(dict.fromkeys([*(sid for part in parts for sid in part["source_ids"]), *access.get("source_ids", [])]))),
        "model_access_notes": access.get("notes", ""),
        "model_access_searches": searches(access),
        "staffing_model": staffing.get("code", ""),
        "staffing_model_source_ids": join(staffing.get("source_ids", [])),
        "staffing_model_notes": staffing.get("notes", ""),
        "staffing_model_searches": searches(staffing),
    }


def event_rows(d: dict) -> list[dict]:
    """Merge the selected dated event categories with version-specific provenance."""
    jurisdictions = {j["id"]: j for j in d["jurisdictions"]}
    institutes = {i["id"]: i for i in d["institutes"]}
    urls = {s["id"]: s["url"] for s in d["sources"]}
    selected = news_selection(d)
    rows = []

    def add(record, date, kind, description, origin, pointer, jid="", iid=""):
        if not date:
            return
        identity = f"{jid}:{record['id']}" if origin == "timeline" else (
            f"{jid}:{record['body']}" if origin == "memberships" else (
                f"{iid}:{record['id']}" if iid and record.get("id") else record.get("id", "")
            )
        )
        if not identity or identity.startswith("/"):
            raise ValueError(f"events {origin}: record needs a stable origin_id")
        rows.append({
            "id": f"{origin}:{identity}", "jurisdiction_id": jid, "jurisdiction": jurisdictions.get(jid, {}).get("name", ""),
            "institute_id": iid, "institute": institutes.get(iid, {}).get("name", ""),
            "type": kind, "news_kind": news_kind(origin, record) if f"{origin}:{identity}" in selected else "", "date": date, "description": description, "short": record.get("short", "") if origin in ("timeline", "network_milestones") else "",
            "news": record.get("news", ""),
            "origin_kind": origin, "origin_id": identity, "source_pointer": pointer,
            "withdraws": f"{jid}:{record['withdraws']}" if origin == "timeline" and record.get("withdraws") else "",
            "scheduled": date > d["dataset"]["as_of"][:len(date)],
            "source_ids": join(record["source_ids"]), "source_urls": join(urls[sid] for sid in record["source_ids"]),
        })

    for n, j in enumerate(d["jurisdictions"]):
        for k, event in enumerate(j.get("timeline", [])):
            add(event, event["date"], event["event"], event["description"], "timeline", f"/jurisdictions/{n}/timeline/{k}", j["id"], j.get("institute_id") or "")
        for k, membership in enumerate(j.get("memberships", [])):
            add(membership, membership.get("since"), "membership", f"Membership of {membership['body']}", "memberships", f"/jurisdictions/{n}/memberships/{k}", j["id"])
    for n, i in enumerate(d["institutes"]):
        # Names are not rows: the timeline event each name links to carries the name change once.
        for collection in ("people", "agreements", "funding"):
            for k, record in enumerate(i.get(collection, [])):
                if collection == "people":
                    date, kind, description = record.get("since"), "appointment", f"{record['name']}: {record['role']}"
                elif collection == "agreements":
                    date, kind = record.get("date"), "agreement"
                    description = f"{record['state'].capitalize()}{' by this date' if record.get('date_basis') else ''}: {record['counterparty']}" + (f". {record['scope']}" if record.get("scope") else "")
                else:
                    date, kind, description = record.get("decision_date"), "funding_decision", record["description"]
                add(record, date, kind, description, collection, f"/institutes/{n}/{collection}/{k}", i["jurisdiction_id"], i["id"])
    for n, milestone in enumerate(d["dataset"].get("network_milestones", [])):
        add(milestone, milestone["date"], f"network_{milestone['type']}", milestone["description"], "network_milestones", f"/dataset/network_milestones/{n}")
    return sorted(rows, key=lambda row: (row["date"], row["origin_kind"], row["id"]))


def news_rows(d: dict, events: list[dict]) -> list[dict]:
    """One row per published Developments item, in the collector's group and item order."""
    by_id = {event["id"]: event for event in events}
    urls = {source["id"]: source["url"] for source in d["sources"]}
    return [{
        "date": group["date"], "jurisdiction": group["name"],
        "institute": by_id[identity]["institute"], "news_kind": by_id[identity]["news_kind"],
        "headline": text, "source_urls": join(urls[sid] for sid in source_ids), "id": identity,
    } for group in d["dataset"].get("display", {}).get("developments", [])
        for identity, text, source_ids in zip(group["items"], group["texts"], group["line_source_ids"], strict=True)]


def ratio_columns(f: dict, j: dict) -> dict:
    """funding.csv budget ratios with the year and sources of the denominator behind each; empty off the compared record."""
    used = f.get("ratio_denominators", {})
    population = j.get("population", {}) if f.get("eur_per_person_est") is not None else {}
    gdp = j.get("gdp", {}) if f.get("share_of_gdp_est") is not None else {}
    return {
        "eur_per_person_est": val(f.get("eur_per_person_est")),
        "population_year": val(used.get("population", {}).get("year") if population else None),
        "population_source_ids": join(population.get("source_ids", [])),
        "share_of_gdp_est": val(f.get("share_of_gdp_est")),
        "gdp_year": val(used.get("gdp", {}).get("year") if gdp else None),
        "gdp_source_ids": join(gdp.get("source_ids", [])),
    }


def tables(d: dict) -> dict[str, list[dict]]:
    """Flatten an already published document; never derive facts in a consumer."""
    url = {s["id"]: s["url"] for s in d["sources"]}

    accessed = {s["id"]: s["accessed"] for s in d["sources"]}
    rate_units = {r["currency"]: r["units_per_eur"] for r in d["dataset"].get("exchange_rates", [])} | {"EUR": 1}

    def links(ids):
        return join(url[i] for i in ids)

    jurisdictions = {j["id"]: j for j in d["jurisdictions"]}

    jur = [{
        "id": j["id"], "name": j["name"], "kind": j["kind"], "europe_scope": j["europe_scope"],
        "iso3": val(j.get("iso3")), "m49": val(j.get("m49")), "wikidata": val(j.get("wikidata")),
        "identifier_source_ids": join(j.get("identifier_source_ids", [])), "identifier_notes": j.get("identifier_notes", ""),
        "eu_member": val(j.get("eu_member")), "region_id": j.get("region", {}).get("id", ""), "region": j.get("region", {}).get("name", ""),
        "subregion_id": j.get("region", {}).get("subregion_id", ""), "subregion": j.get("region", {}).get("subregion", ""),
        "memberships": join(ms["body"] for ms in j.get("memberships", [])),
        "memberships_source_ids": join(sorted({x for ms in j.get("memberships", []) for x in ms["source_ids"]})),
        "population": val(j.get("population", {}).get("value")),
        "population_year": val(j.get("population", {}).get("year")),
        "population_source_ids": join(j.get("population", {}).get("source_ids", [])),
        "gdp": val(j.get("gdp", {}).get("value")), "gdp_currency": j.get("gdp", {}).get("currency", ""),
        "gdp_year": val(j.get("gdp", {}).get("year")), "gdp_source_ids": join(j.get("gdp", {}).get("source_ids", [])),
        # The page address is navigation metadata for JSON readers, not a CSV fact column.
        "status": j["status"], "status_since": j.get("status_since", ""), "status_confidence": j.get("status_confidence", ""), "institute_id": j.get("institute_id") or "",
        "summary": j["summary"],
        "related_bodies": join(with_aside(b["name"], b["role"]) if b.get("role", "").strip() else b["name"] for b in j.get("related_bodies", [])),  # no empty or doubled brackets
        "next_check": j.get("next_check", {}).get("date", ""), "next_check_reason": j.get("next_check", {}).get("reason", ""),
        "last_checked": j["check"]["last_checked"], "last_checked_basis": j["check"].get("last_checked_basis", ""), "check_method": j["check"]["method"],
        "source_ids": join(j["source_ids"]), "source_urls": links(j["source_ids"]), "notes": j.get("notes", ""),
    } for j in d["jurisdictions"]]
    inst = [{
        "id": i["id"], "name": i["name"], "name_local": i.get("name_local", ""), "acronym": i.get("acronym", ""), "short_name": i["short_name"],
        "wikidata": val(i.get("wikidata")), "identifier_source_ids": join(i.get("identifier_source_ids", [])), "identifier_notes": i.get("identifier_notes", ""),
        "jurisdiction_id": i["jurisdiction_id"], "status": i["status"], "announced": i.get("announced") or "",
        "established": i.get("established", ""),
        **{f"{key}_days_{end}": interval_bound(i, key, end) for key in INTERVAL_KEYS for end in ("min", "max")},
        "host": i["host"], "legal_form": i["legal_form"],
        "mandate": i["mandate"], "mandate_short": i.get("mandate_short", ""), "website": i.get("website") or "",
        "legal_basis": i.get("legal_basis", {}).get("type", ""), "legal_basis_state": i.get("legal_basis", {}).get("state", ""),
        "legal_basis_source_ids": join(i.get("legal_basis", {}).get("source_ids", [])),
        "host_type": i.get("placement", {}).get("host_type", ""), "host_type_source_ids": join(i.get("placement", {}).get("source_ids", [])),
        "head_state": i.get("head", {}).get("state", ""), "head_person_id": i.get("head", {}).get("person_id", ""), "head_source_ids": join(i.get("head", {}).get("source_ids", [])),
        "reports_to_state": i.get("reports_to", {}).get("state", ""), "reports_to": i.get("reports_to", {}).get("name", ""), "reports_to_en": i.get("reports_to", {}).get("name_en", ""),
        "reports_to_source_ids": join(i.get("reports_to", {}).get("source_ids", [])),
        "national_partners_state": i.get("national_partners", {}).get("state", ""),
        "head_notes": i.get("head", {}).get("notes", ""), "reports_to_notes": i.get("reports_to", {}).get("notes", ""), "national_partners_notes": i.get("national_partners", {}).get("notes", ""),
        "name_history": join(f"{n['name']} (from {n['from']}; {', '.join(n['source_ids'])})" for n in i.get("names", [])),
        **flag_columns(i),
        "staffing_profile": i.get("staffing_profile", ""), "last_checked": i["check"]["last_checked"], "last_checked_basis": i["check"].get("last_checked_basis", ""), "check_method": i["check"]["method"],
        "source_ids": join(i["source_ids"]), "source_urls": links(i["source_ids"]), "notes": i.get("notes", ""),
    } for i in d["institutes"]]
    fund = [{
        "id": f.get("id", ""), "institute_id": i["id"], "kind": f["kind"], "commitment": f["commitment"], "amount": val(f.get("amount")),
        "amount_qualifier": f.get("amount_qualifier", ""),
        "currency": f.get("currency") or "", "years": val(f.get("years")), "period": f.get("period", ""),
        "coverage": f.get("coverage", ""), "derived_total": "sum_of" in f, "sum_of": join(f.get("sum_of", [])),
        "annual_period_start": f.get("annual_period", {}).get("start", ""), "annual_period_end": f.get("annual_period", {}).get("end", ""),
        "decision_date": f.get("decision_date", ""), "annual_amount": val(f.get("annual_amount")), "annual_basis": f.get("annual_basis", ""), "annual_basis_code": f.get("annual_basis_code", ""),
        "eur_per_year_est": val(f.get("eur_per_year_est")), "units_per_eur": val(rate_units.get(f.get("currency")) if f.get("eur_per_year_est") is not None else None),
        **ratio_columns(f, jurisdictions[i["jurisdiction_id"]]),
        "funding_source": f.get("funding_source", ""), "description": f["description"], "confidence": f["confidence"], "figure_source": f.get("figure_source", ""),
        "source_ids": join(f["source_ids"]), "source_urls": links(f["source_ids"]), "notes": f.get("notes", ""),
        "amount_basis": f.get("amount_basis", ""),  # new columns go last: they move no other (tests/fixtures/csv_columns.json)
        "appropriation_term": f.get("appropriation", {}).get("term", ""), "appropriation_fiscal_year": f.get("appropriation", {}).get("fiscal_year", ""),
        "announced_in": f.get("announced_in", ""),
    } for i in d["institutes"] for f in i.get("funding", [])]
    staff = [{
        "id": s.get("id", ""), "institute_id": i["id"], "as_of": s["as_of"], "total": val(s.get("total")), "total_qualifier": s.get("total_qualifier", ""),
        "technical": val(s.get("technical")), "technical_qualifier": s.get("technical_qualifier", ""), "target": val(s.get("target")),
        "description": s.get("description", ""), "confidence": s["confidence"], "figure_source": s.get("figure_source", ""),
        "source_ids": join(s["source_ids"]), "source_urls": links(s["source_ids"]),
    } for i in d["institutes"] for s in i.get("staff", [])]
    people = [{
        "id": p.get("id", ""), "institute_id": i["id"], "name": p["name"], "role": p["role"], "since": p.get("since", ""),
        "until": p.get("until", ""),
        "background": p.get("background", ""), "confidence": p.get("confidence", ""),
        "source_ids": join(p["source_ids"]), "source_urls": links(p["source_ids"]),
    } for i in d["institutes"] for p in i.get("people", [])]
    evidence = [{
        "id": e["kind"], "institute_id": i["id"], "kind": e["kind"], "date": e["date"], "lineage": e["lineage"],
        "source_ids": join(e["source_ids"]), "source_urls": links(e["source_ids"]),
    } for i in d["institutes"] for e in i.get("operating", [])]
    timeline = [{
        "id": e["id"], "jurisdiction_id": j["id"], "event_id": e["id"], "date": e["date"], "event": e["event"], "instrument": e["instrument"],
        "description": e["description"], "short": e.get("short", ""), "withdraws": e.get("withdraws", ""), "source_ids": join(e["source_ids"]), "source_urls": links(e["source_ids"]),
    } for j in d["jurisdictions"] for e in j.get("timeline", [])]
    agreements = [{
        "id": a.get("id", ""), "institute_id": i["id"], "counterparty": a["counterparty"], "counterparty_type": a["counterparty_type"], "state": a["state"], "participation": a.get("participation", ""), "date": a.get("date", ""), "scope": a.get("scope", ""),
        "source_ids": join(a["source_ids"]), "source_urls": links(a["source_ids"]),
    } for i in d["institutes"] for a in i.get("agreements", [])]
    partners = [{
        "id": e["id"], "institute_id": i["id"], "name": e["name"], "name_en": e.get("name_en", ""), "acronym": e.get("acronym", ""),
        "what": e["what"], "relation": e["relation"], "cyber_agency": val(e.get("cyber_agency")), "how": e["how"], "role": e.get("role", ""),
        "how_generic": val(e.get("how_generic")), "group_id": group.get("id", ""), "group_how": group.get("how", ""),
        "source_ids": join(e["source_ids"]), "source_urls": links(e["source_ids"]),
    } for i in d["institutes"] for e in i.get("national_partners", {}).get("entries", [])
        for group in [next((g for g in i["national_partners"].get("groups", []) if e["id"] in g["entry_ids"]), {})]]
    functions = [{
        "id": row["code"], "institute_id": i["id"], "code": row["code"], "value": row["value"], "claim_ids": join(row["claim_ids"]),
        "since": row.get("since"), "newest": row.get("newest"), "assigned": row.get("assigned"), "lead": row.get("lead"), "proposed": val(row.get("proposed")),
    } for i in d["institutes"] for row in i.get("functions", [])]
    claim_owners = [(j["id"], "", j) for j in d["jurisdictions"]] + [(i["jurisdiction_id"], i["id"], i) for i in d["institutes"]]
    claims = [{
        "id": c["id"], "jurisdiction_id": jid, "institute_id": iid, "kind": c["kind"], "code": c.get("code", ""), "basis": c.get("basis", ""),
        "body_id": c.get("body_id", ""), "lead": val(c.get("lead")), "text": c["text"], "act": c.get("act", ""), "date": c.get("date", ""),
        "source_ids": join(c["source_ids"]), "source_urls": links(c["source_ids"]),
        "reread_state": c.get("reread", {}).get("state", ""), "last_found": c.get("reread", {}).get("last_found", ""), "proposed": val(c.get("proposed")),
    } for jid, iid, record in claim_owners for c in record.get("claims", [])]
    src = [{
        "id": s["id"], "url": s["url"], "title": s["title"], "title_en": s.get("title_en", ""), "publisher": s["publisher"], "type": s["type"],
        "origin": s.get("origin") or "", "published": s.get("published", ""), "accessed": s["accessed"], "language": s.get("language", ""),
        "archive_url": s.get("archive_url") or "", "access_note": s.get("access_note", ""),
        "snapshot_retrieved": s.get("snapshot", {}).get("retrieved", ""), "snapshot_sha256": s.get("snapshot", {}).get("sha256", ""),
        "snapshot_text_sha256": s.get("snapshot", {}).get("text_sha256", ""), "snapshot_text_scheme": s.get("snapshot", {}).get("text_scheme", ""),
        "legal_text": val(s.get("legal_text")), "instrument_status_checked": s.get("instrument_status_checked", ""),
    } for s in d["sources"]]
    outputs = [{
        "id": output["lineage"], "institute_id": i["id"], "date": output["date"], "date_basis": output.get("date_basis", ""), "credited_from": output.get("credited_from", ""),
        "credit_institute_id": output.get("credit", {}).get("institute_id", ""), "credit_date": output.get("credit", {}).get("date", ""), "type": output["type"], "title": output["title"],
        "lineage": output["lineage"], "attribution": output["attribution"], "qualifies_as": output["qualifies_as"], "qualification_note": output["qualification_note"],
        "source_ids": join(output["source_ids"]), "source_urls": links(output["source_ids"]), "topics": join(output["topics"]),
    } for i in d["institutes"] for output in i.get("outputs", [])]
    milestones = [{
        "id": m["id"], "body": m["body"], "type": m["type"], "date": m["date"], "description": m["description"], "short": m.get("short", ""),
        "source_ids": join(m["source_ids"]), "source_urls": links(m["source_ids"]),
    } for m in d["dataset"].get("network_milestones", [])]
    excerpts = [{
        "id": excerpt_identity(excerpt), "source_id": source["id"], "source_url": source["url"], "text": excerpt["text"], "gloss": excerpt.get("gloss", ""), "language": excerpt.get("language", ""),
        "supports": json.dumps(excerpt["supports"], ensure_ascii=False), "url": excerpt.get("url", ""), "accessed": excerpt.get("accessed", ""),
        "anchors": json.dumps(excerpt["anchors"], ensure_ascii=False) if excerpt.get("anchors") else "",
    } for source in d["sources"] for excerpt in source.get("excerpts", [])]
    bodies = [{
        "id": body.get("id", ""), "jurisdiction_id": j["id"], "name": body["name"], "name_en": body.get("name_en", ""), "kind": body["kind"], "role": body["role"], "counts_as_aisi": val(body.get("counts_as_aisi")),
        "designation_state": body.get("designation_state", ""), "authority_roles": join(body.get("authority_roles", [])),
        "designation_step_text": body.get("designation_step", {}).get("text", ""), "designation_step_date": body.get("designation_step", {}).get("date", ""),
        "source_ids": join(body.get("source_ids", [])), "source_urls": links(body.get("source_ids", [])),
    } for j in d["jurisdictions"] for body in j.get("related_bodies", [])]
    closest = [{
        "id": j["id"], "jurisdiction_id": j["id"], **{key: j["closest_body"][key] for key in ("name", "stage", "gap", "note")},
        "body_id": j["closest_body"].get("body_id", ""),
        "active_in": ";".join(row["code"] for row in j["closest_body"].get("active_in", [])),
        "source_ids": join(j["closest_body"]["source_ids"]), "source_urls": links(j["closest_body"]["source_ids"]),
    } for j in d["jurisdictions"] if "closest_body" in j]
    rates = [{
        "id": r["currency"], "currency": r["currency"], "units_per_eur": r["units_per_eur"], "eur_per_unit": r["eur_per_unit"],
        "basis": r["basis"], "period_start": r["period"]["start"], "period_end": r["period"]["end"],
        "source_ids": join(r["source_ids"]), "source_urls": links(r["source_ids"]),
        "source_accessed": join(accessed[i] for i in r["source_ids"]),
    } for r in d["dataset"].get("exchange_rates", [])]
    events = event_rows(d)
    result = {"jurisdictions": jur, "institutes": inst, "funding": fund, "exchange_rates": rates, "staff": staff, "people": people, "known_activity": evidence, "national_partners": partners, "functions": functions, "claims": claims, "timeline": timeline, "agreements": agreements, "sources": src, "outputs": outputs, "network_milestones": milestones, "source_excerpts": excerpts, "related_bodies": bodies, "closest_bodies": closest, "events": events, "news": news_rows(d, events)}
    check_table_identities(result)
    return result


def check_table_identities(exported: dict[str, list[dict]]) -> None:
    """Every exported row exposes a stable identity, never a positional pointer."""
    for table, rows in exported.items():
        for row in rows:
            if not isinstance(row.get("id"), str) or not row["id"].strip():
                raise ValueError(f"{table}: exported row needs a nonempty stable id")
            for key, identity in row.items():
                if (key == "id" or key.endswith("_id")) and isinstance(identity, str):
                    if identity.startswith("/") or any(
                        f"/{root}/" in identity
                        for root in ("jurisdictions", "institutes", "sources", "dataset")
                    ):
                        raise ValueError(f"{table}: {key} must not contain a JSON pointer")


# Data dictionary for the CSVs. Columns not listed here are described by the JSON Schema field of the same name.
FIELD_DOCS = {
    "institute_id": "Institute record ID; see institutes.csv or institutes[].id in aisi.json.",
    "derived_total": "True for a calculated sum of component funding records; do not add this row to its components.",
    "sum_of": "Permanent funding component IDs within this institute, separated by '; '.",
    "id": "Stable row identity, scoped by institute_id, jurisdiction_id or source_id where present. Natural-key aliases: outputs use lineage; evaluation work uses kind; functions use code; exchange rates use currency; closest candidates use jurisdiction_id. Source excerpts use SHA-256 of exact quotation text; duplicate quotations share this quote identity and binding or URL edits retain it. Quotation edits change its content identity. Event IDs combine origin_kind and origin_id.",
    "annual_period_start": "Inclusive start of the annual comparison period; full span for a period mean or repeated identical annual allocations.",
    "announced_in": "Provisional: the timeline event (timeline.csv id, same jurisdiction and date) that reports this funding as part of the same act; that event's News line carries it. Empty when the funding is its own act.",
    "appropriation_term": "On a one_off record whose source names the fiscal year of its appropriation: the kind of allocation as the source names it (supplementary_budget); empty otherwise.",
    "appropriation_fiscal_year": "On a one_off record whose source names the fiscal year of its appropriation: that year as the source writes it, such as FY2025; empty otherwise.",
    "annual_period_end": "Inclusive end of the annual comparison period; full span for a period mean or repeated identical annual allocations.",
    "period_start": "Inclusive start date of the cited exchange-rate table.",
    "period_end": "Inclusive end date of the cited exchange-rate table.",
    "units_per_eur": "ECB euro foreign exchange reference rate: units of the currency per euro, annual average for the period. In funding.csv, the rate applied to that row's annual_amount to give eur_per_year_est; empty when there is no EUR estimate.",
    "source_accessed": "Date the cited rate source was retrieved.",
    "reread_state": "The claim's re-read state (claims[].reread.state in aisi.json): confirmed, not_attempted, quote_gone, source_gone or blocked_or_failed; empty when no bound excerpt has one.",
    "last_found": "The last day the claim's quotation was found in its source (claims[].reread.last_found in aisi.json).",
    "active_in": "The closest body's live activity function codes in vocabulary order, joined with ';'; empty when absent. Claim IDs are in closest_body.active_in in aisi.json.",
    "designation_step_text": "For a proposed AI Act authority: the latest formal step of the bill or draft (related_bodies[].designation_step.text).",
    "designation_step_date": "The date of that step (related_bodies[].designation_step.date).",
    "snapshot_retrieved": "Recorded retrieval timestamp of the complete private source copy, not publication date.",
    "snapshot_sha256": "SHA-256 of complete private response bytes; no private file path is exported.",
    "snapshot_text_sha256": "Versioned SHA-256 of the private copy's normalised main text, for change detection; the rule is the JSON Schema field sources[].snapshot.text_sha256. Empty when the copy yields no text.",
    "snapshot_text_scheme": "Version of the snapshot_text_sha256 rule; hashes of different schemes are not compared.",
    "legal_text": "True when the source is the official text of a legal act, not an explainer; empty otherwise.",
    "title_en": "Faithful English translation of a non-English or mixed-language source title; original title is retained. Omitted when already English or only a proper name/acronym. This is not necessarily an official English title.",
    **{
        f"{key}_days_{end}": f"{'Shortest' if end == 'min' else 'Longest'} reading, in signed whole days, of the interval {words}; empty when not recorded{applies}. Equal bounds mean the interval is exact once each date is bounded (a month-only or year-only date ends no later than dataset.as_of). Rule in dataset.method (Intervals between milestones); see institutes[].intervals in the JSON schema."
        for key, words, applies in (
            ("announced_to_established", "from the first commitment or proposal event to the establishment", ""),
            ("established_to_first_qualifying_activity", "from the establishment to the first qualifying activity", " or the institute is not currently established"),
            ("announced_to_first_qualifying_activity", "from the first commitment or proposal event to the first qualifying activity", " or the institute is not currently established"),
        )
        for end in ("min", "max")
    },
    "credited_from": "Compatibility field generated from credit.date when it differs from the lineage publication date.",
    "credit_institute_id": "The output record's credit.institute_id in aisi.json; see the credit object in the JSON schema.",
    "credit_date": "The output record's credit.date in aisi.json; see the credit object in the JSON schema.",
    "topics": "What the work is about: codes of dataset.vocabularies.topic, joined with '; ', or none. See institutes[].outputs[].topics in the JSON schema.",
    "short": "Plain one-line event summary, at most 12 whitespace-delimited words. Canonical for timeline and network milestones; empty for other event origins.",
    "supports": "JSON-encoded array of RFC 6901 pointers supported by this excerpt in this exact dataset version.",
    "identifier_source_ids": "Citations supporting identifiers, distinct from citations for status; see sources.csv.",
    "source_id": "ID of the source containing the excerpt; see sources.csv.",
    "anchors": "JSON-encoded array of the excerpt's anchors (sources[].excerpts[].anchors in aisi.json), each {text, kind, gloss?, language?, source_id?}: verbatim spans from the same copy unless source_id names another source (kind definition, heading, provision or membership); empty when the excerpt has none.",
    "source_url": "Canonical URL of the source containing the excerpt.",
    "source_ids": "Source ids, separated by '; '; see sources.csv.",
    "source_urls": "URLs of the cited sources, same order as source_ids.",
    "population_source_ids": "Source ids for the population figure; in funding.csv, for the population that eur_per_person_est divides by, empty when that ratio is empty.",
    "population_year": "Year of the population figure; in funding.csv, of the population that eur_per_person_est divides by, empty when that ratio is empty.",
    "gdp": "Gross domestic product in current national currency (World Bank WDI), recorded only for states with a compared annual budget; empty otherwise. The share-of-GDP denominator; rule budget-ratios in dataset.method.",
    "gdp_currency": "ISO 4217 code of the currency the gdp value is in.",
    "gdp_year": "Calendar year of the GDP figure; in funding.csv, of the GDP that share_of_gdp_est divides by, empty when that ratio is empty.",
    "gdp_source_ids": "Source ids for the GDP figure; in funding.csv, for the GDP that share_of_gdp_est divides by, empty when that ratio is empty; see sources.csv.",
    "eur_per_person_est": "Compared funding record only: the unrounded annual EUR amount divided by the jurisdiction's population, 6 significant figures (rounded up for an upper-bound amount_qualifier, down for a lower bound, otherwise half up). amount_qualifier applies unchanged: an upper bound stays an upper bound. Empty on other rows or without a population. Rule budget-ratios in dataset.method.",
    "share_of_gdp_est": "Compared funding record only: annual_amount as a fraction (not a percentage) of the jurisdiction's GDP, in the budget currency when it is the GDP currency, otherwise both converted to EUR at the rates in dataset.exchange_rates; 6 significant figures, rounded as eur_per_person_est; amount_qualifier applies unchanged. Empty on other rows or without GDP. Rule budget-ratios in dataset.method.",
    "status_confidence": "Confidence in the status: high, medium or low (rule in dataset.method).",
    "legal_basis": "Act giving the institute its qualifying mandate: law, decree, cabinet_decision, ministerial_act, administrative or none_found.",
    "legal_basis_state": "in_force, or foreseen for planned and proposed institutes.",
    "head_state": "State of the head row: stated, not_published or not_applicable (schema: institutes[].head).",
    "head_person_id": "ID of the institute's head in people.csv (top executive by published title, chair excluded); empty unless head_state is stated.",
    "reports_to_state": "State of the reporting-line row: stated, not_published or not_applicable.",
    "reports_to": "Ministry-level body the institute answers to, one above an agency, university or research host (equal to the host for a ministry host), in the source's language; several bodies are joined with '; '.",
    "reports_to_en": "Faithful English translation of reports_to; empty when the name is already English.",
    "head_notes": "Search log for the head row: what was searched, in which languages and when (required unless stated).",
    "reports_to_notes": "Search log for the reporting-line row (required unless stated).",
    "national_partners_notes": "Search log for the national partners row, including the cyber agency searched and the date when no cyber partner is listed.",
    "testing_capacity": "Testing modes a source states, joined with '; ' in the order in_house, via_other_bodies; or planned or not_published. Empty when not recorded. Rule in dataset.method (Testing capacity and model access); labels in dataset.vocabularies.testing_capacity.",
    "testing_capacity_source_ids": "Sources for testing_capacity: the plan's, then each mode's, then the notes'; see sources.csv. Per-mode sources are in aisi.json.",
    "testing_capacity_notes": "Notes on testing_capacity: a proposal quoted with its source and date, explicit negative statements, joint network testing reported with its date, or a newer source contradicting an older one.",
    "testing_capacity_searches": "Search log for a not_published testing_capacity, as 'date (language): query' joined with '; '; the sources read are in aisi.json.",
    "model_access": "Generated model access value: recent_access (latest access event within the twelve months up to as_of), earlier_access, by_law, access_agreed or none_found. Empty when not recorded. Rule in dataset.method (Testing capacity and model access); labels in dataset.vocabularies.model_access.",
    "model_access_latest_event": "Generated: date of the latest access event, on or before which that access took place; empty without events.",
    "model_access_events": "Access events as 'date developer model (kind)' joined with '; '; the access took place on or before the date; kind is pre_release or deeper_than_public. Full records in aisi.json.",
    "model_access_legal_power": "The legal power to require model access, as '<act>, <article>'; conditions are in aisi.json. Empty when none is recorded.",
    "model_access_agreement_ids": "IDs in agreements.csv of developer agreements providing for access to, or evaluation of, the developer's models, joined with '; '.",
    "model_access_source_ids": "Sources for model access events, the legal power, developer agreements and the notes; see sources.csv.",
    "model_access_notes": "Notes on model access: access to models outside Epoch AI's frontier set, access from other developers, unknown contractor access, or a newer source contradicting an older one.",
    "model_access_searches": "Search log when nothing is recorded, as 'date (language): query' joined with '; '; the sources read are in aisi.json.",
    "staffing_model": "How a source states the institute is staffed: own_staff, member_bodies, core_with_partners or host_unit; or planned or not_published. Empty when not recorded. Rule in dataset.method (Staffing model); labels in dataset.vocabularies.staffing_model. Dated headcounts are in staff.csv.",
    "staffing_model_source_ids": "Sources for staffing_model and its notes; see sources.csv.",
    "staffing_model_notes": "Notes on staffing_model: secondments, concurrent posts or contractors beside the main model, history from older sources, a proposal quoted with its source and date, or a newer source contradicting an older one.",
    "staffing_model_searches": "Search log for a not_published staffing_model, as 'date (language): query' joined with '; '; the sources read are in aisi.json.",
    "national_partners_state": "State of the national partners row: stated, not_published or not_applicable; entries are in national_partners.csv.",
    "what": "What the partner is, in two to six words.",
    "relation": "How the partner relates to the institute: member (a constituent of a federation institute), works_with or planned; the shown words are in dataset.vocabularies.partner_relation.",
    "cyber_agency": "True when the partner is the national cyber security agency or the body containing it; empty otherwise.",
    "how": "One sentence, at most 25 words, written from the bound quote: how the partner works with the institute.",
    "how_generic": "True when how says only that the body is a partner; the page then shows the name alone. Empty otherwise.",
    "group_id": "The partner group this body belongs to, where a source names several bodies together; empty otherwise.",
    "group_how": "The group's one sentence, said once for all its bodies after their names; empty for a body in no group.",
    "role": "Members only, optional: the member's part in the institute in at most six words, from the same quote as how; empty otherwise.",
    "host_type": "Where the institute sits: ministry, government_agency, public_research_body, university, supranational, multiple (network of bodies) or unknown.",
    "funding_source": "Who pays: national_government, supranational, foreign_or_multilateral, philanthropic, private, mixed or unknown.",
    "event": "Timeline event code; definitions in dataset.vocabularies.timeline_event.",
    "instrument": "The underlying act: speech, press_release, decision, strategy, budget_proposal, budget_act, draft_policy, bill, law, decree, administrative, international_statement, advisory_report (a government-appointed advisory commission's report), publication or unknown.",
    "memberships": "Codes of international bodies the jurisdiction belongs to, separated by '; '; codes are defined in dataset.vocabularies.membership_body.",
    "memberships_source_ids": "Source ids supporting the memberships (all memberships combined, deduplicated), separated by '; '; see sources.csv.",
    "check_method": "individual = sources searched and read one by one; broad_search = region-wide searches only.",
    "last_checked": "Recorded date of the last full record check; last_checked_basis states whether this is evidenced or a historical upper bound. Partial checks do not advance it.",
    "last_checked_basis": "recorded_full_check means a recorded full check; historical_upper_bound means the original full-check log is unavailable and the date does not guarantee freshness. Empty means the basis is not recorded.",
    "name_history": "Names oldest first, with start date (the date of the timeline event that gave the name) and source ids.",
    "commitment": "proposed, adopted, announced or not_applicable; see the schema.",
    "confidence": "high = stated in a primary source; medium = primary but indirect or several consistent secondary sources; low = single secondary source or estimate.",
    "figure_source": "For a low-confidence figure only: secondary_sources, press_report or our_estimate, shown as secondary sources, press report or our estimate. Empty otherwise; a medium-confidence figure is labelled 'indirect or secondary'.",
}


def table_schema(rows: list[dict], schema_doc: dict, columns=None, *, schema_first=False) -> dict:
    def ftype(values):
        vs = [v for v in values if v != ""]
        if vs and all(isinstance(v, bool) for v in vs):
            return "boolean"
        if vs and all(isinstance(v, int) and not isinstance(v, bool) for v in vs):
            return "integer"
        if vs and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in vs):
            return "number"
        return "string"

    fields = []
    for col in columns if columns is not None else rows[0]:
        desc = (schema_doc.get(col) or FIELD_DOCS.get(col, "")) if schema_first else (FIELD_DOCS.get(col) or schema_doc.get(col, ""))
        kind = "boolean" if col in {"scheduled", "counts_as_aisi", "cyber_agency", "legal_text"} else ftype([r[col] for r in rows])
        fields.append({"name": col, "type": kind, **({"description": desc} if desc else {})})
    return {"fields": fields, "missingValues": [""]}


TABLE_NODES = {
    "exchange_rates": ("properties", "dataset", "properties", "exchange_rates", "items"),
    "jurisdictions": ("properties", "jurisdictions", "items"),
    "institutes": ("properties", "institutes", "items"),
    "funding": ("$defs", "funding"),
    "staff": ("$defs", "staff"),
    "people": ("properties", "institutes", "items", "properties", "people", "items"),
    "known_activity": ("$defs", "operating", "items"),
    "timeline": ("properties", "jurisdictions", "items", "properties", "timeline", "items"),
    "agreements": ("properties", "institutes", "items", "properties", "agreements", "items"),
    "national_partners": ("$defs", "partner_entry"),
    "functions": ("$defs", "function_row"),
    "claims": ("$defs", "claim"),
    "sources": ("properties", "sources", "items"),
    "outputs": ("properties", "institutes", "items", "properties", "outputs", "items"),
    "network_milestones": ("properties", "dataset", "properties", "network_milestones", "items"),
    "source_excerpts": ("properties", "sources", "items", "properties", "excerpts", "items"),
    "related_bodies": ("properties", "jurisdictions", "items", "properties", "related_bodies", "items"),
    "closest_bodies": ("properties", "jurisdictions", "items", "properties", "closest_body"),
    "events": ("$defs", "event_export"),
    "news": ("$defs", "news_export"),
}

# New optional catalogues retain a downloadable header and dictionary before research fills them.
EMPTY_COLUMNS = {
    "funding": ["id", "institute_id", "kind", "commitment", "amount", "amount_qualifier", "currency", "years", "period", "coverage", "derived_total", "sum_of", "annual_period_start", "annual_period_end", "decision_date", "annual_amount", "annual_basis", "annual_basis_code", "eur_per_year_est", "units_per_eur", "eur_per_person_est", "population_year", "population_source_ids", "share_of_gdp_est", "gdp_year", "gdp_source_ids", "funding_source", "description", "confidence", "figure_source", "source_ids", "source_urls", "notes", "amount_basis", "appropriation_term", "appropriation_fiscal_year", "announced_in"],
    "staff": ["id", "institute_id", "as_of", "total", "total_qualifier", "technical", "technical_qualifier", "target", "description", "confidence", "figure_source", "source_ids", "source_urls"],
    "people": ["id", "institute_id", "name", "role", "since", "until", "background", "confidence", "source_ids", "source_urls"],
    "exchange_rates": ["id", "currency", "units_per_eur", "eur_per_unit", "basis", "period_start", "period_end", "source_ids", "source_urls", "source_accessed"],
    "timeline": ["id", "jurisdiction_id", "event_id", "date", "event", "instrument", "description", "short", "withdraws", "source_ids", "source_urls"],
    "national_partners": ["id", "institute_id", "name", "name_en", "acronym", "what", "relation", "cyber_agency", "how", "role", "how_generic", "group_id", "group_how", "source_ids", "source_urls"],
    "functions": ["id", "institute_id", "code", "value", "claim_ids", "since", "newest", "assigned", "lead", "proposed"],
    "claims": ["id", "jurisdiction_id", "institute_id", "kind", "code", "basis", "body_id", "lead", "text", "act", "date", "source_ids", "source_urls", "reread_state", "last_found", "proposed"],
    "agreements": ["id", "institute_id", "counterparty", "counterparty_type", "state", "participation", "date", "scope", "source_ids", "source_urls"],
    "events": ["id", "jurisdiction_id", "jurisdiction", "institute_id", "institute", "type", "news_kind", "date", "description", "short", "news", "origin_kind", "origin_id", "source_pointer", "withdraws", "scheduled", "source_ids", "source_urls"],
    "news": ["date", "jurisdiction", "institute", "news_kind", "headline", "source_urls", "id"],
    "outputs": ["id", "institute_id", "date", "date_basis", "credited_from", "credit_institute_id", "credit_date", "type", "title", "lineage", "attribution", "qualifies_as", "qualification_note", "source_ids", "source_urls", "topics"],
    "known_activity": ["id", "institute_id", "kind", "date", "lineage", "source_ids", "source_urls"],
    "network_milestones": ["id", "body", "type", "date", "description", "short", "source_ids", "source_urls"],
    "source_excerpts": ["id", "source_id", "source_url", "text", "gloss", "language", "supports", "url", "accessed", "anchors"],
    "related_bodies": ["id", "jurisdiction_id", "name", "name_en", "kind", "role", "counts_as_aisi", "designation_state", "authority_roles", "designation_step_text", "designation_step_date", "source_ids", "source_urls"],
    "closest_bodies": ["id", "jurisdiction_id", "name", "stage", "gap", "note", "body_id", "active_in", "source_ids", "source_urls"],
}


def table_descriptions(schema: dict, table: str) -> dict:
    """Field descriptions for one table, taken from that table's own schema node."""
    node = schema
    for key in TABLE_NODES[table]:
        node = node[key]
    return {k: v["description"] for k, v in node.get("properties", {}).items() if isinstance(v, dict) and "description" in v}


def prerender(site: Path, state_pages: str = "all") -> None:
    """Replace the built page with the page as rendered by headless Chrome; Chrome is a build requirement."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}  # the script has its own locked environment
    script = Path(__file__).resolve().parent / "prerender.py"
    result = subprocess.run(["uv", "run", "--locked", "-q", str(script), "--dist", str(site), "--state-pages", state_pages], env=env, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout, end="")
    if result.returncode:
        fail([f"pre-rendering failed (scripts/prerender.py exit {result.returncode}): {result.stderr.strip()[-2000:]}"])


def state_pdfs(site: Path) -> None:
    """Print each state page to the PDF that its "Download as PDF" link names."""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}  # the script has its own locked environment
    script = Path(__file__).resolve().parent / "state_pdfs.py"
    result = subprocess.run(["uv", "run", "--locked", "-q", str(script), "--dist", str(site)], env=env, capture_output=True, text=True)
    if result.stdout:
        print(result.stdout, end="")
    if result.returncode:
        fail([f"printing the state pages failed (scripts/state_pdfs.py exit {result.returncode}): {result.stderr.strip()[-2000:]}"])


def content_mark(text: str, version: str) -> str:
    """The dataset version and a short content hash. For the page data it is also the build mark: the page carries
    it in its data meta tag and reloads itself once when the data it loads carries another (a mixed release: for up
    to ten minutes after a deploy a browser can hold the old page, and Pages ignores the ?v= query)."""
    return f"{version}-{hashlib.sha256(text.encode('utf-8')).hexdigest()[:10]}"


def versioned(path: str, text: str, version: str) -> str:
    """A data URL that changes with the file, so a browser's cached copy from an earlier build is never paired with
    this page (Pages itself ignores the query and serves the current file)."""
    return f"{path}?v={content_mark(text, version)}"


def generated_page(page: str, published: dict, resources: list[dict], data_urls: tuple[str, str] = ("data/page.json", "data/datapackage.json"),
                   build_mark: str | None = None) -> str:
    """Build-time insertions into site/index.html: each <!-- build:NAME --> marker appears once."""
    found = re.search(r"<title>([^<]+)</title>", page)
    title = html.unescape(found[1]) if found else published["dataset"]["title"]
    build = f' data-build="{html.escape(build_mark)}"' if build_mark else ""
    if stamp := build_stamp(published["dataset"]["version"]):
        build += f' data-stamp="{html.escape(stamp)}"'
    data_meta = f'<meta name="aisi-page-data" content="{html.escape(data_urls[0])}" data-package="{html.escape(data_urls[1])}"{build}>'
    inserts = {"head": head_links(published, title, page_heading(page) or title) + "\n" + json_ld_script(published, resources) + "\n" + data_meta, "using-data": orientation_html(published)}
    for name, text in inserts.items():
        marker = f"<!-- build:{name} -->"
        if page.count(marker) != 1:
            raise ValueError(f"site/index.html needs exactly one {marker}")
        page = page.replace(marker, text)
    # The served page carries no CSS comments (the design principles stay in the source): search engines read only its first 2 MB.
    return re.sub(r"<style>.*?</style>", lambda found: re.sub(r"/\*.*?\*/", "", found[0], flags=re.S), page, count=1, flags=re.S)


RELEASE_WARNINGS = "release-warnings.md"


def write_release_warnings(warnings: list[str], directory: Path) -> Path:
    """The check report's Release warnings section: listed for the owner, never a failure."""
    directory.mkdir(parents=True, exist_ok=True)
    lines = ["## Release warnings", ""]
    lines += [f"- {warning}" for warning in warnings] if warnings else ["None."]
    path = directory / RELEASE_WARNINGS
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=DATA, help="dataset to validate (default: data/aisi.json)")
    ap.add_argument("--report-dir", type=Path, help="write the informational source-origin report to this directory (default: no report file)")
    ap.add_argument("--out", type=Path, default=DIST, help="output directory for the built site (default: dist/)")
    ap.add_argument("--state-pages", choices=("all", "none"), default="all", help="static state pages to build (default: all)")
    ap.add_argument("--check", action="store_true", help="validate only; write nothing")
    ap.add_argument("--update-readme", action="store_true", help="set the released version and date in dataset.citation (the last release on -dev), regenerate README citation, current-count and definition blocks, CITATION.cff and .zenodo.json, then validate as --check does; the only mode that writes tracked files")
    ap.add_argument("--require-complete", action="store_true", help="require timeline and status confidence for jurisdictions, placement and short mandate for institutes, and legal basis for established institutes")
    ap.add_argument("--require-roster", action="store_true", help="require exactly the jurisdictions in data/reference/roster.csv")
    ap.add_argument("--release", action="store_true", help="also reject draft wording in release prose, and work dated after as_of")
    ap.add_argument("--release-wording", action="store_true", help="the release's wording checks (draft and process wording, the "
                    "changelog entry of the release, the public address) without --release's rule on work dated after as_of, which "
                    "only a release commit meets; CI runs it on every run that does not publish")
    args = ap.parse_args()
    canonical = args.data.resolve() == DATA.resolve()
    if not canonical and (args.update_readme or not args.check):
        fail(["the site and the README are only generated from data/aisi.json; use --check for other files"])
    d = json.loads(args.data.read_text(encoding="utf-8"))
    raw_rereads = rereads.load(args.data.with_name("rereads.json"))
    try:
        as_of = effective_date(d, raw_rereads)
        if args.release:
            require_release(d["dataset"]["version"])
    except (ValueError, KeyError, TypeError) as exc:
        fail([str(exc)])
    if args.update_readme:
        try:
            if citation := write_release_citation(args.data):
                print(f"dataset.citation now reads: {citation}")
        except (ValueError, KeyError, TypeError) as exc:
            fail([f"dataset.citation: {exc}"])
        d = json.loads(args.data.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = Draft202012Validator(authored_schema(schema, strict=fact_pipeline.AUTHORING_STRICT), format_checker=Draft202012Validator.FORMAT_CHECKER)
    errors = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}" for e in validator.iter_errors(d)]
    errors += check_consistency(d, args.require_roster, args.require_complete or args.require_roster, strict=fact_pipeline.AUTHORING_STRICT, as_of=as_of) if not errors else []
    if not errors:
        try:
            published = export_dataset(d, strict=fact_pipeline.AUTHORING_STRICT, as_of=as_of, rereads=raw_rereads)
            errors += [f"published {'/'.join(map(str, e.absolute_path))}: {e.message}" for e in Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER).iter_errors(published)]
            errors += undated_faults(published)
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
            errors.append(f"materialisation: {exc}")
    if errors:
        fail(errors)
    d = dated_data(d, as_of)
    readme = ROOT / "README.md"
    citation_bytes = None
    if canonical:
        try:
            current_readme = readme.read_bytes()
            citation_bytes = generated_citation(current_readme, d["dataset"]["citation"])
            stale = ["citation"] if citation_bytes != current_readme else []
            counted_bytes = generated_counts(citation_bytes, published)
            if counted_bytes != citation_bytes:
                stale.append("counts")
            defined_bytes = generated_block(counted_bytes, definition_markdown(published["dataset"]), "definition")
            if defined_bytes != counted_bytes:
                stale.append("definition")
            citation_bytes = defined_bytes
            if stale and not args.update_readme:
                errors.append(f"README.md {' and '.join(stale)} block is stale; run scripts/build.py --update-readme")
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
    # Tracked metadata files generated whole: path, current text, generated text.
    tracked = []
    if canonical:
        for name, generate in (("CITATION.cff", citation_cff), (".zenodo.json", zenodo_json)):
            path = ROOT / name
            current, text = (path.read_text(encoding="utf-8") if path.is_file() else None), generate(published)
            tracked.append((path, current, text))
            if current != text and not args.update_readme:
                errors.append(f"{name} is missing or stale; run scripts/build.py --update-readme")
    if canonical and citation_bytes is not None:
        errors.extend(check_readme_licence(citation_bytes.decode("utf-8")))
        errors.extend(check_readme_doi(citation_bytes.decode("utf-8"), d["dataset"].get("doi")))
    errors.extend(check_markdown(ROOT, citation_bytes))
    if args.release or args.release_wording:
        errors.extend(public_url_errors())
        errors.extend(check_changelog_entry(published))
        errors.extend(check_launch_wording(published, schema, ROOT, citation_bytes.decode("utf-8") if citation_bytes is not None else None))
    late = dates_after_as_of(d)
    if args.release:
        errors.extend(late)
    if errors:
        fail(errors)
    # Every check above ran against the regenerated citation, so a failing run writes nothing.
    if args.update_readme and citation_bytes != current_readme:
        write_citation(readme, citation_bytes)
        print(f"updated {readme.relative_to(ROOT)} citation, counts and definition blocks", file=sys.stderr)
    for path, current, text in tracked:
        if args.update_readme and current != text:
            write_citation(path, text.encode("utf-8"))
            print(f"updated {path.relative_to(ROOT)}", file=sys.stderr)
    unquoted = unquoted_claims(d)
    warnings = instrument_status_warnings(d, release=args.release) + late + primary_source_warnings(d) + unquoted_warnings(unquoted) + reader_text_warnings(d)
    warnings += [f"re-read: {line}" for line in rereads.alerts(published, raw_rereads, published["dataset"]["as_of"])]
    warnings += [f"closest body: {line}" for line in fact_pipeline.closest_body_warnings(d, published)]
    warnings += fact_pipeline.next_check_warnings(d, published)
    warnings += comparison_year_warnings(d)
    warnings += search_log_notes(d)
    warnings += function_gap_lines(function_gaps(published))
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.report_dir:
        try:
            write_release_warnings(warnings, args.report_dir)
        except OSError as exc:
            print(f"warning: could not write release warnings: {exc}", file=sys.stderr)
        try:
            (args.report_dir / UNQUOTED_REPORT).write_text(unquoted_report(unquoted), encoding="utf-8")
        except OSError as exc:
            print(f"warning: could not write the unquoted-claims list: {exc}", file=sys.stderr)
        try:
            (args.report_dir / READER_TEXT_REPORT).write_text(reader_text_report(d), encoding="utf-8")
        except OSError as exc:
            print(f"warning: could not write the reader-text list: {exc}", file=sys.stderr)
        try:
            origin_report = write_source_origin_report(published, args.report_dir)
        except OSError as exc:
            print(f"warning: could not write informational source-origin report: {exc}", file=sys.stderr)
        else:
            print(f"source origins: {len(origin_report['claim_gaps'])} claim records need review; see {args.report_dir / 'source-origins.md'}", file=sys.stderr)
    else:
        gaps = len(source_origin_report(published)["claim_gaps"])
        print(f"source origins: {gaps} claim records need review; pass --report-dir DIR for the report", file=sys.stderr)
    if args.check or args.update_readme:
        print(f"ok: {args.data} is valid ({len(d['jurisdictions'])} jurisdictions, {len(d['institutes'])} institutes, {len(d['sources'])} sources)")
        return

    d = published
    m = d["dataset"]
    t = tables(d)
    target = args.out.resolve()
    if ROOT.resolve().is_relative_to(target):
        fail([f"--out {args.out} would replace the repository"])
    if target.exists() and any(target.iterdir()) and not (target / "data" / "datapackage.json").is_file():
        fail([f"--out {args.out} is neither empty nor an earlier build; refusing to replace it"])
    target.parent.mkdir(parents=True, exist_ok=True)
    # Stage beside the target so the final move is a rename on the same file system.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=f".{target.name}-") as tmp:
        build = Path(tmp) / "dist"
        out = build / "data"
        out.mkdir(parents=True)
        (out / "aisi.json").write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        shutil.copy(SCHEMA, out / "aisi.schema.json")
        resources = [
            {"name": "aisi", "path": "aisi.json", "format": "json", "mediatype": "application/json"},
            {"name": "aisi-schema", "path": "aisi.schema.json", "format": "json", "mediatype": "application/schema+json"},
        ]
        for name, rows in t.items():
            columns = list(rows[0]) if rows else EMPTY_COLUMNS.get(name)
            if columns is None:
                continue
            with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=columns)
                w.writeheader()
                w.writerows(rows)
            resources.append({"name": name, "path": f"{name}.csv", "format": "csv", "mediatype": "text/csv", "encoding": "utf-8", "schema": table_schema(rows, table_descriptions(schema, name), columns, schema_first=name == "news")})
        coverage = shared_claim_coverage(d)
        (out / "shared-claim-coverage.json").write_text(json.dumps(coverage, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        resources.append({"name": "shared-claim-coverage", "path": "shared-claim-coverage.json", "format": "json", "mediatype": "application/json"})
        undocumented = sorted({r["name"] for r in resources} - set(FILES))
        if undocumented:
            fail([f"published data files lack a FILES title and description: {', '.join(undocumented)}"])
        order = list(FILES)
        resources.sort(key=lambda r: order.index(r["name"]))
        for r in resources:
            r["title"], r["description"] = FILES[r["name"]]
        package = {
            # Frictionless "id": a globally unique identifier, a DOI link where one exists.
            **({"id": doi_url(m["doi"])} if m.get("doi") else {}),
            "name": m["name"], "title": m["title"], "description": m["description"], "version": m["version"],
            "licenses": [LICENSES[m["license"]]],
            "license_note": m["license_note"],
            "contributors": [{"title": p["name"], "role": "maintainer"} for p in m["maintainers"]] + [{"title": p["name"], "role": "contributor"} for p in m.get("contributors", [])] + [{"title": m["publisher"], "role": "publisher"}],
            "keywords": ["AI safety", "AI security", "AI Safety Institutes", "public institutions"],
            "vocabularies": m["vocabularies"],
            "resources": resources,
        }
        package_text = json.dumps(package, indent=2, ensure_ascii=False) + "\n"
        (out / "datapackage.json").write_text(package_text, encoding="utf-8")
        build_mark = content_mark(page_data(d), m["version"])  # of the page data without the mark, which then carries it
        page_text = page_data(d, build_mark)
        (out / "page.json").write_text(page_text, encoding="utf-8")
        data_urls = (f"data/page.json?v={build_mark}", versioned("data/datapackage.json", package_text, m["version"]))
        for path, value in api_files(d).items():
            (build / path).parent.mkdir(parents=True, exist_ok=True)
            (build / path).write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        (build / api_root(d) / "index.html").write_text(api_landing_html(d), encoding="utf-8")
        for name in ("social-preview.png", "favicon.svg"):
            shutil.copy(SITE.parent / name, build / name)
        (build / "404.html").write_text(fill_wordmarks((SITE.parent / "404.html").read_text(encoding="utf-8")), encoding="utf-8")
        # The first-screen map's vendored libraries and world topology, with their licences (site/assets/LICENSES.txt).
        shutil.copytree(SITE.parent / "assets", build / "assets")
        # Both licences travel with the build: MIT for the page code, CC BY 4.0 for data and text.
        for name in ("LICENSE", "LICENSE-DATA"):
            shutil.copy(ROOT / name, build / name)
        (build / "index.html").write_text(generated_page(SITE.read_text(encoding="utf-8"), d, resources, data_urls, build_mark), encoding="utf-8")
        page_source = SITE.read_text(encoding="utf-8")
        method_share = share_tags(METHOD_TITLE, "method.html", image_alt_text(d, page_heading(page_source) or METHOD_TITLE))
        (build / "method.html").write_text(full_method_page(m, page_source, method_share), encoding="utf-8")
        (build / PUBLICATIONS_PATH).write_text(publications_page(d, page_source), encoding="utf-8")
        (build / PUBLICATIONS_FEED_PATH).write_text(publications_feed_xml(d), encoding="utf-8")
        (build / "llms.txt").write_text(llms_txt(d), encoding="utf-8")
        (build / FEED_PATH).write_text(feed_xml(d), encoding="utf-8")
        # Full method and Publications use the state pages' script, also in a build without state pages.
        (build / STATE_SCRIPT).parent.mkdir(exist_ok=True)
        (build / STATE_SCRIPT).write_text(state_script(page_source), encoding="utf-8")
        prerender(build, args.state_pages)
        if args.state_pages == "all":
            state_pdfs(build)
        # Listed last, so the sitemap covers every file written above; the page is its directory URL.
        built = ["" if p.name == "index.html" and p.parent == build else p.relative_to(build).as_posix() for p in build.rglob("*") if p.is_file()]
        (build / "sitemap.xml").write_text(sitemap_xml(d, built), encoding="utf-8")
        (build / "robots.txt").write_text(robots_txt(), encoding="utf-8")
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(build), target)
    europe = [j for j in d["jurisdictions"] if j["europe_scope"]]
    print(f"ok: v{m['version']}, {len(europe)} states in europe_scope, {len(d['institutes'])} institutes, {len(d['sources'])} sources -> {target}")


if __name__ == "__main__":
    main()
