"""Exercise the shared SVG construction and gate's geometry checks in Node, without a browser."""

import json
import re
import subprocess

import pytest

from conftest import ROOT
from scripts import check_page


@pytest.fixture(scope="module")
def harness():
    source = (ROOT / "site/index.html").read_text()
    drawing = source[source.index("  function svgEl("):source.index("  // One matcher for the map search")]
    dot = source[source.index("    function dotMark("):source.index("    // Short names:")]
    # Read the actual ordered status rules so CSS regressions reach the gate, too. Layout/paint still need CI.
    rules = []
    for selectors, declarations in re.findall(r"^((?:\.(?:status-|dot-ground)[^{]+))\{([^}]+)\}", source, re.M):
        rules.append([selectors.strip(), dict(part.strip().split(":", 1) for part in declarations.split(";") if ":" in part)])
    return r"""
const assert = require('node:assert/strict');
class Element {
  constructor(tag) { this.localName = tag; this.attrs = {}; this.children = []; this.overrides = {}; this.dataset = {}; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] ?? null; }
  appendChild(n) { this.children.push(n); n.parentElement = this; return n; }
  get previousElementSibling() { return this.parentElement?.children[this.parentElement.children.indexOf(this) - 1] || null; }
  get nextElementSibling() { return this.parentElement?.children[this.parentElement.children.indexOf(this) + 1] || null; }
  get childElementCount() { return this.children.length; }
  get classList() { return { contains: c => (this.attrs.class || '').split(' ').includes(c) }; }
  matches(selectors) { return selectors.split(',').some(s => { const [tag, ...classes] = s.trim().split('.'); return (!tag || tag === this.localName) && classes.every(c => this.classList.contains(c)); }); }
  closest(s) { return this.matches(s) ? this : this.parentElement?.closest(s) || null; }
  get ownerSVGElement() { return this.parentElement?.closest('svg'); }
  getScreenCTM() { const k = this.ownerSVGElement.scale; return { a: k, b: 0, c: 0, d: k, e: this.offset || 0, f: 0 }; }
}
let region = 'Europe';
const document = {
  createElementNS: (_, tag) => new Element(tag),
  querySelector: s => { assert.equal(s, '#region-chips [aria-pressed="true"]'); return { dataset: { region } }; }
};
function el(tag, cls) { const n = new Element(tag); if (cls) n.setAttribute('class', cls); return n; }
const token = name => name, rgb = value => [value], ratio = () => 4;
""" + f"const rules = {json.dumps(rules)};\n" + r"""
function getComputedStyle(node) {
  const result = { fill: 'black', stroke: 'none', strokeWidth: '1', vectorEffect: 'none', opacity: '1', fillOpacity: '1', strokeOpacity: '1', visibility: 'visible', display: 'inline' };
  for (const [selectors, declarations] of rules) if (node.matches(selectors)) for (const [key, value] of Object.entries(declarations)) {
    result[key.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = value.trim().replace(/^var\((.+)\)$/, '$1');
  }
  return Object.assign(result, node.overrides);
}
""" + drawing + dot + check_page.STATUS_DRAWING_JS + r"""
// highlight: '' for the resting dot and its target, 'temp' (hover, focus: 1.35 times) or 'sel' (selected: 1.6 times), each with its name.
function mapMark(status, scale, narrow = false, highlight = '') {
  const svg = el('svg', narrow ? 'map-narrow' : 'map-wide'); svg.scale = scale;
  const group = svg.appendChild(el('g', highlight ? 'hl-' + highlight : ''));
  const radius = { Europe: 10, Americas: 7.5, Asia: 8, Africa: 8, Oceania: 8, World: 6.5 }[region] * (narrow ? (region === 'World' ? .95 : .72) : 1);
  const mark = dotMark(group, 20, 30, radius * ({ '': 1, temp: 1.35, sel: 1.6 })[highlight], status);
  if (highlight) svgEl('text', { class: 'hl-name' }, group);
  else svgEl('circle', { cx: 20, cy: 30, r: Math.max(radius + 4, narrow ? 18 : 17), class: 'tgt' }, group).dataset.j = 'fixture';
  return mark;
}
function swatch(status) {
  const sw = statusSwatch(status), svg = sw.children[0]; svg.scale = .13;
  return svg.children.find(n => n.localName === 'circle' && !n.classList.contains('dot-ground'));
}
"""


def run(harness, body):
    result = subprocess.run(["node", "-e", harness + body], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_shared_drawing_at_map_scales_and_in_swatches(harness):
    run(harness, r"""
for (const status of ['established', 'planned', 'proposed', 'exploring', 'none_identified']) {
  assert.equal(measureStatusDrawing(swatch(status), status).drawing, true, status + ' swatch');
  for (region of ['Europe', 'Americas', 'Asia', 'Africa', 'Oceania', 'World']) {
    for (const narrow of [false, true]) for (const scale of [.73, .835, 1, 1.083, 1.7]) for (const highlight of ['', 'temp', 'sel']) {
      const mark = mapMark(status, scale, narrow, highlight);
      assert.equal(measureStatusDrawing(mark, status).drawing, true, [status, region, narrow, scale, highlight].join(' '));
      const ground = mark.parentElement.children[0];
      assert.equal(+ground.getAttribute('r'), +mark.getAttribute('data-layout-r') * (status === 'none_identified' ? .6 : 1));
      assert.equal(getComputedStyle(ground).fill, 'none'); // hollow: the country shows through
      if (status !== 'none_identified') assert.equal(getComputedStyle(ground).stroke, 'none');
      if (highlight) { // the wrong scale for the highlight is refused
        const other = mapMark(status, scale, narrow, highlight === 'temp' ? 'sel' : 'temp');
        other.parentElement.setAttribute('class', 'hl-' + highlight);
        assert.equal(measureStatusDrawing(other, status).drawing, false, ['scale', status, region, narrow, highlight].join(' '));
      }
    }
  }
}
""")


@pytest.mark.parametrize("mutation", [
    "ground.setAttribute('r', 10)",
    "ground.setAttribute('cx', 21)",
    "ground.offset = 1",
    "ground.overrides.strokeWidth = '3'",
    "ground.overrides.strokeWidth = '5'",
    "ground.overrides.vectorEffect = 'none'",
    "ground.overrides.fill = '--ground'",
    "ground.overrides.stroke = '--paper'",
    "ground.overrides.opacity = '.5'",
    "ground.overrides.fillOpacity = '0'",
    "ground.overrides.strokeOpacity = '0'",
    "ground.overrides.display = 'none'",
    "ground.overrides.visibility = 'hidden'",
    "ground.setAttribute('class', '')",
    "mark.parentElement.children.unshift(el('circle', 'dot-ground'))",
    "mark.setAttribute('r', 5)",
    "mark.setAttribute('data-layout-r', 9)",
    "mark.overrides.strokeWidth = '.9'",
])
def test_gate_rejects_broken_halo_in_map_legend_and_highlight(harness, mutation):
    run(harness, r"""
for (const mark of [mapMark('none_identified', .835), mapMark('none_identified', 1.083, true), mapMark('none_identified', .835, false, 'temp'), mapMark('none_identified', .835, false, 'sel'), swatch('none_identified')]) {
  const ground = mark.previousElementSibling;
""" + mutation + r""";
  assert.equal(measureStatusDrawing(mark, 'none_identified').drawing, false);
}
""")


@pytest.mark.parametrize("mutation", [
    "mark.nextElementSibling.setAttribute('r', 10)",
    "mark.nextElementSibling.setAttribute('cx', 21)",
    "mark.setAttribute('data-layout-r', 9); mark.setAttribute('r', 5.4); ground.setAttribute('r', 5.4)",
])
def test_gate_keeps_layout_and_target_independent_of_drawn_radius(harness, mutation):
    run(harness, "const mark = mapMark('none_identified', .835), ground = mark.previousElementSibling;\n" + mutation + ";\nassert.equal(measureStatusDrawing(mark, 'none_identified').drawing, false);")


def test_gate_checks_every_none_dot_and_the_legend(harness):
    class Capture:
        def evaluate(self, expression):
            return expression

    expression = check_page.check_none_halos(Capture()).replace(check_page.CONTRAST_JS, "")
    run(harness, r"""
const innerWidth = 1000;
const land = mapMark('none_identified', .835), sea = mapMark('none_identified', .835), legend = swatch('none_identified');
sea.nextElementSibling.dataset.j = 'sea';
const svg = { getClientRects: () => [1], querySelectorAll: () => [land, sea] };
document.querySelectorAll = () => [svg];
const query = document.querySelector;
document.querySelector = s => s.includes('#legend') ? legend : query(s);
const check = """ + expression + r""";
assert.deepEqual(check(), []);
sea.previousElementSibling.overrides.strokeWidth = '5';
assert.equal(check().length, 1);
assert.match(check()[0], /sea/);
legend.previousElementSibling.overrides.opacity = '0';
assert.equal(check().length, 2);
""")
