"""AE's linked wordmark for generated pages; the main page's copy is checked against it."""

WORDMARK_HTML = '<a class="wordmark" href="https://accelerate-europe.org/"><span class="wm">Accelerate Europe</span><sup aria-hidden="true">&#9733;</sup></a>'

# Small pages lack the main stylesheet. Keep its logo geometry and use their own theme's ink.
WORDMARK_CSS = """
:root { --brand: #DE9358; --brand-stroke: rgb(222 147 88 / .2); --head: "Inter", "Segoe UI", Arial, sans-serif; --type-wordmark: 800 1.15rem/1.2 var(--head); }
.wordmark { font: var(--type-wordmark); letter-spacing: -.02em; white-space: nowrap; display: inline-flex; align-items: first baseline; min-height: 1.75rem; color: var(--brand); text-decoration-line: none; align-self: flex-start; }
.wordmark:focus-visible { outline: 2px solid var(--ink); outline-offset: .25rem; }
.wm { position: relative; z-index: 0; }
.wm::after { content: ""; position: absolute; bottom: -.05em; left: -.1em; right: .05em; height: .4em; background: var(--brand-stroke); z-index: -1; transform: skewX(-17deg); }
.wordmark sup { font-size: .65em; position: relative; top: -.3em; opacity: .8; margin-left: -.1em; color: inherit; }
"""


def fill_wordmarks(template: str) -> str:
    """Fill the recovery page's inline slots so nested missing URLs need no assets."""
    return template.replace("<!-- wordmark -->", WORDMARK_HTML).replace("/* wordmark */", WORDMARK_CSS)
