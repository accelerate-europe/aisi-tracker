"""A set-up step that sets a status reads that status's word (owner, 17 Dec 2026, answer 69), from the one status map.

The page's STEP_LABEL names each timeline event; an event in published.IMPLIES must read LABEL[IMPLIES[event]], and no
other event may read a status word, so a step never claims a status it does not set.
"""

import re
from pathlib import Path

import pytest

from scripts.published import IMPLIES

PAGE = Path(__file__).parents[1] / "site/index.html"


ENTRY = re.compile(r'\s*(\w+):\s*"([^"\\]*)"\s*(?:,|$)')


def page_map(name, text):
    """The literal map; any entry that is not a plain `key: "word"` fails, so a computed or quoted value cannot slip past."""
    body = re.search(r"\bvar " + name + r" = \{(.*?)\};", text, re.S).group(1).strip()
    entries, at = {}, 0
    while at < len(body):
        match = ENTRY.match(body, at)
        assert match and match.end() > at, f"{name}: unreadable entry at {body[at:at + 40]!r}"
        entries[match.group(1)] = match.group(2)
        at = match.end()
    return entries


def label_faults(step, label):
    words = {label[status] for status in IMPLIES.values()}
    faults = [f"{event} reads {step.get(event)!r}, not {label[status]!r}" for event, status in IMPLIES.items() if step.get(event) != label[status]]
    faults += [f"{event} reads the status word {word!r} but sets no status" for event, word in step.items() if event not in IMPLIES and word in words]
    return faults


def test_status_steps_read_their_status_word():
    text = PAGE.read_text()
    assert label_faults(page_map("STEP_LABEL", text), page_map("LABEL", text)) == []


def test_the_check_refuses_a_drifted_or_borrowed_word():
    label = {"exploring": "Exploring", "proposed": "Proposed", "planned": "Planned", "established": "Established"}
    step = {"exploration_started": "Exploring", "proposed": "Proposed", "commitment": "Planned", "designated": "Established", "launched": "Started work"}
    assert label_faults(step, label) == []
    assert label_faults({**step, "commitment": "Announced"}, label) == ["commitment reads 'Announced', not 'Planned'"]
    assert label_faults({**step, "launched": "Established"}, label) == ["launched reads the status word 'Established' but sets no status"]


def test_the_reader_refuses_a_value_it_cannot_read_whole():
    assert page_map("M", 'var M = { a: "Planned", b: "Started work" };') == {"a": "Planned", "b": "Started work"}
    for body in ("a: 'Established'", 'a: "Planned" + " later"', 'a: WORD'):
        with pytest.raises(AssertionError):
            page_map("M", "var M = { " + body + " };")
