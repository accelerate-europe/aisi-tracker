"""Shared browser predicate for inline text controls in the walk and page gate."""

# Rhythm applies WCAG 2.5.8's inline exception to controls in text, not to
# particular tags or classes; keep both gates on the same definition.
INLINE_TEXT_HELPER = r"""
  // An editing host is one control; its descendants are not separate controls, but their text belongs to it.
  const interactive = e => e.getAttribute('contenteditable') === 'true' || ['button', 'input', 'select', 'textarea', 'summary'].includes(e.localName) ||
    (e.localName === 'a' && e.hasAttribute('href')) || e.tabIndex >= 0 || e.hasAttribute('aria-expanded') ||
    ['button', 'link', 'checkbox', 'radio', 'switch', 'tab', 'menuitem', 'option', 'slider', 'spinbutton', 'combobox'].includes(e.getAttribute('role'));
  const textTargetRects = e => {
    const nonempty = r => (r.width ?? r.right - r.left) > .5 && (r.height ?? r.bottom - r.top) > .5;
    const own = [...e.getClientRects()].filter(nonempty);
    if (own.length) return own;
    // Zero line-height controls still draw text: their glyphs must be reachable.
    const range = document.createRange(); range.selectNodeContents(e);
    return [...range.getClientRects()].filter(nonempty);
  };
  const inlineTextBlock = (e, style = getComputedStyle) => {
    if (!['inline', 'inline-block'].includes(style(e).display)) return null;
    let block = e.parentElement;
    while (block && ['inline', 'contents'].includes(style(block).display)) block = block.parentElement;
    if (!block) return null;
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (e.contains(node) || !node.textContent.trim()) continue;
      let running = true, inBlock = false;
      for (let a = node.parentElement; a; a = a.parentElement) {
        const s = style(a), r = a.getBoundingClientRect();
        if (a === block) inBlock = true;
        // A label's text belongs to its control.
        if (interactive(a) || (a.localName === 'label' && a.control) || a.matches('.cites, .cite-fallback, .vh, [aria-hidden="true"]') ||
            s.display === 'none' || ['hidden', 'collapse'].includes(s.visibility) || Number(s.opacity) === 0 ||
            ((r.width <= 2 || r.height <= 2) && (s.overflowX !== 'visible' || s.overflowY !== 'visible' || s.clip !== 'auto' || s.clipPath !== 'none')) ||
            // Clipped text may be wholly invisible whatever its box size: it never counts as running text.
            (!inBlock && (s.clip !== 'auto' || s.clipPath !== 'none')) ||
            (!inBlock && !['inline', 'inline-block', 'contents'].includes(s.display))) {
          running = false; break;
        }
      }
      if (running) return block;
    }
    return null;
  };
"""
