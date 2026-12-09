"""Per-quote re-read states from the source monitor's check log (docs/design/claims-1.1.md, section 4).

`export` replays the monitor's private check rows into `data/rereads.json` (keyed by source id, then quote hash:
`state`, `last_found`, `since`, `last_attempt`); `monitor_sources.py --rereads` is its only writer. The file holds
observed states only. `quote_states` adds what depends on `dataset.as_of` (`not_attempted`, deadlines), so the build
is deterministic for a given file; `join` publishes `sources[].excerpts[].reread` and `claims[].reread`/`expired`;
`alerts` lists the maintenance alerts.

States, per quote. A failure state starts at the first attempt that shows it (`since`) and holds until an attempt
finds the quote again; a later access failure never resets it. A confirmed loss replaces an access failure and keeps
its own start. `last_found` moves only when the quote is found. A Wayback copy is not a re-read.
"""

from __future__ import annotations

import calendar
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

if __package__:
    from .claim_checks import CLAIM_LEAVES, years_before
    from .references import located_spans, source_spans
else:
    from claim_checks import CLAIM_LEAVES, years_before  # type: ignore[import-not-found, no-redef]
    from references import located_spans, source_spans  # type: ignore[import-not-found, no-redef]

ROOT = Path(__file__).resolve().parent.parent
REREADS = ROOT / "data/rereads.json"
LIVE_ROUTES = {"direct", "headless", "jina", "headless+jina"}
LOSSES = ("quote_gone", "source_gone")
# Worse states rank higher; a leaf takes the best of its excerpts, a claim the worst of its required leaves.
RANK = {"confirmed": 0, "not_attempted": 1, "blocked_or_failed": 2, "quote_gone": 3, "source_gone": 3}
NOT_ATTEMPTED_DAYS = 14
TRIAGE_DAYS = 7
STALE_FILE_DAYS = 8
DEADLINE_MONTHS = {"quote_gone": 1, "source_gone": 1, "blocked_or_failed": 6}
BLOCKED_ALERT_MONTHS = 5
DEVELOPMENT_YEARS = 3
REGENERATE = "the monitor's --rereads export, docs/source-snapshots.md#change-monitor"
# A link check's class: reached, or as a source's direct route (gone, blocked, failed). A site that answers but refuses
# automated readers (blocked) says nothing about whether a reader reaches the link.
LINK_FAILURES = {"gone", "failed"}
LINK_FAILED_CHECKS = 2  # days with a failed check, in a row, before a link is unreachable: no "temporarily down" state


def quote_id(text: str) -> str:
    """The monitor's quote identity, which is also the excerpt identity (references.excerpt_identity)."""
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def evidence(row: dict, qid: str, own_archive: bool = False) -> str | None:
    """What one check row says about one quote: a state, or None when it says nothing about it.

    own_archive: the source's own URL is an archive capture, so re-reading that capture is a re-read; otherwise an
    archive observation (a Wayback route, or a request that ended at an archive) never confirms.
    """
    klass = row["class"]
    if klass == "skipped":
        return None
    if klass == "gone":
        return "source_gone"
    quote = next((q for q in row.get("quotes", []) if q["id"] == qid), None)
    if quote and not quote["in_cited_copy"] and not quote["in_checked_copy"]:
        # Carried by neither copy: the monitor cannot compare this quote, whatever the row's class.
        return None
    if quote and quote.get("comparable") is False:
        # A fallback render lacked the quote's region: the live page was not compared for it, an access failure.
        return "blocked_or_failed"
    lost = bool(quote and quote["in_cited_copy"] and not quote["in_checked_copy"])
    # Only a live re-read confirms or loses a quote; an archive observation is at most an access failure.
    live = row["route"] in LIVE_ROUTES and (row.get("observation") == "live" or own_archive)
    if live and qid in row.get("confirmed_quote_ids", ()):
        return "quote_gone"
    if live and klass == "substantive" and lost and "confirmed_quote_ids" not in row:
        return "quote_gone"
    if live and klass not in {"blocked", "archived"} and quote and quote["in_checked_copy"]:
        return "confirmed"
    if klass in {"blocked", "archived", "failed"} or lost or not live:
        # An access failure, a fallback loss only one route saw, or a copy that is not a live re-read.
        return "blocked_or_failed"
    return None


def step(entry: dict, found: str, day: str) -> dict:
    entry = {**entry, "last_attempt": day}
    if found == "confirmed":
        return {**entry, "state": "confirmed", "last_found": day, "since": None}
    if entry["state"] in LOSSES or (found == "blocked_or_failed" and entry["state"] == "blocked_or_failed"):
        return entry
    return {**entry, "state": found, "since": day}


def export(data: dict, rows: list[dict], *, is_archive) -> dict:
    """Replay every check row, oldest first, for each bound quote of each source in the dataset.

    The source's own copy (`snapshot.retrieved`) counts as a finding of each bound quote: the copies step checks
    that the cited copy carries it. is_archive(url) says whether a URL is an archive capture (the monitor passes
    snapshot_sources.archive_snapshot).
    """
    by_source: dict[str, list[dict]] = {}
    for row in rows:
        by_source.setdefault(row["source_id"], []).append(row)
    result: dict[str, dict] = {}
    for source in data["sources"]:
        retrieved = (source.get("snapshot") or {}).get("retrieved")
        events = [(retrieved, None)] if retrieved else []
        events += [(row["checked"], row) for row in by_source.get(source["id"], []) if row.get("checked")]
        events.sort(key=lambda event: (event[0], event[1] is not None))
        quotes, own_archive = {}, is_archive(source["url"])
        for _, _, span, _ in source_spans(source, data["sources"], bound_only=True):
            qid = quote_id(span)
            entry = {"state": "confirmed", "last_found": None, "since": None, "last_attempt": None}
            for stamp, row in events:
                found = "confirmed" if row is None else evidence(row, qid, own_archive)
                if found:
                    entry = step(entry, found, stamp[:10])
            if entry["last_attempt"]:
                quotes[qid] = entry
        if quotes:
            result[source["id"]] = dict(sorted(quotes.items()))
    stamps = [row["checked"] for row in rows if row.get("checked")]
    return {"checked_to": max(stamps)[:10] if stamps else None,
            "runs": sorted({row["run_id"] for row in rows}), "sources": result}


def export_links(links: list[dict], rows: list[dict]) -> dict:
    """URL -> {kind, of, state, since, last_reached, last_attempt} for each listed outside link with a check.

    Replays the link check rows oldest first. A link is `unconfirmed` until a check first reaches it, then
    `reachable`; it is `unreachable` from its second failed check in a row on a later day (`since` is that day) until
    a check reaches it again, so a re-check on the day of a failure never makes it unreachable."""
    by_url: dict[str, list[dict]] = {}
    for row in sorted(rows, key=lambda r: r["checked"]):
        by_url.setdefault(row["url"], []).append(row)
    result = {}
    for link in links:
        entry = {"kind": link["kind"], "of": link["of"], "state": "unconfirmed", "since": None, "last_reached": None,
                 "last_attempt": None}
        failed_days: list[str] = []
        for row in by_url.get(link["url"], []):
            day = row["checked"][:10]
            entry["last_attempt"] = day
            if row["class"] == "reached":
                entry.update(state="reachable", since=None, last_reached=day)
                failed_days = []
            elif row["class"] in LINK_FAILURES and day not in failed_days:
                failed_days.append(day)
                if len(failed_days) == LINK_FAILED_CHECKS:
                    entry.update(state="unreachable", since=day)
        if entry["last_attempt"]:
            result[link["url"]] = entry
    return result


def changes(old: dict, new: dict) -> list[str]:
    """Three lines on what an export changes against the previous one: losses, access, hashes.

    A quote is a (source id, quote hash) pair. Losses and access count quotes in both files that changed state;
    a source is offline while any of its quotes is source_gone, back online when none is and one is found again.
    Readable again: an access failure now found.
    """
    def flat(file: dict) -> dict[tuple[str, str], str]:
        return {(sid, qid): e["state"] for sid, quotes in file.get("sources", {}).items() for qid, e in quotes.items()}

    def offline(states: dict) -> set[str]:
        return {sid for (sid, _), state in states.items() if state == "source_gone"}

    def online(states: dict) -> set[str]:
        return {sid for (sid, _), state in states.items() if state == "confirmed"}

    before, after = flat(old), flat(new)
    both = before.keys() & after.keys()
    gone = sum(after[k] == "quote_gone" != before[k] for k in both)
    down = sum(after[k] == "blocked_or_failed" != before[k] for k in both)
    up = sum(before[k] == "blocked_or_failed" and after[k] == "confirmed" for k in both)
    blocked = sum(state == "blocked_or_failed" for state in after.values())
    listed_now = set(new.get("sources", {}))
    down_links = {url for url, link in new.get("links", {}).items() if link["state"] == "unreachable"}
    was_down = {url for url, link in old.get("links", {}).items() if link["state"] == "unreachable"}

    def count(number: int, word: str, words: str = "") -> str:
        return f"{number} {word if number == 1 else words or word + 's'}"

    return [
        f"Re-read export: checked to {new.get('checked_to')}, {count(len(after), 'quote')} in {count(len(listed_now), 'source')}",
        f"Since data/rereads.json (checked to {old.get('checked_to')}): {count(gone, 'quote')} newly not found, "
        f"{count(len(offline(after) - offline(before)), 'source')} newly offline, "
        f"{len((offline(before) - offline(after)) & online(after))} back online"
        + (f"; outside links unreachable {len(down_links)} ({len(down_links - was_down)} new)" if "links" in new else ""),
        f"{count(down, 'quote')} newly not re-readable ({blocked} in all), {up} readable again; "
        f"{count(len(after.keys() - before.keys()), 'hash', 'hashes')} added, {len(before.keys() - after.keys())} dropped",
    ]


def load(path: Path = REREADS) -> dict:
    if not path.is_file():
        return {"checked_to": None, "runs": [], "sources": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def effective(entry: dict, as_of: str) -> dict:
    """The quote's state as of `as_of`: a confirmed quote without an attempt for 14 days is not_attempted."""
    state = entry["state"]
    if state == "confirmed" and (not entry["last_attempt"] or
                                 date.fromisoformat(entry["last_attempt"]) <= date.fromisoformat(as_of) - timedelta(days=NOT_ATTEMPTED_DAYS)):
        state = "not_attempted"
    return {"state": state, "last_found": entry["last_found"], "since": entry["since"]}


def quote_states(data: dict, rereads: dict) -> dict[tuple[str, str], dict]:
    """(source id, quote id) -> full entry, for every span of every excerpt (its text and each anchor); a span
    without a row takes `snapshot.retrieved`."""
    known = rereads.get("sources", {})
    states = {}
    for source in data["sources"]:
        retrieved = (source.get("snapshot") or {}).get("retrieved")
        day = retrieved[:10] if retrieved else None
        for _, _, span, _ in source_spans(source, data["sources"]):
            qid = quote_id(span)
            entry = known.get(source["id"], {}).get(qid)
            if entry is None and day is None:
                continue
            states[source["id"], qid] = entry or {"state": "confirmed", "last_found": day, "since": None, "last_attempt": day}
    return states


def deadline(reread: dict) -> date | None:
    months = DEADLINE_MONTHS.get(reread["state"])
    return add_months(date.fromisoformat(reread["since"]), months) if months else None


def ordinal(day: str | None) -> int:
    return date.fromisoformat(day).toordinal() if day else 0


def best(rereads: list[dict]) -> dict:
    """Lowest rank; among equals the latest `since` (the later deadline), then the latest `last_found`, then the state."""
    return min(rereads, key=lambda r: (RANK[r["state"]], -ordinal(r["since"]), -ordinal(r["last_found"]), r["state"]))


def worst(rereads: list[dict]) -> dict:
    """Highest rank; among equals the earliest `since` (the earlier deadline), then the earliest `last_found`, then the state."""
    return max(rereads, key=lambda r: (RANK[r["state"]], -ordinal(r["since"]), -ordinal(r["last_found"]), r["state"]))


def latest_day(day: str) -> date:
    """The last day a partial date (YYYY or YYYY-MM) can mean, so a partial date never expires early."""
    if len(day) == 4:
        return date(int(day), 12, 31)
    if len(day) == 7:
        year, month = int(day[:4]), int(day[5:])
        return date(year, month, calendar.monthrange(year, month)[1])
    return date.fromisoformat(day)


def claim_expiry(claim: dict, reread: dict | None, as_of: str) -> date | None:
    """The first day the claim is out of the summary, when that day is on or before `as_of`; else None.

    It is the day after its deadline: a loss more than a month old, an access failure more than six months old, or a
    development dated more than three years before `as_of`.
    """
    firsts = []
    if reread and (end := deadline(reread)):
        firsts.append(end + timedelta(days=1))
    if claim.get("kind") == "development" and claim.get("date"):
        # The first day whose three-year window (claim_checks.years_before, the level 2 bar's own rule) excludes it.
        dated = latest_day(claim["date"]).isoformat()
        first = add_months(date.fromisoformat(dated), 12 * DEVELOPMENT_YEARS) - timedelta(days=2)
        while years_before(first.isoformat(), DEVELOPMENT_YEARS) <= dated:
            first += timedelta(days=1)
        firsts.append(first)
    passed = [first for first in firsts if first <= date.fromisoformat(as_of)]
    return min(passed) if passed else None


def claim_owners(published: dict):
    for collection in ("jurisdictions", "institutes"):
        for index, record in enumerate(published.get(collection, [])):
            for number, claim in enumerate(record.get("claims", [])):
                yield f"/{collection}/{index}/claims/{number}", claim


def previous_release(published: dict) -> str | None:
    """The date of the latest changelog entry other than the current version's."""
    dates = [c["date"] for c in published.get("changelog", []) if c["version"] != published["dataset"]["version"]]
    return max(dates) if dates else None


def listed(ids: list[str], shown: int = 8) -> str:
    return ", ".join(ids[:shown]) + (f" and {len(ids) - shown} more" if len(ids) > shown else "")


def alerts(data: dict, rereads: dict, as_of: str) -> list[str]:
    """Maintenance alerts as of `as_of`: overdue triage, long access failures, quotes not attempted, a stale file
    and, when `data` is published (claims carry `reread`), claims that expired since the last release."""
    day = date.fromisoformat(as_of)
    lines = []
    if not rereads.get("checked_to"):
        # The command is named by the docs, not here: modules the build uses never name a browser-only script.
        lines.append(f"data/rereads.json has no monitor results; regenerate it ({REGENERATE})")
    elif date.fromisoformat(rereads["checked_to"]) < day - timedelta(days=STALE_FILE_DAYS):
        lines.append(f"data/rereads.json reflects checks up to {rereads['checked_to']}, more than {STALE_FILE_DAYS} days before {as_of}; "
                     f"regenerate it ({REGENERATE})")
    overdue: dict[tuple[str, str, str], int] = {}
    unattempted: dict[str, int] = {}
    # Quotes from a copy other than the source's own URL: the monitor does not re-read them yet, so they are counted
    # once instead of raising the 14-day alert every week.
    # A quotation's anchors are counted as quotes here: each is a span the monitor re-reads.
    monitored = {(s["id"], quote_id(span)) for s in data["sources"]
                 for _, _, span, _ in source_spans(s, data["sources"], bound_only=True)}
    unmonitored = 0
    for (sid, qid), entry in sorted(quote_states(data, rereads).items()):
        if (sid, qid) not in monitored:
            unmonitored += 1
            continue
        state = entry["state"]
        since = date.fromisoformat(entry["since"]) if entry["since"] else None
        if (state in LOSSES and since < day - timedelta(days=TRIAGE_DAYS)) or (
                state == "blocked_or_failed" and add_months(since, BLOCKED_ALERT_MONTHS) < day):
            key = (sid, state, entry["since"])
            overdue[key] = overdue.get(key, 0) + 1
        if not entry["last_attempt"] or date.fromisoformat(entry["last_attempt"]) <= day - timedelta(days=NOT_ATTEMPTED_DAYS):
            unattempted[sid] = unattempted.get(sid, 0) + 1
    words = {"quote_gone": "quote not found in the source", "source_gone": "offline", "blocked_or_failed": "could not be re-read"}
    for (sid, state, since), count in sorted(overdue.items(), key=lambda item: (item[0][0], -RANK[item[0][1]], item[0][2])):
        start = date.fromisoformat(since)
        due = f"triage was due {start + timedelta(days=TRIAGE_DAYS)}" if state in LOSSES \
            else f"its claims leave summaries after {add_months(start, DEADLINE_MONTHS[state])}"
        lines.append(f"source {sid}: {words[state]} since {since} ({count} {'quote' if count == 1 else 'quotes'}); {due}")
    if unattempted:
        total = sum(unattempted.values())
        lines.append(f"{total} {'quote' if total == 1 else 'quotes'} in {len(unattempted)} {'source' if len(unattempted) == 1 else 'sources'} "
                     f"had no re-read attempt for {NOT_ATTEMPTED_DAYS} days: {listed(sorted(unattempted))}")
    if unmonitored:
        lines.append(f"{unmonitored} {'quote is' if unmonitored == 1 else 'quotes are'} on a page the monitor does not re-read yet")
    for url, link in sorted(rereads.get("links", {}).items()):
        if link["state"] == "unreachable":
            lines.append(f"outside link ({link['kind']} of {listed(link['of'], 3)}) unreachable since {link['since']}: {url}")
    last = previous_release(data)
    for pointer, claim in claim_owners(data):
        if "reread" not in claim and claim.get("kind") != "development":
            continue
        end = claim_expiry(claim, claim.get("reread"), as_of)
        if end and (last is None or end > date.fromisoformat(last)):
            lines.append(f"claim {claim['id']} ({pointer}) left the summary on {end}")
    return lines


def join(published: dict, rereads: dict, as_of: str | None = None) -> dict:
    """Publish per-quote and per-claim re-read states (excerpt supports are RFC 6901 pointers here).

    as_of: the date states and expiry are judged against; by default dataset.as_of (the build), today for the digest.
    """
    as_of = as_of or published["dataset"]["as_of"]
    states = quote_states(published, rereads)
    leaves: dict[str, list[dict]] = {}
    for source in published["sources"]:
        for excerpt in source.get("excerpts", []):
            if (source["id"], quote_id(excerpt["text"])) not in states:
                continue
            # Confirmed only when every span is found: the quotation and its anchors, the worst of them.
            spans = [states[sid, quote_id(span)] for sid, span in located_spans(source["id"], excerpt)
                     if (sid, quote_id(span)) in states]
            if not spans:
                continue
            excerpt["reread"] = dict(worst([effective(s, as_of) for s in spans]))
            for pointer in excerpt["supports"]:
                leaves.setdefault(pointer, []).append(excerpt["reread"])
    for pointer, claim in claim_owners(published):
        found = [best(leaves[f"{pointer}/{leaf}"]) for leaf in CLAIM_LEAVES.get(claim["kind"], ("text",)) if f"{pointer}/{leaf}" in leaves]
        reread = worst(found) if found else None
        if reread:
            claim["reread"] = dict(reread)
        claim["expired"] = claim_expiry(claim, reread, as_of) is not None
    return published
