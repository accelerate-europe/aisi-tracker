"""Mutation checks for the owner's revised method, with hand-worked expectations."""

import copy
import sys

import pytest
from conftest import write_json
from scripts import build, method_checks
from scripts.published import materialise_facts

from scripts.method_checks import (
    UNQUOTED_KINDS,
    UNQUOTED_REPORT,
    check_method_rules,
    materialised_view,
    migrated_unquoted_errors,
    negative_confidence_limit,
    primary_source_errors,
    primary_source_flags,
    primary_source_warnings,
    required_excerpt_pointers,
    unquoted_claims,
    unquoted_items,
    unquoted_warnings,
)


def strict_dataset(dataset):
    d = copy.deepcopy(dataset)
    assert check_method_rules(d) == []
    return d


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            lambda d: d["institutes"][0]["outputs"][0].pop("attribution"),
            "institutional attribution",
        ),
        (
            lambda d: d["institutes"][0]["outputs"].append(
                copy.deepcopy(d["institutes"][0]["outputs"][0])
            ),
            "duplicate output lineage",
        ),
        (
            lambda d: d["institutes"][0]["agreements"][0].pop("participation"),
            "qualifying participation",
        ),
        (
            lambda d: d["institutes"][0]["agreements"][0].update(
                domestic_interagency=True
            ),
            "domestic exclusion",
        ),
        (
            lambda d: d["institutes"][0]["agreements"][0].update(
                counterparty_type="institute", peer_institute_id="inria"
            ),
            "identify a peer institute",
        ),
        (
            lambda d: d["institutes"][0]["check"].update(last_checked="2026-10-18"),
            "full check is after",
        ),
        (
            lambda d: d["institutes"][0]["check"].update(
                partial=[{"date": "2026-10-18", "scope": "Identifiers"}]
            ),
            "partial check is after",
        ),
        (
            lambda d: d["institutes"][0]["people"][0].update(
                title_status="unpublished"
            ),
            "unpublished title requires",
        ),
        (
            lambda d: d["sources"][0].update(
                snapshot={"retrieved": "2026-10-17T00:00:00Z", "sha256": "a" * 64},
                access_note="No usable source copy was retained.",
            ),
            "access_note says no copy was kept",
        ),
    ],
)
def test_revised_method_mutations(dataset, mutation, message):
    d = strict_dataset(dataset)
    mutation(d)
    assert any(message in e for e in check_method_rules(d))


def test_short_names_are_unique_and_never_a_bare_generic_acronym(dataset):
    d = strict_dataset(dataset)
    assert not [e for e in check_method_rules(d) if "short_name" in e]
    d["institutes"][0]["short_name"] = "AISI"
    assert any("bare generic acronym" in e for e in check_method_rules(d))
    d["institutes"][0]["short_name"] = "A-I S I"
    assert any("bare generic acronym" in e for e in check_method_rules(d))
    d["institutes"][0]["short_name"] = ""
    assert any("needs a short_name" in e for e in check_method_rules(d))
    d["institutes"].append({**d["institutes"][0], "id": "gb-test-2", "short_name": "UK Synthetic"})
    d["institutes"][0]["short_name"] = "uk synthetic"
    assert any("is also used by" in e for e in check_method_rules(d))


def test_names_carry_no_status(dataset):
    """The page derives the status from the status field, in heads only (owner, 17 Dec 2026)."""
    d = strict_dataset(dataset)
    d["institutes"][0]["name"] = "Synthetic AI Institute (planned)"
    assert any("name 'Synthetic AI Institute (planned)' carries a status" in e for e in check_method_rules(d))
    d["institutes"][0]["name"] = "Synthetic AI Institute"
    d["institutes"][0]["short_name"] = "Synthetic AISI (proposed)"
    assert any("short_name 'Synthetic AISI (proposed)' carries a status" in e for e in check_method_rules(d))
    d["institutes"][0]["short_name"] = "Synthetic AISI(planned) "
    assert any("carries a status" in e for e in check_method_rules(d))
    d["institutes"][0]["short_name"] = "Synthetic AISI"
    assert not [e for e in check_method_rules(d) if "carries a status" in e]


def test_non_latin_body_names_need_an_english_name(dataset):
    d = strict_dataset(dataset)
    body = d["jurisdictions"][0]["related_bodies"][0]
    assert not [e for e in check_method_rules(d) if "name_en" in e]
    body["name"] = "Комисия за финансов надзор"
    assert any("needs name_en" in e for e in check_method_rules(d))
    body["name_en"] = "Financial Supervision Commission"
    assert not [e for e in check_method_rules(d) if "name_en" in e]
    body["name"], body["name_en"] = "Synthetic regulator", "Synthetic regulator"
    assert any("repeats the name" in e for e in check_method_rules(d))


def test_required_claims_need_exact_not_parent_pointers(dataset):
    d = strict_dataset(dataset)
    d["sources"][0]["excerpts"][-1]["supports"] = ["/institutes/0", "/jurisdictions/0"]
    errors = check_method_rules(d)
    assert "required claim has no excerpt: /jurisdictions/0/status_since" in errors
    assert "required claim has no excerpt: /institutes/0/funding/0/amount" in errors
    assert "required claim has no excerpt: /institutes/0/staff/0/total" in errors
    assert (
        "required claim has no excerpt: /institutes/0/agreements/0/counterparty"
        in errors
    )
    assert "required claim has no excerpt: /institutes/0/legal_basis/type" in errors


def test_glosses_do_not_repeat_across_distinct_excerpts(dataset):
    d = strict_dataset(dataset)
    d["sources"][0]["excerpts"] += [
        {
            "text": "Premier extrait.",
            "gloss": "One combined gloss.",
            "supports": ["/institutes/0/name"],
        },
        {
            "text": "Deuxieme extrait.",
            "gloss": "One combined gloss.",
            "supports": ["/institutes/0/name"],
        },
    ]
    assert any("identical glosses" in e for e in check_method_rules(d))


def negative_record():
    return {
        "id": "XX",
        "source_ids": ["one", "two"],
        "check": {
            "method": "individual",
            "governance_source_ids": ["one"],
            "governance_note": "The government describes its ministry-led AI strategy.",
            "independent_source_ids": ["one", "two"],
            "searches": [
                {
                    "date": "2026-10-17",
                    "language": "fr",
                    "query": "institut securite IA",
                    "national_or_official": True,
                    "source_ids": ["one", "two"],
                },
                {
                    "date": "2026-10-17",
                    "language": "en",
                    "query": "national AI safety institute",
                    "national_or_official": False,
                    "source_ids": [],
                },
            ],
            "explicit_absence": {"source_id": "one", "date": "2025-10-17"},
        },
    }


def negative_sources():
    return {
        "one": {
            "publisher": "Government",
            "type": "primary",
            "published": "2025-10-17",
        },
        "two": {"publisher": "Independent press", "type": "secondary"},
    }


@pytest.mark.parametrize(
    ("publication", "expected"),
    [("2025-10-17", "high"), ("2025-10-16", "medium"), ("2026-10-18", "medium")],
)
def test_negative_calendar_anniversary(publication, expected):
    record, sources = negative_record(), negative_sources()
    record["check"]["explicit_absence"]["date"] = publication
    sources["one"]["published"] = publication
    assert negative_confidence_limit(record, sources, "2026-10-17") == expected


def test_negative_leap_day():
    record, sources = negative_record(), negative_sources()
    for query in record["check"]["searches"]:
        query["date"] = "2024-02-29"
    record["check"]["explicit_absence"]["date"] = "2023-02-28"
    sources["one"]["published"] = "2023-02-28"
    assert negative_confidence_limit(record, sources, "2024-02-29") == "high"
    sources["one"]["published"] = record["check"]["explicit_absence"]["date"] = (
        "2023-02-27"
    )
    assert negative_confidence_limit(record, sources, "2024-02-29") == "medium"


@pytest.mark.parametrize(
    "missing", ["local_search", "english_search", "individual", "governance", "note", "primary", "date"]
)
def test_negative_requirements(missing):
    record, sources = negative_record(), negative_sources()
    if missing == "local_search":
        record["check"]["searches"][0]["national_or_official"] = False
    elif missing == "english_search":
        record["check"]["searches"].pop()
    elif missing == "individual":
        record["check"]["method"] = "broad_search"
    elif missing == "governance":
        record["check"]["governance_source_ids"] = []
    elif missing == "note":
        record["check"]["governance_note"] = "   "
    elif missing == "primary":
        sources["one"]["type"] = "secondary"
    else:
        sources["one"]["published"] = "2025-10"
    assert negative_confidence_limit(record, sources, "2026-10-17") == (
        "medium" if missing == "date" else "low"
    )


@pytest.mark.parametrize("language", ["en", "en-GB"])
def test_negative_single_primary_source_and_official_english(language):
    record, sources = negative_record(), negative_sources()
    record["source_ids"] = ["one"]
    record["check"].pop("explicit_absence")
    record["check"].pop("independent_source_ids")
    record["check"]["searches"] = [dict(record["check"]["searches"][1], national_or_official=True, language=language)]
    assert negative_confidence_limit(record, sources, "2026-10-17") == "medium"
    record["check"]["searches"][0]["national_or_official"] = False
    assert negative_confidence_limit(record, sources, "2026-10-17") == "low"


def test_negative_independence_metadata_does_not_change_limit():
    record, sources = negative_record(), negative_sources()
    record["check"].pop("explicit_absence")
    record["check"]["independent_source_ids"] = []
    sources["two"]["publisher"] = sources["one"]["publisher"]
    assert negative_confidence_limit(record, sources, "2026-10-17") == "medium"
    record["check"]["independent_source_ids"] = ["one", "two"]
    record["check"].pop("governance_source_ids")
    assert negative_confidence_limit(record, sources, "2026-10-17") == "low"


def test_secondary_absence_statement_cannot_raise_medium_to_high():
    record, sources = negative_record(), negative_sources()
    record["check"]["governance_source_ids"] = ["two"]
    sources["two"].update(type="primary", publisher="Digital ministry")
    sources["one"]["type"] = "secondary"
    assert negative_confidence_limit(record, sources, "2026-10-17") == "medium"


@pytest.mark.parametrize("query", ["", "   "])
def test_negative_blank_query_does_not_count(query):
    record, sources = negative_record(), negative_sources()
    record["check"]["searches"][1]["query"] = query
    assert negative_confidence_limit(record, sources, "2026-10-17") == "low"


def test_current_allocation_overrides_mean(dataset):
    d = strict_dataset(dataset)
    f = d["institutes"][0]["funding"][0]
    f.update(
        amount=29_900_000,
        years=4,
        period="2025-26 to 2028-29",
        annual_amount=7_475_000,
        annual_basis="Mean over four years.",
        annual_basis_code="period_mean",
        annual_profile=[
            {
                "start": "2026-07-01",
                "end": "2027-06-30",
                "amount": 10_500_000,
                "source_ids": ["gb-source"],
            }
        ],
    )
    assert any("current fiscal profile" in e for e in check_method_rules(d))
    f.update(
        annual_basis_code="allocation_current_year",
        annual_amount=10_500_000,
        annual_period={"start": "2026-07-01", "end": "2027-06-30"},
    )
    assert not any(
        "annual" in e for e in check_method_rules(d) if "required claim" not in e
    )
    f["annual_period"]["end"] = "2026-06-30"
    assert any("cover the reference date" in e for e in check_method_rules(d))


def test_mean_must_match_total_and_period(dataset):
    d = strict_dataset(dataset)
    f = d["institutes"][0]["funding"][0]
    f.update(
        amount=10,
        years=4,
        period="2023 to 2026",
        annual_amount=3,
        annual_basis="Mean",
        annual_basis_code="period_mean",
    )
    with pytest.raises(ValueError, match="annual_amount.*disagrees with derived 2.5"):
        materialise_facts(d)
    f["annual_amount"] = 2.5
    assert materialise_facts(d)["institutes"][0]["funding"][0]["annual_amount"] == 2.5


def test_authorities_need_basis_and_commission_list(dataset):
    d = strict_dataset(dataset)
    d["jurisdictions"][0]["eu_member"] = True
    body = d["jurisdictions"][0]["related_bodies"][0]
    body.update(kind="ai_act_authority", designation_state="designated")
    assert any("designation_basis" in e for e in check_method_rules(d))
    assert any("Commission list" in e for e in check_method_rules(d))
    body.update(kind="ai_act_authority", designation_basis="none_yet")
    assert any("enacted basis" in e for e in check_method_rules(d))


def test_unpublished_title_and_partial_check(dataset):
    d = strict_dataset(dataset)
    d["institutes"][0]["people"][0].update(
        role="lead", title_status="unpublished", notes="no formal title published"
    )
    d["institutes"][0]["check"]["partial"] = [
        {"date": "2026-10-17", "scope": "Sources only"}
    ]
    assert check_method_rules(d) == []


def test_strict_dispatch_and_schema(dataset):
    from scripts import build
    from jsonschema import Draft202012Validator
    import json

    d = strict_dataset(dataset)
    Draft202012Validator(build.authored_schema(json.loads(build.SCHEMA.read_text()), strict=False)).validate(d)
    assert build.check_consistency(d, complete=True) == []
    d["institutes"][0]["outputs"][0].pop("attribution")
    assert any(
        "institutional attribution" in e
        for e in build.check_consistency(d, complete=True)
    )


@pytest.mark.parametrize(
    ("section", "key", "value"),
    [
        ("outputs", "attribution", "staff_coauthor"),
        ("agreements", "participation", "government_only"),
        ("agreements", "domestic_interagency", True),
        ("funding", "annual_basis_code", "average"),
        ("people", "title_status", "guessed"),
    ],
)
def test_schema_rejects_invalid_method_fields(dataset, section, key, value):
    from scripts import build
    from jsonschema import Draft202012Validator
    import json

    d = strict_dataset(dataset)
    d["institutes"][0][section][0][key] = value
    errors = list(
        Draft202012Validator(build.authored_schema(json.loads(build.SCHEMA.read_text()), strict=False)).iter_errors(d)
    )
    assert (
        any(
            e.validator == "enum" and list(e.path) == ["institutes", 0, section, 0, key]
            for e in errors
        )
        if key != "domestic_interagency"
        else any(
            e.validator == "const"
            and list(e.path) == ["institutes", 0, section, 0, key]
            for e in errors
        )
    )


def test_negative_confidence_dispatch_and_official_quote(dataset):
    from scripts import build

    d = strict_dataset(dataset)
    d["dataset"]["exchange_rates"] = []
    j = d["jurisdictions"][0]
    j.update(status="none_identified", status_confidence="high", institute_id=None)
    j.pop("timeline")
    j.pop("status_since")
    d["institutes"] = []
    # Use the hand-worked two-publisher record, keeping the original source for roster data.
    r, sources = negative_record(), negative_sources()
    j["check"].update(r["check"])
    j["source_ids"] += r["source_ids"]
    for sid, source in sources.items():
        d["sources"].append(
            dict(
                id=sid,
                url=f"https://example.com/{sid}",
                title="Synthetic",
                language="en",
                accessed="2026-10-17",
                **source,
            )
        )
    d["sources"][0]["excerpts"] = []
    assert any(
        "explicit absence needs" in e for e in build.check_consistency(d, complete=True)
    )
    d["sources"][1]["excerpts"] = [
        {
            "text": "There is no institute and none is planned.",
            "supports": ["/jurisdictions/0/check/explicit_absence", "/jurisdictions/0/summary"],
        }
    ]
    assert build.check_consistency(d, complete=True) == []
    j["check"]["searches"][0]["date"] = "2026-10-18"
    errors = build.check_consistency(d, complete=True)
    assert any("negative confidence exceeds low" in e for e in errors)
    assert any("search is after" in e for e in errors)


def test_mean_requires_inputs_not_quotation_of_derived_amount(dataset):
    d = strict_dataset(dataset)
    f = d["institutes"][0]["funding"][0]
    f.update(
        amount=50,
        years=5,
        period="2024 to 2028",
        annual_amount=10,
        annual_basis="Five-year mean",
        annual_basis_code="period_mean",
        annual_profile=[
            {
                "start": "2024-01-01",
                "end": "2024-12-31",
                "amount": 8,
                "source_ids": ["gb-source"],
            }
        ],
    )
    pointers = required_excerpt_pointers(d)
    assert "/institutes/0/funding/0/annual_amount" not in pointers
    assert {
        "/institutes/0/funding/0/amount",
        "/institutes/0/funding/0/years",
        "/institutes/0/funding/0/period",
    } <= pointers
    assert not any("current fiscal profile" in e for e in check_method_rules(d))


def test_self_peer_missing_codes_and_orphan_first_output(dataset):
    d = strict_dataset(dataset)
    i = d["institutes"][0]
    i["agreements"][0].update(counterparty_type="institute", peer_institute_id=i["id"])
    i["people"][0].pop("title_status")
    i["funding"][0].update(annual_amount=1, annual_basis="Annual")
    i["outputs"] = []
    errors = check_method_rules(d)
    for expected in [
        "identify a peer",
        "leadership needs title_status",
        "annual amount needs annual_basis_code",
    ]:
        assert any(expected in e for e in errors)


def test_legacy_orphan_first_output_is_rejected_by_migration(dataset):
    dataset["institutes"][0]["outputs"] = []
    with pytest.raises(ValueError, match="first_output disagrees with output catalogue"):
        materialise_facts(dataset)


def test_peer_and_authority_positive_contract(dataset):
    d = strict_dataset(dataset)
    other = copy.deepcopy(d["institutes"][0])
    other.update(id="eu-office-test", jurisdiction_id="EU", short_name="EU Synthetic")
    other["agreements"] = []
    d["institutes"].append(other)
    j = copy.deepcopy(d["jurisdictions"][0])
    j.update(id="EU", institute_id=other["id"])
    d["jurisdictions"].append(j)
    d["institutes"][0]["agreements"][0].update(
        counterparty_type="institute", peer_institute_id=other["id"]
    )
    d["jurisdictions"][0]["eu_member"] = True
    body = d["jurisdictions"][0]["related_bodies"][0]
    body.update(kind="ai_act_authority", designation_state="designated", designation_basis="law")
    body["source_ids"].append("eu-ai-act-authorities-2026")
    d["sources"][0]["excerpts"][-1]["supports"] = sorted(required_excerpt_pointers(d)) + [
        f"/jurisdictions/{n}/timeline/{k}/{leaf}" for n in (0, 1) for k in range(len(j["timeline"])) for leaf in ("date", "event")
    ]
    assert check_method_rules(d) == []
    d["institutes"][0]["agreements"][0]["counterparty_type"] = "other"
    assert any("non-institute counterparty" in e for e in check_method_rules(d))


def test_governance_source_must_be_cited_by_record():
    r, sources = negative_record(), negative_sources()
    r["source_ids"] = ["two"]
    assert negative_confidence_limit(r, sources, "2026-10-17") == "low"


@pytest.mark.parametrize("fault", ["uncited", "secondary", "unknown", "no_note", "no_sources", "empty_sources_only"])
def test_governance_metadata_validated_even_on_low_records(dataset, fault):
    d = strict_dataset(dataset)
    j = d["jurisdictions"][0]
    j["status"] = "none_identified"
    j["status_confidence"] = "low"
    j["check"].update(governance_source_ids=["gb-source"], governance_note="AI governance ministry.")
    assert not any("governance" in e for e in check_method_rules(d))
    if fault == "uncited":
        j["source_ids"] = []
    elif fault == "secondary":
        next(s for s in d["sources"] if s["id"] == "gb-source")["type"] = "secondary"
    elif fault == "unknown":
        j["check"]["governance_source_ids"] = ["absent"]
    elif fault == "no_note":
        j["check"]["governance_note"] = " "
    else:
        j["check"]["governance_source_ids"] = []
        if fault == "empty_sources_only":
            j["check"].pop("governance_note")
    assert any("governance" in e for e in check_method_rules(d))


def test_an_event_defined_without_status_effect_is_ignored_by_status_derivation(dataset, monkeypatch):
    from scripts import method_checks
    from scripts.method_checks import status_effect_errors

    import json
    from pathlib import Path

    real = json.loads((Path(__file__).resolve().parents[1] / "data/aisi.json").read_text())
    assert status_effect_errors(real) == []
    monkeypatch.setattr(method_checks, "STATUS_EVENTS", (*method_checks.STATUS_EVENTS, "parliament_step"))
    assert any("parliament_step" in e for e in status_effect_errors(real))
    monkeypatch.undo()
    real["dataset"]["vocabularies"]["timeline_event"]["designated"] = "Wrongly defined. No status effect."
    assert any("designated" in e for e in status_effect_errors(real))


def test_status_note_length_and_sources(dataset):
    d = strict_dataset(dataset)
    j = d["jurisdictions"][0]
    j.update(status_note="The lower house has voted funds; the cabinet has not decided.", status_note_source_ids=list(j["source_ids"][:1]))
    assert not any("status_note" in e for e in check_method_rules(d))
    j["status_note_source_ids"] = ["not-cited-by-the-record"]
    assert any("status_note_source_ids must be among" in e for e in check_method_rules(d))
    j["status_note_source_ids"] = list(j["source_ids"][:1])
    j["status_note"] = " ".join(["word"] * 31) + "."
    assert any("status_note has 31 words" in e for e in check_method_rules(d))


def test_found_text_is_what_the_page_gives_after_its_lead_in():
    record = {"status": "none_identified", "check": {}, "summary": "No qualifying institute identified."}
    assert method_checks.found_text(record) == (None, None)
    record["summary"] += " A 2021 ICT policy names AI."
    assert method_checks.found_text(record) == ("summary", "A 2021 ICT policy names AI.")
    assert method_checks.found_text({**record, "closest_body": {}}) == (None, None)
    assert method_checks.found_text({**record, "institute_id": "xx-institute"}) == (None, None)
    assert method_checks.found_text({**record, "status": "exploring"}) == (None, None)
    record["check"]["why_none"] = "We found no body. What we did find: a strategy (2024)."
    assert method_checks.found_text(record) == ("check.why_none", "a strategy (2024).")
    record["check"]["why_none"] = "We found no body."
    assert method_checks.found_text(record) == (None, None)


@pytest.mark.parametrize("found, negative", [
    ("No national AI strategy was found.", True), ("None reported.", True), ("There is no AI law.", True), ("We found no strategy.", True),
    ("Nothing on AI is on record.", True), ("A 2021 ICT policy names AI.", False), ("Norway funds a centre.", False), ("a National AI Strategy (2024).", False),
])
def test_what_we_did_find_does_not_open_with_a_negative(found, negative):
    assert bool(method_checks.NEGATIVE_OPENING.match(found)) is negative


def test_what_we_did_find_is_checked_only_where_the_page_gives_it():
    def errors(reason, **fields):
        record = {"id": "XX", "status": "none_identified", "check": {"why_none": reason, "governance_source_ids": ["source"]}, **fields}
        return method_checks.found_text_errors(record)
    assert errors("We found no body. What we did find: a strategy (2024).") == []
    assert any("negative" in e for e in errors("We found no body. What we did find: no strategy."))
    assert any("ends at" in e for e in errors("We found no body. What we did find:"))
    assert any("cites no source" in e for e in errors("We found no body. What we did find: a strategy.", check={"why_none": "We found no body. What we did find: a strategy."}))
    assert errors("What we did find: a strategy.", status="exploring") == []
    assert errors("What we did find:", status="exploring") == []
    assert errors("We found no body.") == []
    assert any("negative" in e for e in method_checks.found_text_errors(
        {"id": "XX", "status": "none_identified", "check": {}, "summary": "No qualifying institute identified. No AI strategy was found."}))


def test_a_designated_authority_basis_and_an_authored_finding_need_their_own_quotes():
    bodies = [{"kind": "ai_act_authority", "designation_state": "designated", "designation_basis": "law"},
              {"kind": "ai_act_authority", "designation_state": "proposed", "designation_basis": "none_yet"}]
    j = {"id": "XX", "status": "none_identified", "check": {}, "summary": "No qualifying institute identified. A 2021 ICT policy names AI.", "related_bodies": bodies}
    d = {"jurisdictions": [j], "institutes": []}
    required = method_checks.required_excerpt_pointers(d)
    assert "/jurisdictions/0/related_bodies/0/designation_basis" in required
    assert "/jurisdictions/0/related_bodies/1/designation_basis" not in required
    bodies[0]["designation_basis_by_role"] = {"notifying": "decree"}
    assert "/jurisdictions/0/related_bodies/0/designation_basis_by_role/notifying" in method_checks.required_excerpt_pointers(d)
    assert "/jurisdictions/0/summary" in required
    j["summary"] = "No qualifying institute identified."
    assert "/jurisdictions/0/summary" not in method_checks.required_excerpt_pointers(d)


def test_why_none_belongs_to_a_jurisdiction_without_an_institute_record(dataset):
    d = strict_dataset(dataset)
    j = next(j for j in d["jurisdictions"] if j.get("institute_id"))
    j["check"]["why_none"] = "We found no body tasked with testing advanced AI models."
    assert any("why_none belongs" in e for e in check_method_rules(d))
    j["check"].pop("why_none")
    d["institutes"][0]["check"]["why_none"] = "We found no body tasked with testing advanced AI models."
    assert any("why_none belongs" in e for e in check_method_rules(d))
    d["institutes"][0]["check"].pop("why_none")
    assert not any("why_none" in e for e in check_method_rules(d))


def test_fiscal_profile_without_annual_amount_and_invalid_ranges(dataset):
    d = strict_dataset(dataset)
    f = d["institutes"][0]["funding"][0]
    f["annual_profile"] = [
        {
            "start": "2026-01-01",
            "end": "2026-12-31",
            "amount": 8,
            "source_ids": ["gb-source"],
        }
    ]
    assert any("current fiscal profile" in e for e in check_method_rules(d))
    f["annual_profile"].append(dict(f["annual_profile"][0]))
    assert any("overlapping current" in e for e in check_method_rules(d))
    f["annual_profile"] = [
        {
            "start": "2027-01-01",
            "end": "2026-12-31",
            "amount": 8,
            "source_ids": ["gb-source"],
        }
    ]
    assert any("invalid fiscal profile" in e for e in check_method_rules(d))


def test_all_new_evidence_shapes_and_orphan_basis(dataset):
    from scripts import build
    from jsonschema import Draft202012Validator
    import json

    d = materialise_facts(strict_dataset(dataset))
    check = d["jurisdictions"][0]["check"]
    check.update(negative_record()["check"])
    check.update(
        partial=[{"date": "2026-10-17", "scope": "Source excerpts"}],
        language_note="French query",
        independence_note="Separate evidence origins",
    )
    i = d["institutes"][0]
    i["funding"][0].update(
        annual_amount=1,
        annual_basis="Current year",
        annual_basis_code="allocation_current_year",
        annual_period={"start": "2026-01-01", "end": "2026-12-31"},
        annual_profile=[
            {
                "start": "2026-01-01",
                "end": "2026-12-31",
                "amount": 1,
                "source_ids": ["gb-source"],
            }
        ],
    )
    i["agreements"][0].update(
        counterparty_type="institute", peer_institute_id="eu-ai-office"
    )
    body = d["jurisdictions"][0]["related_bodies"][0]
    body.update(
        kind="ai_act_authority",
        designation_state="designated",
        designation_basis="law",
        designation_note="National law takes precedence",
    )
    validator = Draft202012Validator(json.loads(build.SCHEMA.read_text()))
    validator.validate(d)
    i["funding"][0].pop("annual_amount")
    assert any(e.validator == "dependentRequired" for e in validator.iter_errors(d))
    i["funding"][0]["annual_amount"] = None
    assert any(e.validator == "type" for e in validator.iter_errors(d))


def test_current_allocation_needs_period_and_non_eu_authority(dataset):
    d = strict_dataset(dataset)
    f = d["institutes"][0]["funding"][0]
    f.pop("annual_period")
    f.update(
        annual_amount=1,
        annual_basis="Current",
        annual_basis_code="allocation_current_year",
    )
    assert any("cover the reference date" in e for e in check_method_rules(d))
    body = d["jurisdictions"][0]["related_bodies"][0]
    body.update(kind="ai_act_authority", designation_basis="law", designation_state="designated")
    assert not any("Commission list" in e for e in check_method_rules(d))


@pytest.mark.parametrize("state", ["in_force", "foreseen"])
@pytest.mark.parametrize("leaf", ["type", "state"])
def test_none_found_legal_basis_requires_each_exact_leaf_quote(dataset, state, leaf):
    d = strict_dataset(dataset)
    d["institutes"][0]["legal_basis"].update(type="none_found", state=state)
    pointer = f"/institutes/0/legal_basis/{leaf}"
    assert pointer in required_excerpt_pointers(d)
    assert check_method_rules(d) == []
    pointers = d["sources"][0]["excerpts"][0]["supports"]
    pointers.remove(pointer)
    pointers.append("/institutes/0/legal_basis")
    assert f"required claim has no excerpt: {pointer}" in check_method_rules(d)


def test_omitted_legal_basis_has_no_required_claim(dataset):
    d = strict_dataset(dataset)
    d["institutes"][0].pop("legal_basis")
    pointers = d["sources"][0]["excerpts"][0]["supports"]
    pointers.remove("/institutes/0/legal_basis/type")
    pointers.remove("/institutes/0/legal_basis/state")
    assert not any(
        p.startswith("/institutes/0/legal_basis/") for p in required_excerpt_pointers(d)
    )
    assert check_method_rules(d) == []


def test_each_published_fiscal_allocation_needs_exact_amount_quote(dataset):
    d = strict_dataset(dataset)
    d["institutes"][0]["funding"][0]["annual_profile"] = [
        {
            "start": "2024-01-01",
            "end": "2024-12-31",
            "amount": 8,
            "source_ids": ["gb-source"],
        },
        {
            "start": "2025-01-01",
            "end": "2025-12-31",
            "amount": 9,
            "source_ids": ["gb-source"],
        },
    ]
    expected = {
        "/institutes/0/funding/0/annual_profile/0/amount",
        "/institutes/0/funding/0/annual_profile/1/amount",
    }
    assert expected <= required_excerpt_pointers(d)
    supports = d["sources"][0]["excerpts"][0]["supports"]
    supports.append("/institutes/0/funding/0/annual_profile")
    assert {f"required claim has no excerpt: {p}" for p in expected} <= set(
        check_method_rules(d)
    )
    supports.extend(expected)
    assert check_method_rules(d) == []


@pytest.mark.parametrize("currency", ["USD", "GBP"])
@pytest.mark.parametrize("period_mean", [False, True])
def test_usd_estimate_needs_input_quotes_not_a_quote_of_the_result(
    dataset, currency, period_mean
):
    d = strict_dataset(dataset)
    funding = d["institutes"][0]["funding"][0]
    annual_amount = 10 if currency == "USD" else 8
    funding.update(amount=annual_amount, currency=currency, annual_amount=annual_amount,
                   annual_basis="Stated annual allocation.", annual_basis_code="other", eur_per_year_est=10)
    supports = d["sources"][0]["excerpts"][0]["supports"]
    if period_mean:
        funding.update(
            amount=annual_amount * 4,
            years=4,
            period="2023 to 2026",
            annual_amount=annual_amount,
            annual_basis="Mean over four years.",
            annual_basis_code="period_mean",
        )
        supports.extend(
            ["/institutes/0/funding/0/years", "/institutes/0/funding/0/period"]
        )
    pointer = "/institutes/0/funding/0/eur_per_year_est"
    assert pointer not in required_excerpt_pointers(d)
    if not period_mean:
        annual_pointer = "/institutes/0/funding/0/annual_amount"
        assert check_method_rules(d) == [f"required claim has no excerpt: {annual_pointer}"]
        supports.append(annual_pointer)
    assert check_method_rules(d) == []
    supports.remove("/institutes/0/funding/0/amount")
    assert check_method_rules(d) == ["required claim has no excerpt: /institutes/0/funding/0/amount"]


def test_temporary_method_revision_is_not_in_released_schema(dataset):
    from scripts import build
    from jsonschema import Draft202012Validator
    import json

    dataset["dataset"]["method_revision"] = 2
    errors = list(
        Draft202012Validator(build.authored_schema(json.loads(build.SCHEMA.read_text()), strict=False)).iter_errors(dataset)
    )
    assert any(
        e.validator == "additionalProperties" and "method_revision" in e.message
        for e in errors
    )


def test_historical_check_date_basis_schema(dataset):
    import json

    from jsonschema import Draft202012Validator
    from scripts import build

    data = strict_dataset(dataset)
    data["jurisdictions"][0]["check"]["last_checked_basis"] = "historical_upper_bound"
    schema = build.authored_schema(json.loads(build.SCHEMA.read_text()), strict=False)
    validator = Draft202012Validator(
        schema, format_checker=Draft202012Validator.FORMAT_CHECKER
    )
    assert not list(validator.iter_errors(data))
    data["jurisdictions"][0]["check"]["last_checked_basis"] = "guessed"
    assert any(
        list(e.absolute_path)[-1] == "last_checked_basis"
        for e in validator.iter_errors(data)
    )


@pytest.mark.parametrize("jurisdiction_id,eu_member", [("DE", True), ("NO", False)])
def test_authority_cannot_escape_checks_by_removing_designation_metadata(dataset, jurisdiction_id, eu_member):
    d = strict_dataset(dataset)
    j = d["jurisdictions"][0]
    j.update(id=jurisdiction_id, eu_member=eu_member)
    body = j["related_bodies"][0]
    body.update(kind="ai_act_authority", designation_state="designated",
                designation_basis="law", authority_roles=["market_surveillance"])
    body["source_ids"].append("eu-ai-act-authorities-2026")
    for key in ("designation_state", "designation_basis", "authority_roles"):
        body.pop(key)
    body["source_ids"].remove("eu-ai-act-authorities-2026")
    errors = check_method_rules(d)
    for required in ("designation_basis", "Commission list"):
        assert any(required in error for error in errors)


def test_all_related_body_kinds_cannot_be_omitted(dataset):
    import json
    from jsonschema import Draft202012Validator
    from scripts import build

    d = strict_dataset(dataset)
    for j in d["jurisdictions"]:
        for body in j.get("related_bodies", []):
            body.pop("kind")
    validator = Draft202012Validator(build.authored_schema(json.loads(build.SCHEMA.read_text()), strict=False))
    assert any(e.validator == "required" and "kind" in e.message for e in validator.iter_errors(d))
    assert any("related body needs kind" in e for e in check_method_rules(d))


@pytest.mark.parametrize("field,value", [
    ("designation_state", "designated"),
    ("designation_basis", "law"),
    ("designation_basis_by_role", {"notifying": "law"}),
    ("authority_roles", ["market_surveillance"]),
    ("designation_note", "National allocation unresolved."),
])
def test_other_body_cannot_carry_authority_metadata(dataset, field, value):
    import json
    from jsonschema import Draft202012Validator
    from scripts import build

    d = strict_dataset(dataset)
    d["jurisdictions"][0]["related_bodies"][0][field] = value
    validator = Draft202012Validator(build.authored_schema(json.loads(build.SCHEMA.read_text()), strict=False))
    assert list(validator.iter_errors(d))
    assert any("authority metadata requires" in e for e in check_method_rules(d))


@pytest.mark.parametrize("state,by_role,fault", [
    ("designated", {"notifying": "decree"}, None),
    ("designated", {"notifying": "law"}, "repeats designation_basis"),
    ("designated", {"single_point_of_contact": "decree"}, "not designated for"),
    ("proposed", {"notifying": "decree"}, "not designated for"),
])
def test_a_basis_by_role_names_a_role_held_and_another_basis(dataset, state, by_role, fault):
    d = strict_dataset(dataset)
    d["jurisdictions"][0]["related_bodies"][0].update(kind="ai_act_authority", designation_state=state, designation_basis="law",
                                                      authority_roles=["market_surveillance", "notifying"], designation_basis_by_role=by_role)
    errors = [e for e in check_method_rules(d) if "designation_basis_by_role " in e]
    assert not errors if fault is None else any(fault in e for e in errors)


def test_first_output_uses_first_eligible_institute_credit(dataset):
    d = strict_dataset(dataset)
    outputs = d["institutes"][0]["outputs"]
    outputs[0]["credited_from"] = "2025-01"
    d["sources"].append({**copy.deepcopy(d["sources"][0]), "id": "second-source", "url": "https://example.org/second-report", "output_lineage": "second-report"})
    d["sources"][-1]["excerpts"][0]["supports"] = ["/institutes/0/outputs/1/credited_from"]
    outputs.append({**outputs[0], "lineage": "second-report", "date": "2024-12", "credited_from": "2024-12", "source_ids": ["second-source"]})
    d["jurisdictions"][0]["timeline"][-1]["date"] = "2024-12"
    d["jurisdictions"][0]["timeline"][-1]["output_lineage"] = "second-report"
    d["jurisdictions"][0]["timeline"][-1]["source_ids"].append("second-source")
    supports = d["sources"][0]["excerpts"][0]["supports"]
    supports.extend(["/institutes/0/outputs/0/credited_from", "/institutes/0/outputs/1/credited_from"])
    assert check_method_rules(d) == []
    supports.remove("/institutes/0/outputs/0/credited_from")
    assert "required claim has no excerpt: /institutes/0/outputs/0/credited_from" in check_method_rules(d)
    supports.append("/institutes/0/outputs/0/credited_from")
    outputs[0]["credited_from"] = "2024-09"
    assert any("credit cannot precede" in e for e in check_method_rules(d))


def test_shared_lineage_must_retain_one_publication_date(dataset):
    d = strict_dataset(dataset)
    second = copy.deepcopy(d["institutes"][0])
    second["id"] = "second-institute"
    second["outputs"][0]["date"] = "2024-11"
    d["institutes"].append(second)
    assert any("shared output lineage" in e for e in check_method_rules(d))


def test_authority_may_leave_designation_state_unresolved(dataset):
    d = strict_dataset(dataset)
    body = d["jurisdictions"][0]["related_bodies"][0]
    body.update(kind="ai_act_authority", designation_basis="none_yet")
    assert "designation_state" not in body
    assert check_method_rules(d) == []


# Primary sources for status changes (rule status-evidence): errors, except the listed accepted exceptions.


def flagged(d):
    return [f"primary source {line}" for *_, line in primary_source_flags(d)]


def press_source(d, supports):
    """A secondary (press) account of the designation, as the only citation on that event."""
    d["sources"].append({
        "id": "gb-press", "origin": "GB", "url": "https://press.example.org/institute", "title": "Press report",
        "publisher": "Test newspaper", "type": "secondary", "language": "en", "accessed": "2026-10-17",
        "excerpts": [{"text": "Government sets up institute", "supports": supports}],
    })
    d["jurisdictions"][0]["source_ids"].append("gb-press")
    d["jurisdictions"][0]["timeline"][1]["source_ids"] = ["gb-press"]


def test_primary_excerpts_on_every_status_event_raise_no_warning(dataset):
    d = strict_dataset(dataset)
    assert flagged(d) == []


def test_status_with_only_a_press_source_is_an_error(dataset):
    d = strict_dataset(dataset)
    supports = d["sources"][0]["excerpts"][0]["supports"]
    for leaf in ("date", "event"):
        supports.remove(f"/jurisdictions/0/timeline/1/{leaf}")
    press_source(d, ["/jurisdictions/0/timeline/1/date", "/jurisdictions/0/timeline/1/event"])
    assert flagged(d) == [
        "primary source [no primary source cited] GB act (designated, 2024; sets the current status, established, at high confidence; sets gb-test's established date): cites gb-press (secondary)"
    ]
    assert [e for e in check_method_rules(d) if "status evidence" in e] == [
        "status evidence (rule status-evidence) [no primary source cited] GB act (designated, 2024; sets the current status, "
        "established, at high confidence; sets gb-test's established date): cites gb-press (secondary)"
    ]


def test_cited_primary_source_must_bind_the_date_and_the_act(dataset):
    d = strict_dataset(dataset)
    supports = d["sources"][0]["excerpts"][0]["supports"]
    supports.remove("/jurisdictions/0/timeline/0/date")
    assert flagged(d) == [
        "primary source [primary excerpt misses a leaf] GB plan (commitment, 2023; sets gb-test's announced date): "
        "no primary excerpt binds its date"
    ]
    supports.remove("/jurisdictions/0/timeline/0/event")
    supports.append("/jurisdictions/0/timeline/0/description")
    assert flagged(d) == [
        "primary source [primary source cited, no primary excerpt bound] GB plan (commitment, 2023; "
        "sets gb-test's announced date): no primary excerpt binds its date or event"
    ]
    # A secondary excerpt on the same leaves does not count, even when a primary source is cited too.
    press_source(d, ["/jurisdictions/0/timeline/0/date", "/jurisdictions/0/timeline/0/event"])
    d["jurisdictions"][0]["timeline"][1]["source_ids"] = ["gb-source"]
    d["jurisdictions"][0]["timeline"][0]["source_ids"] = ["gb-source", "gb-press"]
    assert [w.split("]")[0] for w in flagged(d)] == ["primary source [primary source cited, no primary excerpt bound"]


def test_a_primary_source_published_on_the_act_date_carries_the_date(dataset):
    d = strict_dataset(dataset)
    d["sources"][0]["excerpts"][0]["supports"].remove("/jurisdictions/0/timeline/0/date")
    event = d["jurisdictions"][0]["timeline"][0]
    d["sources"][0]["published"] = event["date"]
    assert flagged(d) == []
    # The same year at a finer precision is not the act's date.
    d["sources"][0]["published"] = event["date"] + "-05"
    assert [w.split("]")[0] for w in flagged(d)] == ["primary source [primary excerpt misses a leaf"]
    # Nor does a secondary source published that day carry it.
    press_source(d, [])
    d["jurisdictions"][0]["timeline"][1]["source_ids"] = ["gb-source"]
    event["source_ids"] = ["gb-source", "gb-press"]
    d["sources"][-1]["published"] = event["date"]
    assert [w.split("]")[0] for w in flagged(d)] == ["primary source [primary excerpt misses a leaf"]


def test_launch_needs_a_primary_date_and_other_milestones_are_not_checked(dataset):
    d = strict_dataset(dataset)
    timeline = d["jurisdictions"][0]["timeline"]
    timeline += [{**timeline[1], "id": "start", "event": "launched"}, {**timeline[1], "id": "remit", "event": "mandate_changed"}]
    assert flagged(d) == [
        "primary source [primary source cited, no primary excerpt bound] GB start (launched, 2024; no status effect): "
        "no primary excerpt binds its date"
    ]
    d["sources"][0]["excerpts"][0]["supports"].append("/jurisdictions/0/timeline/3/date")
    assert flagged(d) == []


def press_only_event(d):
    supports = d["sources"][0]["excerpts"][0]["supports"]
    for leaf in ("date", "event"):
        supports.remove(f"/jurisdictions/0/timeline/1/{leaf}")
    press_source(d, ["/jurisdictions/0/timeline/1/date", "/jurisdictions/0/timeline/1/event"])
    d["jurisdictions"][0]["timeline"][1]["source_ids"] = ["gb-source", "gb-press"]  # gb-source still quotes its description


def test_a_listed_exception_with_an_access_note_is_a_warning_not_an_error(dataset):
    d = strict_dataset(dataset)
    press_only_event(d)
    exceptions = {("GB", "act"): "gb-press"}
    assert primary_source_errors(d, exceptions) == [
        "status evidence: accepted exception GB act needs its cited source gb-press with an access note saying what was tried"
    ]
    d["sources"][-1]["access_note"] = "No government text was found on the ministry's site."
    assert primary_source_errors(d, exceptions) == []
    assert [w.split("]")[0] for w in primary_source_warnings(d, exceptions)] == ["primary source [accepted exception"]


def test_a_stale_exception_is_an_error(dataset):
    d = strict_dataset(dataset)
    assert primary_source_errors(d, {("GB", "act"): "gb-source"}) == [
        "status evidence: accepted exception GB act is no longer flagged; remove it from PRIMARY_SOURCE_EXCEPTIONS"
    ]
    # An entry for a jurisdiction the data does not hold, as in this fixture, is not checked.
    assert primary_source_errors(d, {("KR", "kr-2024-05-22-commitment"): "kr-inews24-2024"}) == []


def test_a_check_that_cannot_run_is_an_error_not_a_pass(dataset):
    d = strict_dataset(dataset)
    d["jurisdictions"][0]["timeline"][0]["date"] = "2023-02-30"
    assert [e.split(" (")[0] for e in primary_source_errors(d)] == ["status evidence: not checked"]


def test_accepted_exceptions_reach_the_report_without_failing(dataset, monkeypatch, tmp_path_factory, capsys):
    press_only_event(dataset)
    dataset["sources"][-1]["access_note"] = "No government text was found on the ministry's site."
    monkeypatch.setattr(method_checks, "PRIMARY_SOURCE_EXCEPTIONS", {("GB", "act"): "gb-press"})
    write_json(build.DATA, dataset)
    report = tmp_path_factory.mktemp("report")
    monkeypatch.setattr(sys, "argv", ["build.py", "--check", "--report-dir", str(report)])
    build.main()
    assert "is valid" in capsys.readouterr().out
    assert "primary source [accepted exception] GB act" in (report / build.RELEASE_WARNINGS).read_text()


# Unquoted claims (the blind sample of 14 November 2026): warnings only, a count per kind.


def test_quoted_fixture_has_no_unquoted_claims(dataset):
    d = strict_dataset(dataset)
    assert unquoted_claims(d) == dict.fromkeys(UNQUOTED_KINDS, [])
    assert unquoted_warnings(unquoted_claims(d)) == []


def test_a_european_related_body_with_no_source_is_an_error(dataset):
    d = strict_dataset(dataset)
    body = {"id": "test-unsourced", "name": "Unsourced centre", "kind": "other", "counts_as_aisi": False, "role": "It advises on AI."}
    d["jurisdictions"][0]["related_bodies"].append(body)
    assert "GB related body 'Unsourced centre': cites no source (Europe scope)" in check_method_rules(d)
    d["jurisdictions"][0]["europe_scope"] = False
    assert not [e for e in check_method_rules(d) if "cites no source" in e]


def test_related_body_with_no_source_is_flagged_once(dataset):
    # The Maldives case: a body named as current lead in its role, with no source at all.
    d = strict_dataset(dataset)
    d["jurisdictions"][0]["related_bodies"].append({
        "id": "test-dissolved", "name": "Dissolved centre (planned)", "kind": "other", "counts_as_aisi": False,
        "role": "It is reported to lead the AI masterplan.",
    })
    found = unquoted_claims(d)
    assert found["related body with no source"] == ["GB Dissolved centre (planned)"]
    assert [kind for kind, items in found.items() if items] == ["related body with no source"]
    assert unquoted_warnings(found) == [
        "unquoted [related body with no source]: 1 (first: GB Dissolved centre (planned)); "
        "full list in unquoted-claims.md beside the release warnings"
    ]


def test_cited_body_needs_excerpts_on_its_role_stage_and_designation(dataset):
    d = strict_dataset(dataset)
    body = d["jurisdictions"][0]["related_bodies"][0]
    supports = d["sources"][0]["excerpts"][0]["supports"]
    supports.remove("/jurisdictions/0/related_bodies/0/role")
    body.update(name="Synthetic regulator (proposed)", designation_state="proposed")
    found = unquoted_claims(d)
    assert found["related body role with no excerpt"] == ["GB Synthetic regulator (proposed)"]
    assert found["stage in a body's name with no excerpt on the name"] == ["GB Synthetic regulator (proposed)"]
    assert found["AI Act authority designation_state with no excerpt"] == ["GB Synthetic regulator (proposed) (proposed)"]
    supports += [f"/jurisdictions/0/related_bodies/0/{leaf}" for leaf in ("role", "name", "designation_state")]
    assert not any(unquoted_claims(d).values())


def test_notes_without_an_excerpt_count_their_checkable_sentences(dataset):
    d = strict_dataset(dataset)
    d["jurisdictions"][0]["notes"] = "The NCIT leads the plan since January 2026. It is well regarded."
    found = unquoted_claims(d)["free text with no excerpt"]
    assert found == ["jurisdictions[].notes: GB (1 checkable sentences)"]
    assert unquoted_warnings({"free text with no excerpt": found}) == [
        "unquoted [free text with no excerpt]: 1 leaves, 1 sentences in them with a date, figure or named body "
        "(jurisdictions[].notes 1); full list in unquoted-claims.md beside the release warnings"
    ]
    # A bound excerpt clears the whole leaf; whether it carries every sentence is left to review.
    d["sources"][0]["excerpts"][0]["supports"].append("/jurisdictions/0/notes")
    assert unquoted_claims(d)["free text with no excerpt"] == []


def test_unquoted_counts_reach_the_report_without_failing(dataset, monkeypatch, tmp_path_factory, capsys):
    dataset["sources"][0]["excerpts"][0]["supports"].remove("/jurisdictions/0/related_bodies/0/role")
    write_json(build.DATA, dataset)
    report = tmp_path_factory.mktemp("report")
    monkeypatch.setattr(sys, "argv", ["build.py", "--check", "--report-dir", str(report)])
    build.main()  # a warning never fails validation
    assert "is valid" in capsys.readouterr().out
    assert "unquoted [related body role with no excerpt]: 1 (first: GB Synthetic regulator)" in (report / build.RELEASE_WARNINGS).read_text()
    assert "## related body role with no excerpt (1)\n\n- GB Synthetic regulator\n" in (report / UNQUOTED_REPORT).read_text()


@pytest.fixture
def minimal_method_data():
    return {
        "dataset": {"as_of": "2026-10-17", "method": []},
        "jurisdictions": [],
        "institutes": [],
        "sources": [],
    }


@pytest.fixture(params=["selector", "facts"])
def broken_method_view(minimal_method_data, request):
    d = minimal_method_data
    if request.param == "selector":
        d["sources"] = [{"id": "source", "excerpts": [{
            "text": "Synthetic excerpt.",
            "supports": [["jurisdictions", {"id": "missing"}, "summary"]],
        }]}]
        cause = "ValueError: selector {'id': 'missing'} matched 0 records"
    else:
        d["jurisdictions"] = [{"id": "GB", "timeline": None}]
        cause = "TypeError: 'NoneType' object is not iterable"
    return d, cause


@pytest.mark.parametrize("check", [
    materialised_view, unquoted_items, migrated_unquoted_errors,
    unquoted_claims, primary_source_flags, primary_source_warnings,
])
def test_unavailable_view_raises_with_cause(broken_method_view, check):
    d, cause = broken_method_view
    with pytest.raises(ValueError) as raised:
        check(d)
    assert str(raised.value) == f"cannot build materialised view ({cause})"
    assert raised.value.__cause__ is not None


def test_unavailable_view_blocks_method_rules(broken_method_view):
    d, cause = broken_method_view
    assert check_method_rules(d) == [
        f"authored facts or references: cannot build materialised view ({cause})"
    ]
    assert primary_source_errors(d) == [
        f"status evidence: not checked (ValueError: cannot build materialised view ({cause}))"
    ]


def test_unavailable_primary_source_flags_block_method_rules(minimal_method_data, monkeypatch):
    assert check_method_rules(minimal_method_data) == []
    def unavailable(d):
        raise ValueError("cannot build materialised view (KeyError: 'x')")
    monkeypatch.setattr(method_checks, "primary_source_flags", unavailable)
    assert check_method_rules(minimal_method_data) == [
        "status evidence: not checked (ValueError: cannot build materialised view (KeyError: 'x'))"
    ]


def test_strings_in_a_list_under_a_free_text_key_are_checked(dataset):
    d = strict_dataset(dataset)
    d["institutes"][0]["staffing_model"]["notes"] = ["The Ministry funds it from 2026."]
    assert unquoted_claims(d)["free text with no excerpt"] == ["institutes[].staffing_model.notes[]: gb-test (1 checkable sentences)"]


def test_appropriation_marker_needs_a_one_off_with_its_fiscal_year_and_a_quotation(dataset):
    """A one-off allocation whose source names its appropriation's fiscal year (schema funding.appropriation): a
    period alone is not the marker, so the marker needs the year in period, the year's dates and a bound quotation."""
    marked = {"id": "f-jp", "kind": "one_off", "period": "FY2025 supplementary",
              "appropriation": {"term": "supplementary_budget", "fiscal_year": "FY2025"},
              "annual_period": {"start": "2025-04-01", "end": "2026-03-31"}}
    assert method_checks.appropriation_errors("jp", marked) == []
    assert method_checks.appropriation_errors("jp", {k: v for k, v in marked.items() if k != "appropriation"}) == []
    assert any("only a one_off" in e for e in method_checks.appropriation_errors("jp", {**marked, "kind": "annual"}))
    assert any("must appear in period" in e for e in method_checks.appropriation_errors("jp", {**marked, "period": "FY2025-26 supplementary"}))
    assert any("annual_period" in e for e in method_checks.appropriation_errors("jp", {k: v for k, v in marked.items() if k != "annual_period"}))
    for period in ("FY2025/26 supplementary", "FY2025–26 supplementary"):
        assert any("must appear in period" in e for e in method_checks.appropriation_errors("jp", {**marked, "period": period}))
    for start, end in (("2025-04-01", "2027-03-31"), ("2025-04-01", "2025-04-02"), ("2025-04-01", "2026-04-01")):
        assert any("one whole fiscal year" in e for e in method_checks.appropriation_errors("jp", {**marked, "annual_period": {"start": start, "end": end}}))
    assert any("does not name" in e for e in method_checks.appropriation_errors("jp", {**marked, "annual_period": {"start": "2030-04-01", "end": "2031-03-31"}}))
    us = {**marked, "period": "FY2025 enacted", "annual_period": {"start": "2024-10-01", "end": "2025-09-30"}}
    assert method_checks.appropriation_errors("us", us) == []  # a fiscal year named by the year it ends in
    split = {**marked, "period": "FY2025-26 supplementary", "appropriation": {"term": "supplementary_budget", "fiscal_year": "FY2025-26"}}
    assert method_checks.appropriation_errors("gb", split) == []
    assert any("does not name" in e for e in method_checks.appropriation_errors("gb", {**split, "period": "FY2025-27", "appropriation": {"term": "supplementary_budget", "fiscal_year": "FY2025-27"}}))
    d = copy.deepcopy(dataset)
    institute = d["institutes"][0]
    institute.setdefault("funding", []).append({**marked, "description": "JPY 8.8bn", "source_ids": [institute["source_ids"][0]],
                                                 "confidence": "high", "commitment": "adopted", "coverage": "whole_institute"})
    k = len(institute["funding"]) - 1
    assert {f"/institutes/0/funding/{k}/appropriation/term", f"/institutes/0/funding/{k}/appropriation/fiscal_year"} <= required_excerpt_pointers(d)
