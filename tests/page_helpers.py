"""Shared page-script dependencies for the small Node rendering harnesses."""


def and_join(source):
    """The page's andJoin, one line, for harnesses whose slices call it (citationName, the figures note)."""
    return next(line for line in source.splitlines() if line.startswith("  function andJoin(")) + "\n"


def dates_line(source):
    """The page's nonbreakingDates, one line, which prose() calls."""
    return next(line for line in source.splitlines() if line.startswith("  function nonbreakingDates(")) + "\n"


def currency_helpers(source):
    """The page's currency helpers and prose(), with the nonbreakingDates line prose() calls."""
    return dates_line(source) + source[source.index("  var PAGE_CURRENCY_SYMBOLS ="):source.index("  // Currencies with an ECB")]
