"""Above eight steps the Timeline opens on the latest ones; the earlier ones fold above them (owner, 16 Dec 2026, item 41)."""

import json
import subprocess
from pathlib import Path

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"

STUBS = """
function el(tag, cls, text) { return { tag, className: cls || "", text: text || "", children: [], dataset: {}, attrs: {},
  setAttribute(k, v) { this.attrs[k] = v; }, appendChild(n) { this.children.push(n); return n; } }; }
const statusSwatch = () => el("span", "sw"), updateDateline = (d) => el("p", "dateline", d), prose = (t) => t, cite = () => el("span", "cites");
const STEP_LABEL = {}, NAMED_LABEL = {}, STATE_WORDS = { next: "Next", earlierSteps: "Show earlier steps" };
"""


def render(count: int, next_step: bool = False, news: tuple = ()):
    page = PAGE.read_text()
    source = page[page.index("  var FOLD_MIN ="):page.index("  function shownAndHidden(")]
    source += page[page.index("  var STEPS_OPEN ="):page.index("  // Place in the EU framework")]
    steps = [{"id": f"s{n}", "date": f"20{10 + n}", "text": f"Step {n}.", "cited": []} for n in range(count)]
    nxt = {"id": "next", "date": "2030", "text": "Next.", "cited": []} if next_step else None
    script = STUBS + source + f"""
const news = {json.dumps(news)}.map(date => ({{ date, row: () => Object.assign(el("div"), {{ classList: {{ add() {{}} }}, news: date }}) }}));
const out = stateSteps({json.dumps(steps)}, {json.dumps(nxt)}, cite, news);
const ids = list => list.children.map(li => li.dataset.event || (li.id ? li.id + " " : "") + li.children[1].news);
console.log(JSON.stringify(out.className === "setup-steps" ? {{open: ids(out)}} :
  {{fold: out.children[0].children[0].text, earlier: ids(out.children[0].children[1]), open: ids(out.children[1])}}));"""
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


def test_eight_steps_stay_open():
    assert render(8) == {"open": [f"s{n}" for n in range(8)]}


def test_above_eight_the_latest_eight_open_and_the_earlier_fold_above():
    got = render(11)
    assert got == {"fold": "Show earlier steps (3)", "earlier": ["s0", "s1", "s2"], "open": [f"s{n}" for n in range(3, 11)]}


def test_the_dated_next_step_counts_and_stays_open_last():
    got = render(9, next_step=True)
    assert got["fold"] == "Show earlier steps (2)" and got["open"][-1] == "next" and len(got["open"]) == 8


def test_one_step_over_the_limit_shows_instead_of_folding():
    """A fold hides two records or more, never one (owner, 17 Dec 2026)."""
    assert render(8, next_step=True) == {"open": [f"s{n}" for n in range(8)] + ["next"]}


def test_news_lines_stand_in_their_place_by_date_and_keep_the_address():
    """One section for what happened (owner, 22 Dec 2026): the first news line keeps the address of the section it came from."""
    assert render(3, news=("2013", "2011-05", "2011")) == {"open": ["s0", "s1", "news 2011", "2011-05", "s2", "2013"]}
