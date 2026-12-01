"""Selection uses the release scope, including evidence-only changes."""

import copy

from scripts.changed_cards import changed_records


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
