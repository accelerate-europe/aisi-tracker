"""Claim bindings and the claims as the pages save them, without starting Chromium."""

import json
import re
from pathlib import Path
import subprocess

import pytest
from bs4 import BeautifulSoup

from scripts import check_page

PAGE = Path(__file__).resolve().parents[1] / "site/index.html"

# A text-only DOM stub: no HTML parsing or browser. It records DOM construction so quotes cannot turn source
# markup into elements, and lets the same production helpers run on synthetic published bindings.
DOM = """
function el(tag, cls, text) {
  return {tag, tagName: tag.toUpperCase(), className: cls || '', attrs: {}, dataset: {}, children: [],
    classList: {add(c) {}},
    setAttribute(k, v) { this.attrs[k] = v; },
    appendChild(n) { this.children.push(n); return n; },
    set textContent(t) { this.children = [{text: t}]; },
    get textContent() { return this.children.map(n => n.text ?? n.textContent).join(''); },
    ...(text == null ? {} : {children: [{text}]})};
}
var window = {}, document = {createTextNode: text => ({text}), addEventListener() {}};
function nonbreakingDates(s) { return s; }
function rereadLine(s) { var st = (s.excerpts || [])[0] && s.excerpts[0].reread; return el('span', st && ['blocked_or_failed', 'source_gone', 'quote_gone'].indexOf(st.state) >= 0 ? 'reread failed' : 'reread', s.id || ('R' + (s.excerpts || []).length)); } // a source, or one quotation's own state
function archiveCopy(parent, s) {}
function andJoin(xs) { return xs.length < 2 ? xs.join('') : xs.slice(0, -1).join(', ') + ' and ' + xs[xs.length - 1]; }
"""


def page_call(expression):
    from page_helpers import currency_helpers

    page = PAGE.read_text()
    source = page[page.index("  function originalNote("):page.index("  // Institute name, linked to its official website")]
    source += page[page.index('  var QUOTE_LABEL ='):page.index('  function sourceList(')]
    source += currency_helpers(page)
    result = subprocess.run(["node", "-"], input="var STATE_PAGES = false;\n" + DOM + source + "\nconsole.log(JSON.stringify(" + expression + "));",
                            text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


def texts(node):
    return node.get("text", "") + "".join(texts(child) for child in node.get("children", []))


@pytest.mark.parametrize("gloss", [None, "Models"])
def test_quote_rule_translation_alone_in_summary_and_original_muted_in_the_fold(gloss):
    """Originals by layer (Naming, owner, 4 Dec 2026): no tip or focus stop on a quote; the fold adds the original muted."""
    quote = page_call(f"window.quoteNode('<b>Modelle</b>', {json.dumps(gloss)})")
    english, = quote["children"]  # summary text: the shown quote alone, no marker and no original
    assert texts(english) == "\u201c" + (gloss or "<b>Modelle</b>") + "\u201d"  # a quote inside a line: curly marks
    assert english["tag"] == "span" and english["attrs"] == {} and "tabIndex" not in english
    folded = page_call(f"window.quoteNode('<b>Modelle</b>', {json.dumps(gloss)}, 'de')")
    if gloss:
        english, original, tag = folded["children"]
        assert tag["className"] == "quote-lang" and texts(tag) == "German"  # the language tag is text after the verbatim original
        assert english["attrs"] == {} and "tabIndex" not in english
        assert original["className"].split() == ["original", "small"] and original["lang"] == "de"
        assert texts(original) == "\u201c<b>Modelle</b>\u201d"  # verbatim text, never parsed into markup
    else:
        assert len(folded["children"]) == 1  # an English quote has no original line
    block = page_call(f"window.quoteNode('<b>Modelle</b>', {json.dumps(gloss)}, 'de', true, 'https://example.org/')")
    assert block["tag"] == "blockquote" and texts(block["children"][0]) == (gloss or "<b>Modelle</b>")  # a quote block: no outer marks (owner, 16 Dec 2026)
    if gloss:
        assert texts(block["children"][1]) == "<b>Modelle</b>"


@pytest.mark.parametrize('text, gloss', [('has\ninitiated13', None), ('projects.\nwhich', None),
    ('(AISI)\nhave', None), ('1. First task\n2. Second task\n(a) Third task', None),
    ('Original\nquotation', 'Translated\r\nquotation')])
def test_quote_renderer_keeps_word_boundaries_and_statutory_lines(text, gloss):
    quote = page_call(f'window.quoteNode({json.dumps(text)}, {json.dumps(gloss)})')
    shown = quote['children'][0]
    assert texts(shown) == "\u201c" + (gloss or text) + "\u201d"
    assert sum(child.get('tag') == 'br' for child in shown['children']) == len(re.findall(r'\r\n|\r|\n', gloss or text))


def test_every_stored_multiline_excerpt_gloss_and_anchor_keeps_its_breaks():
    data = json.loads((PAGE.parent.parent / 'data/aisi.json').read_text())
    spans = check_page.multiline_quotes(data)
    quotes = page_call(f'{json.dumps(spans)}.map(s=>window.quoteNode(s.text,s.gloss))')
    for span, quote in zip(spans, quotes, strict=True):
        shown = quote['children'][0]
        expected = span.get('gloss') or span['text']
        assert texts(shown) == "\u201c" + expected + "\u201d", span['key']
        assert sum(child.get('tag') == 'br' for child in shown['children']) == len(re.findall(r'\r\n|\r|\n', expected)), span['key']


def test_quote_label_names_plain_languages_once():
    data = bound_data()
    data["sources"][0]["language"] = "nb"
    data["sources"].append({"id": "fr", "language": "fr"})
    data["sources"][0]["excerpts"][0]["anchors"].append({"kind": "heading", "text": "x", "gloss": "y", "source_id": "fr"})
    labels = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), [quoteLabel(quoteLanguages('fact')), quoteLabel(quoteLanguages('development'))])")
    assert labels == ["Quote, translated from Norwegian and French", "Quote"]


def bound_data():
    claims = [{"id": "fact", "kind": "fact", "text": "A fact.", "citations": {"text": ["s"]}},
              {"id": "development", "kind": "development", "act": "the government acted", "date": "2026-09-01", "text": "assigns tests", "citations": {k: ["s"] for k in ("text", "act", "date")}}]
    prefix = "/jurisdictions/0/claims/"
    return {"jurisdictions": [{"id": "XX", "status": "planned", "claims": claims}], "institutes": [], "sources": [
        {"id": "s", "language": "de", "excerpts": [
            {"text": "Fakt", "gloss": "A fact", "supports": [prefix + "0/text"], "anchors": [{"kind": "heading", "text": "Titel", "gloss": "Title"}]},
            {"text": "Testing", "supports": [prefix + "1/text"]},
            {"text": "Act and date", "supports": [prefix + "1/act", prefix + "1/date"], "anchors": [{"kind": "provision", "text": "Article 1"}]},
            {"text": "Unrelated", "supports": ["/jurisdictions/0/summary"]},
        ]}]}


def test_bindings_use_required_leaves_and_deduplicate_a_shared_act_and_date_excerpt():
    data = bound_data()
    index = page_call(f"claimIndex({json.dumps(data)})")
    assert [x["index"] for x in index["fact"]["excerpts"]] == [0]
    assert [x["index"] for x in index["development"]["excerpts"]] == [1, 2]
    assert [i for _, i, _ in check_page.claim_bindings(data, "development")] == [1, 2]
    body = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), claimQuoteBody('fact'))")
    assert len(body["children"]) == 1
    assert texts(body) == "A factFaktGermanUnder the heading \u201cTitle\u201d\u201cTitel\u201dGerman"  # the fold shows each translated quote's original after it; a confirmed or unchecked quote shows no re-read line (source lists only)
    data["sources"][0]["excerpts"][0]["reread"] = {"state": "source_gone", "since": "2026-11-10", "last_found": "2026-10-17"}
    failed = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), claimQuoteBody('fact'))")
    assert texts(failed) == "A factFaktGermanUnder the heading \u201cTitle\u201d\u201cTitel\u201dGermanR1"  # a failed state shows, the quotation's own (R1), never its source's
    assert body["children"][0]["dataset"] == {"sourceId": "s", "excerptIndex": 0}


@pytest.mark.parametrize("ending", [".", " with them."])
def test_lead_keeps_its_authored_quoted_substring_with_the_translation_alone(ending):
    data = bound_data()
    claim = data["jurisdictions"][0]["claims"][0]
    claim.update(lead=True, body_id="body", text='It says "fact"' + ending)
    line = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), claimSentence(CLAIM_INDEX.fact.claim, CLAIM_INDEX.fact.claim.text))")
    assert texts(line) == "It says \u201cfact\u201d" + ending  # a quote inside a line takes curly marks
    quotation = line["children"][1]
    assert len(quotation["children"]) == 1  # summary text: no original line in the claim sentence
    assert quotation["children"][0]["attrs"] == {} and "tabIndex" not in quotation["children"][0]


def test_currency_conversion_preserves_quoted_lead_and_original_gloss():
    data = bound_data()
    claim = data["jurisdictions"][0]["claims"][0]
    claim.update(lead=True, body_id="body", text='EUR 10m for "GBP 20m" and USD 30m.')
    data["sources"][0]["excerpts"][0].update(text="GBP 20m original", gloss="GBP 20m")
    line = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), claimSentence(CLAIM_INDEX.fact.claim, CLAIM_INDEX.fact.claim.text))")
    assert texts(line) == "€10m for \u201cGBP 20m\u201d and US$30m."
    assert line["children"][1]["children"][0]["attrs"] == {}
    quote = page_call("quoteNode('EUR 10m original', 'GBP 20m gloss', 'en')")
    assert texts(quote["children"][0]) == "\u201cGBP 20m gloss\u201d"
    assert texts(quote["children"][1]) == "\u201cEUR 10m original\u201d"  # the fold's original keeps its own currency wording


@pytest.mark.parametrize("state, kept", [("source_gone", True), ("blocked_or_failed", True), ("quote_gone", False)])
def test_expired_leads_and_body_roles_match_summary_selection(state, kept):
    record = {"summary": "No qualifying institute identified. It tests models.", "closest_body": {"body_id": "body"}, "claims": [
        {"id": "lead", "kind": "function", "text": "It tests models.", "body_id": "body", "lead": True, "expired": True, "reread": {"state": state}},
        {"id": "role", "kind": "function", "body_id": "body"},
        {"id": "old-role", "kind": "function", "body_id": "body", "expired": True}]}
    actual = page_call(f"(j = {json.dumps(record)}, [!!shownLead(j), bodyClaims(j, 'body').map(c => c.id)])")
    assert actual == [kept, (["role", "old-role"] if kept else ["lead", "role", "old-role"])]
    record["summary"] = "No qualifying institute identified. A finding written by hand."  # it does not give the lead, which then stands with the others
    assert page_call(f"(j = {json.dumps(record)}, [!!shownLead(j), bodyClaims(j, 'body').map(c => c.id)])") == [False, ["lead", "role", "old-role"]]


@pytest.mark.parametrize("named, migrated, given", [(True, True, True), (False, True, False), (True, False, False)])
def test_closest_body_in_summary_needs_a_migrated_summary_that_names_it(named, migrated, given):
    # Summary pattern 2 names the closest body with its stage; only then does the block leave both out.
    record = {"summary": "Closest body: Fixture lab." if named else "An authority is listed.",
              "closest_body": {"name": "Fixture lab", "body_id": "lab", "display": {"source_links": ["s1"]}}}
    if migrated:
        record["claims"] = [{"id": "role", "kind": "function", "body_id": "lab"}]
    assert page_call(f"(closestBodyInSummary({json.dumps(record)}))") is given
    record["check"] = {"why_none": "We found no law."}  # a state's page gives this in the summary's place, so its block names the body
    assert page_call(f"(STATE_PAGES = true, closestBodyInSummary({json.dumps(record)}))") is False


def test_a_written_reason_leaves_the_lead_claim_to_the_closest_body():
    record = {"check": {"why_none": "We found no law."}, "summary": "It tests models.", "closest_body": {"body_id": "body"},
              "claims": [{"id": "lead", "kind": "function", "text": "It tests models.", "body_id": "body", "lead": True}, {"id": "role", "kind": "function", "body_id": "body"}]}
    assert page_call(f"(j = {json.dumps(record)}, bodyClaims(j, 'body').map(c => c.id))") == ["lead", "role"]


def saved_claim(kind="fact"):
    """One claim as a state page saves it, with the published data it comes from."""
    data = bound_data()
    claims = {c["id"]: c for c in data["jurisdictions"][0]["claims"]}
    sentence = {"fact": "A fact.", "development": "On 1 Sep 2026 the government acted, which assigns tests."}[kind]
    label = {"fact": "Quote, translated from German", "development": "Quote"}[kind]
    html = (f'<div class="claim" data-claim-id="{kind}"><span class="claim-text">{sentence}'
            '<span class="cites"><a class="cn" data-source-id="s">1</a></span></span>'
            f'<details class="quote" data-quote-claim="{kind}"><summary aria-label="{label}">Quote</summary></details></div>')
    return html, claims[kind], data


def claim_errors(html, claim, data, leads=False):
    return check_page.claim_faults(BeautifulSoup(html, "html.parser").div, claim, leads, data)


@pytest.mark.parametrize("kind", ["fact", "development"])
def test_a_state_pages_claim_has_its_sentence_citations_and_quote(kind):
    html, claim, data = saved_claim(kind)
    assert claim_errors(html, claim, data) == []


@pytest.mark.parametrize("before, after", [
    ("A fact.", "Something else."), ('class="cn"', 'class="lost"'),
    ('data-source-id="s"', 'data-source-id="wrong"'), ('data-quote-claim="fact"', 'data-quote-claim="other"'),
    ('class="claim-text"', 'class="gone"'), ("Quote, translated from German", "Quote"),
])
def test_a_claims_wrong_sentence_citation_or_quote_is_seen(before, after):
    html, claim, data = saved_claim()
    assert claim_errors(html.replace(before, after), claim, data)


def test_a_development_cites_all_three_of_its_facts():
    html, claim, data = saved_claim("development")
    claim["citations"]["act"] = ["different-act-source"]
    assert any("citations" in e for e in claim_errors(html, claim, data))


def test_a_translated_lead_shows_its_translation_alone():
    html, claim, data = saved_claim()
    claim["text"] = 'It says "a fact".'
    html = html.replace("A fact.", 'It says <span class="quotation"><span class="quote-text">"a fact"</span></span>.')
    assert claim_errors(html, claim, data, leads=True) == []
    for broken in (html.replace('<span class="quote-text">', '<span class="quote-text" tabindex="0" aria-description="Fakt">'),  # the former tip route
                   html.replace('"a fact"</span>', '"a fact"</span> <span class="original quote-original">Fakt</span>')):
        assert any("its translation alone" in e for e in claim_errors(broken, claim, data, leads=True))


def test_other_copy_anchor_shows_its_source_title_language_and_original():
    data = bound_data()
    named = {"id": "unit-source", "title": "Unit <membership>", "language": "fr"}
    data["sources"].append(named)
    anchor = {"kind": "provision", "text": "Le laboratoire appartient à l'institut.", "gloss": "The lab belongs to the institute.", "source_id": named["id"]}
    data["sources"][0]["excerpts"][0]["anchors"].append(anchor)
    body = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), claimQuoteBody('fact'))")
    line, = [n for n in body["children"][0]["children"] if "quote-anchor" in n.get("className", "").split() and texts(n).startswith("In the source")]
    # the quote, its muted original (a block), then the copy's title on its own line
    assert texts(line) == "In the source \u201cThe lab belongs to the institute.\u201d\u201c" + anchor["text"] + "\u201dFrench(Unit <membership>)"
    assert line["children"][-1]["className"] == "anchor-copy"
    quote, original, tag = line["children"][1]["children"]
    assert texts(tag) == "French"
    assert quote["attrs"] == {} and texts(original) == "\u201c" + anchor["text"] + "\u201d" and original["lang"] == "fr"  # the fold: the original muted, in its language
    copy = line["children"][-1]["children"]
    assert copy[-1] == {"text": ")"} and texts(copy[-2]) == "Unit <membership>"
    assert copy[-2].get("lang") == "fr" or copy[-2].get("attrs", {}).get("lang") == "fr"


def test_other_copy_anchor_title_shows_english_then_the_original_muted():
    data = bound_data()
    named = {"id": "unit-source", "title": "Unité <membership>", "title_en": "Unit <membership>", "language": "fr"}
    data["sources"].append(named)
    anchor = {"kind": "provision", "text": "Le laboratoire appartient à l'institut.", "gloss": "The lab belongs to the institute.", "source_id": named["id"]}
    data["sources"][0]["excerpts"][0]["anchors"].append(anchor)
    body = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), claimQuoteBody('fact'))")
    line, = [n for n in body["children"][0]["children"] if "quote-anchor" in n.get("className", "").split() and texts(n).startswith("In the source")]
    assert texts(line).endswith("(Unit <membership> Unité <membership>)")
    copy = line["children"][-1]  # after the quote's muted original, the copy's title takes its own line
    assert copy["className"] == "anchor-copy" and texts(copy) == "(Unit <membership> Unité <membership>)"
    title, original = copy["children"][-4], copy["children"][-2]
    assert texts(title) == "Unit <membership>" and title["attrs"] == {} and "tabIndex" not in title
    assert original["className"].split() == ["original", "small"] and original["lang"] == "fr" and texts(original) == "Unité <membership>"


def test_an_expired_body_role_carries_its_warning():
    html, claim, data = saved_claim()
    claim.update(kind="function", body_id="body", expired=True, reread={"state": "quote_gone"})
    assert any("warning" in e for e in claim_errors(html, claim, data))
    assert claim_errors(html.replace('<details class="quote"', '<span class="reread">Not found in the source; under review.</span><details class="quote"'), claim, data) == []


def test_a_development_without_a_closest_body_is_the_finding():
    # Pattern 3: the summary row shows the development sentence; the fold shows it once, as a cited claim, and never
    # brings back the dropped "No qualifying institute identified" opening (review of 15 November).
    card = page_call("""(function () {
      fmtDate = d => d; fieldCitations = () => ['s1']; var cite = ids => el('span', 'cites', ids.join(','));
      var j = {id: 'SI', summary: 'No qualifying institute identified as of October 2026. On 2026-03-05 the government adopted the strategy, which plans tests.',
               claims: [{id: 'claims-d', kind: 'development', date: '2026-03-05', act: 'the government adopted the strategy', text: 'plans tests'}]};
      var card = el('div'); migratedFinding(card, j, 'On 2026-03-05 the government adopted the strategy, which plans tests.', cite); return card; })()""")
    shown = texts(card)
    assert "No qualifying institute" not in shown
    assert shown.count("the government adopted the strategy") == 1 and "s1" in shown


@pytest.mark.parametrize("kind", ("definition", "membership"))
def test_context_anchors_stay_out_of_the_reader_view(kind):
    """Owner, 16 Dec 2026 (item 35): "Context in the source" lines leave the page; the data keeps them for verification."""
    data = bound_data()
    data["sources"].append({"id": "fr", "language": "fr"})
    data["sources"][0]["language"] = "en"
    data["sources"][0]["excerpts"][0].pop("gloss", None)
    data["sources"][0]["excerpts"][0]["anchors"] = [{"kind": kind, "text": "x", "gloss": "y", "source_id": "fr"}]
    body = page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), claimQuoteBody('fact'))")
    assert not [n for n in body["children"][0]["children"] if "quote-anchor" in n.get("className", "").split()]
    assert page_call(f"(CLAIM_INDEX = claimIndex({json.dumps(data)}), quoteLabel(quoteLanguages('fact')))") == "Quote"
