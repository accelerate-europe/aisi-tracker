"""Acting (owner, 3 Dec 2026, D1): established with the basis acting, not a fifth status. Only a government
designation or a lapsed condition (the acting event withdrawn) ends it, and acting dates stay out of the intervals."""

from scripts.published import intervals, status_basis, status_ground


def ev(eid, event, date, **extra):
    return {"id": eid, "event": event, "date": date, **extra}


ACTING = [ev("x", "exploration_started", "2025-02"), ev("a", "acting", "2026-10-23")]


def test_an_acting_body_is_established_with_the_basis_acting():
    assert status_basis(ACTING) == ("established", "2026-10-23", 1)
    assert status_ground(ACTING) == "acting"


def test_a_designation_replaces_acting_and_dates_the_status():
    events = ACTING + [ev("d", "designated", "2027-03-01")]
    assert status_basis(events) == ("established", "2027-03-01", 2)
    assert status_ground(events) == "government"


def test_acting_never_replaces_a_designation():
    events = [ev("d", "designated", "2025-01-01"), ev("a", "acting", "2026-10-23")]
    assert status_basis(events)[:2] == ("established", "2025-01-01")
    assert status_ground(events) == "government"


def test_a_lapsed_condition_ends_acting_and_falls_back():
    events = ACTING + [ev("w", "withdrawn", "2027-01", withdraws="a")]
    assert status_basis(events)[0] == "exploring"
    assert status_ground(events) == "government"
    assert status_ground([ev("a", "acting", "2026"), ev("w", "withdrawn", "2027", withdraws="a")]) is None


def test_acting_dates_stay_out_of_the_intervals():
    institute = {"status": "established", "outputs": []}
    events = [ev("c", "commitment", "2025-01-01"), ev("a", "acting", "2026-10-23")]
    assert all(value is None for value in intervals(institute, events, "2026-12-05").values())


def test_an_acting_event_needs_each_condition_bound_to_an_excerpt():
    from scripts.claim_checks import ACTING_CONDITIONS, required_claim_pointers

    data = {"jurisdictions": [{"id": "XX", "summary": "s", "timeline": [ACTING[0], {**ACTING[1], "conditions": {}}]}],
            "institutes": []}
    assert {f"/jurisdictions/0/timeline/1/conditions/{key}" for key in ACTING_CONDITIONS} <= required_claim_pointers(data)
    assert not any("/timeline/0/" in pointer for pointer in required_claim_pointers(data))


def test_the_schema_requires_conditions_on_acting_events_only():
    import json
    from pathlib import Path

    from jsonschema import Draft202012Validator

    schema = json.loads((Path(__file__).parents[1] / "schema/aisi.schema.json").read_text())
    event = schema["properties"]["jurisdictions"]["items"]["properties"]["timeline"]["items"]
    validator = Draft202012Validator({**event, "$defs": schema["$defs"]})
    base = {"id": "a", "date": "2026-10-23", "event": "acting", "instrument": "press_release", "description": "d", "source_ids": ["s"]}
    assert list(validator.iter_errors(base))
    conditions = dict.fromkeys(("state_body", "government_text", "self_description", "testing"), "x")
    assert not list(validator.iter_errors({**base, "conditions": conditions}))
    assert list(validator.iter_errors({**base, "conditions": {**conditions, "testing": ""}}))
    assert list(validator.iter_errors({**base, "event": "designated", "conditions": conditions}))
