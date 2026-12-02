"""The fold gate's content comparison and lazy traversal, without launching a browser."""

import json
import subprocess
from pathlib import Path

import pytest

from scripts import check_page


@pytest.mark.parametrize("revealed, features, fails", [
    ("Canada France", {}, True),
    ("Our institute studies advanced systems and publishes detailed independent research for everyone", {}, False),
    ("Canada (2024)", {}, False),
    ("Canada France", {"links": [{"text": "Canada", "targets": ["#canada"]}]}, False),
    ("Canada France", {"figures": 1}, False),
    ("Canada France", {"controls": [{"text": "Canada", "targets": ["#canada"]}]}, True),
    ("Canada Details", {"controls": [{"text": "Details", "targets": []}]}, False),
])
def test_fold_requires_new_words_or_added_content(revealed, features, fails):
    assert check_page.fold_value_counts("Not published: Canada, France", revealed, **features)["fails"] is fails


def test_fold_words_ignore_case_whitespace_punctuation_and_stop_words():
    counts = check_page.fold_value_counts("Not published: Canada, France (2024)", "  CANADA;\nFrance! The 2024.")
    assert counts["fails"]
    assert counts["new_words"] == counts["new_numbers"] == 0
    assert counts["revealed_words"] == 2


def test_fold_threshold_counts_distinct_words_and_does_not_stem_plurals():
    assert check_page.FOLD_MIN_NEW_WORDS == 3
    assert check_page.fold_value_counts("Members", "Research research science")["fails"]
    assert not check_page.fold_value_counts("Members", "Research science testing")["fails"]
    assert check_page.fold_value_counts("Partner", "Partners")["new_words"] == 1


@pytest.mark.parametrize("line, revealed, new_numbers", [
    ("1.5", "5.1", 1),
    ("1,000", "1000", 0),
    ("1000", "1,000", 0),
    ("1,234.50", "1234.5", 0),
    ("1 5", "1.5", 1),
    ("0.5", ".5", 0),
    ("5", ".5", 1),
    ("1", "-1", 1),
    ("-1", "−1", 0),
    ("2024 2025", "2024-2025", 0),
])
def test_fold_compares_whole_numeric_values(line, revealed, new_numbers):
    counts = check_page.fold_value_counts(line, revealed)
    assert counts["new_numbers"] == new_numbers
    assert counts["fails"] is (new_numbers == 0)


@pytest.mark.parametrize("kind, text, targets, line_targets, qualifies", [
    ("links", "Canada", ["#canada"], [], True),
    ("links", "Canada", ["#canada"], ["#canada"], False),
    ("links", "Evidence", ["#canada"], ["#canada"], True),
    ("links", "Canada", [], [], False),
    ("controls", "Canada", ["#records-ca"], [], False),
    ("controls", "Canada", ["#records-ca"], ["#records-ca"], False),
    ("controls", "Evidence", ["#records-ca"], ["#records-ca"], True),
    ("controls", "Canada", [], [], False),
    ("controls", "", ["#records-ca"], [], False),
    ("controls", "", [], [], False),
])
def test_interactions_need_new_words_or_a_new_destination(kind, text, targets, line_targets, qualifies):
    counts = check_page.fold_value_counts("Canada", text, line_targets=line_targets, **{kind: [{"text": text, "targets": targets}]})
    assert counts["new_" + kind] == int(qualifies)
    assert counts["fails"] is not qualifies


def test_fold_diagnostic_names_control_section_and_all_counts():
    errors = check_page.fold_value_errors([dict(name="Not published", section="funding", line="Canada France", revealed="Canada France", links=[], figures=0, controls=[], line_targets=[])])
    assert len(errors) == 1
    assert "Not published (#funding)" in errors[0]
    for count in ("line_words=2", "revealed_words=2", "new_words=0", "new_numbers=0", "links=0", "figures=0", "controls=0"):
        assert count in errors[0]


def test_fold_value_has_an_independent_job_at_fold_layout_widths():
    assert check_page.FOLD_WIDTHS == (1440, 1000, 390)
    assert ("interactions", check_page.check_fold_value, ()) in check_page.browser_jobs(Path("site"), {}, None)
    assert check_page.JOB_COST["interactions/check_fold_value"] > check_page.DEFAULT_COST


def test_fold_walk_opens_closed_lazy_folds_and_only_counts_newly_visible_content():
    # This DOM models event timing and visibility, not page markup: lazy quotes, a nested
    # fold, a partly visible controlled list and a removed preview exercise distinct paths.
    harness = r"""
const assert = require('node:assert/strict');
const selector = SELECTOR, nonContent = NON_CONTENT;
class Element {
  constructor(tag, text = '', attrs = {}) {
    this.tagName = tag.toUpperCase(); this.attrs = attrs; this.children = []; this.childNodes = [];
    this.parentElement = null; this.isConnected = true; this.hidden = false; this._open = false; this.listeners = [];
    if (text) this.childNodes.push({nodeType: 3, textContent: text, parentElement: this});
  }
  append(n) { n.parentElement = this; this.children.push(n); this.childNodes.push(n); return n; }
  get id() { return this.attrs.id || ''; }
  get textContent() { return this.childNodes.map(n => n.textContent).join(' '); }
  get innerText() { return this.textContent; }
  getAttribute(k) { return this.attrs[k] ?? null; }
  matches(s) {
    if (s === selector) return this.tagName === 'DETAILS' || 'aria-expanded' in this.attrs && 'aria-controls' in this.attrs;
    if (s === nonContent || s.startsWith('.view-switch')) return false;
    if (s === 'details:not([open])') return this.tagName === 'DETAILS' && !this.open;
    if (s === '.vh, [hidden], script, style, template') return this.hidden;
    return s.split(/,\s*/).some(part => {
      if (part === '[tabindex="0"]') return this.attrs.tabindex === '0';
      if (part === 'a[href]') return this.tagName === 'A' && 'href' in this.attrs;
      return this.tagName.toLowerCase() === part;
    });
  }
  closest(s) { for (let n = this; n; n = n.parentElement) if (n.matches(s)) return n; return null; }
  contains(n) { for (; n; n = n.parentElement) if (n === this) return true; return false; }
  querySelectorAll(s) { return this.children.flatMap(n => [...(s === '*' || n.matches(s) ? [n] : []), ...n.querySelectorAll(s)]); }
  querySelector(s) { return s === ':scope > summary' ? this.children.find(n => n.tagName === 'SUMMARY') : this.querySelectorAll(s)[0]; }
  checkVisibility() { for (let n = this; n; n = n.parentElement) if (n.hidden) return false; return true; }
  addEventListener(type, fn) { assert.equal(type, 'toggle'); this.listeners.push(fn); }
  get open() { return this._open; }
  set open(value) {
    this._open = value;
    setTimeout(() => { if (value && this.onOpen) { this.onOpen(); this.onOpen = null; } const listeners = this.listeners.splice(0); listeners.forEach(fn => fn()); }, 0);
  }
  click() { this.onClick(); }
}
const body = new Element('body'), section = body.append(new Element('section', '', {id: 'example'}));
const lazy = section.append(new Element('details')); lazy.append(new Element('summary', 'Quote'));
lazy.onOpen = () => {
  lazy.append(new Element('p', 'Research science testing'));
  const nested = lazy.append(new Element('details')); nested.append(new Element('summary', 'Other evidence'));
  nested.onOpen = () => nested.append(new Element('p', 'Canada France'));
};
const line = section.append(new Element('div', 'Canada France'));
const button = line.append(new Element('button', '', {'aria-expanded':'false', 'aria-controls':'entries', display:'inline-flex'}));
button.append(new Element('span', 'Earlier', {display:'block'}));
const preview = line.append(new Element('p', 'Current preview'));
const entries = line.append(new Element('ul', '', {id:'entries'}));
const prior = entries.append(new Element('li', 'Already visible research evidence'));
prior.append(new Element('a', 'Existing link', {href:'#old'}));
const extra = entries.append(new Element('li', 'Canada France')); extra.hidden = true;
button.onClick = () => { const opened = button.attrs['aria-expanded'] !== 'true'; button.attrs['aria-expanded'] = String(opened); extra.hidden = !opened; preview.hidden = opened; };
const block = section.append(new Element('div'));
const blockEntries = block.append(new Element('ul', '', {id:'block-entries'}));
blockEntries.append(new Element('li', 'Research science testing'));
const blockExtra = blockEntries.append(new Element('li', 'Research science testing')); blockExtra.hidden = true;
const blockButton = block.append(new Element('button', 'Show earlier', {'aria-expanded':'false', 'aria-controls':'block-entries', display:'flex'}));
blockButton.onClick = () => { const opened = blockButton.attrs['aria-expanded'] !== 'true'; blockButton.attrs['aria-expanded'] = String(opened); blockExtra.hidden = !opened; };
// The removed Funding pattern: the line prints every name, then reveals record-opening buttons.
const funding = section.append(new Element('div'));
const names = 'Not published: Canada, France, Germany';
const fundingToggle = funding.append(new Element('button', names, {'aria-expanded':'false', 'aria-controls':'fund-list', display:'flex'}));
const fundList = funding.append(new Element('ul', '', {id:'fund-list'})); fundList.hidden = true;
fundingToggle.onClick = () => { const opened = fundingToggle.attrs['aria-expanded'] !== 'true'; fundingToggle.attrs['aria-expanded'] = String(opened); fundList.hidden = !opened; };
for (const state of ['Canada','France','Germany']) {
  const row = fundList.append(new Element('li'));
  const open = row.append(new Element('button', state, {'aria-expanded':'false', 'aria-controls':'record-' + state}));
  const record = row.append(new Element('div', 'Research science testing', {id:'record-' + state})); record.hidden = true;
  open.onClick = () => { const opened = open.attrs['aria-expanded'] !== 'true'; open.attrs['aria-expanded'] = String(opened); record.hidden = !opened; };
}
global.Node = {TEXT_NODE: 3};
global.getComputedStyle = n => ({display:n.attrs.display || (n.tagName === 'A' ? 'inline' : 'block')});
global.requestAnimationFrame = fn => setTimeout(fn, 0);
global.document = {
  body, baseURI:'https://example.test/', getElementById: id => [body, ...body.querySelectorAll('*')].find(n => n.id === id),
  querySelectorAll: s => body.querySelectorAll(s),
  createRange: () => ({selectNodeContents(){}, getClientRects: () => [{width:1, height:1}]})
};
(FOLD_JS)({selector, nonContent}).then(result => {
  assert.deepEqual(result.errors, []);
  assert.equal(result.samples.length, 8);
  const quote = result.samples.find(n => n.name === 'Quote');
  assert.ok(quote.revealed.includes('Research science testing'));
  assert.equal(quote.controls.length, 1); // The newly revealed nested summary, never Quote's own summary.
  assert.deepEqual(quote.controls[0], {text:'Other evidence', targets:[]});
  const nested = result.samples.find(n => n.name === 'Other evidence');
  assert.equal(nested.revealed, 'Canada France'); assert.equal(nested.controls.length, 0);
  const earlier = result.samples.find(n => n.name === 'Earlier');
  assert.ok(earlier.line.includes('Canada France')); assert.ok(earlier.line.includes('Earlier'));
  assert.ok(!earlier.line.includes('Current preview'));
  assert.ok(!earlier.line.includes('Already visible'));
  assert.ok(!earlier.line.includes('Canada France Canada France'));
  assert.equal(earlier.revealed, 'Canada France'); assert.equal(earlier.links.length, 0);
  assert.deepEqual(earlier.line_targets, ['https://example.test/#entries']);
  const afterList = result.samples.find(n => n.name === 'Show earlier');
  assert.equal(afterList.line, 'Show earlier'); assert.equal(afterList.revealed, 'Research science testing');
  assert.equal(lazy.open, false); assert.equal(lazy.querySelectorAll('details')[0].open, false);
  assert.equal(button.attrs['aria-expanded'], 'false'); assert.equal(extra.hidden, true); assert.equal(preview.hidden, false);
  const oldFunding = result.samples.find(n => n.name === names);
  assert.equal(oldFunding.line, names); assert.equal(oldFunding.revealed, 'Canada France Germany');
  assert.deepEqual(oldFunding.controls.map(n => n.targets), ['Canada','France','Germany'].map(n => ['https://example.test/#record-' + n]));
  console.log(JSON.stringify(oldFunding));
}).catch(error => { console.error(error); process.exitCode = 1; });
"""
    harness = harness.replace("SELECTOR", json.dumps(check_page.FOLD_SELECTOR)).replace("NON_CONTENT", json.dumps(check_page.FOLD_NON_CONTENT)).replace("FOLD_JS", check_page.FOLD_VALUE_JS)
    result = subprocess.run(["node", "-e", harness], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    errors = check_page.fold_value_errors([json.loads(result.stdout)])
    assert len(errors) == 1
    assert "revealed controls repeat the line's names" in errors[0]
    assert "put the links on the line itself, as in Funding" in errors[0]
