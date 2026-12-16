"""jurisdictions[].function_coverage: the shape, its checks, each with its mutation, and the citations the page reads."""

import copy
import json

import pytest
from jsonschema import Draft202012Validator

from scripts import build
from scripts.claim_checks import check_claims, coverage_codes
from scripts.references import authored_schema, stable_selector, support_pointer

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
    "a state with an institute": (lambda d: d["jurisdictions"][1].update(institute_id="gb-test"), "is for a jurisdiction without an institute record"),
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
    "bodies without sources": (lambda d: cells(d)[1].update(source_ids=[]), "a cell that names a body or has a note cites its sources"),
}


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
