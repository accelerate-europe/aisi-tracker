"""No browser or Playwright imports are needed for the report contract."""

import json
import subprocess
from types import SimpleNamespace

import pytest

from scripts import check_page
from scripts.walk import INSTALL, MEASURE, RULE_HELPERS, group_findings, report, signature, write_result


def javascript(body, data=None, source=RULE_HELPERS):
    result = subprocess.run(
        ["node", "-e", "const fs = require('node:fs'); const p = JSON.parse(fs.readFileSync(0, 'utf8')); "
         "Promise.resolve(new Function('data', p.source + '\\n' + p.body)(p.data))"
         ".then(value => process.stdout.write(JSON.stringify(value)))"
         ".catch(error => { console.error(error); process.exitCode = 1; });"],
        input=json.dumps({"source": source, "body": body, "data": data}),
        text=True, capture_output=True, timeout=10, check=True,
    )
    return json.loads(result.stdout)


INLINE_DOM = r'''
  const defaults = {display:'inline', visibility:'visible', opacity:'1', overflowX:'visible', overflowY:'visible', clip:'auto', clipPath:'none'};
  const element = (name, parentElement = null, attrs = {}, styles = {}) => {
    const e = {name, localName:name, parentElement, attrs, childNodes:[], styles:{...defaults, ...styles},
      control:name === 'label' && attrs.for ? {} : null,
      tabIndex:attrs.tabindex ?? (name === 'button' || name === 'a' && attrs.href ? 0 : -1),
      hasAttribute:k=>Object.hasOwn(attrs,k), getAttribute:k=>attrs[k] ?? null,
      getBoundingClientRect:()=>({width:styles.width ?? 100, height:styles.height ?? 24}),
      matches:selectors=>selectors.split(',').some(selector=>selector.trim().startsWith('.') ?
        (attrs.class || '').split(' ').includes(selector.trim().slice(1)) :
        selector.trim() === '[aria-hidden="true"]' ? attrs['aria-hidden'] === 'true' : selector.trim() === name),
      closest(selector) { for (let a=e; a; a=a.parentElement) if (a.matches(selector)) return a; return null; },
      contains(node) { for (let a=node; a; a=a.parentElement) if (a===e) return true; return false; }};
    parentElement?.childNodes.push(e); return e;
  };
  const text = (parentElement, textContent) => {const node={parentElement,textContent}; parentElement.childNodes.push(node); return node;};
  const NodeFilter = {SHOW_TEXT:4}, document = {createTreeWalker:root=>{
    const texts=n=>n.childNodes ? n.childNodes.flatMap(texts) : [n], nodes=texts(root); let index=0;
    return {nextNode(){this.currentNode=nodes[index++];return !!this.currentNode;}};
  }};
  const style = e=>e.styles;
'''


@pytest.mark.parametrize('display, ancestor, outside, expected', [
    ('inline', 'block', 'Words', True),
    ('inline', 'inline', 'Words', True),
    ('inline', 'contents', 'Words', True),
    ('inline', 'inline-block', 'Words', True),
    ('inline', 'inline-flex', 'Words', True),
    ('inline', 'block', ' \n ', False),
    ('inline', 'inline-block', '', True),
    ('inline', 'inline-flex', '', False),
    ('inline-block', 'block', 'Words', True),
    ('inline-block', 'block', '', False),
    ('block', 'block', 'Words', False),
    ('flex', 'block', 'Words', False),
    ('list-item', 'block', 'Words', False),
])
def test_inline_exception_uses_exact_display_and_text_in_nearest_block(display, ancestor, outside, expected):
    result = javascript('''
      const outer=element('outer',null,{}, {display:'block'}), parent=element('parent',outer,{}, {display:data.ancestor});
      const control=element('abbr',parent,{tabindex:0},{display:data.display});
      text(control,'Control text'); text(parent,data.outside); text(outer,'Further away');
      return inlineTextBlock(control,style)?.name || null;
    ''', {'display': display, 'ancestor': ancestor, 'outside': outside}, source=RULE_HELPERS + INLINE_DOM)
    assert result == (('outer' if ancestor in ('inline', 'inline-block', 'contents') else 'parent') if expected else None)


@pytest.mark.parametrize('context', ['sentence', 'citation', 'another-term', 'hidden', 'vh', 'clipped', 'clip-path', 'zero-width', 'editable', 'editable-child', 'label', 'invisible', 'transparent', 'display-none', 'separate-block', 'link', 'button', 'summary', 'role', 'expanded'])
def test_only_visible_running_text_can_make_a_control_inline(context):
    result = javascript('''
      const block=element('p',null,{}, {display:'block'}), control=element('abbr',block,{tabindex:0});
      text(control,'Figure');
      if (data==='sentence') text(block,'A figure in a sentence.');
      else if (data==='citation') {
        const cites=element('span',block,{class:'cites'});
        text(element('button',cites), '1–2');
        text(element('span',cites,{class:'cite-fallback'}),'1,2');
      } else {
        const tag=['button','summary','label'].includes(data) ? data : data==='link' ? 'a' : 'span';
        const attrs={}; const styles={};
        if (data==='another-term') attrs.tabindex=0;
        if (data==='hidden') attrs['aria-hidden']='true';
        if (data==='vh') attrs.class='vh';
        if (data==='clipped') Object.assign(styles,{width:1,height:1,overflowX:'hidden',overflowY:'hidden'});
        if (data==='clip-path') Object.assign(styles,{display:'inline-block',clipPath:'inset(100%)'});
        if (data==='zero-width') Object.assign(styles,{display:'inline-block',width:0,height:24,overflowX:'hidden',overflowY:'hidden'});
        if (data==='editable' || data==='editable-child') Object.assign(attrs,{contenteditable:'true',tabindex:-1});
        if (data==='label') attrs.for='field';
        if (data==='invisible') styles.visibility='hidden';
        if (data==='transparent') styles.opacity='0';
        if (data==='display-none') styles.display='none';
        if (data==='separate-block') styles.display='block';
        if (data==='link') attrs.href='#source';
        if (data==='role') attrs.role='link';
        if (data==='expanded') attrs['aria-expanded']='false';
        const other=element(tag,block,attrs,styles); text(element('span',other),'Other words');
      }
      return !!inlineTextBlock(control,style);
    ''', context, source=RULE_HELPERS + INLINE_DOM)
    assert result is (context in {'sentence', 'citation', 'another-term', 'editable', 'editable-child',
                                 'label', 'link', 'button', 'summary', 'role', 'expanded'})


def test_meta_lines_count_citations_archive_qualifiers_and_other_terms():
    assert javascript('''
      const meta=element('p',null,{}, {display:'block'});
      const item=element('span',meta,{class:'meta-item'},{display:'inline-block'});
      const glue=element('span',item,{class:'cite-glue'}), term=element('abbr',glue,{tabindex:0});
      text(term,'Term');
      const cites=element('span',glue,{class:'cites'});
      const citation=element('button',cites,{class:'cite-group'},{display:'inline-block'}); text(citation,'1,2');
      const results=[inlineTextBlock(term,style)===meta, inlineTextBlock(citation,style)===meta];
      const qualifier=element('span',meta,{class:'trailing-qualifier'},{display:'inline-block'});
      const qualifierText=element('span',qualifier,{class:'qualifier-text'});
      const archive=element('a',qualifierText,{href:'#archive'}); text(archive,'archived copy');
      results.push(inlineTextBlock(archive,style)===meta);
      const terms=element('p',null,{}, {display:'block'});
      const first=element('abbr',element('span',terms,{}, {display:'inline-block'}),{tabindex:0}); text(first,'First');
      const second=element('abbr',element('span',terms,{}, {display:'inline-block'}),{tabindex:0}); text(second,'Second');
      results.push(inlineTextBlock(first,style)===terms, inlineTextBlock(second,style)===terms);
      const name=element('span',element('div',null,{}, {display:'block'}),{class:'original-text',tabindex:0});
      text(name,'Name'); text(element('a',element('span',name,{class:'cites'}),{href:'#source',class:'cn'}),'1');
      results.push(!!inlineTextBlock(name,style));
      return results;
    ''', source=RULE_HELPERS + INLINE_DOM) == [True] * 6


@pytest.mark.parametrize('tag, attrs', [('a', {'href': '#source', 'class': 'cn'}),
                                      ('button', {'class': 'cite-group'})])
def test_citations_always_get_the_inline_exception(tag, attrs):
    assert javascript('''
      const block=element('p',null,{}, {display:'block'});
      const citation=element(data.tag,block,data.attrs,{display:'block'}); text(citation,'1');
      return inlineTextBlock(citation,style)===block;
    ''', {'tag': tag, 'attrs': attrs}, source=RULE_HELPERS + INLINE_DOM)


def test_lone_link_in_list_item_is_standalone_but_nexts_prose_links_remain_exempt():
    assert javascript('''
      const list=element('ul',null,{}, {display:'block'}), li=element('li',list,{}, {display:'list-item'});
      const link=element('a',li,{href:'#source'}); text(link,'Title');
      text(element('li',list,{}, {display:'list-item'}),'A different item');
      const results=[inlineTextBlock(link,style)===null];
      text(element('span',li,{}, {display:'block'}),'Last re-read yesterday');
      results.push(inlineTextBlock(link,style)===li);
      const block=element('div',null,{}, {display:'block'});
      const links=element('span',block,{class:'inline-links'},{display:'block'});
      const another=element('a',links,{href:'#other'}); text(another,'Other'); text(block,'Outside');
      results.push(inlineTextBlock(another,style)===block);
      return results;
    ''', source=RULE_HELPERS + INLINE_DOM) == [True] * 3


def test_zero_line_height_control_uses_its_visible_text_rectangles():
    result = javascript('''
      const glyph={left:10,right:30,top:10,bottom:22,width:20,height:12};
      const document={createRange:()=>({selectNodeContents(){},getClientRects:()=>[glyph]})};
      const control={getClientRects:()=>[{left:10,right:30,top:20,bottom:20,width:20,height:0}]};
      return textTargetRects(control);
    ''')
    assert result == [{'left': 10, 'right': 30, 'top': 10, 'bottom': 22, 'width': 20, 'height': 12}]


@pytest.mark.parametrize('top, bottom, expected', [
    (10, 26, True), (7.5, 32.5, True), (7.4, 32, False), (8, 32.6, False),
    (0, 44, False), (30, 42, False), (42, 58, True),
])
def test_one_line_extension_stays_with_an_actual_fragment(top, bottom, expected):
    assert javascript('''
      return withinTextLine(data, [{top: 10, bottom: 30}, {top: 42, bottom: 62}],
        [{top: 10, bottom: 30, lh: 24}, {top: 42, bottom: 62, lh: 24}], 24);
    ''', {'top': top, 'bottom': bottom}) is expected


def test_raised_citation_uses_surrounding_line_and_not_its_own_centre():
    assert javascript('''
      return withinTextLine({top: 10, bottom: 30}, [{top: 7, bottom: 18}],
        [{top: 7, bottom: 30, lh: 0}], 24);
    ''') is True


def test_raised_second_line_citation_cannot_shift_the_first_line_centre():
    assert javascript('''
      const fragments=[{top:0,bottom:20,lh:18.9}, {top:10.9,bottom:25.9,lh:0,raised:true},
        {top:18.9,bottom:38.9,lh:18.9}];
      const own=[{top:0,bottom:20}], extension={top:2.9,bottom:16.9};
      return [withinTextLine(extension,own,lineBoxes(fragments),18.9),
        withinTextLine(extension,own,textLineBoxes(fragments),18.9),
        withinTextLine({top:-5,bottom:25},own,textLineBoxes(fragments),18.9)];
    ''') == [False, True, False]


def test_wrapped_control_checks_the_real_pseudo_against_its_own_text_fragments():
    assert javascript('''
      const own=[{top:10,bottom:30}, {top:34,bottom:54}], lines=textLineBoxes(own.map(r=>({...r,lh:24})));
      const first=pseudoBounds({top:10,bottom:54}, {top:'12px',height:'16px',minHeight:'0px',boxSizing:'border-box'},-8);
      const middle=pseudoBounds({top:10,bottom:54}, {top:'22px',height:'16px',minHeight:'0px',boxSizing:'border-box'},-8);
      return [withinTextLine(first,own,lines,24),withinTextLine(middle,own,lines,24)];
    ''') == [True, False]


def test_text_fragment_hit_tests_never_scroll_or_probe_unseen_fragments():
    result = javascript('''
      const innerWidth=320, innerHeight=900, fail=()=>{throw Error('measurement scrolled');};
      const viewport={parentElement:null,clientLeft:0,clientTop:0,clientWidth:320,clientHeight:900,
        scrollBy:fail,scrollTo:fail,getBoundingClientRect:()=>({left:0,top:-1400})};
      const scroller={parentElement:viewport, clientLeft:0, clientTop:0, clientWidth:200, clientHeight:300,
        scrollTop:17, scrollLeft:4, scrollBy:fail, scrollTo:fail, getBoundingClientRect:()=>({left:0,top:100})};
      const control={parentElement:scroller,scrollIntoView:fail,contains:()=>false};
      let probes=0, tipOpen=true;
      const document={scrollingElement:viewport,elementFromPoint:()=>{probes++; return control;}};
      const results=[120, 450, 1400, -10].map(top=>hitTextFragment(control,
        {left:20,right:120,top,bottom:top+20},()=>({overflowX:'auto',overflowY:'auto'})));
      results.push(hitTextFragment(control,{left:20,right:120,top:120,bottom:140},
        ()=>({overflowX:'auto',overflowY:'auto'}),()=>true));
      return {results,probes,tipOpen,scroll:[scroller.scrollLeft,scroller.scrollTop]};
    ''')
    assert result == {'results': [{'tested': True, 'reachable': True}] + [{'tested': False}] * 4,
                      'probes': 2, 'tipOpen': True, 'scroll': [4, 17]}


@pytest.mark.parametrize("rect, expected", [
    ({"left": 0, "right": 20, "top": 18.9, "bottom": 38.9}, None),
    ({"left": 0, "right": 20, "top": 15, "bottom": 35}, None),
    ({"left": 0, "right": 20, "top": 14.9, "bottom": 34.9}, {"width": 20, "height": 5.1}),
    ({"left": 18, "right": 38, "top": 0, "bottom": 20}, None),
    ({"left": 17.5, "right": 37.5, "top": 0, "bottom": 20}, {"width": 2.5, "height": 20}),
    ({"left": 0, "right": 20, "top": 18, "bottom": 24}, None),
    ({"left": 0, "right": 20, "top": 17.5, "bottom": 23.5}, {"width": 20, "height": 2.5}),
    ({"left": 0, "right": 20, "top": 21, "bottom": 41}, None),
])
def test_overlap_ignores_tight_leading_but_keeps_substantial_intersections(rect, expected):
    result = javascript("return overlap({left: 0, right: 20, top: 0, bottom: 20}, data);", rect)
    assert result == (pytest.approx(expected) if expected else None)


@pytest.mark.parametrize("dx, dy, expected", [
    (0, 0, False), (0, .5, False), (0, -.5, False), (.5, 0, False), (-.5, 0, False),
    (0, .51, True), (0, -.51, True), (.51, 0, True), (-.51, 0, True), (0, -200, True),
])
def test_sticky_layer_uses_displacement_from_unstuck_rect(dx, dy, expected):
    assert javascript("""
      const unstuck = {left: 100, right: 300, top: 500, bottom: 530};
      const rect = {left: unstuck.left + data.dx, right: unstuck.right + data.dx,
        top: unstuck.top + data.dy, bottom: unstuck.bottom + data.dy};
      return ownLayer('sticky', rect, unstuck);
    """, {"dx": dx, "dy": dy}) is expected


def test_other_positions_do_not_need_a_sticky_probe():
    assert javascript("return data.map(position => ownLayer(position));",
                      ["fixed", "absolute", "relative", "static"]) == [True, True, False, False]


def test_line_boxes_keep_pitch_inputs_and_report_tallest_fragment():
    result = javascript("const lines = lineBoxes(data); return {lines, evidence: lineEvidence(lines), original: data};", [
        {"top": 36, "bottom": 56, "lh": 24, "element": "span.second"},
        {"top": 10, "bottom": 30, "lh": 24, "element": "span.tall"},
        {"top": 18, "bottom": 32, "lh": 28, "element": "a.short"},
    ])
    assert result["lines"] == [
        {"top": 10, "bottom": 32, "lh": 28, "element": "span.tall", "tallest": "span.tall", "height": 20},
        {"top": 36, "bottom": 56, "lh": 24, "element": "span.second", "tallest": "span.second", "height": 20},
    ]
    assert result["original"][0]["element"] == "span.second"
    assert result["evidence"] == (
        "1: top 10.0px, bottom 32.0px, tallest span.tall (20.0px); "
        "2: top 36.0px, bottom 56.0px, tallest span.second (20.0px)"
    )


def test_hit_height_includes_reachable_translated_pseudo_and_label_without_label_gap():
    result = javascript("""
      const target = {left: 100, right: 120, top: 100, bottom: 120};
      const pseudo = pseudoBounds(target, {left: '50px', width: '44px', top: '-10px', bottom: 'auto', height: '28px', minHeight: '0px', boxSizing: 'border-box'}, -6, -22);
      const control = {contains: n => n === control}, document = {elementFromPoint: () => control};
      const boxes = [target, ...reachableExtension(control, target, pseudo, [])];
      const label = {top: 200, bottom: 244};
      return {pseudo, targetHeight: unionHeight(boxes),
        labelledHeight: Math.max(unionHeight(boxes), unionHeight([label]))};
    """)
    assert result == {"pseudo": {"left": 128, "right": 172, "top": 84, "bottom": 112}, "targetHeight": 36, "labelledHeight": 44}


def test_pseudo_height_counts_content_box_edges_minimum_and_bottom_offset():
    assert javascript("""
      return pseudoBounds({left: 100, right: 120, top: 100, bottom: 120}, {left: 'auto', right: '-5px', width: '20px', top: 'auto', bottom: '-5px',
        height: '10px', minHeight: '20px', boxSizing: 'content-box',
        paddingTop: '2px', paddingBottom: '2px', borderTopWidth: '1px', borderBottomWidth: '1px'}, 0);
    """) == {"left": 105, "right": 125, "top": 99, "bottom": 125}


@pytest.mark.parametrize('pseudo', ['::before', '::after'])
@pytest.mark.parametrize('anchor', ['start', 'end'])
@pytest.mark.parametrize('fault, expected', [
    ('none', 44), ('covered', 20), ('disjoint', 40), ('scaled', 20), ('rotated', 20), ('own-large', 44),
])
def test_pseudo_hit_measure_credits_only_reachable_area_and_restores_scroll(pseudo, anchor, fault, expected):
    fixture = '''
      const eps = .5, minimum = 44, w = {visible: () => true}, scrolls = [], hits = [];
      const parent = {parentElement: null, scrollLeft: 10, scrollTop: 25,
        scrollTo({left, top}) { this.scrollLeft = left; this.scrollTop = top; }};
      const e = {parentElement: parent, clientLeft: 2, clientTop: 2, contains: n => n === e,
        getBoundingClientRect() {
          const left = 130 - parent.scrollLeft, top = 500 - parent.scrollTop;
          const height = data.fault === 'own-large' ? 44 : 20;
          return {left, top, right: left + 20, bottom: top + height, width: 20, height};
        },
        scrollIntoView(options) { scrolls.push(options); parent.scrollLeft = 30; parent.scrollTop = 400; }};
      const controls = [e], style = () => ({borderRightWidth: '2px', borderBottomWidth: '2px'});
      const getComputedStyle = (target, pseudo) => {
        if (pseudo !== data.pseudo) return {content: 'none'};
        const start = data.anchor === 'start', translation = start ? -22 : 22;
        const s = {position: 'absolute', content: '""', display: 'block', visibility: 'visible', pointerEvents: 'auto',
          boxSizing: 'border-box', width: '44px', height: '44px',
          top: start ? '8px' : 'auto', left: start ? '8px' : 'auto',
          bottom: start ? 'auto' : '8px', right: start ? 'auto' : '8px',
          transform: `matrix(1,0,0,1,${translation},${translation})`};
        if (data.fault === 'disjoint') Object.assign(s, {top: '28px', left: '-2px', bottom: 'auto', right: 'auto',
          width: '20px', height: '20px', transform: 'none'});
        if (data.fault === 'scaled') s.transform = 'matrix(2,0,0,2,0,0)';
        if (data.fault === 'rotated') s.transform = 'matrix(0,1,-1,0,0,0)';
        return s;
      };
      class DOMMatrix {
        constructor(value = 'matrix(1,0,0,1,0,0)') {
          [this.a, this.b, this.c, this.d, this.e, this.f] = value.slice(7, -1).split(',').map(Number);
        }
      }
      const cover = {}, document = {elementFromPoint: (x, y) => {
        hits.push([x, y]);
        if (data.fault === 'covered') return cover;
        // The extension as laid out: ::before from the border box, ::after from the padding edge (2px borders), so
        // start-anchored boxes sit 2px earlier for ::before and end-anchored ones 2px later.
        const shift = data.pseudo === '::before' ? (data.fault === 'disjoint' || data.anchor === 'start' ? -2 : 2) : 0;
        x -= shift; y -= shift;
        const inside = data.fault === 'disjoint' ? x >= 100 && x < 120 && y >= 130 && y < 150 :
          x >= 88 && x < 132 && y >= 88 && y < 132;
        return inside ? e : null;
      }};
    '''
    # Keep pseudo selection in the regression so geometric shortcuts cannot bypass the probes.
    start = MEASURE.index('    const height = Math.max(...[e,')
    end = MEASURE.index('    if (height + eps < minimum)', start)
    result = javascript(MEASURE[start:end] + '''
      return {height, scrolls, restored: [parent.scrollLeft, parent.scrollTop], probed: hits.length > 0};
    ''', {'pseudo': pseudo, 'anchor': anchor, 'fault': fault}, source=RULE_HELPERS + fixture)
    assert result == {
        'height': expected,
        'scrolls': [] if fault == 'own-large' else [{'block': 'center', 'inline': 'center', 'behavior': 'instant'}],
        'restored': [10, 25],
        'probed': fault in ('none', 'covered', 'disjoint'),
    }


def test_hit_union_does_not_credit_unreachable_gaps():
    assert javascript('return unionHeight(data);', [
        {'top': 0, 'bottom': 10}, {'top': 8, 'bottom': 20}, {'top': 40, 'bottom': 50},
    ]) == 30


@pytest.mark.parametrize('fault, expected', [('none', 44), ('clipped', 20), ('neighbour', 34), ('covered', 20)])
def test_pseudo_credit_requires_reachable_corners_and_edges(fault, expected):
    result = javascript('''
      const own={left:100,right:120,top:100,bottom:120}, extension={left:88,right:132,top:88,bottom:132};
      const target={contains:n=>n===target}, neighbour={contains:()=>false,
        getClientRects:()=>[{left:88,right:132,top:88,bottom:98}]};
      const document={elementFromPoint:(x,y)=>{
        if (data==='clipped' && (x<100 || x>=120 || y<100 || y>=120)) return null;
        if (data==='neighbour' && y<98) return neighbour;
        if (data==='covered' && (y<100 || y>=120)) return {};
        return target;
      }};
      return unionHeight([own, ...reachableExtension(target, own, extension, data==='neighbour' ? [neighbour] : [])]);
    ''', fault)
    assert result == expected


@pytest.mark.parametrize('fault, message', [
    ('none', None), ('hole', 'misses'), ('large-neighbour', 'another control lies inside'),
    ('neighbour-centre', 'centre or box obstructed'), ('neighbour-edge', 'centre or box obstructed'),
])
def test_info_target_checks_interior_points_and_whole_neighbours(fault, message):
    fixture = '''
      const rect=(left,top,width,height)=>({left,top,width,height,right:left+width,bottom:top+height});
      const node={id:'info',contains:()=>false,getBoundingClientRect:()=>rect(100,100,12,12),appendChild:()=>{}};
      const neighbour={id:'neighbour',contains:()=>false,matches:()=>false,closest:()=>null,textContent:'Neighbour',
        getClientRects:()=>[data==='large-neighbour' ? rect(84,84,16,44) : rect(59,100,30,12)]};
      const inside=(r,x,y)=>x>=r.left && x<r.right && y>=r.top && y<r.bottom;
      const controls=data.includes('neighbour') ? [neighbour] : [];
      const document={
        querySelectorAll:()=>controls,
        createElement:()=>({style:{},getBoundingClientRect:()=>({width:44}),remove:()=>{}}),
        elementFromPoint:(x,y)=>{
          if (data==='hole' && inside(rect(88,88,1,1),x,y)) return {closest:()=>null};
          if (data==='neighbour-centre' && inside(rect(59,100,25,12),x,y)) return {closest:()=>null};
          if (data==='neighbour-edge' && inside(rect(59,100,5,12),x,y)) return {closest:()=>null};
          if (controls.length && inside(neighbour.getClientRects()[0],x,y)) return neighbour;
          return node;
        }
      };
      const pseudoBox=()=>rect(100,100,12,12), visible=()=>true, onScreen=()=>true;
      const innerWidth=320, innerHeight=600;
    '''
    result = javascript('return infoTarget(node);', fault, source=fixture + check_page.INFO_TARGET_JS)
    if message is None:
        assert result['errors'] == []
        assert result['samples'] >= 121
        assert result['neighbourShare'] == 0
    else:
        assert any(message in error for error in result['errors']), result


COLOURS = {
    "white": [255, 255, 255, 1], "black": [0, 0, 0, 1],
    "transparent": [0, 0, 0, 0], "rgb(119, 119, 119)": [119, 119, 119, 1],
    "rgba(0, 0, 0, 0.5)": [0, 0, 0, 0.5], "color(srgb 1 1 1 / 0.5)": [255, 255, 255, 0.5],
}


def test_gradient_stops_nested_colours_positions_and_multiple_layers():
    result = javascript("""
      const colour = s => data[s], valid = s => Object.hasOwn(data, s);
      const images = 'linear-gradient(to bottom in srgb, rgba(0, 0, 0, 0.5) 0% 10%, 30%, transparent calc(100% - 1px)), linear-gradient(white, white)';
      return {layers: splitLayers(images), grounds: backgroundPaints(data.transparent, images, colour, valid),
        modern: stopColour('color(srgb 1 1 1 / 0.5) calc(10% + 2px) 100%', valid)};
    """, COLOURS)
    assert len(result["layers"]) == 2
    assert result["grounds"] == [[127.5, 127.5, 127.5, 1], [255, 255, 255, 1]]
    assert result["modern"] == "color(srgb 1 1 1 / 0.5)"


def test_contrast_takes_worst_stop_including_nonuniform_and_translucent_gradients():
    result = javascript("""
      const grounds = backgroundPaints(data.white,
        'linear-gradient(white 0%, rgb(119, 119, 119) 50%, rgba(0, 0, 0, 0.5) 100%)',
        s => data[s], s => Object.hasOwn(data, s));
      const pairs = compositePairs([{ink: data.white, ground: data.transparent}], grounds, 1);
      return {ratios: pairs.map(contrast), worst: Math.min(...pairs.map(contrast))};
    """, COLOURS)
    assert result["ratios"] == pytest.approx([1, 4.4780894536, 3.9766530249])
    assert result["worst"] == 1


@pytest.mark.parametrize("checker", ["gate", "walk"])
@pytest.mark.parametrize("host, tag", [("header", "a"), ("footer", "span")])
@pytest.mark.parametrize("logo", [True, False])
def test_text_contrast_exempts_only_wordmark_descendants(checker, host, tag, logo):
    fixture = r"""
      const nodes = [], defaults = {
        color: 'rgb(222, 147, 88)', backgroundColor: 'rgba(0, 0, 0, 0)', backgroundImage: 'none',
        opacity: '1', visibility: 'visible', fontSize: '16px', fontWeight: '400',
        clipPath: 'none', clip: 'auto', position: 'static', overflowX: 'visible', overflowY: 'visible'
      };
      const element = (tag, classes, parentElement, textContent = '', styles = {}) => {
        const e = {localName: tag, tagName: tag.toUpperCase(), classList: classes.split(' ').filter(Boolean),
          parentElement, textContent, childNodes: textContent ? [{nodeType: 3, textContent}] : [],
          styles: {...defaults, ...styles}, matches: () => false,
          getClientRects: () => [{width: 200, height: 24}],
          getBoundingClientRect: () => ({width: 200, height: 24}),
          closest(selectors) {
            for (let n = this; n; n = n.parentElement)
              if (selectors.split(',').some(selector => {
                const s = selector.trim();
                return s.startsWith('.') ? n.classList.includes(s.slice(1)) : n.localName === s;
              })) return n;
            return null;
          }
        };
        nodes.push(e); return e;
      };
      const body = element('body', '', null, '', {backgroundColor: 'rgb(243, 237, 228)'});
      const host = element(data.host, '', body), mark = element(data.tag, data.logo ? 'wordmark' : '', host);
      element('span', 'wm', mark, 'Accelerate Europe');
      element('sup', '', mark, '★', {opacity: '.8'});
      element('span', 'wm ordinary', host, 'Ordinary orange');
      const getComputedStyle = e => e.styles, style = getComputedStyle;
      // Only RGB colours occur in this fixture; keep the production compositing and contrast maths.
      const context = {
        clearRect() {}, fillRect() {},
        getImageData() {
          const c = this.fillStyle.match(/[\d.]+/g).map(Number);
          return {data: [...c.slice(0, 3), Math.round((c[3] ?? 1) * 255)]};
        }
      };
      const document = {querySelectorAll: () => nodes, createElement: () => ({getContext: () => context})};
      const CSS = {supports: () => true};
    """
    data = {"host": host, "tag": tag, "logo": logo}
    if checker == "gate":
        page = SimpleNamespace(evaluate=lambda source, limits: javascript(
            "return (" + source + ")(data.limits);", {**data, "limits": limits}, source=fixture,
        ))
        errors = check_page.check_text_contrast(page)
    else:
        # Run the walk's contrast pass on the same visible text nodes, without its layout probes.
        start = MEASURE.index("  const canvas =")
        end = MEASURE.index("  const controls =", start)
        errors = javascript(
            "const texts = nodes.filter(e => e.childNodes.length).map(e => ({e})), errors = [];"
            "const add = (rule, e, message) => errors.push(e.textContent + ': ' + message);"
            + MEASURE[start:end] + "return errors;", data, source=RULE_HELPERS + fixture,
        )
    assert len(errors) == (1 if logo else 3), errors
    assert any("Ordinary orange" in error and "2.14:1" in error and "needs 4.5:1" in error for error in errors)
    for text in ("Accelerate Europe", "★"):
        assert any(text in error for error in errors) is (not logo), errors


def test_paired_compositing_preserves_ancestor_opacity_and_deduplicates():
    result = javascript("""
      const pairs = compositePairs([{ink: data['rgba(0, 0, 0, 0.5)'], ground: data.transparent}], [data.white, data.white], .5);
      const final = compositePairs(pairs, [data.black], 1);
      return {pairs, final, transparent: over(data.transparent, data.transparent), black: luminance(data.black), white: luminance(data.white)};
    """, COLOURS)
    assert result == {
        "pairs": [{"ink": [127.5, 127.5, 127.5, .5], "ground": [255, 255, 255, .5]}],
        "final": [{"ink": [63.75, 63.75, 63.75, 1], "ground": [127.5, 127.5, 127.5, 1]}],
        "transparent": [0, 0, 0, 0], "black": 0, "white": 1,
    }


def test_url_background_remains_unresolved_and_plain_background_resolves():
    assert javascript("""
      return ['none', 'url("photo.png")', 'linear-gradient(black, white), url("photo.png")']
        .map(image => backgroundPaints(data.white, image, s => data[s], s => Object.hasOwn(data, s)));
    """, COLOURS) == [[[255, 255, 255, 1]], None, None]


def test_none_layer_does_not_discard_resolvable_gradient_stops():
    assert javascript("""
      return backgroundPaints(data.transparent, 'none, linear-gradient(black, white), none',
        s => data[s], s => Object.hasOwn(data, s));
    """, COLOURS) == [[0, 0, 0, 1], [255, 255, 255, 1]]


def test_embedded_browser_programs_parse_without_a_browser():
    assert javascript("for (const source of data) new Function('return (' + source + ')'); return true;", [INSTALL, MEASURE])


def test_control_actions_and_revisits_use_visible_openers_and_restore_typed_value():
    result = javascript(r"""
      const actions = [], nodes = [];
      class Element {
        constructor(tag, id, attrs = {}) {
          Object.assign(this, {localName: tag, id, attrs, classList: [], parentElement: null,
            isConnected: true, shown: true, textContent: id, open: false});
          nodes.push(this);
        }
        getAttribute(name) { return this.attrs[name] ?? null; }
        hasAttribute(name) { return Object.hasOwn(this.attrs, name); }
        checkVisibility() {
          for (let a = this; a.parentElement; a = a.parentElement)
            if (a.parentElement.localName === 'details' && !a.parentElement.open && a !== a.parentElement.summary) return false;
          return this.shown;
        }
        getBoundingClientRect() { return {width: 30, height: 30}; }
        getClientRects() { return this.shown ? [this.getBoundingClientRect()] : []; }
        matches() { return false; }
        closest() { return null; }
        querySelector() { return this.summary || null; }
        scrollIntoView() { actions.push(['scroll', this.id]); }
        focus() { actions.push(['focus', this.id]); }
        dispatchEvent(event) {
          actions.push([event.type, this.id, event.bubbles, this.value ?? null]);
          this.handle?.(event); return true;
        }
      }
      globalThis.window = globalThis;
      globalThis.getComputedStyle = () => ({pointerEvents: 'auto', overflow: 'visible'});
      globalThis.document = {
        fonts: {ready: Promise.resolve()}, documentElement: {},
        querySelectorAll: selector => selector === '*' ? nodes : nodes.filter(n => n.hasAttribute('aria-controls')),
        getElementById: id => nodes.find(n => n.id === id)
      };
      globalThis.MutationObserver = class { observe() {} disconnect() {} };
      globalThis.requestAnimationFrame = fn => fn();
      globalThis.MouseEvent = globalThis.InputEvent = class {
        constructor(type, options) { this.type = type; Object.assign(this, options); }
      };
      const svg = new Element('circle', 'svg', {'aria-expanded': 'false'});
      svg.handle = event => { if (event.type === 'click') svg.attrs['aria-expanded'] = 'true'; };
      const combo = new Element('input', 'combo', {role: 'combobox', 'aria-expanded': 'false'});
      combo.value = 'original';
      combo.handle = event => { if (event.type === 'input') combo.attrs['aria-expanded'] = String(combo.value === 'a'); };
      const detail = new Element('details', 'native'), summary = new Element('summary', 'summary');
      detail.summary = summary;
      summary.click = () => { actions.push(['summary-click']); detail.open = !detail.open; };
      const hidden = new Element('details', 'remote'), hiddenSummary = new Element('summary', 'hidden-summary');
      hidden.summary = hiddenSummary; hidden.shown = hiddenSummary.shown = false;
      hiddenSummary.click = () => { throw new Error('ineligible summary clicked'); };
      const anonymous = new Element('details', ''); anonymous.shown = false;
      new Element('button', 'empty-controls', {'aria-controls': ' '});
      const button = new Element('button', 'opener', {'aria-expanded': 'false', 'aria-controls': 'elsewhere remote'});
      button.click = () => {
        actions.push(['opener-click']); hidden.open = hidden.shown = hiddenSummary.shown = true;
        button.attrs['aria-expanded'] = 'true';
      };
      const nested = (name, parentElement = null) => {
        const e = new Element('details', name), summary = new Element('summary', name + '-summary');
        e.parentElement = parentElement; e.summary = summary; summary.parentElement = e;
        summary.click = () => {
          if (!summary.checkVisibility()) throw new Error('closed ancestor hides summary');
          actions.push(['summary-click', name]); e.open = !e.open;
        };
        return e;
      };
      const outer = nested('outer'), inner = nested('inner', outer), member = nested('member', inner);
      const install = new Function('return (' + data + ')')(); install();
      const w = window.__layoutWalk;
      const initial = w.snapshot(), remoteEligible = initial.find(c => c.id === w.id(hidden)).eligible;
      const anonymousEligible = initial.find(c => c.id === w.id(anonymous)).eligible;
      return (async () => {
        for (const e of [svg, detail, hidden, combo]) await w.open(w.id(e));
        const opened = w.snapshot().filter(c => [svg, detail, hidden, combo].some(e => w.id(e) === c.id)).every(c => c.open);
        const typedValue = combo.value;
        await w.open(w.id(member), true);
        const revisited = outer.open && inner.open && member.open;
        await w.restore();
        return {remoteEligible, anonymousEligible, opened, revisited, typedValue, restoredValue: combo.value,
          restoredExpanded: combo.getAttribute('aria-expanded'), actions};
      })();
    """, INSTALL, source="")
    assert result == {
        "remoteEligible": True, "anonymousEligible": False, "opened": True, "revisited": True, "typedValue": "a", "restoredValue": "original",
        "restoredExpanded": "false",
        "actions": [["click", "svg", True, None], ["summary-click"], ["opener-click"],
                    ["focus", "combo"], ["input", "combo", True, "a"], ["summary-click", "outer"],
                    ["summary-click", "inner"], ["scroll", "member-summary"], ["summary-click", "member"],
                    ["input", "combo", True, "original"]],
    }


def test_signature_ignores_id_text_and_class_order():
    element = {"tag": "button", "classes": ["small", "action", "small"], "id": "one",
               "parent": {"tag": "section", "classes": ["panel"]}}
    assert signature(element) == "section.panel > button.action.small"
    assert signature({**element, "id": "two", "classes": ["action", "small"]}) == signature(element)
    assert signature({"tag": "html"}) == "html"


def test_grouping_counts_nodes_once_per_view_and_preserves_evidence():
    finding = {"rule": "hit-size", "element": {"tag": "button"}, "node": 1,
               "label": "Open", "message": "20px < 28px", "view": "320-light", "state": "as loaded"}
    grouped = group_findings([finding, {**finding, "state": "all open"},
                              {**finding, "node": 2, "label": "Close"},
                              {**finding, "view": "1440-dark"}, {**finding, "rule": "contrast"}])
    assert [g["rule"] for g in grouped] == ["contrast", "hit-size"]
    hit = next(g for g in grouped if g["rule"] == "hit-size")
    assert hit["count"] == 3
    assert hit["views"] == ["1440-dark", "320-light"]
    assert hit["states"] == ["all open", "as loaded"]
    assert hit["examples"] == ["Close: 20px < 28px", "Open: 20px < 28px"]


def test_report_and_files_distinguish_pass_failure_and_not_run(tmp_path):
    assert report({"status": "PASS", "findings": [], "views": []}) == "PASS: 0 finding groups; 0 views.\n"
    missing = write_result(tmp_path, [], "Chromium missing")
    assert missing["status"] == "NOT RUN"
    assert "Chromium missing" in (tmp_path / "report.txt").read_text()
    logs = [{"view": "320-light", "states": 2, "opened": 0, "discovered": 1, "findings": [
        {"rule": "control-completeness", "element": {"tag": "button"}, "node": 1, "label": "Unopened",
         "message": "control was never seen open", "view": "320-light", "state": "walk"}]}]
    failed = write_result(tmp_path, logs)
    assert failed["status"] == "FAIL"
    assert json.loads((tmp_path / "findings.json").read_text()) == failed
    text = (tmp_path / "report.txt").read_text()
    assert "0/1 eligible controls seen open" in text
    assert "Unopened: control was never seen open" in text


def test_inline_coverage_is_recorded_without_counting_untested_fragments_as_passes(tmp_path):
    target = {'node': 7, 'label': 'Term', 'element': {'tag': 'abbr'}, 'height': 18, 'lineHeight': 24,
              'hitTested': 0, 'notHitTested': 3}
    result = write_result(tmp_path, [{'view': '320-light', 'states': 1, 'opened': 0, 'discovered': 0,
                                     'findings': [], 'one_line_targets': [target]}])
    assert result['status'] == 'PASS'
    assert result['views'][0]['one_line_targets'] == [target]
    assert '1 inline text targets' in report(result)
    assert '1 not hit-tested; 3 fragment observations not hit-tested' in report(result)


def test_inline_measurement_preserves_scroll_and_open_tip_state():
    start = MEASURE.index('    const textBlock =')
    end = MEASURE.index("    const token =", start)
    fixture = r'''
      const block=element('p',null,{}, {display:'block'}), e=element('abbr',block,{tabindex:0});
      text(e,'Term'); text(block,'Other words');
      let tipOpen=true;
      block.scrollTop=13; block.scrollLeft=7;
      e.scrollIntoView=block.scrollTo=block.scrollBy=()=>{tipOpen=false; throw Error('measurement scrolled');};
      const innerWidth=320,innerHeight=900, rect={left:10,right:50,top:1400,bottom:1420,width:40,height:20};
      const w={id:()=>1,describe:()=>({tag:'abbr'}),label:()=> 'Term'}, oneLineTargets=[], findings=[];
      const textLines=()=>({lines:[{...rect,lh:24}],own:[rect]}),lineHeight=()=>24,eps=.5;
      const getComputedStyle=()=>({content:'none'}),add=(...args)=>findings.push(args);
      document.elementFromPoint=()=>{throw Error('off-screen fragment was probed');};
      const targetControl=e;
    '''
    result = javascript(fixture + 'for (const e of [targetControl]) {' + MEASURE[start:end] + '''
      }
      return {tipOpen,scroll:[block.scrollLeft,block.scrollTop],findings,targets:oneLineTargets};
    ''', source=RULE_HELPERS + INLINE_DOM)
    assert result['tipOpen'] is True
    assert result['scroll'] == [7, 13]
    assert result['findings'] == []
    assert result['targets'][0]['hitTested'] == 0
    assert result['targets'][0]['notHitTested'] == 1


def test_only_an_editing_host_is_a_control_not_its_descendants():
    result = javascript('''
      const host=element('div',null,{contenteditable:'true',tabindex:-1}), child=element('span',host,{});
      return [interactive(host), interactive(child)];
    ''', None, source=RULE_HELPERS + INLINE_DOM)
    assert result == [True, False]
