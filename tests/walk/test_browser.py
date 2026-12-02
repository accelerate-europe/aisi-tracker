"""Static rule probes. Missing Chromium fails with AISI_REQUIRE_CHROMIUM=1 (CI), otherwise skips."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from scripts import check_page

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).with_name("fixtures")
pytestmark = pytest.mark.chromium


def walk_fixture(tmp_path, markup):
    dist = tmp_path / 'site'
    dist.mkdir()
    (dist / 'index.html').write_text(markup)
    out = tmp_path / 'out'
    result = subprocess.run(['uv', 'run', '--locked', 'scripts/walk.py', '--dist', str(dist),
                             '--out', str(out), '--views', '320-light'],
                            cwd=ROOT, capture_output=True, text=True, timeout=90)
    if result.returncode == 3:
        if os.environ.get("AISI_REQUIRE_CHROMIUM") == "1":
            pytest.fail(result.stderr.strip())
        pytest.skip(result.stderr.strip())
    assert result.returncode in (0, 1), result.stdout + result.stderr
    return result, json.loads((out / 'findings.json').read_text())['findings']


def info_styles():
    # Read the shared page rules so the regression follows the real geometry and stacking order.
    prefixes = ('.info {', '.info::before {', ':root[data-js] .info::after {', '.info-letter {',
                'a, abbr.g,', 'a::before,', '.cite-group, .cn {', '.cite-group::before, .cn::before {', '.cites {',
                '@property --cite-line', ':where(:not(.cn, .cites, .cite-group, .cite-fallback))')
    lines = (ROOT / 'site/index.html').read_text().splitlines()
    tokens = '\n'.join(line for line in lines if line.strip().startswith('--size-info:'))
    return ':root {\n' + tokens + '\n}\n' + '\n'.join(line for line in lines if line.startswith(prefixes))


def test_inline_targets_keep_their_line_reachability_and_standalone_boundary(tmp_path):
    source = (ROOT / 'site/index.html').read_text()
    text_rules = source[source.index('a, abbr.g,'):source.index('li:has(> .reread-tail)')]
    region_rules = '\n'.join(line for line in source.splitlines() if line.startswith(
        ('.region-rows', '.region-short-name', '.pick {', '.fund-figure abbr.g::before')))
    markup = '''<!doctype html><html data-js><head><link rel="icon" href="data:,"><style>
      :root { --hit:28px; --fund-hit:44px; --size-meta:12px; --sp-3:12px; --type-body:16px/24px monospace; }
      body { font:16px/24px monospace; color:black; background:white; }
      p { margin:32px 0; width:240px; }
      INFO_STYLES
      TEXT_RULES
      REGION_RULES
      #too-tall::before { top:50%; height:44px; transform:translateY(-50%); }
      #wrapping { overflow-wrap:anywhere; }
      #atomic { display:inline-block; max-width:120px; }
      #clipping { width:100px; overflow:hidden; white-space:nowrap; }
      .region-rows { width:200px; padding:0; }
      .region-rows .small { max-width:90px; font:14px/20px monospace; }
      .cite-group { padding:0; border:0; background:none; }
    </style></head><body>
      <p class="running-text">Text <abbr tabindex="0" id="inline">term</abbr> on a line.<br>Another line.</p>
      <p class="running-text">Text <abbr tabindex="0" class="g" id="too-tall">term</abbr> on a line.<br>Another line.</p>
      <p><abbr tabindex="0" class="g" id="alone">term</abbr></p>
      <p class="running-text" id="clipping">X <abbr tabindex="0" class="g" id="clipped">abcdefghijkl</abbr> tail</p>
      <p class="running-text">Text <abbr tabindex="0" class="g" id="wrapping">a long glossary term that wraps over several lines</abbr> tail.</p>
      <p class="running-text">Text <abbr tabindex="0" class="g" id="atomic">an atomic glossary term wrapping onto several lines</abbr> tail.</p>
      <p class="running-text">Text <abbr tabindex="0" class="g" id="long">LONG_TEXT</abbr> tail.</p>
      <div class="v"><span class="smark value" tabindex="0" id="missing-work">None found yet</span></div>
      <p>Text <span class="cite-glue"><abbr tabindex="0" class="g val" id="value">value</abbr><span class="cites"><button class="cite-group" id="citation" type="button">1–2</button></span></span></p>
      <p><span class="fund-figure"><strong><abbr tabindex="0" class="g val" id="figure">€2m</abbr></strong><span class="cites"><a class="cn" href="#" id="figure-citation">1</a></span></span></p>
      <ul class="region-rows"><li><button class="pick">State</button><span class="small"><abbr tabindex="0" class="g region-short-name" id="region-name"><span>A very long institute name</span></abbr></span></li></ul>
      <script>
        const figure = document.querySelector('#figure'), target = getComputedStyle(figure, '::before');
        if (parseFloat(target.minHeight) !== 44 || target.transform === 'none') throw new Error('Funding figure lost its centred --fund-hit');
      </script>
    </body></html>'''.replace('INFO_STYLES', info_styles()).replace('TEXT_RULES', text_rules).replace('REGION_RULES', region_rules).replace('LONG_TEXT', 'Long text ' * 150)
    _, findings = walk_fixture(tmp_path, markup)
    labels = {example.split(': ', 1)[0] for f in findings if f['rule'] == 'hit-size' for example in f['examples']}
    # Inline eligibility does not shrink the funding figure's explicit --fund-hit.
    assert labels == {'too-tall', 'clipped'}, findings
    result = json.loads((tmp_path / 'out/findings.json').read_text())
    targets = {target['label'] for target in result['views'][0]['one_line_targets']}
    assert targets == {'inline', 'too-tall', 'clipped', 'wrapping', 'atomic', 'long', 'value', 'citation', 'figure', 'figure-citation'}
    assert any('extends outside its text line' in example for f in findings for example in f['examples'])
    assert not [f for f in findings if f['rule'] in ('walk-error', 'page-error', 'console-error')], findings


@pytest.mark.parametrize('pseudo', ['before', 'after'])
def test_walk_credits_only_reachable_pseudo_extensions(tmp_path, pseudo):
    markup = '''<!doctype html><html data-js><head><link rel="icon" href="data:,"><style>
      :root { --hit:44px; --info-hit:44px; --muted:black; --weight-body:400; }
      body { font:16px/24px sans-serif; background:white; min-height:1800px; }
      .probe { position:absolute; left:100px; width:20px; height:20px; border:0; padding:0; }
      .probe::PSEUDO { content:""; position:absolute; width:44px; height:44px; top:50%; left:50%; transform:translate(-50%,-50%); }
      #reachable { top:60px; } #clipped { top:140px; overflow:hidden; }
      #covered { top:220px; } #cover { position:absolute; left:80px; top:205px; width:60px; height:10px; z-index:1; }
      #parent { position:absolute; top:300px; left:100px; width:20px; height:20px; overflow:hidden; }
      #parent-clipped { position:relative; left:0; }
      #far { top:1500px; }
      /* 22px tall with its border; the 42px extension from top:0 reaches 44px only from the padding edge. */
      #bordered { top:460px; border-top:2px solid black; }
      #bordered::PSEUDO { top:0; left:0; height:42px; transform:none; }
      INFO_STYLES
      #real-info { position:absolute; top:380px; left:100px; }
    </style></head><body>
      <button id="reachable" class="probe">X</button><button id="clipped" class="probe">X</button>
      <button id="covered" class="probe">X</button><button id="cover" aria-label="cover"></button>
      <div id="parent"><button id="parent-clipped" class="probe">X</button></div>
      <button id="real-info" class="info"><span class="info-letter">i</span></button>
      <button id="far" class="probe">X</button><button id="bordered" class="probe">X</button>
    </body></html>'''.replace('PSEUDO', pseudo).replace('INFO_STYLES', info_styles())
    _, findings = walk_fixture(tmp_path, markup)
    # findings.json groups findings; each example starts with the failing element's label.
    labels = {example.split(': ', 1)[0] for f in findings if f['rule'] == 'hit-size' for example in f['examples']}
    # Hit-testing only removes credit: ::before keeps its border-box origin, so the bordered probe still falls short.
    assert labels == {'clipped', 'parent-clipped', 'covered', 'cover'} | ({'bordered'} if pseudo == 'before' else set()), findings
    assert not [f for f in findings if f['rule'] in ('page-error', 'console-error')], findings


def test_information_target_grid_detects_holes_large_neighbours_and_stolen_centres(tmp_path):
    script = check_page.BROWSER_GEOMETRY + check_page.INFO_TARGET_JS + '''
      const info=document.querySelector('.info'), cover=document.querySelector('#cover');
      const require=(ok, message)=>{ if (!ok) throw new Error(message); };
      const target=()=>infoTarget(info);
      require(!target().errors.length, 'real info geometry: '+JSON.stringify(target()));
      // This small obstruction falls between the former five-by-five probes.
      cover.style.cssText='position:absolute;left:184px;top:184px;width:3px;height:3px;z-index:2';
      require(target().errors.some(e=>e.includes('misses')), 'sparse grid missed an interior hole');
      cover.setAttribute('role','button'); cover.tabIndex=0;
      cover.style.cssText='position:absolute;left:178px;top:178px;width:16px;height:44px;z-index:2';
      require(target().errors.some(e=>e.includes('another control lies inside')), 'a neighbour inside the square was not rejected');
      // A neighbour can be intact inside the info square but obstructed elsewhere on its own box.
      cover.style.cssText='position:absolute;left:150px;top:196px;width:35px;height:8px;z-index:2';
      const blocker=document.createElement('span'); blocker.style.cssText='position:absolute;left:150px;top:196px;width:27px;height:8px;z-index:3';
      document.body.append(blocker);
      require(target().errors.some(e=>e.includes('centre or box obstructed')), 'neighbour centre and own box not tested');
      blocker.remove(); cover.remove();
      // A clipped extension must fail the page gate as well as the walk.
      info.style.overflow='hidden';
      require(target().errors.some(e=>e.includes('misses')), 'clipped info extension accepted');
      info.style.overflow='';
    '''
    markup = '''<!doctype html><html data-js><head><link rel="icon" href="data:,"><style>
      :root { --hit:44px; --info-hit:44px; --muted:black; --weight-body:400; }
      body { font:16px/24px sans-serif; background:white; }
      INFO_STYLES
      .info { position:absolute; left:200px; top:200px; margin:0; transform:translate(-50%,-50%); }
    </style></head><body><button class="info" id="real-info"><span class="info-letter">i</span></button>
      <span id="cover"></span><script>SCRIPT</script></body></html>'''.replace('INFO_STYLES', info_styles()).replace('SCRIPT', script)
    _, findings = walk_fixture(tmp_path, markup)
    assert not [f for f in findings if f['rule'] in ('page-error', 'console-error', 'hit-size')], findings


@pytest.mark.parametrize("name, rules", [
    ("clean", set()),
    ("overflow", {"horizontal-overflow"}),
    ("overlap", {"text-overlap"}),
    ("clipping", {"clipped-text"}),
    ("hit", {"hit-size"}),
    ("contrast", {"contrast"}),
    ("pitch", {"line-pitch"}),
    ("console", {"console-error"}),
    ("page-error", {"page-error"}),
    ("take-over", {"take-over"}),
])
def test_static_page(tmp_path, name, rules):
    result, findings = walk_fixture(tmp_path, (FIXTURES / f"{name}.html").read_text())
    assert result.returncode == (1 if rules else 0), result.stdout + result.stderr
    assert {finding["rule"] for finding in findings} == rules, findings
