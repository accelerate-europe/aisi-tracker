"""Pending steps retain source evidence across downloads, API and page data."""

import copy
import csv
import io
import json
import subprocess
import sys

import pytest
from jsonschema import Draft202012Validator

from conftest import ROOT
from scripts import agent_files, build, display, reader_text
from scripts.references import authored_schema


@pytest.fixture
def pending_step():
    return {
        "step": "Cabinet approval of the draft AI policy",
        "decider": "Cabinet",
        "instrument": "decision",
        "expected": "2027-02",
        "source_ids": ["pending-source"],
    }


@pytest.fixture(params=["published", "authored", "strict_authored"])
def pending_validator(request):
    schema = json.loads(build.SCHEMA.read_text())
    if request.param != "published":
        schema = authored_schema(schema, strict=request.param == "strict_authored")
    return Draft202012Validator({
        "$ref": "#/properties/jurisdictions/items/properties/pending_step",
        "$defs": schema["$defs"],
        "properties": schema["properties"],
    })


def state(data):
    return next(j for j in data["jurisdictions"] if j["id"] == "GB")


@pytest.fixture
def pending_data(dataset, pending_step):
    data = copy.deepcopy(dataset)
    state(data)["pending_step"] = copy.deepcopy(pending_step)
    index = next(n for n, j in enumerate(data["jurisdictions"]) if j["id"] == "GB")
    data["sources"].append({
        "id": "pending-source", "url": "https://example.org/pending-step",
        "title": "Synthetic pending step", "publisher": "Test government",
        "type": "primary", "origin": "GB", "language": "en", "accessed": "2026-10-17",
        "excerpts": [{
            "text": "Cabinet will decide whether to approve the draft AI policy in February 2027.",
            "supports": [f"/jurisdictions/{index}/pending_step/{key}"
                         for key in ("step", "decider", "instrument", "expected")],
        }],
    })
    return data


@pytest.mark.parametrize("expected", [None, "2027", "2027-02", "2028-02-29"])
def test_schema_accepts_optional_fields_and_date_precision(pending_validator, pending_step, expected):
    if expected is None:
        for field in ("expected", "instrument"):
            pending_step.pop(field)
    else:
        pending_step["expected"] = expected
    pending_validator.validate(pending_step)


@pytest.mark.parametrize("field", ["step", "decider", "source_ids"])
def test_schema_requires_step_decider_and_sources(pending_validator, pending_step, field):
    pending_step.pop(field)
    assert any(e.validator == "required" and field in e.message
               for e in pending_validator.iter_errors(pending_step))


@pytest.mark.parametrize(("field", "value"), [
    ("step", ""), ("step", " \t"), ("decider", ""), ("decider", " \t"),
    ("source_ids", []), ("source_ids", None),
    ("expected", "February 2027"), ("expected", "2027-2"), ("expected", "2027-02-01T12:00:00Z"),
    ("instrument", "invented"), ("forecast", "Our estimate"),
])
def test_schema_rejects_invalid_pending_step(pending_validator, pending_step, field, value):
    pending_step[field] = value
    assert list(pending_validator.iter_errors(pending_step))


@pytest.mark.parametrize("strict", [False, True])
def test_authored_schema_rejects_generated_citations(pending_step, strict):
    schema = json.loads(build.SCHEMA.read_text())
    pending_step["citations"] = {"step": ["pending-source"], "display": ["pending-source"]}
    path = "#/properties/jurisdictions/items/properties/pending_step"
    Draft202012Validator({"$ref": path, **{key: schema[key] for key in ("$defs", "properties")}}).validate(pending_step)
    authored = authored_schema(schema, strict=strict)
    validator = Draft202012Validator({"$ref": path, **{key: authored[key] for key in ("$defs", "properties")}})
    assert list(validator.iter_errors(pending_step))


def test_instrument_reuses_every_timeline_code(pending_validator, pending_step):
    schema = json.loads(build.SCHEMA.read_text())
    instruments = schema["properties"]["jurisdictions"]["items"]["properties"]["timeline"]["items"]["properties"]["instrument"]["enum"]
    for instrument in instruments:
        pending_step["instrument"] = instrument
        pending_validator.validate(pending_step)


@pytest.mark.parametrize("expected", ["2027", "2027-02", "2028-02-29"])
def test_consistency_accepts_partial_dates(pending_data, expected):
    state(pending_data)["pending_step"]["expected"] = expected
    assert build.check_consistency(pending_data) == []


@pytest.mark.parametrize("expected", ["0000", "2027-00", "2027-13", "2027-02-29", "2027-04-31"])
def test_consistency_rejects_impossible_dates(pending_data, expected):
    state(pending_data)["pending_step"]["expected"] = expected
    assert any("/pending_step/expected:" in e and "not a real date" in e
               for e in build.check_consistency(pending_data))


def test_consistency_rejects_unknown_source(pending_data):
    state(pending_data)["pending_step"]["source_ids"] = ["missing"]
    assert "jurisdiction GB pending_step: unknown source id 'missing'" in build.check_consistency(pending_data)


def test_pending_step_needs_its_own_primary_source(pending_data):
    next(s for s in pending_data["sources"] if s["id"] == "pending-source")["type"] = "secondary"
    assert "jurisdiction GB pending_step: step needs an excerpt from a primary source" in build.check_consistency(pending_data)


@pytest.mark.parametrize("primary_names_step", [False, True])
def test_pending_step_needs_primary_excerpt_support_for_step(pending_data, primary_names_step):
    primary = next(s for s in pending_data["sources"] if s["id"] == "pending-source")
    secondary = {
        **copy.deepcopy(primary), "id": "pending-secondary", "type": "secondary",
        "url": "https://example.org/pending-step-secondary",
    }
    pending_data["sources"].append(secondary)
    state(pending_data)["pending_step"]["source_ids"].append(secondary["id"])
    if not primary_names_step:
        for excerpt in primary["excerpts"]:
            excerpt["supports"] = [p for p in excerpt["supports"] if not p.endswith("/pending_step/step")]
    errors = build.check_consistency(pending_data)
    if primary_names_step:
        assert errors == []
    else:
        assert errors == ["jurisdiction GB pending_step: step needs an excerpt from a primary source"]


@pytest.mark.parametrize("field", ["step", "decider", "instrument", "expected"])
def test_pending_step_needs_exact_excerpt_leaves(pending_data, field):
    source = next(s for s in pending_data["sources"] if s["id"] == "pending-source")
    index = next(n for n, j in enumerate(pending_data["jurisdictions"]) if j["id"] == "GB")
    pointer = f"/jurisdictions/{index}/pending_step"
    for excerpt in source["excerpts"]:
        excerpt["supports"] = [p for p in excerpt["supports"] if not p.endswith(f"/pending_step/{field}")]
        excerpt["supports"].append(pointer)
    assert f"required claim has no excerpt: {pointer}/{field}" in build.check_consistency(pending_data)


@pytest.mark.parametrize("field", ["step", "decider"])
@pytest.mark.parametrize("text", ["Cabinet\u2014approval", "Cabinet  approval", "See the table below."])
def test_pending_step_uses_reader_text_rules(pending_data, field, text):
    state(pending_data)["pending_step"][field] = text
    assert any(f"/pending_step/{field}:" in e for e in reader_text.check_reader_text(pending_data))


@pytest.mark.parametrize("optional", [False, True])
def test_pending_step_round_trips_with_citations(pending_data, optional):
    if not optional:
        for field in ("instrument", "expected"):
            state(pending_data)["pending_step"].pop(field)
        source = next(s for s in pending_data["sources"] if s["id"] == "pending-source")
        for excerpt in source["excerpts"]:
            excerpt["supports"] = [p for p in excerpt["supports"] if p.endswith(("/step", "/decider"))]
    before = copy.deepcopy(pending_data)
    assert build.check_consistency(pending_data) == []
    published = build.export_dataset(pending_data)
    validator = Draft202012Validator(json.loads(build.SCHEMA.read_text()))
    assert not [f"{e.json_path}: {e.message}" for e in validator.iter_errors(published)]
    step = state(published)["pending_step"]
    assert {key: value for key, value in step.items() if key != "citations"} == state(before)["pending_step"]
    assert step["citations"] == {
        **dict.fromkeys(("step", "decider", "instrument", "expected") if optional else ("step", "decider"), ["pending-source"]),
        "display": ["pending-source"],
    }
    served = agent_files.api_files(published)["api/v1/jurisdictions/GB.json"]
    assert served["record"]["pending_step"] == step
    source = next(s for s in served["sources"] if s["id"] == "pending-source")
    assert {p for e in source["excerpts"] for p in e["supports"]} == {
        f"/record/pending_step/{key}" for key in step if key not in {"source_ids", "citations"}
    }
    assert state(json.loads(build.page_data(published)))["pending_step"] == step
    assert pending_data == before


def test_absent_step_stays_absent_in_every_json_export(dataset):
    published = build.export_dataset(dataset)
    assert "pending_step" not in state(published)
    assert "pending_step" not in agent_files.api_files(published)["api/v1/jurisdictions/GB.json"]["record"]
    assert "pending_step" not in state(json.loads(build.page_data(published)))
    assert not any("pending_step" in key for key in display.NON_DISPLAY_FIELDS)


@pytest.mark.parametrize("present", [False, True])
def test_csv_and_datapackage_columns_match(pending_data, present):
    state(pending_data)["pending_step"]["source_ids"].append("gb-source")
    if not present:
        state(pending_data).pop("pending_step")
        pending_data["sources"] = [s for s in pending_data["sources"] if s["id"] != "pending-source"]
    rows = build.tables(build.export_dataset(pending_data))["jurisdictions"]
    columns = json.loads((ROOT / "tests/fixtures/csv_columns.json").read_text())["jurisdictions"]
    schema = json.loads(build.SCHEMA.read_text())
    fields = build.table_schema(rows, build.table_descriptions(schema, "jurisdictions"))["fields"]
    assert list(next(row for row in rows if row["id"] == "GB")) == columns == [field["name"] for field in fields]
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    stream.seek(0)
    row = next(row for row in csv.DictReader(stream) if row["id"] == "GB")
    expected = {
        "pending_step": "Cabinet approval of the draft AI policy", "pending_step_decider": "Cabinet",
        "pending_step_instrument": "decision", "pending_step_expected": "2027-02",
        "pending_step_source_ids": "pending-source; gb-source",
    }
    for key, value in expected.items():
        assert row[key] == (value if present else "")
        field = next(field for field in fields if field["name"] == key)
        assert field["type"] == "string" and field["description"]


def test_api_notes_describe_pending_step(dataset):
    published = build.export_dataset(dataset)
    note = agent_files.PENDING_STEP_NOTE
    assert note in agent_files.API_FILES["jurisdictions/{id}.json"]
    assert note in agent_files.api_index(published)["notes"]
    assert note in agent_files.llms_txt(published)
    assert "record.pending_step" in agent_files.api_landing_html(published)


@pytest.mark.parametrize("module", ["agent_files", "display", "published"])
@pytest.mark.parametrize("package", [False, True])
def test_api_modules_import_without_a_cycle(module, package):
    name = f"scripts.{module}" if package else module
    result = subprocess.run(
        [sys.executable, "-c", f"import {name}"],
        cwd=ROOT if package else ROOT / "scripts", capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr


def test_deferred_publications_import_keeps_feed_entries(dataset):
    institute = next(i for i in dataset["institutes"] if i["id"] == "gb-test")
    output = next(o for o in institute["outputs"] if o["lineage"] == "evaluation-report")
    output["credit"] = {"institute_id": "gb-test", "date": "2024-10"}
    entries = agent_files.feed_entries(build.export_dataset(dataset))
    assert any(e["kind"] == "publication" and "evaluation-report" in e["id"] for e in entries)
