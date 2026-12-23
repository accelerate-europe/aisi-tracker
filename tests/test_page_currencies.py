"""Page-only currency notation, with independent symbol cases and gate mutations."""

import json
from html import escape
from pathlib import Path
import subprocess

import pytest

from scripts.check_page import (
    CURRENCY_ATTRIBUTES,
    CURRENCY_EXCLUSIONS,
    PAGE_CURRENCY_SYMBOLS,
    browser_jobs,
    check_page_currencies,
    page_amount,
    page_currency,
)


SYMBOL_CASES = [
    ("EUR", "€"), ("GBP", "£"), ("KRW", "₩"), ("INR", "₹"),
    ("USD", "US$"), ("CAD", "C$"), ("AUD", "A$"), ("SGD", "S$"),
    ("TWD", "NT$"), ("JPY", "JP¥"), ("CNY", "CN¥"),
]
TEXT_CASES = [
    ("~EUR 52m (JPY 8.8bn)", "~€52m (JP¥8.8bn)"),
    ("up to GBP 360m", "up to £360m"),
    ("USD 34m+", "US$34m+"),
    ("EUR 1m–2m; CAD 3m to CAD 5m", "€1m–2m; C$3m to C$5m"),
    ("about AUD ~3m; at least SGD 4m", "about A$~3m; at least S$4m"),
    ("NOK 45.1m; KES 2bn; CHF 1m; XYZ ~2m", "NOK 45.1m; KES 2bn; CHF 1m; XYZ ~2m"),
    ("EUR figures; USD per year; XEUR 3m; eur 5m", "EUR figures; USD per year; XEUR 3m; eur 5m"),
    ("€52m £360m US$34m JP¥8.8bn", "€52m £360m US$34m JP¥8.8bn"),
    ('"EUR 5m"', '"EUR 5m"'),
    ('“GBP 20m”', '“GBP 20m”'),
    ('EUR 10m for "GBP 20m"; USD 30m for “JPY 8bn”.', '€10m for "GBP 20m"; US$30m for “JPY 8bn”.'),
    ('"EUR 5m\nplus GBP 2m" and CAD 1m', '"EUR 5m\nplus GBP 2m" and C$1m'),
    ('“EUR 5m\nplus GBP 2m” and CAD 1m', '“EUR 5m\nplus GBP 2m” and C$1m'),
    ('"" EUR 5m; “USD 2m” GBP 1m', '"" €5m; “USD 2m” £1m'),
    (None, None), (0, 0),
]


def test_page_helpers_cover_every_symbol_fallback_qualifier_and_range():
    source = (Path(__file__).resolve().parents[1] / "site/index.html").read_text()
    helpers = source[source.index("  var PAGE_CURRENCY_SYMBOLS ="):source.index("  var RATED =")]
    cases = [(code + " 10m", symbol + "10m") for code, symbol in SYMBOL_CASES] + TEXT_CASES
    result = subprocess.run(
        ["node", "-e", helpers + "\nconsole.log(JSON.stringify({text:" + json.dumps([text for text, _ in cases])
         + ".map(pageCurrency), amounts:" + json.dumps([code for code, _ in SYMBOL_CASES] + ["NOK", "KES", "XYZ"])
         + ".map(code => pageAmount(code, '10m'))}));"],
        check=True, capture_output=True, text=True,
    )
    actual = json.loads(result.stdout)
    assert actual["text"] == [expected for _, expected in cases]
    assert actual["amounts"] == [symbol + "10m" for _, symbol in SYMBOL_CASES] + ["NOK 10m", "KES 10m", "XYZ 10m"]
    assert PAGE_CURRENCY_SYMBOLS == dict(SYMBOL_CASES)
    assert [page_currency(text) for text, _ in cases] == actual["text"]
    assert [page_amount(code, "10m") for code, _ in SYMBOL_CASES] == actual["amounts"][:len(SYMBOL_CASES)]


@pytest.mark.parametrize("code,symbol", SYMBOL_CASES)
def test_currency_gate_rejects_each_mapped_iso_amount_and_accepts_symbol(code, symbol):
    for amount in ("1m", "~1m"):
        assert check_page_currencies(f"<main><p>{symbol}{amount}</p></main>") == []
        assert any("text retains" in error for error in check_page_currencies(f"<main><p>{code} {amount}</p></main>"))
        assert check_page_currencies(f"<main><p>{code} <span>{amount}</span></p></main>")


@pytest.mark.parametrize("attribute", CURRENCY_ATTRIBUTES)
def test_currency_gate_checks_accessible_names_and_tooltips(attribute):
    good = f'<main><span {attribute}="up to US$10m">€8m</span></main>'
    assert check_page_currencies(good) == []
    assert any(attribute in error for error in check_page_currencies(good.replace("US$10m", "USD 10m")))


def test_currency_gate_exclusions_are_narrow_and_do_not_cover_source_statements():
    assert CURRENCY_EXCLUSIONS == ".quotation, .source-title, a.cn"
    evidence = '''<main><p class="claim-text">€1m <span class="quotation"><span class="quote-text" aria-description="USD 10m">EUR 5m</span></span></p>
      <a class="source-title" title="GBP 2m">GBP 2m</a><span class="source-title">JPY 8bn</span>
      <a class="cn" data-tip="USD 10m" aria-label="Source USD 10m">1</a>
      <details class="source-statement"><summary>About this figure</summary><p>C$50m</p></details>
      <p>NOK 45.1m; KES 2bn; CHF 1m</p></main>'''
    assert check_page_currencies(evidence) == []
    assert check_page_currencies(evidence.replace("€1m", "EUR 1m"))
    assert check_page_currencies(evidence.replace("C$50m", "CAD 50m"))
    assert check_page_currencies(evidence.replace('class="source-title"', 'class="ordinary-link"', 1))


@pytest.mark.parametrize("text,expected", TEXT_CASES[:-2])
def test_currency_gate_preserves_quotes_but_checks_surrounding_prose(text, expected):
    assert check_page_currencies(f"<main><p>{escape(expected)}</p></main>") == []
    if text != expected:
        assert check_page_currencies(f"<main><p>{escape(text)}</p></main>")


@pytest.mark.parametrize("attribute", CURRENCY_ATTRIBUTES)
def test_currency_gate_preserves_quotes_in_tooltips_without_exempting_surrounding_text(attribute):
    text = '€10m for "GBP 20m"; US$30m for “JPY 8bn”.'
    assert check_page_currencies(f'<main><span {attribute}="{escape(text)}">Name</span></main>') == []
    for symbol, iso in [("€10m", "EUR 10m"), ("US$30m", "USD 30m")]:
        errors = check_page_currencies(f'<main><span {attribute}="{escape(text.replace(symbol, iso))}">Name</span></main>')
        assert any(attribute in error for error in errors)


def test_currency_gate_quotes_cross_inline_markup_but_not_unrelated_blocks():
    text = '<main><p>€1m for "EUR <em>5m</em>" and “GBP <span>2m</span>”. US$3m.</p></main>'
    assert check_page_currencies(text) == []
    for symbol, iso in [("€1m", "EUR 1m"), ("US$3m", "USD 3m")]:
        assert check_page_currencies(text.replace(symbol, iso))
    assert check_page_currencies('<main><p>Unmatched "</p><p>EUR 5m</p><p>Another "</p></main>')


def test_currency_gate_checks_closed_folds_and_rejects_missing_main():
    assert check_page_currencies('<main><details><summary>More</summary><p>EUR 1m</p></details></main>')
    assert check_page_currencies('<main><span class="vh">GBP 5m</span></main>')
    assert check_page_currencies('<p>€1m</p>') == ["page currencies: main is missing"]
    assert any(check.__name__ == "check_currency_folds" for _, check, _ in browser_jobs(Path("site"), {}, None) if hasattr(check, "__name__"))
