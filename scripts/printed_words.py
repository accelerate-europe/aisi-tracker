"""Whether a state's PDF holds every word its page shows on paper (scripts/state_pdfs.py stops the build where one is lost).

The page and the file come from one print, but only the file shows what the browser cut away while drawing it: for 1.7.0
the source lists of 11 states lost all lines after the first, and the page itself looked right.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

# The text the page shows, in its own order; run as the browser starts to print, in the print styles. Text nodes that
# meet inside a word stay one word.
SHOWN_JS = """(() => {
  const text = [], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node; node = walk.nextNode();) {
    const box = node.parentElement, before = node.previousSibling, range = document.createRange();
    if (!node.data.trim() || box.closest('.vh, svg, script, style, noscript') || getComputedStyle(box).visibility !== 'visible') continue;
    range.selectNodeContents(node);
    if (![...range.getClientRects()].some(rect => rect.width > 1 && rect.height > 1)) continue;
    text.push((before && (before.nodeType === Node.TEXT_NODE || before.nodeName === 'WBR') ? '' : ' ') + node.data);
  }
  return text.join('');
})()"""


def words(text: str) -> list[str]:
    """The text's words as letters and digits alone: one form per letter, without marks that only steer line breaks. A word
    written from right to left has one direction here, as a PDF reader gives it in the order it is drawn."""
    plain = "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")
    return [min(w, w[::-1]) if unicodedata.bidirectional(w[0]) in ("R", "AL") else w for w in re.findall(r"[^\W_]+", plain)]


def runs(pieces: list[str], missing: Counter) -> Iterator[list[str]]:
    """Runs of neighbouring pieces that together spell a missing word, each piece in one run and each word as often as it is missing."""
    longest, start = max(map(len, missing), default=0), 0
    while start < len(pieces):
        joined, end = pieces[start], start + 1
        while end < len(pieces) and len(joined) < longest:
            joined, end = joined + pieces[end], end + 1
            if missing[joined] > 0:
                missing[joined] -= 1
                yield pieces[start:end]
                start = end - 1
                break
        start += 1


def lost_words(shown: str, printed: str) -> Counter:
    """How often each word of the page is missing in the file. The file breaks a word at a line's end and draws neighbours
    without a space: such pieces are put together, and such joins taken apart, each of them once."""
    page, file = words(shown), words(printed)
    wanted, held = Counter(page), Counter(file)
    for pieces in runs(file, wanted - held):
        held["".join(pieces)] += 1
        held.subtract(pieces)
    for parts in runs(page, held - wanted):
        held["".join(parts)] -= 1
        held.update(parts)
    return wanted - held
