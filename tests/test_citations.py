"""Citation groups compress only consecutive runs of three or more and retain each source's identity and fallback link."""

import json
import subprocess
from pathlib import Path

import pytest
from page_helpers import and_join

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"
DOM = r"""
function el(tag, cls, text) {
  const node={tag, className:cls || '', dataset:{}, attrs:{}, children:text == null ? [] : [{text}],
    setAttribute(k,v) {this.attrs[k]=v;},
    appendChild(n) {
      if(n.parentNode)n.parentNode.children.splice(n.parentNode.children.indexOf(n),1);
      Object.defineProperty(n,'parentNode',{value:this,writable:true,configurable:true});
      this.children.push(n);return n;
    },
    querySelectorAll(selector) {
      const walk=n=>(n.children||[]).flatMap(c=>[c,...walk(c)]);
      return walk(this).filter(n=>selector==='.cites'?n.className==='cites':n.tag==='a'&&n.className==='cn');
    }};
  Object.defineProperties(node,{
    childNodes:{get(){return this.children;}},firstChild:{get(){return this.children[0];}},
    textContent:{get(){return this.children.map(n=>n.text??n.textContent).join('');}}
  });
  return node;
}
const document={createTextNode:text=>({text})};
const sourceHref=s=>s.archive_url || s.url, hostOf=url=>new URL(url).hostname, linkedHost=s=>hostOf(sourceHref(s));
"""


def run(expression):
    source = PAGE.read_text()
    helpers = source[source.index("  function citations("):source.index("  // None-identified entries")] + and_join(source)
    script = DOM + helpers + "\nconsole.log(JSON.stringify(" + expression + "));"
    return json.loads(subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True).stdout)


@pytest.mark.parametrize("numbers, compressed, name", [
    ([1], "1", "1"),
    ([1, 2], "1,2", "1 and 2"),
    ([1, 2, 3], "1–3", "1 to 3"),
    ([1, 3, 4], "1,3,4", "1, 3 and 4"),
    ([2, 3, 4, 7, 8], "2–4,7,8", "2, 3, 4, 7 and 8"),
    ([1, 2, 4, 5, 6], "1,2,4–6", "1, 2, 4, 5 and 6"),
    ([1, 3, 5], "1,3,5", "1, 3 and 5"),
])
def test_compression_and_spoken_name(numbers, compressed, name):
    assert run(f"[compressCitations({json.dumps(numbers)}), citationName({json.dumps(numbers)})]") == [compressed, name]


def test_group_keeps_card_order_roles_direct_links_and_single_source_tip_text():
    result = run(r"""(() => {
      const S={a:{title:'Original <title>',title_en:'English title',publisher:'Publisher (P)',url:'https://example.org/a'},
        b:{title:'Second',publisher:'Publisher',url:'https://example.org/b',archive_url:'https://example.org/archive'},
        c:{title:'Third',publisher:'Third publisher',url:'https://example.org/c'}};
      const order=['b','c'], roles={}, cite=citations(S,order,roles);
      const group=cite(['a','b','a','absent'],'Budget'), single=cite(['b','b'],'Staff');
      return {order,roles,group,single,empty:cite(['absent'])};
    })()""")
    assert result["order"] == ["b", "c", "a"]
    assert result["roles"] == {"a": ["Budget"], "b": ["Budget", "Staff"]}
    group, fallback = result["group"]["children"]
    assert group == {"tag": "button", "className": "cite-group", "type": "button", "dataset": {"sourceIds": "b a"},
                     "attrs": {"aria-label": "Sources 1 and 3", "aria-expanded": "false", "aria-haspopup": "dialog"}, "children": [{"text": "1,3"}]}
    assert fallback["className"] == "cite-fallback"
    first, comma, last = fallback["children"]
    assert comma == {"text": ","}
    assert [(a["children"][0]["text"], a["dataset"]["sourceId"], a["href"]) for a in (first, last)] == [
        ("1", "b", "https://example.org/archive"), ("3", "a", "https://example.org/a")]
    assert last["dataset"] == {"sourceId": "a", "tip": "English title (Publisher)", "tipSub": "Original <title> · example.org", "tipExt": ""}
    assert result["single"]["children"] == [first]
    assert first["tag"] == "a" and first["className"] == "cn" and first["attrs"]["aria-label"] == "Source 1: Second"
    assert result["empty"]["children"] == []


def test_read_only_numbering_still_rejects_a_source_missing_from_the_card():
    assert run("(() => { try { citations({s:{title:'Source'}},[])(['s']); } catch(e) { return e.message; } })()") == "Source missing from card order: s"


def test_saved_groups_adopt_the_live_form_before_hydration_without_changing_links():
    result = run(r"""(() => {
      const S=Object.fromEntries(['a','b','c'].map(id=>[id,{title:'Source '+id,publisher:'Publisher',url:'https://example.org/'+id}]));
      const cite=citations(S,['a','b','c']), live=cite(['c','a']), single=cite(['b']);
      const expected=JSON.parse(JSON.stringify(live)), saved=el('span','cites'), root=el('div');
      [...live.children[1].childNodes].forEach(n=>saved.appendChild(n));
      const links=saved.querySelectorAll('a.cn');root.appendChild(saved);root.appendChild(single);
      groupSavedCitations(root);
      return {expected,saved,single,keptLinks:saved.querySelectorAll('a.cn').every((a,i)=>a===links[i])};
    })()""")
    assert result["saved"] == result["expected"] and result["keptLinks"]
    assert len(result["single"]["children"]) == 1 and result["single"]["children"][0]["tag"] == "a"


def test_tooltip_tab_explicitly_moves_to_the_adjacent_page_control():
    source = PAGE.read_text()
    start = source.index("  function adjacentTabbable(")
    handler = source[start:source.index("  // A tip opened by pointer or tap hides on scroll", start)]
    script = r"""
const assert=require('node:assert/strict');
function control(id, options={}) {
  return {id,tabIndex:options.tabIndex??0,
    matches:selector=>selector===':disabled'&&!!options.disabled,
    closest:selector=>options.within&&selector.split(', ').includes(options.within)?{}:null,
    checkVisibility:()=>!options.hidden,
    getClientRects:()=>options.noBox?[]:[{width:options.empty?0:12,height:0}],
    focus(){document.activeElement=this;}};
}
const before=control('before'), trigger=control('group'), after=control('after'), last=control('last');
const targets=[before,trigger,control('fallback',{within:'.cite-fallback'}),control('tip',{within:'#tip'}),
  control('hidden',{hidden:true}),control('no-box',{noBox:true}),control('empty',{empty:true}),
  control('inert',{within:'[inert]'}),control('disabled',{disabled:true}),control('negative',{tabIndex:-1}),after,last];
let keydown;
const document={activeElement:null,querySelectorAll:()=>targets,addEventListener:(type,fn,capture)=>{
  assert.equal(type,'keydown');assert.equal(capture,true);keydown=fn;
}};
const links=[control('source-one'),control('source-two')], tip={hidden:false,querySelectorAll:()=>links};
let tipFor=trigger;
const linkedTip=()=>true, focusTipTrigger=n=>n.focus(), hideTip=()=>{tip.hidden=true;tipFor=null;};
""" + handler + r"""
assert.equal(adjacentTabbable(trigger,1),after);
assert.equal(adjacentTabbable(trigger,-1),before);
assert.equal(adjacentTabbable(before,-1),null);
assert.equal(adjacentTabbable(last,1),null);
assert.equal(adjacentTabbable(control('absent'),1),null);
for (const [from,shift,to,closed] of [[links[1],false,after,true],[trigger,true,before,true],[links[0],true,trigger,false]]) {
  tipFor=trigger;tip.hidden=false;document.activeElement=from;
  const event={key:'Tab',target:from,shiftKey:shift,defaultPrevented:false,preventDefault(){this.defaultPrevented=true;}};
  keydown(event);
  assert.equal(event.defaultPrevented,true);
  assert.equal(document.activeElement,to);
  assert.equal(tip.hidden,closed);
}
"""
    subprocess.run(["node", "-"], input=script, text=True, capture_output=True, check=True)


@pytest.mark.parametrize("mutation", ["", "text", "ids", "name", "expanded", "tag", "fallback", "extra", "duplicate", "exposed", "stray-before", "stray-between", "stray-after"])
def test_group_gate_rejects_corrupted_control_and_fallback(mutation):
    from scripts.check_page import CITATION_GROUP_CHECK_JS

    script = r"""
const source=n=>({tagName:'A',textContent:String(n),dataset:{sourceId:'s'+n},tabIndex:0,hasAttribute:k=>k==='href'});
const links=[source(1),source(3),source(4),source(5)], attrs={'aria-label':'Sources 1, 3, 4 and 5','aria-expanded':'false','aria-haspopup':'dialog'};
const button={tagName:'BUTTON',type:'button',tabIndex:0,textContent:'1,3–5',dataset:{sourceIds:'s1 s3 s4 s5'},getAttribute:k=>attrs[k]};
const fallback={textContent:'1,3,4,5',display:'none'};
links.forEach(a=>a.parentElement=fallback);button.nextElementSibling=fallback;
const groups=[button], cites={children:[button,fallback],childNodes:[button,fallback],querySelectorAll:s=>s==='a.cn'?links:groups,querySelector:()=>fallback};
Object.defineProperty(cites,'textContent',{get(){return this.childNodes.map(n=>n.textContent).join('');}});
const getComputedStyle=n=>({display:n.display});
switch(MUTATION) {
  case 'text':button.textContent='1,3,4,5';break;
  case 'ids':button.dataset.sourceIds='s1 s4 s3 s5';break;
  case 'name':attrs['aria-label']='Sources 1 to 5';break;
  case 'expanded':delete attrs['aria-expanded'];break;
  case 'tag':button.tagName='SPAN';break;
  case 'fallback':fallback.textContent='1,4';break;
  case 'extra':cites.children.push({tagName:'BUTTON'});break;
  case 'duplicate':groups.push(button);break;
  case 'exposed':fallback.display='inline';break;
  case 'stray-before':cites.childNodes.unshift({textContent:'stray'});break;
  case 'stray-between':cites.childNodes.splice(1,0,{textContent:'stray'});break;
  case 'stray-after':cites.childNodes.push({textContent:'stray'});break;
}
""".replace("MUTATION", json.dumps(mutation))
    result = subprocess.run(["node", "-"], input=script + CITATION_GROUP_CHECK_JS + "console.log(JSON.stringify(citationGroupErrors(cites)));", text=True, capture_output=True, check=True)
    errors = json.loads(result.stdout)
    assert bool(errors) == bool(mutation)
    if mutation.startswith("stray-"):
        assert errors == ["citation group contains stray text"]
