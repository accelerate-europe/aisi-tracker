"""Shared page-script dependencies for the small Node rendering harnesses."""


def currency_helpers(source):
    return source[source.index("  var PAGE_CURRENCY_SYMBOLS ="):source.index("  // Currencies with an ECB")]
