"""jurisdictions[].function_coverage: the shape, its checks, each with its mutation, and the citations the page reads."""

import copy
import json

import pytest
from jsonschema import Draft202012Validator

from scripts import build, published
from scripts.claim_checks import body_names, check_claims, check_coverage, coverage_codes
from scripts.references import authored_schema, stable_selector, support_pointer
from scripts.row_checks import check_websites

SCHEMA = json.loads(build.SCHEMA.read_text())
GROUPS = {"model_testing": "Testing and science", "convening": "Ecosystem", "policy_advice": "Informing government", "certification": "Rules"}
VOCABULARY = {code: {"label": code, "short": code, "definition": "Synthetic test.", "summary": "Explains the function.", "group": group}
              for code, group in GROUPS.items()}
CELL = "/jurisdictions/1/function_coverage/cells"


@pytest.fixture
def covered(dataset):
    d = copy.deepcopy(dataset)
    d["dataset"]["vocabularies"]["function"] = copy.deepcopy(VOCABULARY)
    # The shared fixture's one state has an institute; the field is for a state without one.
    with_institute = d["jurisdictions"][0]
    state = {k: copy.deepcopy(with_institute[k]) for k in ("kind", "population", "gdp", "region", "check", "source_ids", "related_bodies")}
    state.update(europe_scope=False, id="FR", name="Second synthetic state", eu_member=True, status="exploring", status_since="2024", status_confidence="high", summary="A synthetic plan is explored.",
                 timeline=[{**copy.deepcopy(with_institute["timeline"][0]), "id": "explored", "event": "exploration_started", "date": "2024"}])
    state["check"]["passes"] = [{"date": "2026-10-17", "languages": ["en"], "places": ["web search"], "fields": ["functions"]}]
    d["jurisdictions"].append(state)
    related = state["related_bodies"][0]
    named = {"id": "bodies-" + "1" * 32, "body_id": "test-regulator", "basis": "mandate", **{k: related[k] for k in ("name", "name_en") if k in related}}
    state["function_coverage"] = {"date": "2026-10-17", "cells": [
        {"code": "model_testing", "bodies": [], "searched": "The body's founding act.", "source_ids": []},
        {"code": "policy_advice", "bodies": [named, {"id": "bodies-" + "2" * 32, "name": "Synthetic Council", "short": "SC", "basis": "activity", "note": "It advises on research funding."}],
         "note": "It advises on digital policy.", "source_ids": ["gb-source"]},
        {"code": "certification", "bodies": [], "searched": "The national AI law.", "source_ids": []},
    ]}
    d["sources"][0]["excerpts"] += [
        {"text": "The state explores an institute.", "supports": ["/jurisdictions/1/timeline/0/date", "/jurisdictions/1/timeline/0/event", "/jurisdictions/1/timeline/0/news", "/jurisdictions/1/status", "/jurisdictions/1/status_since", "/jurisdictions/1/summary"]},
        {"text": "The regulator advises the government.", "supports": [f"{CELL}/1/bodies/0/name"]},
        {"text": "The council advises the government.", "supports": [f"{CELL}/1/bodies/1/name"]},
        {"text": "Advice on digital policy.", "supports": [f"{CELL}/1/note"]},
        {"text": "The council advises on research funding.", "supports": [f"{CELL}/1/bodies/1/note"]},
    ]
    assert shape_errors(d) == []
    assert build.check_consistency(d, require_roster=False, complete=True) == []
    return d


def shape_errors(d):
    validator = Draft202012Validator(authored_schema(SCHEMA), format_checker=Draft202012Validator.FORMAT_CHECKER)
    return [e.message for e in validator.iter_errors(d)]


def cells(d):
    return d["jurisdictions"][1]["function_coverage"]["cells"]


def unbind(d, pointer):
    for e in d["sources"][0]["excerpts"]:
        e["supports"] = [p for p in e["supports"] if p != pointer]
    d["sources"][0]["excerpts"] = [e for e in d["sources"][0]["excerpts"] if e["supports"]]


def test_codes_leave_out_the_ecosystem_group_and_retired_codes():
    vocabulary = copy.deepcopy(VOCABULARY)
    vocabulary["certification"].update(deprecated=True, replaced_by=["policy_advice"])
    assert coverage_codes({"function": VOCABULARY}) == ["model_testing", "policy_advice", "certification"]
    assert coverage_codes({"function": vocabulary}) == ["model_testing", "policy_advice"]


def test_each_body_carries_its_own_citations(covered):
    other = copy.deepcopy(covered["sources"][0])
    other.update(id="gb-second", url="https://example.org/second", excerpts=[e for e in other["excerpts"] if f"{CELL}/1/bodies/1/name" in e["supports"]])
    unbind(covered, f"{CELL}/1/bodies/1/name")
    covered["sources"].append(other)
    cells(covered)[1]["source_ids"].append("gb-second")
    bodies = build.export_dataset(covered)["jurisdictions"][1]["function_coverage"]["cells"][1]["bodies"]
    assert [b["citations"]["name"] for b in bodies] == [["gb-source"], ["gb-second"]]


def test_selectors_are_stable(covered):
    selector = ["jurisdictions", {"id": "FR"}, "function_coverage", "cells", {"code": "policy_advice"}, "bodies", {"id": "bodies-" + "2" * 32}, "name"]
    assert stable_selector(covered, f"{CELL}/1/bodies/1/name") == selector
    assert support_pointer(covered, selector) == f"{CELL}/1/bodies/1/name"


CHECKS = {
    "the state's own institute": (lambda d: (d["jurisdictions"][1].update(institute_id="gb-test"), cells(d)[1]["bodies"][1].update(name="Synthetic institute")),
                                  "'Synthetic institute' is the state's own institute"),
    "the institute by its short name": (lambda d: (d["jurisdictions"][1].update(institute_id="gb-test"), cells(d)[1]["bodies"][1].update(short="UK Synthetic")),
                                        "'Synthetic Council' is the state's own institute"),
    "a missing cell": (lambda d: cells(d).pop(), "cells are one per current function code"),
    "an Ecosystem code": (lambda d: cells(d)[2].update(code="convening"), "cells are one per current function code"),
    "cells out of order": (lambda d: cells(d).insert(0, cells(d).pop()), "cells are one per current function code"),
    "a body not related": (lambda d: cells(d)[1]["bodies"][0].update(body_id="nobody"), "body_id 'nobody' is not a related body"),
    "two names for one body": (lambda d: cells(d)[1]["bodies"][0].update(name="Another name"), "differs from the name or name_en of related body"),
    "a body named twice": (lambda d: cells(d)[1]["bodies"][1].update(name=cells(d)[1]["bodies"][0]["name"]), "a body is named twice"),
    "two sentences in a note": (lambda d: cells(d)[1].update(note="It advises. It also plans."), "note is one sentence"),
    "two sentences in a body's note": (lambda d: cells(d)[1]["bodies"][1].update(note="It advises. It also plans."), "'Synthetic Council' note is one sentence"),
    "a note opening on a verb": (lambda d: cells(d)[1].update(note="Is to advise the government."), "note opens with ['Is'], not with its subject"),
    "a body's note opening on a verb": (lambda d: cells(d)[1]["bodies"][1].update(note="Advises the government."), "'Synthetic Council' note opens with ['Advises']"),
    "a limit to EU institutions without its reach": (lambda d: (d["jurisdictions"][1].update(id="EU"), cells(d)[1]["bodies"][1].update(note="It advises the EU's own institutions.")), "the note on 'Synthetic Council' limits it to EU institutions"),
    "a limit to EU institutions with another reach": (lambda d: (d["jurisdictions"][1].update(id="EU"), d["dataset"]["vocabularies"].update(body_reach={"moon": {"label": "for the moon only", "definition": "Synthetic."}}),
                                                                cells(d)[1]["bodies"][1].update(note="It advises EU institutions.", reach="moon")), "needs the reach eu_institutions"),
    "an unknown reach": (lambda d: cells(d)[1]["bodies"][1].update(reach="moon"), "'Synthetic Council' has the reach 'moon', which needs a code"),
    "a reach that no note says": (lambda d: (d["dataset"]["vocabularies"].update(body_reach={"moon": {"label": "for the moon only", "definition": "Synthetic."}}), cells(d)[1]["bodies"][0].update(reach="moon")), "and a note that says it"),
    "bodies without sources": (lambda d: cells(d)[1].update(source_ids=[]), "a cell that names a body or has a note cites its sources"),
}


def test_a_state_with_an_institute_names_its_other_bodies(covered):
    covered["jurisdictions"][1]["institute_id"] = "gb-test"
    assert not [e for e in check_claims(covered) if "function_coverage" in e]


@pytest.mark.parametrize("name", CHECKS)
def test_check_fails(covered, name):
    mutate, message = CHECKS[name]
    mutate(covered)
    errors = check_claims(covered)
    assert any(message in e for e in errors), errors


@pytest.mark.parametrize("leaf", ["bodies/0/name", "bodies/1/name", "note", "bodies/1/note"])
def test_every_body_and_note_needs_an_excerpt(covered, leaf):
    unbind(covered, f"{CELL}/1/{leaf}")
    errors = build.check_consistency(covered, require_roster=False, complete=True)
    assert any(f"required claim has no excerpt: {CELL}/1/{leaf}" in e for e in errors), errors


SHAPES = {
    "no body and nothing read": lambda d: cells(d)[0].pop("searched"),
    "body id not permanent": lambda d: cells(d)[1]["bodies"][0].update(id="bodies-1"),
    "no basis": lambda d: cells(d)[1]["bodies"][0].pop("basis"),
    "a basis outside the two": lambda d: cells(d)[1]["bodies"][0].update(basis="planned"),
    "no date": lambda d: d["jurisdictions"][1]["function_coverage"].pop("date"),
}


@pytest.mark.parametrize("name", SHAPES)
def test_shape_fails(covered, name):
    SHAPES[name](covered)
    assert shape_errors(covered)


def test_a_source_cited_only_by_a_cell_is_cited(covered):
    cells(covered)[1]["source_ids"].append("nowhere")
    assert any("function_coverage.cells[policy_advice]: unknown source id 'nowhere'" in e for e in build.check_consistency(covered, require_roster=False, complete=True))


def test_a_body_note_carries_its_own_citations(covered):
    body = build.export_dataset(covered)["jurisdictions"][1]["function_coverage"]["cells"][1]["bodies"][1]
    assert body["note"] == "It advises on research funding." and body["citations"]["note"] == ["gb-source"]


def test_an_excerpt_inside_a_cell_comes_from_one_of_its_sources(covered):
    other = copy.deepcopy(covered["sources"][0])
    other.update(id="gb-second", url="https://example.org/second", excerpts=[{"text": "The council advises on research funding.", "supports": [f"{CELL}/1/bodies/1/note"]}])
    unbind(covered, f"{CELL}/1/bodies/1/note")
    covered["sources"].append(other)
    covered["jurisdictions"][1]["source_ids"].append("gb-second")
    errors = build.check_consistency(covered, require_roster=False, complete=True)
    assert any("excerpt from gb-second binds" in e and "the cell does not list that source" in e for e in errors), errors
    cells(covered)[1]["source_ids"].append("gb-second")
    assert not any("the cell does not list that source" in e for e in build.check_consistency(covered, require_roster=False, complete=True))


CLAIM = "claims-" + "3" * 32


@pytest.fixture
def linked(covered):
    """The regulator's policy-advice body linked to the state's claim on it, whose text quotes the task in place of the name."""
    state = covered["jurisdictions"][1]
    state["claims"] = [{"id": CLAIM, "kind": "function", "code": "policy_advice", "basis": "mandate", "body_id": "test-regulator",
                        "text": "It advises the government.", "source_ids": ["gb-source"]}]
    cells(covered)[1]["bodies"][0]["claim_id"] = CLAIM
    unbind(covered, f"{CELL}/1/bodies/0/name")
    covered["sources"][0]["excerpts"].append({"text": "The regulator advises the government.", "supports": ["/jurisdictions/1/claims/0/text"]})
    assert shape_errors(covered) == []
    assert build.check_consistency(covered, require_roster=False, complete=True) == []
    return covered


def test_a_linked_body_cites_its_claim(linked):
    other = copy.deepcopy(linked["sources"][0])
    other.update(id="gb-second", url="https://example.org/second", excerpts=[{"text": "The regulator advises the government.", "supports": ["/jurisdictions/1/claims/0/text"]}])
    unbind(linked, "/jurisdictions/1/claims/0/text")
    linked["sources"].append(other)
    linked["jurisdictions"][1]["claims"][0]["source_ids"] = ["gb-second"]
    cells(linked)[1]["source_ids"].append("gb-second")
    body = build.export_dataset(linked)["jurisdictions"][1]["function_coverage"]["cells"][1]["bodies"][0]
    assert body["claim_id"] == CLAIM and body["citations"]["name"] == ["gb-second"]


LINKS = {
    "no such claim": (lambda d: cells(d)[1]["bodies"][0].update(claim_id="claims-" + "4" * 32), "claim_id names no function claim"),
    "a claim of another kind": (lambda d: d["jurisdictions"][1]["claims"][0].update(kind="fact"), "claim_id names no function claim"),
    "the claim's quotation on the name too": (lambda d: d["sources"][0]["excerpts"][-1]["supports"].append(f"{CELL}/1/bodies/0/name"), "is linked to a claim, whose text alone binds its name"),
    "the claim's quotation kept unlinked": (lambda d: (cells(d)[1]["bodies"][0].pop("claim_id"), d["sources"][0]["excerpts"][-1]["supports"].append(f"{CELL}/1/bodies/0/name")),
                                            "repeats the quotation of claim"),
    "another function": (lambda d: d["jurisdictions"][1]["claims"][0].update(code="certification"), "claim_id names no function claim"),
    "another basis": (lambda d: d["jurisdictions"][1]["claims"][0].update(basis="activity"), "claim_id names no function claim"),
    "another body": (lambda d: cells(d)[1]["bodies"][0].pop("body_id"), "claim_id names no function claim"),
    "the claim's sources not in the cell": (lambda d: d["jurisdictions"][1]["claims"][0]["source_ids"].append("gb-second"), "the cell lists the sources of"),
}


@pytest.mark.parametrize("name", LINKS)
def test_link_fails(linked, name):
    mutate, message = LINKS[name]
    mutate(linked)
    assert any(message in e for e in check_claims(linked)), check_claims(linked)


def test_a_state_gives_one_search_date(covered):
    published = build.export_dataset(covered)["jurisdictions"][1]
    assert published["check"]["last_searched"] == published["function_coverage"]["date"] == "2026-10-17"
    covered["jurisdictions"][1]["check"]["passes"].append({"date": "2026-10-19", "languages": ["en"], "places": ["web search"], "fields": ["status"]})
    assert build.export_dataset(covered)["jurisdictions"][1]["check"]["last_searched"] == "2026-10-19"
    covered["jurisdictions"][1]["function_coverage"]["date"] = "2026-10-18"
    assert any("differs from the latest check.passes entry for functions (2026-10-17)" in e for e in check_claims(covered))


def test_a_search_note_states_nothing(covered):
    cells(covered)[0]["searched"] = "The body's founding act, which sets it up for research."
    assert any("'which' starts a statement" in e for e in check_claims(covered))


def test_a_body_has_one_homepage(covered):
    """A coverage body takes its related body's homepage; two addresses for one body in a state's record fail."""
    state = covered["jurisdictions"][1]
    state["related_bodies"][0]["website"] = "https://regulator.example/"
    cells(covered)[1]["bodies"][1]["website"] = "https://council.example/"
    assert shape_errors(covered) == []
    bodies = build.export_dataset(covered)["jurisdictions"][1]["function_coverage"]["cells"][1]["bodies"]
    assert [b["website"] for b in bodies] == ["https://regulator.example/", "https://council.example/"]
    twin = copy.deepcopy(cells(covered)[1]["bodies"][1])
    twin.update(id="bodies-" + "3" * 32, name="Synthetic Council (SC)", website="https://other.example/")
    cells(covered)[2]["bodies"].append(twin)
    assert any("elsewhere in the same state's record" in e for e in check_websites(covered))
    twin.update(name="Synthetic Council; Synthetic Office")
    assert any("names several bodies" in e for e in check_websites(covered))


@pytest.fixture
def separate(covered):
    """A cell with a sector regulator and a law not yet passed beside its bodies."""
    cells(covered)[1].update(sector_bodies=[{"id": "bodies-" + "3" * 32, "name": "Medicines Agency", "basis": "mandate", "note": "It advises on medicines."}],
                             pending_law={"note": "Under a draft law the ministry would advise.", "named_bodies": [{"name": "Synthetic Ministry"}]})
    covered["sources"][0]["excerpts"] += [{"text": "The agency advises on medicines.", "supports": [f"{CELL}/1/sector_bodies/0/name", f"{CELL}/1/sector_bodies/0/note"]},
                                          {"text": "The ministry would advise.", "supports": [f"{CELL}/1/pending_law/note"]}]
    return covered


def test_sector_regulators_and_a_pending_law_stand_apart_with_their_sources(separate):
    assert shape_errors(separate) == [] and check_claims(separate) == []
    shown = published.publish(separate)["jurisdictions"][1]["function_coverage"]["cells"][1]
    assert shown["sector_bodies"][0]["citations"]["note"] == ["gb-source"] and shown["pending_law"]["citations"]["note"] == ["gb-source"]
    assert [body["name"] for body in shown["bodies"]] == [body["name"] for body in cells(separate)[1]["bodies"]]


@pytest.mark.parametrize(("change", "fault"), [
    (lambda d: cells(d)[1]["pending_law"]["named_bodies"].append({"name": "Medicines agency"}), "is named twice"),
    (lambda d: cells(d)[1]["pending_law"]["named_bodies"][0].update(body_id="test-regulator"), "is named twice"),  # one body under two names
    (lambda d: cells(d)[1]["pending_law"]["named_bodies"].append({"name": "Another name", "body_id": "test-regulator"}), "differs from the name"),
    (lambda d: cells(d)[1]["pending_law"]["named_bodies"][0].update(body_id="nobody"), "is not a related body"),
    (lambda d: cells(d)[1]["bodies"][1].update(member_id="nobody"), "does not name it as a member"),
    (lambda d: unbind(d, f"{CELL}/1/sector_bodies/0/name"), "sector_bodies/0/name"),
    (lambda d: unbind(d, f"{CELL}/1/sector_bodies/0/note"), "sector_bodies/0/note"),
    (lambda d: unbind(d, f"{CELL}/1/pending_law/note"), "pending_law/note"),
])
def test_a_fault_in_the_separate_entries_is_seen(separate, change, fault):
    change(separate)
    assert any(fault in e for e in build.check_consistency(separate, require_roster=False, complete=True))


def test_a_body_is_known_by_either_name_however_it_is_spelt():
    lab = {"name": "Laboratoire national d'essais", "name_en": "National Testing Laboratory"}
    assert body_names(lab) & body_names({"name": "Laboratoire National d\u2019Essais"})
    assert body_names(lab) & body_names({"name": "LNE", "name_en": "National Testing Laboratory"})
    assert not body_names(lab) & body_names({"name": "Another laboratory", "name_en": "Another Laboratory"})


@pytest.mark.parametrize("entries", [lambda cell: cell["sector_bodies"], lambda cell: cell["pending_law"]["named_bodies"]])
def test_an_alias_and_the_own_institute_are_seen_in_both_new_lists(separate, entries):
    entry = entries(cells(separate)[1])[0]
    entry["name_en"] = "SYNTHETIC COUNCIL"  # a counted body's name, in other capitals
    assert any("is named twice" in e for e in build.check_consistency(separate, require_roster=False, complete=True))
    institute = copy.deepcopy(separate["institutes"][0]) | {"id": "own", "name": "Synthetic Own Institute"}
    entry["name_en"] = "Synthetic own institute"
    faults = check_coverage(separate["jurisdictions"][1] | {"institute_id": "own"}, separate["dataset"]["vocabularies"], {"own": institute})
    assert any("is the state's own institute" in e for e in faults)
