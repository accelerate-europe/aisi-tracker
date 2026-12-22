"""Output judgements and both directions of the informational function-gap report."""

import copy
import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from conftest import write_json
from scripts import build, check, claim_checks, function_gaps as gaps
from scripts.references import authored_schema, materialise_references

ROOT = Path(__file__).resolve().parents[1]
CLAIM = "claims-" + "1" * 32
VOCABULARY = {
    code: {"label": code, "short": code, "definition": "Synthetic test.",
           "summary": "Explains the function.", "group": "Testing and science"}
    for code in ("research", "model_testing", "evaluation_methods", "international_cooperation", "standards_guidance")
}


def output(**changes):
    return {
        "type": "report", "date": "2024-01", "title": "Synthetic research report", "lineage": "research-report",
        "credit": {"institute_id": "test", "date": "2024-02"}, "source_ids": ["bound"],
        "attribution": "institutional_author", "qualifies_as": "published_work", "qualification_note": "Synthetic research.",
        **changes,
    }


def claim(**changes):
    return {
        "id": CLAIM, "kind": "function", "basis": "activity", "code": "research",
        "text": "It researches AI risks.", "source_ids": ["bound", "listed-only"], **changes,
    }


@pytest.fixture
def fragment():
    return {
        "dataset": {"vocabularies": {"function": copy.deepcopy(VOCABULARY)}},
        "jurisdictions": [],
        "institutes": [{"id": "test", "outputs": [output()], "claims": [claim()]}],
        "sources": [
            {"id": "bound", "excerpts": [{"text": "Research on AI risks.", "supports": [
                ["institutes", {"id": "test"}, "claims", {"id": CLAIM}, "text"],
            ]}]},
            {"id": "listed-only", "excerpts": []},
        ],
    }


@pytest.mark.parametrize("kind, expected", [
    ("joint_testing", {"model_testing", "international_cooperation"}),
    ("evaluation", {"model_testing"}),
    ("tool", {"evaluation_methods"}),
    ("dataset", {"evaluation_methods"}),
    ("guidance", {"standards_guidance"}),
    ("report", {"research"}),
    ("other", set()),
])
def test_unreviewed_type_fallback(fragment, kind, expected):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(type=kind)]
    institute["claims"] = []
    fragment["sources"] = []
    report = gaps.function_gaps(fragment)
    assert {row["code"] for row in report["shown_without_entry"]} == expected
    assert report["counts"] == {
        "credited_outputs": 1, "reviewed": 0, "unreviewed": 1,
        "shown_without_entry": len(expected), "entry_not_shown": 0, "agreement_without_entry": 0,
        "entry_later_than_work": 0,
    }
    assert all(detail["review"] == "unreviewed" for row in report["shown_without_entry"] for detail in row["outputs"])


@pytest.mark.parametrize("functions", [[], ["evaluation_methods"], ["evaluation_methods", "model_testing"]])
def test_reviewed_judgement_replaces_type_including_empty(fragment, functions):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(functions=functions)]
    report = gaps.function_gaps(fragment)
    assert {row["code"] for row in report["shown_without_entry"]} == set(functions)
    assert report["counts"]["reviewed"] == 1
    assert report["counts"]["unreviewed"] == 0
    assert report["counts"]["entry_not_shown"] == 1


@pytest.mark.parametrize("entry, expected", [
    (None, 1), (claim(), 0), (claim(expired=True), 1), (claim(basis="mandate"), 1),
    ({"id": CLAIM, "kind": "fact", "text": "A fact.", "source_ids": ["bound"]}, 1),
])
def test_only_live_activity_suppresses_direction_one(fragment, entry, expected):
    institute, = fragment["institutes"]
    institute["claims"] = [entry] if entry else []
    if entry is None:
        fragment["sources"] = []
    assert gaps.function_gaps(fragment)["counts"]["shown_without_entry"] == expected


def test_groups_outputs_once_per_institute_and_code(fragment):
    institute, = fragment["institutes"]
    institute["claims"][0]["basis"] = "mandate"
    institute["outputs"] = [output(date="2025", lineage="later", functions=["research"]), output()]
    report = gaps.function_gaps(fragment)
    row, = report["shown_without_entry"]
    assert row["institute_id"] == "test"
    assert row["code"] == "research"
    assert [(o["date"], o["review"]) for o in row["outputs"]] == [("2024-01", "unreviewed"), ("2025", "reviewed")]
    assert report["counts"]["shown_without_entry"] == 1
    assert report["counts"]["credited_outputs"] == 2


@pytest.mark.parametrize("judgement, expected", [({}, 0), ({"functions": []}, 1), ({"functions": ["model_testing"]}, 1), ({"functions": ["research"]}, 0)])
def test_direction_two_requires_reviewed_output_omitting_code(fragment, judgement, expected):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(**judgement)]
    assert gaps.function_gaps(fragment)["counts"]["entry_not_shown"] == expected


def test_direction_two_uses_only_source_bound_to_text(fragment):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(functions=[], source_ids=["listed-only"])]
    # A binding to another leaf is not the text's source either.
    fragment["sources"][1]["excerpts"] = [{"text": "Other citation.", "supports": [
        ["institutes", {"id": "test"}, "claims", {"id": CLAIM}, "source_ids"],
    ]}]
    assert gaps.function_gaps(fragment)["entry_not_shown"] == []
    institute["outputs"][0]["source_ids"].append("bound")
    row, = gaps.function_gaps(fragment)["entry_not_shown"]
    assert (row["claim_id"], row["source_id"]) == (CLAIM, "bound")


@pytest.mark.parametrize("changes", [{"expired": True}, {"basis": "mandate"}])
def test_direction_two_excludes_expired_and_mandate_entries(fragment, changes):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(functions=[])]
    institute["claims"] = [claim(**changes)]
    assert gaps.function_gaps(fragment)["entry_not_shown"] == []


def test_direction_two_groups_disagreements_but_keeps_each_output_judgement(fragment):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(lineage="b", functions=[]), output(lineage="a", functions=["model_testing"])]
    report = gaps.function_gaps(fragment)
    row, = report["entry_not_shown"]
    assert [o["lineage"] for o in row["outputs"]] == ["a", "b"]
    assert report["counts"]["entry_not_shown"] == 1


@pytest.mark.parametrize("other", [{"functions": ["research"]}, {}])
def test_direction_two_shared_source_needs_every_citing_output_judged_against_the_code(fragment, other):
    # A source backing several outputs is not a disagreement while one of them shows the code or is unjudged.
    institute, = fragment["institutes"]
    institute["outputs"] = [output(lineage="judged", functions=[]), output(lineage="other", **other)]
    assert gaps.function_gaps(fragment)["entry_not_shown"] == []


def test_uncredited_outputs_are_excluded_from_both_directions_and_counts(fragment):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(functions=["model_testing"]), output(lineage="unreviewed")]
    for item in institute["outputs"]:
        item.pop("credit")
    report = gaps.function_gaps(fragment)
    assert all(count == 0 for count in report["counts"].values())


def test_authored_and_published_bindings_match_without_mutation(fragment):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(functions=["model_testing"])]
    before = copy.deepcopy(fragment)
    resolved = materialise_references(fragment)
    assert gaps.function_gaps(fragment) == gaps.function_gaps(resolved)
    assert fragment == before
    assert resolved == materialise_references(before)


@pytest.mark.parametrize("judgement, held, since", [({}, {}, "2025-01"), ({"functions": ["research"]}, {"research": ["2024-02"]}, None)])
def test_report_research_fallback_never_changes_since_rule_but_a_judgement_does(fragment, judgement, held, since):
    # The gap report's type fallback for an unreviewed report never withholds since; a reviewed judgement does,
    # as the since rule and the gap report read outputs the same way.
    institute, = fragment["institutes"]
    institute["outputs"] = [output(**judgement)]
    assert "report" not in claim_checks.OUTPUT_FUNCTIONS
    assert claim_checks.held_work_dates(institute) == held
    rows = claim_checks.function_rows(institute, fragment["dataset"]["vocabularies"], {CLAIM: {"published": "2025-01"}})
    assert next(row for row in rows if row["code"] == "research")["since"] == since


@pytest.mark.parametrize("code", ["unknown", "retired"])
def test_validation_rejects_unknown_and_retired_output_codes(fragment, code):
    fragment["dataset"]["vocabularies"]["function"]["retired"] = {"deprecated": True, "replaced_by": ["research"]}
    institute, = fragment["institutes"]
    institute["outputs"] = [output(functions=[code])]
    assert claim_checks.check_claims(materialise_references(fragment)) == [
        f"test output research-report: functions lists '{code}', which is not a current function code"
    ]


@pytest.mark.parametrize("judgement, valid", [
    ({"functions": ["research"]}, True), ({"functions": [], "functions_note": "Not function evidence: a plan."}, True),
    ({"functions": []}, False), ({"functions": ["research"], "functions_note": "A reason."}, False), 
])
def test_an_output_that_shows_no_function_gives_the_reason(fragment, judgement, valid):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(**judgement)]
    errors = [e for e in claim_checks.check_claims(materialise_references(fragment)) if "functions_note" in e]
    assert errors == ([] if valid else ["test output research-report: functions_note gives the reason exactly when functions is empty"])


@pytest.mark.parametrize("judgement", [{}, {"functions_note": "A reason."}])
def test_every_output_is_judged(fragment, judgement):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(**judgement)]
    error, = claim_checks.check_claims(materialise_references(fragment))
    assert error.startswith("test output research-report: not judged against the function tests")


@pytest.mark.parametrize("published, expected", [
    ("2024-02", None), ("2024-02-20", None), ("2024-01-05", None),  # no later than the credited work, at shared precision
    ("2024-03", {"work": "2024-02", "entry": "2024-03"}), (None, {"work": "2024-02", "entry": None}),
])
def test_work_older_than_the_first_dated_entry_is_reported(fragment, published, expected):
    institute, = fragment["institutes"]
    institute["outputs"] = [output(functions=["research"])]
    if published:
        fragment["sources"][0]["published"] = published
    report = gaps.function_gaps(fragment)
    assert report["entry_later_than_work"] == ([{"institute_id": "test", "code": "research", **expected}] if expected else [])
    # The report names a cell exactly when the published row shows no start date.
    rows = claim_checks.function_rows(institute, fragment["dataset"]["vocabularies"], {CLAIM: {"published": published}})
    assert (next(row for row in rows if row["code"] == "research")["since"] is None) is bool(expected)


def test_a_year_only_work_does_not_hide_an_older_dated_one(fragment):
    institute, = fragment["institutes"]
    works = [output(functions=["research"]), output(functions=["research"])]
    for work, day in zip(works, ("2024", "2024-02"), strict=True):
        work["date"] = work["credit"]["date"] = day
    works[1]["lineage"] = "second-report"
    institute["outputs"] = works
    fragment["sources"][0]["published"] = "2024-03"
    assert gaps.function_gaps(fragment)["entry_later_than_work"] == [
        {"institute_id": "test", "code": "research", "work": "2024-02", "entry": "2024-03"}]
    rows = claim_checks.function_rows(institute, fragment["dataset"]["vocabularies"], {CLAIM: {"published": "2024-03"}})
    assert next(row for row in rows if row["code"] == "research")["since"] is None


@pytest.mark.parametrize("judgement, valid", [({}, True), ({"functions": []}, True), ({"functions": ["research"]}, True),
                                             ({"functions": ["research", "research"]}, False), ({"functions": "research"}, False),
                                             ({"functions": [1]}, False), ({"functions": None}, False)])
def test_functions_schema_allows_optional_unique_strings_in_authored_and_download(judgement, valid):
    download = json.loads((ROOT / "schema/aisi.schema.json").read_text())
    for schema in (download, authored_schema(download, strict=True)):
        node = schema["properties"]["institutes"]["items"]["properties"]["outputs"]["items"]
        validator = Draft202012Validator({**node, "$defs": schema["$defs"]})
        assert validator.is_valid(output(topics=["none"], **judgement)) is valid
        assert not validator.is_valid(output(**judgement)) and not validator.is_valid(output(topics=[], **judgement))  # topics are required


def test_provisional_path_and_published_judgement(dataset):
    real = json.loads((ROOT / "data/aisi.json").read_text())
    assert "institutes[].outputs[].functions" in real["dataset"]["provisional"]
    assert claim_checks.schema_node("institutes[].outputs[].functions")
    institute, = dataset["institutes"]
    institute["outputs"][0]["functions"] = ["research"]
    del institute["outputs"][0]["functions_note"]
    dataset["dataset"]["vocabularies"]["function"] = copy.deepcopy(VOCABULARY)
    assert claim_checks.check_claims(dataset) == []
    published = build.export_dataset(dataset)
    assert published["institutes"][0]["outputs"][0]["functions"] == ["research"]


@pytest.mark.parametrize("as_json", [False, True])
def test_cli_publishes_before_reporting(fragment, monkeypatch, tmp_path, capsys, as_json):
    path = write_json(tmp_path / "aisi.json", fragment)
    monkeypatch.setattr(gaps, "DATA", path)
    published = materialise_references(fragment)
    published["institutes"][0]["claims"][0]["expired"] = True

    def publish(data):
        assert data == fragment
        return published

    monkeypatch.setattr(gaps, "publish", publish)
    monkeypatch.setattr(sys, "argv", ["function_gaps.py", *(["--json"] if as_json else [])])
    gaps.main()
    captured = capsys.readouterr()
    report = gaps.function_gaps(published)
    assert report["counts"]["shown_without_entry"] == 1
    assert captured.err == ""
    assert (json.loads(captured.out) == report) if as_json else (captured.out.splitlines() == gaps.report_lines(report))


def test_warning_lines_never_fail_validation_or_check_report(fragment, dataset, monkeypatch, tmp_path, capsys):
    fragment["institutes"][0]["outputs"] = [output(functions=["model_testing"])]
    report = gaps.function_gaps(fragment)
    lines = gaps.report_lines(report)
    assert report["counts"]["shown_without_entry"] == report["counts"]["entry_not_shown"] == 1
    assert all("\u2014" not in line for line in lines)

    def report_for_published(data):
        assert "functions" in data["institutes"][0]
        return report

    dataset["dataset"]["vocabularies"]["function"] = copy.deepcopy(VOCABULARY)
    write_json(build.DATA, dataset)
    monkeypatch.setattr(build, "function_gaps", report_for_published)
    report_dir = tmp_path / "warnings"
    monkeypatch.setattr(sys, "argv", ["build.py", "--check", "--report-dir", str(report_dir)])
    build.main()
    captured = capsys.readouterr()
    assert "is valid" in captured.out
    warning_text = (report_dir / build.RELEASE_WARNINGS).read_text()
    assert all(f"warning: {line}" in captured.err and f"- {line}" in warning_text for line in lines)

    def validated(ctx, step, command):
        directory = Path(command[command.index("--report-dir") + 1])
        build.write_release_warnings(lines, directory)
        return check.Result(step, "PASS")

    monkeypatch.setattr(check, "command_step", validated)
    ctx = check.Context(tmp_path, tmp_path, tmp_path, tmp_path / "check-report", "HEAD", False, tmp_path / "dist", tmp_path / "cache")
    assert check.step_validate(ctx).status == "PASS"
    assert all(line in ctx.sections["warnings"] for line in lines)


def agreement(**changes):
    return {"id": "agreements-a", "counterparty_type": "government", "counterparty": "A foreign government",
            "state": "signed", "date": "2026-11-12", **changes}


@pytest.mark.parametrize("changes, entry, expected", [
    ({}, None, 1),
    ({"counterparty_type": "institute"}, None, 1),
    ({"counterparty_type": "developer"}, None, 0),
    ({"counterparty_type": "multilateral"}, None, 0),
    ({"state": "announced"}, None, 0),
    ({}, claim(code="international_cooperation"), 0),
    ({}, claim(code="international_cooperation", basis="mandate"), 1),
    ({}, claim(code="international_cooperation", expired=True), 1),
    ({}, claim(), 1),
])
def test_signed_agreement_without_cooperation_activity(fragment, changes, entry, expected):
    institute, = fragment["institutes"]
    institute["outputs"] = []
    institute["agreements"] = [agreement(**changes)]
    institute["claims"] = [entry] if entry else []
    if entry is None:
        fragment["sources"] = []
    report = gaps.function_gaps(fragment)
    assert report["counts"]["agreement_without_entry"] == expected
    assert [row["institute_id"] for row in report["agreement_without_entry"]] == ["test"] * expected
    lines = gaps.report_lines(report)
    # With no credited output the report still speaks when an agreement is unmatched, and only then.
    assert len(lines) == (2 if expected else 0)
    if expected:
        assert lines[1] == ("function gaps: test international_cooperation: signed agreement without an activity entry; "
                            "2026-11-12 A foreign government (agreements-a)")


def test_signed_agreements_listed_once_in_date_order(fragment):
    institute, = fragment["institutes"]
    institute["agreements"] = [agreement(id="agreements-b"), agreement(id="agreements-c", date="2025-01-01"),
                               agreement(id="agreements-d", state="announced")]
    report = gaps.function_gaps(fragment)
    row, = report["agreement_without_entry"]
    assert [a["id"] for a in row["agreements"]] == ["agreements-c", "agreements-b"]
    # The count is of institutes, however many agreements each holds.
    assert report["counts"]["agreement_without_entry"] == 1
    assert gaps.report_lines(report)[0].endswith("; 1 institutes with a signed agreement but no cooperation entry")


def test_no_credited_output_means_no_warning_lines(fragment):
    fragment["institutes"][0]["outputs"] = []
    assert gaps.report_lines(gaps.function_gaps(fragment)) == []


TOPICS = {"cyber": {}, "influence": {}, "reliability": {}, "safeguards": {}}


@pytest.mark.parametrize("fields, error", [
    ({"topics": ["none"]}, None),
    ({"topics": ["cyber", "safeguards"]}, None),
    ({"topics": ["cyber", "influence", "safeguards"], "topics_note": "It tests each."}, None),
    ({}, "no topics"),
    ({"topics": []}, "no topics"),
    ({"topics": ["none", "cyber"]}, "stands alone"),
    ({"topics": ["weather"]}, "not in dataset.vocabularies.topic"),
    ({"topics": ["safeguards", "cyber"]}, "vocabulary order"),
    ({"topics": ["cyber", "influence", "safeguards"]}, "topics_note"),
    ({"topics": ["cyber"], "topics_note": "Unneeded."}, "topics_note"),
])
def test_every_output_states_its_topics(fields, error):
    data = {"dataset": {"vocabularies": {"topic": TOPICS}}, "institutes": [{"id": "test", "outputs": [output(**fields)]}]}
    errors = claim_checks.check_topics(data)
    assert [error in e for e in errors] == ([True] if error else [])


def test_one_work_has_one_set_of_topics():
    data = {"dataset": {"vocabularies": {"topic": TOPICS}},
            "institutes": [{"id": "a", "outputs": [output(topics=["cyber"])]}, {"id": "b", "outputs": [output(topics=["none"])]}]}
    assert ["differ from a's record" in e for e in claim_checks.check_topics(data)] == [True]
