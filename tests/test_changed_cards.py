"""Selection uses the release scope, including evidence-only changes."""

import copy

import pytest

from conftest import write_json
from scripts.changed_cards import api_supplements, changed_records, not_drawn_lines


def test_changed_institutes_include_their_state_and_removed_records():
    old = {
        "jurisdictions": [{"id": "AA", "name": "A"}, {"id": "BB", "name": "B"}],
        "institutes": [{"id": "a", "jurisdiction_id": "AA", "name": "Old"},
                       {"id": "b", "jurisdiction_id": "BB"}],
    }
    new = copy.deepcopy(old)
    new["institutes"] = [{"id": "a", "jurisdiction_id": "AA", "name": "New"}]
    assert changed_records(old, new) == {
        "AA": {"institutes": ["a"], "names": ["A"]},
        "BB": {"institutes": ["b"], "names": ["B"]},
    }


def test_source_change_selects_its_record_without_a_direct_record_change():
    old = {
        "jurisdictions": [{"id": "AA", "name": "A"}, {"id": "BB", "name": "B"}],
        "institutes": [{"id": "a", "jurisdiction_id": "AA", "source_ids": ["source"]}],
        "sources": [{"id": "source", "title": "Old", "excerpts": []}],
    }
    new = copy.deepcopy(old)
    new["sources"][0]["title"] = "New"
    assert changed_records(old, new) == {"AA": {"institutes": ["a"], "names": ["A"]}}
    assert changed_records(new, new) == {}


def test_changed_jurisdiction_and_reassigned_institute_select_both_states():
    old = {
        "jurisdictions": [{"id": "AA", "name": "A"}, {"id": "BB", "name": "B"}],
        "institutes": [{"id": "a", "jurisdiction_id": "AA"}],
    }
    new = copy.deepcopy(old)
    new["jurisdictions"][1]["name"] = "Renamed"
    assert changed_records(old, new) == {"BB": {"institutes": [], "names": ["B", "Renamed"]}}
    new["institutes"][0]["jurisdiction_id"] = "BB"
    assert changed_records(old, new) == {
        "AA": {"institutes": ["a"], "names": ["A"]},
        "BB": {"institutes": ["a"], "names": ["B", "Renamed"]},
    }


@pytest.mark.parametrize("page_blocks, record, expected", [
    (["Finding\nResearch\u00a0notes with\nwrapped lines."],
     {"notes": "Research notes with wrapped lines."}, []),
    (["Name\nNone identified\nFinding"],
     {"notes": "Additional research notes.", "related_bodies": [
         {"name": "Original name", "name_en": "English name", "role": "Studies model safety."},
         {"name": "Another body", "role": "Advises the government."},
     ]},
     ["Notes: Additional research notes.", "Related body (English name): Studies model safety.",
      "Related body (Another body): Advises the government."]),
    (["English name [1]\nStudies\u00a0model\nsafety."],
     {"related_bodies": [{"name": "Original name", "name_en": "English name", "role": "Studies model safety."}]}, []),
    (["English name"],
     {"related_bodies": [{"name": "Original name", "name_en": "English name", "role": "Studies model safety."}]},
     ["Related body (English name): Studies model safety."]),
    (["Studies model safety."],
     {"related_bodies": [{"name": "Office", "role": "Studies model safety."}]}, ["Related body: Office"]),
    (["First research note."],
     {"notes": "First research note.\n\nAnother research note."}, ["Notes: Another research note."]),
    ([], {}, []),
])
def test_not_drawn_lines(page_blocks, record, expected):
    assert not_drawn_lines(page_blocks, record) == expected


def test_api_supplements_use_built_version_api_text_and_each_states_blocks(tmp_path):
    write_json(tmp_path / "data/aisi.json", {
        "dataset": {"version": "7.2.0-dev"},
        "jurisdictions": [{"id": "AA", "notes": "Not the API text."}, {"id": "BB"}],
    })
    for identity in ("AA", "BB"):
        write_json(tmp_path / "api/v7/jurisdictions" / f"{identity}.json", {
            "record": {"id": identity, "notes": "Shared research note."},
        })
    records = {identity: {} for identity in ("AA", "BB", "REMOVED")}
    assert api_supplements(tmp_path, records, {"AA": ["Shared\nresearch note."]}) == [
        "Not drawn on the page (API file) [BB]\nNotes: Shared research note.",
    ]
    assert api_supplements(tmp_path, {"AA": {}}, {"AA": ["Shared research note."]}) == []
