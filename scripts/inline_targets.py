"""Shared browser predicate for inline text controls in the walk and page gate."""

# Keep both gates on the owner's Rhythm definition, including citations even
# when the figure or term they annotate is the only other text on the line.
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
  const inlineWrapper = display => ['inline', 'inline-block', 'contents'].includes(display);
  const lineBlock = (e, style = getComputedStyle) => {
    let block = e.parentElement;
    while (block && inlineWrapper(style(block).display)) block = block.parentElement;
    return block;
  };
  const visibleLineText = (node, block, style = getComputedStyle, sameLine = true) => {
    if (!node.textContent.trim()) return false;
    let inBlock = false;
    for (let a = node.parentElement; a; a = a.parentElement) {
      const s = style(a), r = a.getBoundingClientRect();
      if (a === block) inBlock = true;
      if (a.matches('.vh, [aria-hidden="true"]') ||
          s.display === 'none' || ['hidden', 'collapse'].includes(s.visibility) || Number(s.opacity) === 0 ||
          ((r.width <= 2 || r.height <= 2) && (s.overflowX !== 'visible' || s.overflowY !== 'visible' || s.clip !== 'auto' || s.clipPath !== 'none')) ||
          (!inBlock && (s.clip !== 'auto' || s.clipPath !== 'none' || (sameLine && !inlineWrapper(s.display))))) return false;
    }
    return inBlock;
  };
  const inlineTextBlock = (e, style = getComputedStyle) => {
    const block = lineBlock(e, style);
    if (!block) return null;
    if (e.matches('.cn, .cite-group')) return block;
    if (!['inline', 'inline-block'].includes(style(e).display) || e.localName === 'summary') return null;
    const walker = document.createTreeWalker(block, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (!visibleLineText(node, block, style)) continue;
      if (!e.contains(node)) return block;
      // glueCitations can put a separate citation control inside an original-language name.
      for (let a = node.parentElement; a && a !== e; a = a.parentElement) {
        if (interactive(a)) return block;
      }
    }
    // Keep next's paragraph/list and inline-links exemptions: source entries
    // may put their re-read text in a descendant block after the title link.
    if ((e.localName === 'a' || e.getAttribute('role') === 'link') && style(e).display === 'inline') {
      const prose = e.closest('p, li') || e.closest('.inline-links')?.parentElement;
      if (prose) {
        const texts = document.createTreeWalker(prose, NodeFilter.SHOW_TEXT);
        while (texts.nextNode()) {
          if (!e.contains(texts.currentNode) && visibleLineText(texts.currentNode, prose, style, false)) return prose;
        }
      }
    }
    return null;
  };
"""
