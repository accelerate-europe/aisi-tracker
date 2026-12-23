"""The shared item outline rejects drift in every group, without a browser."""

import copy
import subprocess

import pytest
from bs4 import BeautifulSoup

from conftest import ROOT
from scripts import check_page


@pytest.fixture(scope="module")
def source_page():
    return BeautifulSoup((ROOT / "site/index.html").read_text(), "html.parser")


def test_source_outline_and_rows_match_the_shared_list(source_page):
    assert check_page.item_heading_errors(source_page) == []
    assert check_page.check_section_bar(source_page) == []


def test_heading_line_with_its_information_mark_counts_as_the_item_start(source_page):
    # infoAfterHeading wraps the h2 and its (i) in one heading line at the item's start (Testing and access).
    soup = copy.deepcopy(source_page)
    heading = soup.find(id="testing")
    line = heading.wrap(soup.new_tag("div", attrs={"class": "head-line"}))
    line.append(soup.new_tag("button", attrs={"class": "info", "type": "button"}))
    assert check_page.item_heading_errors(soup) == []
    # Anything before the heading inside that line still displaces it.
    line.insert(0, soup.new_tag("span"))
    assert check_page.item_heading_errors(soup)


def test_item_arrival_uses_its_own_row_height_and_rounds_into_the_box():
    source = (ROOT / "site/index.html").read_text()
    helper = source[source.index("  function scrollTarget("):source.index("  (function () { // at once")]
    script = r"""
const assert=require('node:assert/strict');
let last=null;
const window={scrollY:123.5,scrollTo(x,y){last=[x,y];this.scrollY=y;}};
const document={querySelector(selector){
 assert.equal(selector,'.secnav');
 return {getBoundingClientRect:()=>({height:57.5,bottom:400})};
}};
function item(height){
 const row={height,getBoundingClientRect(){return {height:this.height};}};
 const group={classList:{contains:c=>c==='group'},querySelector(selector){assert.equal(selector,'.group-nav');return row;}};
 return {tagName:'SECTION',parentElement:group,row,
  getBoundingClientRect:()=>({top:2000.375-window.scrollY}),
  scrollIntoView(){throw Error('item arrival must use its own sticky row');}};
}
""" + helper + r"""
const short=item(36.25), wrapped=item(60.125);
scrollTarget(short);assert.deepEqual(last,[0,1907]);
assert(short.getBoundingClientRect().top<=93.75 && short.getBoundingClientRect().top>92.75);
scrollTarget(wrapped);assert.deepEqual(last,[0,1883]);
assert(wrapped.getBoundingClientRect().top<=117.625 && wrapped.getBoundingClientRect().top>116.625);
// Reflow changes only this group's row; neither a global maximum nor a rounded stored height may replace it.
wrapped.row.height=83.875;scrollTarget(wrapped);assert.deepEqual(last,[0,1859]);
scrollTarget(short);assert.deepEqual(last,[0,1907]);
const plain={tagName:'SECTION',parentElement:{classList:{contains:()=>false}},scrollIntoView(){last=this;}};
scrollTarget(plain);assert.equal(last,plain);
const detail={tagName:'H3',parentElement:{},scrollIntoView(){last=this;}};
scrollTarget(detail);assert.equal(last,detail);
"""
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("item_id", [item["id"] for group in check_page.GROUP_ITEMS for item in group["items"]])
@pytest.mark.parametrize("mutation", ["missing", "duplicate", "wrong-level", "wrapped", "not-first", "heading-text", "row-text"])
def test_every_item_rejects_missing_repeated_displaced_or_drifting_headings(source_page, item_id, mutation):
    soup = copy.deepcopy(source_page)
    heading = soup.find(id=item_id)
    section = heading.parent
    if mutation == "missing":
        heading.decompose()
    elif mutation == "duplicate":
        duplicate = copy.deepcopy(heading)
        duplicate["id"] = "duplicate-heading"
        section.append(duplicate)
    elif mutation == "wrong-level":
        heading.name = "h3"
    elif mutation == "wrapped":
        heading.wrap(soup.new_tag("div", attrs={"class": "section-label"}))
    elif mutation == "not-first":
        section.insert(0, soup.new_tag("p"))
    elif mutation == "heading-text":
        heading.string = "Wrong heading"
    elif not soup.select_one(f'.group-nav a[href="#{item_id}"]'):  # a group of one item has no row, so an added one is the drift
        section.insert_before(BeautifulSoup(f'<nav class="group-nav"><span class="group-links"><a href="#{item_id}">Row</a></span></nav>', "html.parser"))
    else:
        soup.select_one(f'.group-nav a[href="#{item_id}"]').string = "Wrong row label"
    assert check_page.item_heading_errors(soup), (item_id, mutation)
