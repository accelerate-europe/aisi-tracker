"""Build the source monitor's short digest and send it with the maintainers' notification command.

The command is configured on the host, never in the repository: AISI_DIGEST_COMMAND holds it (split like a
shell command line), and the digest's title and body are added as its last two arguments.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
from datetime import date

CLASSES = (
    "substantive", "gone", "trivial", "unchanged", "archived", "blocked", "failed", "skipped",
)
ROUTES = ("headless", "jina", "wayback")
BODY_LIMIT = 1500
# A notification command may name its endpoint in an error; the digest never repeats a URL.
URL = re.compile(r"[a-z][a-z0-9+.-]*://\S+", re.IGNORECASE)


def _safe(text: str) -> str:
    return URL.sub("<url>", text.strip())


def _source_lines(heading: str, rows: list[dict], shown: int) -> list[str]:
    if not rows:
        return []
    lines = [heading + ":"]
    lines.extend(
        f"{row['source_id']} ({row['reason']}, {row['route']})" for row in rows[:shown]
    )
    if len(rows) > shown:
        lines.append(f"and {len(rows) - shown} more")
    return lines


def build(summary: dict) -> tuple[str, str]:
    """Keep the digest within its budget, shortening triage IDs last and naming any omissions."""
    run_id = summary["run_id"]
    run_date = date.fromisoformat(run_id.split("T", 1)[0]).isoformat()
    title = f"AISI monitor {run_date}"
    error = summary["error"]
    if summary["interrupted"]:
        title = "INTERRUPTED: " + title
    elif error is not None:
        title = "FAILED: " + title

    revision = summary["dataset_revision"]
    commit = (revision["commit"] or "unknown")[:7]
    lines = [
        f"Run {run_id[:24]}",
        f"Dataset {revision['version']} ({commit}); {summary['seconds'] / 60:.1f} minutes",
    ]
    counts = ", ".join(
        f"{'not found (triage)' if name == 'gone' else name} {summary['counts'][name]}"
        for name in CLASSES if summary["counts"].get(name)
    )
    if counts:
        lines.append(counts)
    baselines = ", ".join(f"{label} {count}" for label, count in summary["baselines"])
    comparison = (baselines + "; " if baselines else "") + f"target under {summary['target']}"
    lines.append(f"Live-unchecked {summary['live_unchecked']} ({comparison})")
    routes = ", ".join(
        f"{route} {summary['by_route'][route]}"
        for route in ROUTES if summary["by_route"].get(route)
    )
    if routes:
        lines.append("Decided by fallback: " + routes)

    # Source ID order, with reason and route as tie-breaks, makes truncation stable.
    groups = [
        (name.capitalize(), sorted(summary[name], key=lambda r: (
            r["source_id"], r["reason"], r["route"],
        )))
        for name in ("substantive", "unconfirmed")
    ]
    shown = [min(8, len(rows)) for _, rows in groups]
    tail = []
    # Quotations no live route compared: neither a loss nor a pass; the monitor marks a run of them.
    gaps = summary.get("not_compared", [])
    if gaps:
        long = sorted(f"{g['source_id']} ({g['runs']} runs)" for g in gaps if g["marked"])
        tail.append(f"Live page not compared: {len(gaps)}" + (f"; marked: {', '.join(long[:5])}" if long else ""))
    links = summary.get("links", {})
    if links.get("total"):
        # Reachability of the page's outside links; an unreachable one is a re-read alert below.
        failed = links["checked"] - links.get("reached", 0) - links.get("refused", 0)
        tail.append(f"Outside links checked: {links['checked']} of {links['total']}; reached {links.get('reached', 0)}, "
                    f"refused {links.get('refused', 0)}, failed {failed}")
    # The end-of-run export (monitor_sources.export_summary): written with its three lines, or why not.
    tail.extend(summary.get("export", {}).get("lines", []))
    # Maintenance alerts from the re-read states (scripts/rereads.py): the count and the first three, shortened.
    alerts = summary.get("reread_alerts", [])
    if alerts:
        tail.append(f"Re-read alerts: {len(alerts)}")
        tail.extend(alert if len(alert) <= 120 else alert[:117] + "..." for alert in map(_safe, alerts[:3]))
    due = summary["next_checks_due"]
    if due:
        # Keep the caller's due-date order; the monitor breaks ties by jurisdiction ID.
        tail.append(f"next_check due: {len(due)} ({', '.join(due[:5])})")
    if not summary["complete"]:
        tail.append(f"Not complete: resume with --resume {run_id}")
    if error is not None:
        detail = _safe(" ".join(error.split()))
        if len(detail) > 240:
            detail = detail[:237] + "..."
        tail.append("Error: " + detail)
    report = _safe(summary["report"])
    if len(report) > BODY_LIMIT // 2:
        report = report[: BODY_LIMIT // 2 - 3] + "..."
    gone = sorted(summary["gone"], key=lambda r: (r["source_id"], r["reason"], r["route"]))
    ids = [_safe(row["source_id"]) for row in gone]

    def triage_lines(count: int) -> list[str]:
        if not gone:
            return []
        result = ["Sources not found (triage):", *ids[:count]]
        if count < len(ids):
            result.append(f"and {len(ids) - count} more in the report")
        return result

    # Reserve IDs and the report path before spending any space on the rest of the summary.
    count = len(ids)
    triage = triage_lines(count)
    while len("\n".join([*triage, report])) > BODY_LIMIT:
        count -= 1
        triage = triage_lines(count)
    budget = BODY_LIMIT - len("\n".join([*triage, report])) - 1

    while True:
        sections = [
            _source_lines(heading, rows, count)
            for (heading, rows), count in zip(groups, shown, strict=True)
        ]
        body = _safe("\n".join(lines + [line for section in sections for line in section] + tail))
        if len(body) <= budget:
            break
        if not any(shown):
            body = body[: budget - 4].rstrip() + "\n..." if budget >= 4 else ""
            break
        # Shorten the largest section first, retaining an explicit omitted count.
        largest = max(
            (i for i, count in enumerate(shown) if count),
            key=lambda i: len("\n".join(sections[i])),
        )
        shown[largest] -= 1

    prefix = [body] if body else []
    remaining = BODY_LIMIT - len("\n".join([*prefix, *triage, report]))
    for i, row in enumerate(gone[:count]):
        detail = " ".join(_safe(f"{row['reason']}, {row['route']}").split())
        if len(detail) > 80:
            detail = detail[:77] + "..."
        suffix = f" ({detail})"
        if len(suffix) <= remaining:
            triage[i + 1] += suffix
            remaining -= len(suffix)
    return title, "\n".join([*prefix, *triage, report])


COMMAND = "AISI_DIGEST_COMMAND"


def send(title: str, body: str) -> None:
    """Send once, raising on failure so the run can retry notification on resume."""
    try:
        command = shlex.split(os.environ.get(COMMAND, ""))
    except ValueError as exc:
        raise RuntimeError(f"{COMMAND} is not a valid command line: {exc}") from None
    if not command or not command[0]:
        raise RuntimeError(f"no notification command: set {COMMAND}")
    name = os.path.basename(command[0])
    try:
        result = subprocess.run(
            [*command, title, body], capture_output=True, text=True, timeout=60, check=False,
        )
    except FileNotFoundError:
        raise RuntimeError(f"{name} not found") from None
    except subprocess.TimeoutExpired as exc:
        stderr = exc.stderr or ""
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", errors="replace")
        detail = _safe(stderr)
        raise RuntimeError(
            f"{name} timed out after 60 seconds" + (f": {detail}" if detail else "")
        ) from None  # the timeout's own message repeats the command
    if result.returncode:
        detail = _safe(result.stderr)
        raise RuntimeError(f"{name} exited {result.returncode}" + (f": {detail}" if detail else ""))
