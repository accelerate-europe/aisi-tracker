# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.63.0"]
# ///
"""Print what a reader sees of the records a commit changed: card (or, for a state without one, its own page), table rows and News items.

  uv run --locked scripts/changed_cards.py --dist DIR [--base origin/next] [--head REF] [--out FILE]

The changed records are release_scope.compare's; an institute brings its state. Only IDs and names select the
records. Printed text comes from the rendered page (1440 px, light, folds open), except the labelled
"Not drawn on the page (API file)" blocks: notes and related body names and roles absent from a state's page
blocks come from that state's built API file. It does not read the method page. Exit 3 (NOT_RUN) without
Chromium. Takes the host's browser slot.
"""

import argparse
import json
import os
import re
import sys
import threading
import time
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

if __package__:
    from .agent_files import api_root, state_page
    from .browser_lock import browser_slot
    from .release_scope import compare, git, resolve_base
    from .sweep_page import NOT_RUN, OPEN_ALL, QuietHandler
else:
    from agent_files import api_root, state_page
    from browser_lock import browser_slot
    from release_scope import compare, git, resolve_base
    from sweep_page import NOT_RUN, OPEN_ALL, QuietHandler

ROOT = Path(__file__).resolve().parents[1]


def changed_records(old, new):
    scope, _ = compare(old, new, None, 0)
    institutes = {(i["id"], i["jurisdiction_id"]) for data in (old, new) for i in data.get("institutes", [])}
    changed = {row["id"] for row in scope["records"] if row["collection"] == "institutes"}
    states = {row["id"] for row in scope["records"] if row["collection"] == "jurisdictions"}
    states.update(home for identity, home in institutes if identity in changed)
    return {state: {
        "institutes": sorted(identity for identity, home in institutes if home == state),
        "names": sorted({j["name"] for data in (old, new) for j in data.get("jurisdictions", []) if j["id"] == state}),
    } for state in sorted(states)}


def not_drawn_lines(page_blocks: list[str], record: dict) -> list[str]:
    """API notes and body text absent from this state's rendered blocks, ignoring whitespace."""
    shown = [" ".join(block.split()) for block in page_blocks]

    def absent(text):
        normalised = " ".join(text.split())
        return normalised and not any(normalised in block for block in shown)

    lines = [f"Notes: {note.strip()}" for note in re.split(r"\n\s*\n", record.get("notes", "")) if absent(note)]
    for body in record.get("related_bodies", []):
        name = body.get("name_en") or body["name"]
        role = body.get("role", "")
        if absent(role):
            # Keep the role attached to its body even when the page already names it.
            lines.append(f"Related body ({name}): {role}")
        elif absent(name):
            lines.append(f"Related body: {name}")
    return lines


def api_supplements(dist: Path, records: dict, page_blocks: dict[str, list[str]]) -> list[str]:
    if not records:
        return []
    published = json.loads((dist / "data/aisi.json").read_text(encoding="utf-8"))
    root = dist / api_root(published) / "jurisdictions"
    present = {j["id"] for j in published["jurisdictions"]}
    blocks = []
    for identity in sorted(records):
        if identity not in present:
            continue  # Removed states have no API file in this build.
        record = json.loads((root / f"{identity}.json").read_text(encoding="utf-8"))["record"]
        lines = not_drawn_lines(page_blocks.get(identity, []), record)
        if lines:
            blocks.append(f"Not drawn on the page (API file) [{identity}]\n" + "\n".join(lines))
    return blocks


READ = """async records => {
  const openAll = OPEN_ALL;
  const visible = el => el.checkVisibility();
  const pause = () => new Promise(resolve => requestAnimationFrame(resolve));
  async function expand(root) {
    // Toggle events fill lazy quote bodies before their text is read.
    for (let n = 0; n < 6; n++) {
      const acted = openAll(root, 'button.fn-cell');
      await pause();
      if (!acted) break;
    }
  }
  for (const button of document.querySelectorAll('button')) {
    if (visible(button) && button.innerText.trim() === 'Show all') button.click();
  }
  for (const button of document.querySelectorAll('#developments-more')) {
    if (visible(button) && button.getAttribute('aria-expanded') === 'false') button.click();
  }
  await pause();
  const order = [...new Set([...document.querySelectorAll('.card[data-j], #world-rows tr[data-j]')]
    .map(el => el.dataset.j))];
  const blocks = [], byRecord = {}, seen = new Set();
  function add(section, id, text) {
    // Only a card counts as found: a table row alone is not the record.
    if (text.trim()) {
      blocks.push(section + ' [' + id + ']\\n' + text.trim());
      (byRecord[id] ||= []).push(text.trim());
      if (section === 'Card') seen.add(id);
    }
  }
  const markers = ['data-j', 'data-state', 'data-institute', 'data-pick', 'data-id'];
  const selector = markers.map(key => '[' + key + ']').join(',');
  for (const id of order.filter(id => records[id])) {
    const record = records[id], ids = new Set([id, ...record.institutes]);
    const card = [...document.querySelectorAll('.card[data-j]')].find(el => el.dataset.j === id);
    if (card) {
      location.hash = card.id;
      await pause();
      await expand(card);
      add('Card', id, card.innerText);
    }
    // Take the rows before opening them, so inserted detail lists are not read twice.
    const rows = [...document.querySelectorAll('tr, li')].filter(row => {
      if (!visible(row) || row.closest('.card, #development-list')) return false;
      return [row, ...row.querySelectorAll(selector)].some(el =>
        markers.some(key => ids.has(el.getAttribute(key))));
    });
    for (const row of rows) {
      await expand(row);
      const section = row.closest('section')?.querySelector('h2')?.innerText;
      if (!section) continue;
      const group = row.closest('.group-block, .fund-list, .fn-phone-block')?.querySelector('h3')?.innerText;
      const columns = row.closest('table')?.querySelector('thead')?.innerText;
      add(section, id, [group, columns, row.innerText].filter(Boolean).join('\\n'));
    }
    for (const item of document.querySelectorAll('#development-list > li')) {
      const label = item.querySelector('.development-name')?.innerText || '';
      const named = record.names.some(name => new RegExp('(^|, | and )' +
        name.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&') + '(?=, | and |$)').test(label));
      // An entry that names this state but belongs to another numbers its sources as that state's card does.
      if (visible(item) && (item.dataset.j === id || named))
        add(document.querySelector('#developments').innerText, id, item.innerText + (item.dataset.j === id ? '' :
          '\\n(Numbers refer to the ' + item.dataset.j + " card's sources.)"));
    }
  }
  return {text: blocks.join('\\n\\n') + (blocks.length ? '\\n' : ''),
    by_record: byRecord,
    missing: Object.keys(records).filter(id => !seen.has(id))};
}""".replace("OPEN_ALL", OPEN_ALL)

READ_PAGE = """async () => {
  const main = document.querySelector('main');
  // Toggle events fill lazy quote bodies before their text is read; a fold may hold another.
  for (let n = 0; n < 6 && main.querySelector('details:not([open])'); n++) {
    main.querySelectorAll('details:not([open])').forEach(fold => { fold.open = true; });
    await new Promise(resolve => requestAnimationFrame(resolve));
  }
  return main.innerText.trim();
}"""


def read_state_pages(page, site: str, dist: Path, result: dict) -> None:
    """Add the own page of each state without a card to the reading; a state without a page either stays missing."""
    for identity in list(result["missing"]):
        path = state_page(identity)
        if not (dist / path).is_file():
            continue
        page.goto(site + path, wait_until="networkidle")
        text = page.evaluate(READ_PAGE)
        result["text"] += ("\n" if result["text"] else "") + f"State page [{identity}]\n{text}\n"
        result["by_record"].setdefault(identity, []).append(text)
        result["missing"].remove(identity)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dist", type=Path, required=True, help="built site with index.html at its root")
    parser.add_argument("--base", default="origin/next")
    parser.add_argument("--head", help="commit to read; defaults to working-tree data")
    parser.add_argument("--out", type=Path, help="also save stdout to this file")
    args = parser.parse_args()
    if not (args.dist / "index.html").is_file():
        parser.error(f"no index.html in {args.dist}")
    try:
        base = resolve_base(ROOT, args.base, release=False)
        old = json.loads(git(ROOT, "show", f"{base}:data/aisi.json"))
        new = json.loads(git(ROOT, "show", f"{args.head}:data/aisi.json") if args.head
                         else (ROOT / "data/aisi.json").read_text())
        records = changed_records(old, new)
    except ValueError as exc:
        parser.error(str(exc))
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        chrome = playwright.chromium.executable_path
        if not (os.path.isfile(chrome) and os.access(chrome, os.X_OK)):
            print("NOT RUN: Chromium missing; uv run --locked scripts/check_page.py --install-chrome", file=sys.stderr)
            return NOT_RUN
        handler = partial(QuietHandler, directory=str(args.dist.resolve()))
        with browser_slot("changed_cards.py"), ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                # Disabling the session bus keeps Chromium inside the job's memory cap.
                browser = playwright.chromium.launch(executable_path=chrome, headless=True,
                    env={**os.environ, "DBUS_SESSION_BUS_ADDRESS": "disabled:"})
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 900}, color_scheme="light", locale="en-GB")
                    site = f"http://127.0.0.1:{server.server_address[1]}/"
                    page.goto(site, wait_until="networkidle")
                    page.add_style_tag(content="*, *::before, *::after { content-visibility: visible !important; }")
                    result = page.evaluate(READ, records)
                    read_state_pages(page, site, args.dist, result)
                finally:
                    browser.close()
            finally:
                server.shutdown()
    try:
        supplements = api_supplements(args.dist, records, result["by_record"])
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    text = result["text"]
    if supplements:
        text += ("\n" if text else "") + "\n\n".join(supplements) + "\n"
    print(text, end="")
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    if result["missing"]:
        print("No card or state page found: " + ", ".join(result["missing"]), file=sys.stderr)
    return 0


if __name__ == "__main__":
    started = time.monotonic()
    try:
        sys.exit(main())
    finally:
        print(f"Elapsed: {time.monotonic() - started:.2f}s", file=sys.stderr)
