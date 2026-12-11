"""Running lines abbreviate a source (owner, 18 Nov 2026): the publisher without its bracketed parts or a "hosted by",
"published by" or "reproducing" tail, and a title over 80 characters cut at a word boundary with an ellipsis. A record's
source list and the hover keep the full form. One function each, in site/index.html."""

import json
import subprocess
from pathlib import Path

import pytest

PAGE = Path(__file__).resolve().parents[1] / "site" / "index.html"


def call(expression: str):
    lines = PAGE.read_text(encoding="utf-8").splitlines()
    source = "\n".join(next(line for line in lines if line.startswith(f"  function {name}(")) for name in ("shortPublisher", "shortTitle"))
    result = subprocess.run(["node", "-"], input=source + "\nconsole.log(JSON.stringify(" + expression + "));", text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


@pytest.mark.parametrize("full, short", [
    ("Industrial Technology Research Institute (ITRI)", "Industrial Technology Research Institute"),
    ("AI Malaysia Berhad (National AI Office), Ministry of Digital", "AI Malaysia Berhad, Ministry of Digital"),
    ("National Technical Committee 260 on Cybersecurity (TC260), published by the Cyberspace Administration of China", "National Technical Committee 260 on Cybersecurity"),
    ("Ministry of Information, Communications and the Digital Economy, Kenya (copy hosted by Data4SDGs)", "Ministry of Information, Communications and the Digital Economy, Kenya"),
    ("Hungarian AI Council (file hosted by the Hungarian Intellectual Property Office)", "Hungarian AI Council"),
    ("Government of the Federation of Bosnia and Herzegovina, hosted by the Government of West Herzegovina Canton", "Government of the Federation of Bosnia and Herzegovina"),
    ("Some outlet reproducing a Reuters report", "Some outlet"),
    ("Department for Science, Innovation and Technology", "Department for Science, Innovation and Technology"),
    ("", ""),
])
def test_short_publisher(full, short):
    assert call(f"shortPublisher({json.dumps(full)})") == short


def test_short_title_cuts_at_a_word_boundary_with_an_ellipsis():
    short = "Budget proposition 1 S (2026-2027), Ministry of Digitalisation and Public Governance"
    assert call(f"shortTitle({json.dumps(short[:80])})") == short[:80]
    title = "Major countries step up AI risk verification; Korea has only 6 safety evaluation staff and more"
    cut = call(f"shortTitle({json.dumps(title)})")
    assert cut.endswith("…") and len(cut) <= 81 and title.startswith(cut[:-1]) and title[len(cut) - 1] == " "
    assert not cut[:-1].endswith((",", ";", ":", " "))
    assert call('shortTitle("' + "x" * 81 + '")').endswith("…")


def call_publisher(expression: str):
    """Runs the page's publisher short-form functions (publisherInTitle, shortPublisher, publisherTerm) under node."""
    text = PAGE.read_text(encoding="utf-8")
    start, end = text.index("  // The publisher is not printed again"), text.index("  function shortTitle(")
    result = subprocess.run(["node", "-"], input=text[start:end] + "\nconsole.log(JSON.stringify(" + expression + "));", text=True, capture_output=True, check=True)
    return json.loads(result.stdout)


GLOSSARY = {"BSI": "Federal Office for Information Security", "IMDA": "Infocomm Media Development Authority",
            "SA": "Straße Agency", "AX": {"XX": "Agency X"}}


@pytest.mark.parametrize("publisher", [
    "Bundesamt für Sicherheit in der Informationstechnik (BSI)", "Infocomm Media Development Authority", "IMDA",
    "Bulgarian News Agency (BTA)", "Agency X (AX)", "STRASSE Agency", "straße agency", "Infocomm Media Development Authority, hosted by X", "Constructor", "toString", "",
])
def test_publisher_term_matches_the_check(publisher):
    """Publisher short forms (owner, 4 Dec 2026): the page and check_page.publisher_term agree, case rules included."""
    from scripts import check_page
    page = call_publisher(f"(usePublisherTerms({json.dumps(GLOSSARY)}), publisherTerm({json.dumps(publisher)}))")
    assert page == check_page.publisher_term(publisher or None, GLOSSARY)


PUBLISHERS = ["Bundesamt für Sicherheit in der Informationstechnik (BSI)", "Agency Y (AY)", "Agency Z (Report)"]


@pytest.mark.parametrize(("publisher", "short"), [
    ("Bundesamt für Sicherheit in der Informationstechnik (report of the task force)", "BSI"),
    ("Bundesamt für Sicherheit in der Informationstechnik", "BSI"),
    ("Agency Y", None), ("Agency Z", None), ("Bundesamt für Sicherheit", None),
])
def test_publisher_term_lent_by_a_bracketed_publisher(publisher, short):
    """A name written with its glossary key in brackets elsewhere lends the key to the same name without it; a key that is
    not a dataset-wide glossary term lends nothing."""
    from scripts import check_page
    page = call_publisher(f"(usePublisherTerms({json.dumps(GLOSSARY)}, {json.dumps(PUBLISHERS)}), publisherTerm({json.dumps(publisher)}))")
    assert page == check_page.publisher_term(publisher, GLOSSARY, PUBLISHERS) == short


@pytest.mark.parametrize(("title", "named"), [
    ("BSI guidance on AI", True), ("Guidance (BSI)", True), ("Official website", False), ("BSI-Leitfaden", True), ("TheBSI note", False),
])
def test_publisher_in_title_needs_a_whole_word(title, named):
    from scripts import check_page
    src = {"title": title, "publisher": "BSI"}
    assert call_publisher(f"publisherInTitle({json.dumps(src)}, 'BSI')") == named == check_page.publisher_in_title(src, "BSI")
