"""Shared page-script dependencies for the small Node rendering harnesses."""


def and_join(source):
    """The page's andJoin, one line, for harnesses whose slices call it (citationName, the figures note)."""
    return next(line for line in source.splitlines() if line.startswith("  function andJoin(")) + "\n"


def currency_helpers(source):
    return source[source.index("  var PAGE_CURRENCY_SYMBOLS ="):source.index("  // Currencies with an ECB")]
