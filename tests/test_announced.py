"""The announced status (owner, 3 Dec 2026, D2): one status for a commitment or a formal proposal, dated from the first
announcing act, with the latest announcing act named on the Latest line (status_latest_event)."""

from scripts.published import latest_announcing, status_basis


def ev(eid, event, date, **extra):
    return {"id": eid, "event": event, "date": date, **extra}


KENYA = [
    ev("strategy", "commitment", "2025-03-27"),
    ev("roadmap", "commitment", "2025"),
    ev("draft", "proposed", "2026-07"),
]


def test_kenya_is_announced_from_its_strategy_with_the_draft_policy_latest():
    assert status_basis(KENYA)[:2] == ("announced", "2025-03-27")
    assert KENYA[latest_announcing(KENYA)]["id"] == "draft"


def test_a_year_only_date_starts_on_1_january_and_ties_go_to_the_greater_id_in_any_order():
    events = [ev("a", "commitment", "2025-03-27"), ev("b", "commitment", "2025")]
    assert events[latest_announcing(events)]["id"] == "a"
    same = [ev("a", "proposed", "2025-03"), ev("b", "commitment", "2025-03")]
    assert same[latest_announcing(same)]["id"] == "b"
    assert same[::-1][latest_announcing(same[::-1])]["id"] == "b"


def test_withdrawn_acts_and_acts_before_a_closure_never_count():
    events = KENYA + [ev("w", "withdrawn", "2026-08", withdraws="draft")]
    assert events[latest_announcing(events)]["id"] == "strategy"
    closed = [ev("old", "proposed", "2023"), ev("c", "closed", "2024"), ev("new", "commitment", "2025")]
    assert closed[latest_announcing(closed)]["id"] == "new"


def test_only_an_announced_status_has_a_latest_line():
    assert latest_announcing([ev("a", "commitment", "2023"), ev("d", "designated", "2024")]) is None
    assert latest_announcing([ev("x", "exploration_started", "2024")]) is None
    assert latest_announcing([]) is None


def test_the_dating_act_does_not_depend_on_the_authored_order():
    assert status_basis(KENYA[::-1])[:2] == ("announced", "2025")
    assert status_basis([ev("p", "proposed", "2026-07"), ev("c", "commitment", "2025-03-27")])[:2] == ("announced", "2025-03-27")
