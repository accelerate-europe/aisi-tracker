"""The set-up and framework lines (docs/design/schema-1.0.md#set-up-and-framework-lines): shape, checks, each with its mutation, and what the state page receives."""

import copy
import json

import pytest
from jsonschema import Draft202012Validator

from scripts import build, display, row_checks
from scripts.published import publish
from scripts.references import authored_schema

SCHEMA = json.loads(build.SCHEMA.read_text())
HEX = "a" * 32


def line(field, n, date, text):
    return {"id": f"{field}-{str(n) * 32}", "date": date, "text": text, "source_ids": ["gb-source"]}


@pytest.fixture
def lined(dataset):
    """The shared state outside the EU with its institute's lines, and a second state, in the EU, exploring an institute."""
    d = copy.deepcopy(dataset)
    gb, institute = d["jurisdictions"][0], d["institutes"][0]
    gb["timeline"][0]["by"] = "Synthetic ministry"
    gb["national_framework"] = [line("national_framework", 1, "2026-10", "The state regulates AI through its sector regulators."),
                                line("national_framework", 2, "2026-12", "The institute is not a regulator.")]
    institute["board"] = {"name": "Advisory board", "text": "It advises the institute.", "source_ids": ["gb-source"]}
    institute["publication_rule"] = {"text": "Results are shared as each agreement with the developer sets out.", "source_ids": ["gb-source"]}
    state = {k: copy.deepcopy(gb[k]) for k in ("kind", "population", "gdp", "region", "check", "source_ids")}
    state.update(europe_scope=False, id="FR", name="Second synthetic state", eu_member=True, status="exploring", status_since="2024", status_confidence="high", summary="A synthetic plan is explored.",
                 timeline=[{**copy.deepcopy(gb["timeline"][0]), "id": "explored", "event": "exploration_started", "date": "2024", "by": "Synthetic cabinet"}],
                 next_step=line("next_step", 3, "2027", "The cabinet is to report on its exploration in 2027."))
    d["jurisdictions"].append(state)
    d["sources"][0]["excerpts"] += [
        {"text": "The ministry commits to an institute.", "supports": ["/jurisdictions/0/timeline/0/by"]},
        {"text": "Sector regulators regulate AI.", "supports": ["/jurisdictions/0/national_framework/0/date", "/jurisdictions/0/national_framework/0/text"]},
        {"text": "The institute is not a regulator.", "supports": ["/jurisdictions/0/national_framework/1/date", "/jurisdictions/0/national_framework/1/text"]},
        {"text": "An advisory board advises the institute.", "supports": ["/institutes/0/board/name", "/institutes/0/board/text"]},
        {"text": "Results are shared in line with each agreement.", "supports": ["/institutes/0/publication_rule/text"]},
        {"text": "The cabinet explores an institute.", "supports": ["/jurisdictions/1/timeline/0/date", "/jurisdictions/1/timeline/0/event", "/jurisdictions/1/timeline/0/news", "/jurisdictions/1/timeline/0/by",
                                                         "/jurisdictions/1/status", "/jurisdictions/1/status_since", "/jurisdictions/1/summary"]},
        {"text": "The cabinet reports in 2027.", "supports": ["/jurisdictions/1/next_step/date", "/jurisdictions/1/next_step/text"]},
    ]
    assert shape_errors(d) == []
    assert build.check_consistency(d, require_roster=False, complete=True) == []
    return d


@pytest.fixture
def in_eu(lined):
    """The shared state as an EU member: its institute's lines under Place in the EU framework instead."""
    d = copy.deepcopy(lined)
    gb, institute = d["jurisdictions"][0], d["institutes"][0]
    gb["eu_member"] = True
    del gb["national_framework"]
    institute["ai_act_role"] = {"text": "None: the government says it takes on no supervisory tasks.", "source_ids": ["gb-source"]}
    institute["eu_position"] = {"text": "Two of its member bodies are the state's AI Act authorities.", "source_ids": ["gb-source"]}
    institute["ai_office_links"] = [line("ai_office_links", 4, "2026-08-31", "The ministry says a technical exchange with the AI Office is taking place."),
                                    line("ai_office_links", 5, "2026-10-19", "The government says the institute will work closely with the AI Office.")]
    d["sources"][0]["excerpts"] = [e for e in d["sources"][0]["excerpts"] if not any("national_framework" in p for p in e["supports"])]
    d["sources"][0]["excerpts"] += [
        {"text": "No supervisory tasks.", "supports": ["/institutes/0/ai_act_role/text"]},
        {"text": "Its member bodies are the authorities.", "supports": ["/institutes/0/eu_position/text"]},
        {"text": "An exchange takes place.", "supports": ["/institutes/0/ai_office_links/0/date", "/institutes/0/ai_office_links/0/text"]},
        {"text": "It will work closely with the AI Office.", "supports": ["/institutes/0/ai_office_links/1/date", "/institutes/0/ai_office_links/1/text"]},
    ]
    assert shape_errors(d) == []
    assert build.check_consistency(d, require_roster=False, complete=True) == []
    return d


def shape_errors(d):
    validator = Draft202012Validator(authored_schema(SCHEMA), format_checker=Draft202012Validator.FORMAT_CHECKER)
    return [e.message for e in validator.iter_errors(d)]


def unbind(d, pointer):
    for e in d["sources"][0]["excerpts"]:
        e["supports"] = [p for p in e["supports"] if p != pointer]


@pytest.mark.parametrize("mutate, message", {
    "a next step once set up": (lambda d: d["jurisdictions"][0].update(next_step=line("next_step", 6, "2027", "A step is due.")), "next_step is for a state where no institute is set up yet"),
    "national lines in the EU": (lambda d: d["jurisdictions"][1].update(national_framework=[line("national_framework", 7, "2026", "A line.")]), "national_framework is for a state outside the EU"),
    "EU lines outside the EU": (lambda d: d["institutes"][0].update(ai_act_role={"text": "None.", "source_ids": ["gb-source"]}), "only for an institute in an EU member state"),
    "three sentences": (lambda d: d["institutes"][0]["publication_rule"].update(text="Results are shared. Some are not. The rest are late."), "must be one or two sentences"),
    "no full stop": (lambda d: d["jurisdictions"][1]["next_step"].update(text="The cabinet reports in 2027"), "must be one or two sentences"),
    "an id of another field": (lambda d: d["jurisdictions"][0]["national_framework"][0].update(id="next_step-" + HEX), "must have the id national_framework-"),
}.values(), ids=["a next step once set up", "national lines in the EU", "EU lines outside the EU", "three sentences", "no full stop", "an id of another field"])
def test_check_fails(lined, mutate, message):
    mutate(lined)
    assert any(message in e for e in build.check_consistency(lined, require_roster=False, complete=True))


@pytest.mark.parametrize("pointer", ["/jurisdictions/0/timeline/0/by", "/jurisdictions/0/national_framework/1/text", "/jurisdictions/0/national_framework/1/date", "/institutes/0/board/name",
                                     "/institutes/0/board/text", "/institutes/0/publication_rule/text", "/jurisdictions/1/next_step/date", "/jurisdictions/1/next_step/text"])
def test_every_line_needs_an_excerpt(lined, pointer):
    unbind(lined, pointer)
    assert build.check_consistency(lined, require_roster=False, complete=True)


@pytest.mark.parametrize("pointer", ["/institutes/0/ai_act_role/text", "/institutes/0/eu_position/text", "/institutes/0/ai_office_links/0/date", "/institutes/0/ai_office_links/1/text"])
def test_every_eu_line_needs_an_excerpt(in_eu, pointer):
    unbind(in_eu, pointer)
    assert build.check_consistency(in_eu, require_roster=False, complete=True)


@pytest.mark.parametrize("mutate", [lambda d: d["institutes"][0]["board"].pop("name"), lambda d: d["institutes"][0]["publication_rule"].update(text=" Padded."),
                                    lambda d: d["jurisdictions"][1]["next_step"].pop("date"), lambda d: d["jurisdictions"][0]["timeline"][0].update(by="")],
                         ids=["a board without a name", "padded text", "an undated next step", "an empty By"])
def test_shape_fails(lined, mutate):
    mutate(lined)
    assert shape_errors(lined)


def test_the_state_page_receives_steps_with_who_took_them_the_next_step_and_dated_lines(lined, in_eu):
    lists = display.state_page_lists(publish(copy.deepcopy(lined), rereads={}))
    fr, gb = lists["FR"], lists["GB"]
    # The line names who acted; the timeline shows no By: and no tooltip word (actor_once, items 11 and 30).
    assert [(s["id"], s.get("by"), s.get("actor")) for s in fr["steps"]] == [("explored", None, None)]
    assert "gb-source" in fr["steps"][0]["cited"]
    assert fr["next"]["text"] == "The cabinet is to report on its exploration in 2027." and fr["next"]["cited"] == ["gb-source"]
    assert [x["date"] for x in gb["framework"]] == ["2026-10", "2026-12"]  # in the order written, which is the date order here
    links = display.state_page_lists(publish(copy.deepcopy(in_eu), rereads={}))["GB"]["ai_office"]
    assert [x["date"] for x in links] == ["2026-10-19", "2026-08-31"]  # newest first


@pytest.mark.parametrize("text", ["Results are shared with public bodies, e.g. EU authorities. Each U.S. agreement sets out how.", "Results are shared. Some are not."])
def test_a_line_may_have_a_second_sentence_and_an_abbreviation_starts_none(lined, text):
    lined["institutes"][0]["publication_rule"]["text"] = text
    assert build.check_consistency(lined, require_roster=False, complete=True) == []


def test_a_source_cited_only_by_a_line_is_cited_and_an_unknown_one_fails(lined):
    only = {**copy.deepcopy(lined["sources"][0]), "id": "line-only", "url": "https://example.org/line-only", "excerpts": []}
    only.pop("snapshot", None)
    lined["sources"].append(only)
    lined["institutes"][0]["board"]["source_ids"].append("line-only")
    assert not any("never cited" in e for e in build.check_consistency(lined, require_roster=False, complete=True))
    lined["jurisdictions"][0]["national_framework"][0]["source_ids"].append("nowhere")
    assert any("national_framework[0]: unknown source id 'nowhere'" in e for e in build.check_consistency(lined, require_roster=False, complete=True))


def test_a_function_note_needs_a_known_code_its_own_id_and_an_excerpt(lined):
    note = {"id": "function_notes-" + "6" * 32, "code": "sandbox", "text": "The institute may set up a sandbox.", "source_ids": ["gb-source"]}
    lined["institutes"][0]["function_notes"] = [note]
    lined["dataset"].setdefault("vocabularies", {})["function"] = {"sandbox": {}}
    assert "/institutes/0/function_notes/0/text" in row_checks.line_pointers(lined)
    assert row_checks.check_lines(lined) == []
    lined["institutes"][0]["function_notes"] = [note, note]
    assert any("one note at most" in e for e in row_checks.check_lines(lined))
    lined["institutes"][0]["function_notes"] = [note | {"code": "other", "id": "sandbox-" + "6" * 32}]
    assert [part in " ".join(row_checks.check_lines(lined)) for part in ("must have the id", "function of the vocabulary")] == [True, True]
    # A note that stands for "none found" cannot stand beside access on record.
    lined["dataset"]["vocabularies"]["function"] = {"model_testing": {}}
    lined["institutes"][0]["function_notes"] = [note | {"code": "model_testing", "tells_access": True}]
    for access, refused in (({"value": "none_found"}, False), ({"developer_agreements": [{"provides": "evaluation"}]}, False), ({"legal_power": {"act": "A"}}, True)):
        lined["institutes"][0]["model_access"] = access
        assert any("tells_access" in e for e in row_checks.check_lines(lined)) is refused


def test_actor_once():
    """Items 11 and 30 (owner, 16 Dec 2026): the line names who acted in short form; the timeline shows no By: and no tooltip word,
    and the actor's citations join the line."""
    step = {"text": "Digital and interior ministries establish the institute.", "cited": ["a"], "by": "Ministry A and Ministry B", "by_cited": ["b"]}
    display.actor_once(step, lambda *groups: sorted({x for g in groups for x in g}))
    assert step == {"text": "Digital and interior ministries establish the institute.", "cited": ["a", "b"]}
