"""Reading-head replacement and its independent geometry oracle, without a browser."""

import subprocess

from conftest import ROOT
from scripts import check_page, sweep_page


def node(script):
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_shared_replacement_uses_pinned_box_columns_and_pending_moves():
    source = (ROOT / "site/index.html").read_text()
    helper = source[source.index("  var READING_HEADS ="):source.index("  function installReadingHeads()")]
    node(r"""
const assert=require('node:assert/strict');
let PRERENDERING=false, heads=[];
const window={innerHeight:900};
const document={querySelectorAll:s=>s==='[data-head-covered]'?heads.filter(h=>h.covered):heads.filter(h=>!h.closed)};
const getComputedStyle=h=>({position:h.position||'sticky',overflowY:h.overflowY||'visible'});
function head(name,top,height,start,end,left=0,right=600) {
  const owner={clientTop:0,matches:()=>false,getBoundingClientRect:()=>({top:start,bottom:end,height:end-start,left,right})};
  return {name,parentElement:owner,covered:false,getBoundingClientRect:()=>({top,bottom:top+height,height}),
    removeAttribute(){this.covered=false;},setAttribute(){this.covered=true;}};
}
""" + helper + r"""
function update(moved=new Map()) {
  const writes=[]; coverReadingHeads(96,moved,writes); writes.forEach(f=>f());
  return heads.filter(h=>h.covered).map(h=>h.name);
}
// The reported release: 79px Budget, 24px gap. Actual boxes do not overlap.
heads=[head('Budget',70,79,0,149),head('Staff',173,53,173,800)];
assert.deepEqual(update(),['Budget']);
heads[1]=head('Staff',175,53,175,800); assert.deepEqual(update(),[]); // exact boundary is not entry
heads[1]=head('Staff',174.9,53,174.9,800); assert.deepEqual(update(),['Budget']);
// A shorter detail replaces its parent early and the parent returns once the detail ends.
heads=[head('Table',96,200,-200,1500),head('Detail',250,60,230,800)];
assert.deepEqual(update(),['Table']);
heads[1]=head('Detail',20,60,-300,80); assert.deepEqual(update(),[]);
// Side-by-side heads remain independent; a later card in the same column replaces only that column.
heads=[head('Left',96,43,0,400,0,290),head('Right',96,43,0,450,310,600),head('Next left',130,43,130,600,0,290)];
assert.deepEqual(update(),['Left']);
heads.push(head('Next right',138,43,138,600,310,600)); assert.deepEqual(update(),['Left','Right']);
// A spanning next card meets both columns. On phones the same intervals become one column.
heads=[head('Left',96,43,0,400,0,290),head('Right',96,43,0,450,310,600),head('Spanning',130,43,130,600)];
assert.deepEqual(update(),['Left','Right']);
heads=[head('Phone first',96,56,0,500),head('Phone next',140,56,140,800)];
assert.deepEqual(update(),['Phone first']);
// Use the transforms about to be written, including a real table head and the wide record head.
heads=[head('Overflow table',-30,79,-100,900),head('Detail',-100,56,-100,500)];
const moves=new Map([[heads[0],{top:96,bottom:175,height:79}],[heads[1],{top:100,bottom:156,height:56}]]);
assert.deepEqual(update(moves),['Overflow table']);
heads[0].name='Wide record'; heads[0].parentElement.matches=()=>true;
heads[0].parentElement.overflowY='auto'; heads[0].parentElement.getBoundingClientRect=()=>({top:120,bottom:900,height:780,left:0,right:600});
assert.deepEqual(update(new Map([[heads[0],{top:120,bottom:199,height:79}],[heads[1],{top:180,bottom:236,height:56}]])),['Wide record']);
// Hidden views, closed summaries, print/sweep and the saved page cannot retain replacement visibility.
heads[0].closed=true; assert.deepEqual(update(),[]);
heads=[head('Budget',70,79,0,149),head('Staff',173,53,173,800)];
assert.deepEqual(update(),['Budget']); PRERENDERING=true; assert.deepEqual(update(),[]);
PRERENDERING=false; heads.forEach(h=>h.position='static'); assert.deepEqual(update(),[]);
heads[0].position='sticky'; heads[1]=head('Hidden view',100,0,0,0); assert.deepEqual(update(),[]);
""")


def test_sticky_gate_rejects_release_strip_missing_news_row_and_misaligned_heads():
    node("const check=" + check_page.STICKY_FRAME_ERRORS_JS + r""";
const assert=require('node:assert/strict');
const group={name:'News',top:0,bottom:900,row:{top:60,bottom:96,height:36,visible:true}};
const budget={name:'Budget',left:0,right:600,start:0,end:149,top:70,bottom:149,height:79,edge:96,visible:true};
const staff={name:'Staff',left:0,right:600,start:173,end:800,top:173,bottom:226,height:53,edge:96,visible:true};
function errors(heads,groups=[group]) { return check({bar:60,groups,heads}); }
assert(errors([budget,staff]).some(e=>e.includes('column 0.0..600.0: Budget leaves visible pixels above Staff')));
assert.deepEqual(errors([{...budget,visible:false},staff]),[]);
assert(errors([{...budget,visible:false,closeVisible:true},staff]).some(e=>e.includes('close still paints')));
assert(errors([],[{...group,row:null}]).some(e=>e.includes('News: missing group row')));
assert(errors([],[{...group,row:{...group.row,top:62,bottom:98}}]).length);
assert.deepEqual(errors([],[{...group,bottom:80,row:{...group.row,top:44,bottom:80}}]),[]); // final release tail
const stuck={...staff,start:0,top:96,bottom:149};
assert.deepEqual(errors([stuck]),[]);
assert(errors([{...stuck,top:97.1,bottom:150.1}]).some(e=>e.includes('reading top')));
assert(errors([{...stuck,visible:false}]).some(e=>e.includes('not visible')));
assert.deepEqual(errors([stuck,{...stuck,left:620,right:900,name:'Other column'}]),[]);
assert.deepEqual(errors([{...budget,visible:true}]),[]); // a sole releasing head is bounded by its container
""")


def test_queued_move_uses_only_the_transform_still_applied_after_resize():
    source = (ROOT / "site/index.html").read_text()
    shift = source[source.index("  function stickyShift("):source.index("  var READING_HEADS =")]
    move = source[source.index("      function move(head,"):source.index('      document.querySelectorAll(".fn-scroll, .table-scroll > .scroll")')]
    node(r"""
const assert=require('node:assert/strict');
const top=96,writes=[],moved=new Map();
let rendered=80,style={position:'relative',transform:'matrix(1,0,0,1,0,120)'};
const getComputedStyle=()=>style;
const owner={getBoundingClientRect:()=>({bottom:600})};
const head={readingShift:120,getBoundingClientRect:()=>({top:rendered,bottom:rendered+79,height:79}),style:{setProperty(){}}};
""" + shift + move + r"""
move(head,owner,true);assert.equal(moved.get(head).top,96);writes.splice(0).forEach(f=>f());assert.equal(head.readingShift,136);
// CSS switched to sticky and removed its transform before the resize callback ran.
rendered=96;style={position:'sticky',transform:'none'};
move(head,owner,false);assert.equal(moved.get(head).top,96);writes.splice(0).forEach(f=>f());assert.equal(head.readingShift,0);
""")


def test_group_spy_uses_item_boxes_at_the_reading_top_for_every_group():
    source = (ROOT / "site/index.html").read_text()
    helper = source[source.index("    var groupRows ="):source.index("    function revealActive(")]
    node(r"""
const assert=require('node:assert/strict');
function run(ids){
let navChoice=null, offset=0, rowBottom=96;
const sections=ids.map((id,i)=>({tagName:'SECTION',hidden:false,
 getClientRects(){return this.hidden?[]:[{}];},
 getBoundingClientRect(){return {top:30+i*500+offset,bottom:30+(i+1)*500+offset};}}));
const box={getBoundingClientRect:()=>({top:offset,bottom:30+ids.length*500+offset}),contains:n=>sections.includes(n)};
const targets=Object.fromEntries(ids.map((id,i)=>[id,{tagName:'H2',closest:()=>sections[i]}]));
const links=ids.map(id=>({active:false,current:null,getAttribute:()=> '#'+id,
 classList:{toggle(_,v){this.owner.active=v;}},setAttribute(_,v){this.current=v;},removeAttribute(){this.current=null;}}));
links.forEach(l=>l.classList.owner=l);
const row={parentElement:box,classList:{toggle(){}},querySelectorAll:()=>links,getBoundingClientRect:()=>({top:60,bottom:rowBottom,height:rowBottom-60})};
const window={scrollY:0,innerHeight:800}, document={querySelectorAll:()=>[row],documentElement:{scrollHeight:100000}}, $=id=>targets[id];
// Each item's h2 sits at its top, 40px tall.
sections.forEach(s=>{s.querySelector=()=>({getClientRects:()=>[{}],getBoundingClientRect:()=>({top:s.getBoundingClientRect().top,bottom:s.getBoundingClientRect().top+40})})});
""" + helper + r"""
function current(){return links.filter(l=>l.active&&l.current==='location').map(l=>l.getAttribute());}
function expect(id){assert.deepEqual(current(),id?['#'+id]:[]);}
spyGroups(60);expect(ids[0]);
for(let i=1;i<ids.length;i++){
 // Includes Data: Downloads stays current while its end still crosses the reading top.
 offset=rowBottom-(30+i*500)+1;
 navChoice={target:sections[i]};spyGroups(60,true);expect(ids[i-1]);
 offset-=1;spyGroups(60);expect(ids[i]);
 offset-=1;spyGroups(60);expect(ids[i]);
 offset+=2;spyGroups(60);expect(ids[i-1]);
}
// Wrapped rows use their real bottom, not a constant row height or a look-ahead.
rowBottom=144;offset=rowBottom-(30+500)+1;spyGroups(60);expect(ids[0]);
offset-=1;spyGroups(60);expect(ids[1]);
sections[1].hidden=true;spyGroups(60);expect(null);sections[1].hidden=false;
// A group outside the reading area has no current item, even after a link or at page end.
offset=rowBottom-30+1;spyGroups(60,true);expect(null);
offset=rowBottom-(30+ids.length*500);spyGroups(60,true);expect(null);
// At the page end the last item whose heading is on screen below the rows is current, not the one at the reading top.
const last=ids.length-1;
offset=rowBottom-(30+(last-1)*500)-100;window.scrollY=5000;document.documentElement.scrollHeight=5000+window.innerHeight;
spyGroups(60);expect(ids[last]);
// A heading not yet on screen does not count, and away from the page end the reading top decides.
window.innerHeight=500;document.documentElement.scrollHeight=5000+window.innerHeight;offset=rowBottom-(30+(last-1)*500)-10;spyGroups(60);expect(ids[last-1]);window.innerHeight=800;
document.documentElement.scrollHeight=100000;offset=rowBottom-(30+(last-1)*500)-100;spyGroups(60);expect(ids[last-1]);
window.scrollY=0;
}
for(const ids of [['functions','testing','set-up','funding'],['developments','publications'],['europe','world'],['data','method']]) run(ids);
""")


def test_page_end_marks_one_item_across_groups():
    source = (ROOT / "site/index.html").read_text()
    helper = source[source.index("    var groupRows ="):source.index("    function revealActive(")]
    node(r"""
const assert=require('node:assert/strict');
// Two groups: States ends just below the reading top while Data's two items are short and both headings are on screen.
const window={scrollY:5000,innerHeight:800}, tops={europe:-400,world:-100,data:250,method:500}, ends={europe:-100,world:120,data:500,method:700};
const mk=id=>({tagName:'SECTION',hidden:false,getClientRects:()=>[{}],getBoundingClientRect:()=>({top:tops[id],bottom:ends[id]}),
  querySelector:()=>({getClientRects:()=>[{}],getBoundingClientRect:()=>({top:tops[id],bottom:tops[id]+40})})});
const sections=Object.fromEntries(Object.keys(tops).map(id=>[id,mk(id)]));
function group(ids, rowTop){
  const links=ids.map(id=>({active:false,current:null,getAttribute:()=> '#'+id,
    classList:{toggle(_,v){this.owner.active=v;}},setAttribute(_,v){this.current=v;},removeAttribute(){this.current=null;}}));
  links.forEach(l=>l.classList.owner=l);
  return {links,row:{parentElement:{getBoundingClientRect:()=>({top:-1000,bottom:ends[ids[ids.length-1]]})},classList:{toggle(){}},
    querySelectorAll:()=>links,getBoundingClientRect:()=>({top:rowTop,bottom:rowTop+36,height:36})}};
}
const states=group(['europe','world'],60), data=group(['data','method'],250);
const document={querySelectorAll:()=>[states.row,data.row],documentElement:{scrollHeight:5800}};
const $=id=>({closest:()=>sections[id]});
""" + helper + r"""
const marked=()=>[...states.links,...data.links].filter(l=>l.active&&l.current==='location').map(l=>l.getAttribute());
spyGroups(60);
assert.deepEqual(marked(),['#method']); // one item on the page: the last heading on screen, not The world as well
document.documentElement.scrollHeight=50000; spyGroups(60);
assert.deepEqual(marked(),['#world']); // away from the page end the reading top decides
""")


def test_sweep_restores_script_heads_and_css_heads_to_flow():
    node("const unstick=" + sweep_page.UNSTICK + r""";
const assert=require('node:assert/strict');
const getComputedStyle=n=>({position:n.position});
function item(position,shift) { return {position,readingShift:shift,covered:true,properties:{},
  style:{setProperty(k,v){this.owner.properties[k]=v;}},removeAttribute(){this.covered=false;}}; }
const css=item('sticky'), script=item('relative',120), root=item('static');
for(const n of [root,css,script]) n.style.owner=n;
root.querySelectorAll=()=>[css,script];
assert.equal(unstick(root),2);
for(const n of [css,script]) { assert.equal(n.properties.position,'static');assert.equal(n.readingShift,0);assert.equal(n.properties['--sticky-shift'],'0px');assert.equal(n.covered,false); }
""")
