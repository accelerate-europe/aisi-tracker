"""Claims: one sentence, one bound quote and a code where a code fits; the structural checks and
the generated institutes[].functions rows.

Design in docs/design/claims-1.1.md (sections 1, 2, 3 and 5; build steps A1 and A2). A claim sits
in jurisdictions[].claims or institutes[].claims. A function claim on an institute is about the
institute; on a jurisdiction it is about the related body its body_id names. A fact claim has no
code and sits on an institute or on a jurisdiction with a status. A development claim is a state's
lead development, at most one, on a jurisdiction with none identified: its act and date are bound
too, the act to a primary source of the state, dated within three years before check.last_checked.
When closest_body.body_id names the closest body and the body has role claims, exactly one is marked
lead and quotes its excerpt's gloss (or the excerpt). In a migrated record (no authored summary), which
must set body_id for its closest body (published.generate_texts), the gap also needs an excerpt; an
unmigrated record's gap stays explained by its authored note, as no quote can show an absence (hub
default, 15 November, awaiting the owner); designation_step is optional.
Function codes, their tests and groups live only in dataset.vocabularies.function; a retired code
stays there with deprecated and replaced_by. A jurisdiction's function_coverage names who holds each
function outside the Ecosystem group, by bodies other than the state's own institute: one cell per code,
each body's name and each note quoted, or the body linked to the state's function claim that already
quotes the task with the same quotation (claim_id), so the quotation has one home. check.functions (institutes only) lists the codes an
institute was coded against: a listed code with no claim is not_found, an unlisted current code
not_coded. The code list and the functions rows are provisional (dataset.provisional).
"""

import itertools
import json
import re
from datetime import date
from pathlib import Path

if __package__:
    from .row_checks import SENTENCE_BREAK
else:
    from row_checks import SENTENCE_BREAK  # type: ignore[import-not-found, no-redef]

SCHEMA = Path(__file__).resolve().parent.parent / "schema" / "aisi.schema.json"
# Generated functions values; the first two are claim bases.
BASES = ("mandate", "activity")
FUNCTION_VALUES = (*BASES, "both", "not_found", "not_coded")
SENTENCE_END = (".", "!", "?")
CLOSERS = "\"'’”)]"  # a sentence may end inside a closing quotation mark or bracket
# The leaves of a claim that need exactly one bound excerpt, by kind.
CLAIM_LEAVES = {"function": ("text",), "fact": ("text",), "development": ("text", "act", "date")}
UNCOVERED_GROUP = "Ecosystem"  # function_coverage leaves this group out: its functions are not an institute's own tasks
DEVELOPMENT_YEARS = 3  # the level 2 bar: an act dated within three years before check.last_checked
QUOTED = re.compile(r'"([^"]*)"|“([^”]*)”')
# The check reads the opening word only. It accepts closed-class words that can stand before or as a subject, names the
# record or the source's publisher holds, and acts cited by name or number. An unknown word fails, so a verb never needs
# listing; what follows an introduction ("In 2026, published ...") stays the reviewer's to read.
SUBJECT_OPENERS = frozenset(
    "It Its The A An This That These Those One Two Three Both Each Every All Some Several Many Most Another Other No"
    " After Alongside Among As At Because Before Besides Between By During For From If In On Over Since Through To"
    " Together Under Until Upon When Where While With Within Without".split()
)
NAMED_ACT = re.compile(r"(?:Act|Amendment|Bill|Decree|Directive|Law|Motion|Order|Regulation|Resolution) (?:[Nn]os?\.? )?(?:\d|[IVXLC]+\b)"
                       r"|(?:Executive|Legal|Legislative|Royal) [A-Z]|Scale AI ")
OPENING_WORD = re.compile(r"[\w-]+")
# The AI Act's text, original or consolidated, by its CELEX number in the source's address.
AI_ACT_TEXT = re.compile(r"CELEX(?::|%3A)[03]2024R1689\b", re.IGNORECASE)
AI_ACT_CLAUSE = re.compile(r"\b(?:Annex [IVX]+|Article \d+)\b")
# A search note names what was read; these words start a statement about it, which would stand without a citation.
SEARCH_NOTE_FACT = re.compile(r"\b(?:which|whose|who|but|without|is|are|was|were|has|had|have|would)\b")


def current_codes(vocabularies: dict) -> list[str]:
    """Function codes in vocabulary order, retired codes left out."""
    return [
        code
        for code, entry in vocabularies.get("function", {}).items()
        if not entry.get("deprecated")
    ]


def coverage_codes(vocabularies: dict) -> list[str]:
    """The codes a function_coverage holds one cell for, in vocabulary order."""
    vocabulary = vocabularies.get("function", {})
    return [code for code in current_codes(vocabularies) if vocabulary[code].get("group") != UNCOVERED_GROUP]


# Subjects a coverage note may open on besides the bodies' own names: AI Act roles named as a class ("Market surveillance
# authorities receive ...").
NOTE_SUBJECTS = ("Market surveillance authorities",)


def body_names(body: dict, keys: tuple[str, ...] = ("name", "name_en")) -> set[str]:
    """A body's names without capitals and with one kind of apostrophe, which two sources write differently. Two entries that share one are one body."""
    return {body[key].replace("\u2019", "'").casefold() for key in keys if body.get(key)}


# "EU institutions" or "the EU's own institutions": whom a body serves, not the member states.
EU_INSTITUTIONS = re.compile(r"\bEU(?:['\u2019]s own)? institutions\b")


def check_coverage(record: dict, vocabularies: dict, institutes: dict[str, dict]) -> list[str]:
    """One cell per code, no body twice in a cell across its bodies, sector_bodies and pending_law, never the state's own institute, the related body's own names where a
    cell points to one, and a linked claim that matches the body."""
    coverage = record.get("function_coverage")
    if coverage is None:
        return []
    where = f"{record['id']} function_coverage"
    errors = []
    # The institute's functions are its own claims; a cell names the other bodies (owner, 16 Dec 2026).
    institute = institutes.get(record.get("institute_id") or "", {})
    own = body_names(institute, ("name", "name_en", "short_name"))
    claims = {c["id"]: c for c in record.get("claims", []) if "id" in c}
    members = {entry["id"]: entry for entry in institute.get("national_partners", {}).get("entries", []) if entry.get("relation") == "member"}
    codes, expected = [cell["code"] for cell in coverage["cells"]], coverage_codes(vocabularies)
    if codes != expected:
        errors.append(f"{where}: cells are one per current function code outside {UNCOVERED_GROUP}, in vocabulary order: {expected}, not {codes}")
    searched = max((p["date"] for p in record.get("check", {}).get("passes", []) if "functions" in p["fields"]), default=None)
    if coverage["date"] != searched:
        errors.append(f"{where}: date {coverage['date']} differs from the latest check.passes entry for functions ({searched}); a state gives one date for one search")
    related = {b["id"]: b for b in record.get("related_bodies", []) if "id" in b}
    # A note opens with its subject, not a verb ("It is to ...", not "Is to ..."), as a claim's text does (owner, 16 Dec 2026).
    subjects = [*NOTE_SUBJECTS, *(body.get(key, "") for cell in coverage["cells"] for body in cell["bodies"] for key in ("name", "name_en", "short")),
                *(body.get(key, "") for body in related.values() for key in ("name", "name_en", "short"))]
    for cell in coverage["cells"]:
        at = f"{where} {cell['code']}"
        sector, pending = cell.get("sector_bodies", []), cell.get("pending_law")
        # A body stands once in a cell: what a law not yet passed would add to it is no second entry.
        named = [*cell["bodies"], *sector, *(pending["named_bodies"] if pending else [])]
        if any(body_names(one) & body_names(other) or "body_id" in one and one["body_id"] == other.get("body_id") for one, other in itertools.combinations(named, 2)):
            errors.append(f"{at}: a body is named twice")
        for body in named:
            if record["id"] == "EU" and EU_INSTITUTIONS.search(body.get("note", "")) and body.get("reach") != "eu_institutions":
                errors.append(f"{at}: the note on {body['name']!r} limits it to EU institutions, so the entry needs the reach eu_institutions: the member states' pages show the name without the note")
            if "reach" in body and (body["reach"] not in vocabularies.get("body_reach", {}) or "note" not in body):
                errors.append(f"{at}: {body['name']!r} has the reach {body['reach']!r}, which needs a code of dataset.vocabularies.body_reach and a note that says it")
            if own & body_names(body, ("name", "name_en", "short")):
                errors.append(f"{at}: {body['name']!r} is the state's own institute, whose functions are its own claims")
            if "claim_id" in body:
                claim = claims.get(body["claim_id"], {})
                if (claim.get("kind"), claim.get("code"), claim.get("body_id"), claim.get("basis")) != ("function", cell["code"], body.get("body_id"), body["basis"]):
                    errors.append(f"{at}: {body['name']!r} claim_id names no function claim of this jurisdiction with the cell's code and the body's body_id and basis")
                elif not set(claim["source_ids"]) <= set(cell["source_ids"]):
                    errors.append(f"{at}: the cell lists the sources of {body['name']!r}'s claim")
            if "body_id" not in body:
                continue
            if body["body_id"] not in related:
                errors.append(f"{at}: body_id {body['body_id']!r} is not a related body of this jurisdiction")
            elif any(body.get(key) != related[body["body_id"]].get(key) for key in ("name", "name_en")):
                errors.append(f"{at}: {body['name']!r} differs from the name or name_en of related body {body['body_id']!r}")
        stated = SEARCH_NOTE_FACT.search(cell.get("searched", ""))
        if stated:
            errors.append(f"{at}: searched names what was read and searched for; {stated.group(0)!r} starts a statement, which needs a quote and belongs in the note")
        note = cell.get("note", "").strip()
        if note and (not note.rstrip(CLOSERS).endswith(SENTENCE_END) or SENTENCE_BREAK.search(note)):
            errors.append(f"{at}: note is one sentence, ending with its full stop")
        if note and not opens_with_subject(note, subjects):
            errors.append(f"{at}: note opens with {note.split()[:1]}, not with its subject")
        for body in [*cell["bodies"], *sector, *([{"name": "pending_law", **pending}] if pending else [])]:
            told = body.get("note", "").strip()
            if told and (not told.rstrip(CLOSERS).endswith(SENTENCE_END) or SENTENCE_BREAK.search(told)):
                errors.append(f"{at}: {body['name']!r} note is one sentence, ending with its full stop")
            if told and not opens_with_subject(told, subjects):
                errors.append(f"{at}: {body['name']!r} note opens with {told.split()[:1]}, not with its subject")
        errors += [f"{at}: {body['name']!r} member_id does not name it as a member of the institute's network" for body in cell["bodies"]
                   if "member_id" in body and not body_names(body) & body_names(members.get(body["member_id"], {}))]
        if not cell["source_ids"] and (cell["bodies"] or sector or pending or note):
            errors.append(f"{at}: a cell that names a body or has a note cites its sources")
    return errors


def check_coverage_links(record: dict, path: str, binding: dict[str, list[tuple[dict, dict]]]) -> list[str]:
    """A coverage body keeps no quotation of its own that a function claim of the state already holds for the same body and
    function: it links the claim (claim_id), and a linked body's name is bound by the claim's text alone."""
    errors = []
    claim_at = {c["id"]: k for k, c in enumerate(record.get("claims", [])) if "id" in c}
    for k, cell in enumerate(record.get("function_coverage", {}).get("cells", [])):
        for b, body in enumerate(cell["bodies"]):
            at = f"{record['id']} function_coverage {cell['code']}: {body['name']!r}"
            own = {(source["id"], excerpt["text"]) for source, excerpt in binding.get(f"{path}/function_coverage/cells/{k}/bodies/{b}/name", [])}
            if "claim_id" in body:
                if own:
                    errors.append(f"{at} is linked to a claim, whose text alone binds its name")
                continue
            for claim in record.get("claims", []):
                if (claim.get("kind"), claim.get("code"), claim.get("body_id")) != ("function", cell["code"], body.get("body_id")) or "id" not in claim:
                    continue
                quoted = {(source["id"], excerpt["text"]) for source, excerpt in binding.get(f"{path}/claims/{claim_at[claim['id']]}/text", [])}
                if own & quoted:
                    errors.append(f"{at} repeats the quotation of claim {claim['id']}; link it with claim_id")
    return errors


# Held work that shows a function without being a claim: a credited output whose reviewed `functions` list the
# function, an unreviewed credited output of these types, or a signed agreement with a counterparty other than a
# developer. A function's since is withheld while such work predates its earliest entry and has no entry itself, so the page
# never dates a function by newer work alone; an entry is dated by its source, which may follow the act it reports. An unreviewed report is left out: its type does not say which function it shows
# (research, monitoring, foresight or advice), so only a judgement or a quoted entry can. The gap report reads
# outputs the same way (function_gaps.py).
OUTPUT_FUNCTIONS = {
    "joint_testing": ("model_testing", "international_cooperation"),
    "evaluation": ("model_testing",),
    "tool": ("evaluation_methods",),
    "dataset": ("evaluation_methods",),
    "guidance": ("standards_guidance",),
}
AGREEMENT_FUNCTION = "international_cooperation"


def earlier(day: str, other: str) -> bool:
    """Whether a partial date is before another at the precision both share: "2025-06" is not before "2025-06-15"."""
    n = min(len(day), len(other))
    return day[:n] < other[:n]


def entered_agreements(institute: dict, sources_of) -> set[str]:
    """IDs of the agreements a live cooperation entry, on either basis, reports: the entry's text source is also quoted for the agreement's
    state. sources_of(collection, record ID, field) gives the IDs of the sources quoted for a field of the institute."""
    entries = {sid for c in institute.get("claims", []) if c.get("kind") == "function" and c.get("code") == AGREEMENT_FUNCTION
               and not c.get("expired") for sid in sources_of("claims", c["id"], "text")}
    return {a["id"] for a in institute.get("agreements", []) if entries and entries & set(sources_of("agreements", a["id"], "state"))}


def agreement_days(institute: dict, sources_of) -> dict[str, str]:
    """The days of the entries that their source does not date: the claim's own `date` where the record gives one; else, for a cooperation
    entry that reports a dated agreement, the agreement's own, signed or announced, so that one act
    has one date under Partners and under Functions; the source may be published later. Matched as in entered_agreements; an entry whose source
    reports agreements of several days keeps its source's date."""
    days = {}
    for claim in institute.get("claims", []):
        if claim.get("kind") == "function" and claim.get("date"):
            days[claim["id"]] = claim["date"]
        elif claim.get("kind") == "function" and claim.get("code") == AGREEMENT_FUNCTION and (quoted := set(sources_of("claims", claim["id"], "text"))):
            found = {a["date"] for a in institute.get("agreements", []) if a.get("date") and quoted & set(sources_of("agreements", a["id"], "state"))}
            if len(found) == 1:
                days[claim["id"]] = found.pop()
    return days


def held_work_dates(institute: dict, entered: frozenset[str] | set[str] = frozenset()) -> dict[str, list[str]]:
    """Dates of credited outputs and signed non-developer agreements, by the function they show.

    A reviewed output (one with `functions`, even empty) shows exactly its judged codes; an unreviewed one falls
    back to its type. Agreements that a live entry reports (entered:
    their IDs, from entered_agreements) are not held back.
    """
    held: dict[str, list[str]] = {}
    for output in institute.get("outputs", []):
        day = (output.get("credit") or {}).get("date") or output.get("date")
        if output.get("credit") and day:
            codes = output["functions"] if "functions" in output else OUTPUT_FUNCTIONS.get(output.get("type"), ())
            for code in codes:
                held.setdefault(code, []).append(day)
    for agreement in institute.get("agreements", []):
        if agreement.get("state") == "signed" and agreement.get("counterparty_type") != "developer" and agreement.get("date") \
                and agreement.get("id") not in entered:
            held.setdefault(AGREEMENT_FUNCTION, []).append(agreement["date"])
    return held


def state_reported(agreement: dict, published: dict[str, str]) -> str | None:
    """The earliest date of a source quoted for the agreement's state, by which that state was reached; an earlier source
    on something else, such as an announcement, does not count. published: source ID to date."""
    return min((published[sid] for sid in agreement.get("citations", {}).get("state", []) if published.get(sid)), default=None)


def undated_faults(published: dict) -> list[str]:
    """A page never says that work goes on, or that an agreement stands, without a date: an active function has a start
    (function_rows' since; newest names its live entry, dated or not), and an agreement has its own date or a dated source for its state."""
    dated = {source["id"]: source["published"] for source in published.get("sources", []) if source.get("published")}
    return [f"{i['id']} functions: {row['code']} is active without a start date; add an entry for its oldest dated work"
            for i in published.get("institutes", []) for row in i.get("functions") or []
            if row["value"] in ("activity", "both") and row["newest"] and not row["since"]] + [
            f"{i['id']} agreement {a['id']}: neither the agreement nor a source quoted for its state has a date"
            for i in published.get("institutes", []) for a in i.get("agreements", [])
            if not a.get("date") and not state_reported(a, dated)]


def function_rows(institute: dict, vocabularies: dict, text_sources: dict | None = None, entered: frozenset[str] | set[str] = frozenset()) -> list[dict] | None:
    """One row per current code: the bases of the institute's function claims, else not_found or not_coded.

    text_sources maps claim IDs to the sources bound to their text leaves, whose published date dates the entry (the caller puts
    agreement_days' day there where it applies); entered: entered_agreements. None when the
    dataset defines no function vocabulary. Equal dates retain the authored claim order.
    """
    if not vocabularies.get("function"):
        return None
    coded = set(institute.get("check", {}).get("functions", {}).get("codes", []))
    claims = [c for c in institute.get("claims", []) if c.get("kind") == "function"]
    dates = {c["id"]: (text_sources or {}).get(c["id"], {}).get("published") for c in claims}
    held = held_work_dates(institute, entered)
    rows = []
    for code in current_codes(vocabularies):
        matching = [c for c in claims if c.get("code") == code]
        bases = {c.get("basis") for c in matching}
        if bases >= set(BASES):
            value = "both"
        elif bases & set(BASES):
            value = next(b for b in BASES if b in bases)
        else:
            value = "not_found" if code in coded else "not_coded"
        mandates = [c for c in matching if c.get("basis") == "mandate"]
        live = [c for c in matching if c.get("basis") == "activity" and not c.get("expired")]
        expired = [c for c in matching if c.get("basis") == "activity" and c.get("expired")]
        # Padding puts a partial date before longer dates with the same prefix; stable sorting preserves ties.
        live.sort(key=lambda c: (dates[c["id"]] or "").ljust(10), reverse=True)
        dated_live = [dates[c["id"]] for c in live if dates[c["id"]]]
        # "Since at least" the oldest dated entry: an undated entry may be older, but the dated one still bounds it.
        since = min(dated_live, key=lambda day: day.ljust(10)) if dated_live else None
        if since and any(earlier(day, since) for day in held.get(code, [])):
            since = None  # older held work of this kind has no entry yet
        # A text that assigns the task outweighs one that only proposes it: the row is proposed where every assigning claim is.
        firm = [c for c in mandates if not c.get("proposed")] or mandates
        proposed = bool(mandates) and all(c.get("proposed") for c in mandates)
        given = [dates[c["id"]] for c in firm if dates[c["id"]]]
        ids = [c["id"] for c in mandates + live + expired]
        # The status line's two dates and the one entry a short view shows (a hover): the text that assigns the function says
        # what it is, so it leads; else the newest live work; else the first entry (owner and hub, 17 Dec 2026, round 6).
        rows.append({"code": code, "value": value, "claim_ids": ids, "since": since, "newest": live[0]["id"] if live else None,
                     "assigned": min(given, key=lambda day: day.ljust(10)) if given else None,
                     "lead": (firm[0]["id"] if firm else live[0]["id"] if live else ids[0]) if ids else None, **({"proposed": True} if proposed else {})})
    return rows


def required_claim_pointers(d: dict, authored: dict | None = None) -> set[str]:
    """Exact leaves that need a bound excerpt.

    Every claim's text, a development's act and date, and the date of an institute's function claim where it has one; the gap of a closest body that names its
    related body (closest_body.body_id) in a migrated record, judged on the authored input (no authored
    summary); each designation_step's text and date; each body's name, unless the body is linked to a claim,
    and each note, a cell's or a body's, in function_coverage.
    """
    authored_summary = {j["id"]: "summary" in j for j in (d if authored is None else authored)["jurisdictions"]}
    required = set()
    for collection in ("jurisdictions", "institutes"):
        for n, record in enumerate(d[collection]):
            for k, claim in enumerate(record.get("claims", [])):
                keys = {*CLAIM_LEAVES.get(claim.get("kind"), ("text",)), *(["date"] if "date" in claim else [])}
                required.update(f"/{collection}/{n}/claims/{k}/{key}" for key in keys)
    for n, record in enumerate(d["jurisdictions"]):
        if "body_id" in record.get("closest_body", {}) and not authored_summary.get(record["id"], False):
            required.add(f"/jurisdictions/{n}/closest_body/gap")
        for k, body in enumerate(record.get("related_bodies", [])):
            if "designation_step" in body:
                required.update(f"/jurisdictions/{n}/related_bodies/{k}/designation_step/{key}" for key in ("text", "date"))
        for k, cell in enumerate(record.get("function_coverage", {}).get("cells", [])):
            prefix = f"/jurisdictions/{n}/function_coverage/cells/{k}"
            # A body linked to a claim is quoted by that claim's text, which is required above.
            required.update(f"{prefix}/bodies/{b}/name" for b, body in enumerate(cell["bodies"]) if "claim_id" not in body)
            required.update(f"{prefix}/bodies/{b}/note" for b, body in enumerate(cell["bodies"]) if "note" in body)
            required.update(f"{prefix}/sector_bodies/{b}/{field}" for b in range(len(cell.get("sector_bodies", []))) for field in ("name", "note"))
            if "pending_law" in cell:
                required.add(f"{prefix}/pending_law/note")
            if "note" in cell:
                required.add(f"{prefix}/note")
    return required


def years_before(day: str, years: int) -> str:
    """The same calendar day `years` earlier (ISO dates); 29 February becomes 28 February."""
    start = date.fromisoformat(day)
    try:
        return start.replace(year=start.year - years).isoformat()
    except ValueError:
        return start.replace(year=start.year - years, day=28).isoformat()


def quoted_spans(text: str) -> list[str]:
    """The spans of text inside straight or curly double quotation marks."""
    return [a or b for a, b in QUOTED.findall(text)]


def check_development(where: str, record: dict, claim: dict, vocabularies: dict, leaves: dict) -> list[str]:
    """A lead development: code, the clause shape, the act's source and the three-year window.

    leaves maps each of the claim's required leaves to the (source, excerpt) pairs that bind it.
    """
    errors = []
    vocabulary = vocabularies.get("development", {})
    code = claim["code"]
    if code not in vocabulary:
        errors.append(f"{where}: unknown development code {code!r}")
    elif vocabulary[code].get("deprecated"):
        errors.append(f"{where}: development code {code!r} is retired")
    if record.get("status") != "none_identified":
        errors.append(f"{where}: a development sits only on a jurisdiction with none identified")
    text = claim["text"].strip()
    sentence = f"On {claim['date']} {claim['act'].strip()}, which {text}."
    if not text[:1].islower() or text.rstrip(CLOSERS).endswith(SENTENCE_END) or SENTENCE_BREAK.search(sentence):
        errors.append(
            f"{where}: a development's text is the clause that ends 'On {{date}} {{act}}, which {{text}}.': lower-case start, no full stop, one sentence"
        )
    for source, _ in leaves.get("act", []):
        if source.get("type") != "primary" or source.get("origin") != record["id"]:
            errors.append(
                f"{where}: the act's excerpt is from {source['id']}, not a primary source of {record['id']}"
            )
    last_checked = record.get("check", {}).get("last_checked")
    if not last_checked:
        errors.append(f"{where}: a development needs check.last_checked, which its three-year window counts back from")
    elif not years_before(last_checked, DEVELOPMENT_YEARS) <= claim["date"] <= last_checked:
        errors.append(
            f"{where}: a development is dated within {DEVELOPMENT_YEARS} years before check.last_checked ({last_checked}), not {claim['date']}"
        )
    return errors


def opens_with_subject(text: str, names: list[str]) -> bool:
    """Whether an entry opens with a subject or the words before it, not with a verb ("Is to ...", "Published ...")."""
    found = OPENING_WORD.match(text.strip())
    if not found:
        return False
    word = found.group(0)
    if word in SUBJECT_OPENERS or NAMED_ACT.match(text.strip()) or not word[1:].islower():  # an acronym or a name such as IndiaAI
        return True
    return any(word in OPENING_WORD.findall(name) for name in names)


def check_lead(where: str, claim: dict, leaves: dict) -> list[str]:
    """The lead claim quotes its excerpt: a quoted span in the gloss, or in the excerpt when it has none (case ignored)."""
    spans = quoted_spans(claim["text"])
    for _, excerpt in leaves.get("text", []):
        quote = (excerpt.get("gloss") or excerpt["text"]).casefold()
        if any(span.strip().casefold() in quote for span in spans if span.strip()):
            return []
    return [f"{where}: the lead claim's text quotes, in quotation marks, a span of its excerpt's gloss, or of the excerpt when it has none"]


def check_clause_quotes(where: str, claim: dict, own: list) -> list[str]:
    """The AI Act's own words beside a claim's quote: only to say what a clause covers that the quote itself cites by
    number, and after the quote's source, so the claim's first quote and its date stay those of its own source."""
    errors = []
    if not any(AI_ACT_CLAUSE.search(excerpt.get("gloss") or excerpt["text"]) for _, excerpt in own):
        errors.append(f"{where}: the AI Act is quoted beside the claim's quote, which cites no article or annex of it")
    if own and claim["source_ids"][0] != own[0][0]["id"]:
        errors.append(f"{where}: source_ids lists the quote's own source first, then the AI Act")
    return errors


def schema_node(path: str) -> bool:
    """Whether a dataset.provisional path ('institutes[].functions', 'vocabularies.function') names a schema field."""
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    root = schema["properties"]
    head = path.split(".")[0].removesuffix("[]")
    node = schema if head in root and head != "dataset" else root["dataset"]
    for step in path.split("."):
        name, many = step.removesuffix("[]"), step.endswith("[]")
        while "$ref" in node:
            node = schema["$defs"][node["$ref"].rsplit("/", 1)[1]]
        node = node.get("properties", {}).get(name)
        if node is None:
            return False
        if many:
            while "$ref" in node:
                node = schema["$defs"][node["$ref"].rsplit("/", 1)[1]]
            node = node.get("items")
            if node is None:
                return False
    return True


NO_TOPIC = "none"


def check_topics(d: dict) -> list[str]:
    """Every output says what it is about: known topics in vocabulary order, or the single entry 'none'."""
    errors: list[str] = []
    order = list(d["dataset"].get("vocabularies", {}).get("topic", {}))
    by_lineage: dict[str, tuple[str, list[str]]] = {}
    for institute in d["institutes"]:
        for output in institute.get("outputs", []):
            where, topics = f"{institute['id']} output {output['lineage']}", output.get("topics")
            if not topics:
                errors.append(f"{where}: no topics: give one or two codes of dataset.vocabularies.topic, or ['{NO_TOPIC}'] (docs/research-passes.md, Topics)")
                continue
            if topics != [NO_TOPIC]:
                unknown = [topic for topic in topics if topic not in order]
                if unknown:
                    errors.append(f"{where}: topics lists {unknown}, not in dataset.vocabularies.topic; '{NO_TOPIC}' stands alone")
                elif topics != sorted(topics, key=order.index):
                    errors.append(f"{where}: topics must stand in vocabulary order")
            if ("topics_note" in output) != (len(topics) > 2):
                errors.append(f"{where}: topics_note gives the reason exactly when there are three topics")
            first, agreed = by_lineage.setdefault(output["lineage"], (institute["id"], topics))
            if topics != agreed:
                errors.append(f"{where}: topics {topics} differ from {first}'s record of the same work, {agreed}")
    return errors


def check_claims(d: dict) -> list[str]:
    """Cross-field checks JSON Schema cannot express; d has resolved excerpt pointers."""
    errors: list[str] = []
    vocabularies = d["dataset"].get("vocabularies", {})
    vocabulary = vocabularies.get("function", {})
    current = set(current_codes(vocabularies))
    for path in d["dataset"].get("provisional", []):
        if not schema_node(path):
            errors.append(f"dataset.provisional: {path!r} names no field in the schema")
    for name in ("function", "development"):
        codes = vocabularies.get(name, {})
        for code, entry in codes.items():
            for successor in entry.get("replaced_by", []):
                # A successor may itself be retired later (A to B, then B to C); it must stay in the list.
                if successor not in codes or successor == code:
                    errors.append(
                        f"dataset.vocabularies.{name}.{code}: replaced_by {successor!r} is not another code in the list"
                    )
    binding: dict[str, list[tuple[dict, dict]]] = {}
    for source in d["sources"]:
        for excerpt in source.get("excerpts", []):
            for pointer in excerpt["supports"]:
                binding.setdefault(pointer, []).append((source, excerpt))
    publishers = {s.get("id"): s.get("publisher", "") for s in d["sources"]}
    seen: set[str] = set()
    for collection in ("jurisdictions", "institutes"):
        for n, record in enumerate(d[collection]):
            if collection == "institutes":
                for output in record.get("outputs", []):
                    for code in output.get("functions", []):
                        if code not in current:
                            errors.append(
                                f"{record['id']} output {output['lineage']}: functions lists {code!r}, which is not a current function code"
                            )
                    if "functions" not in output:
                        errors.append(f"{record['id']} output {output['lineage']}: not judged against the function tests: functions lists what it shows, or is empty with the reason in functions_note")
                    elif ("functions_note" in output) != (output["functions"] == []):
                        errors.append(f"{record['id']} output {output['lineage']}: functions_note gives the reason exactly when functions is empty")
            errors += check_coverage(record, vocabularies, {i["id"]: i for i in d["institutes"]})
            errors += check_coverage_links(record, f"/{collection}/{n}", binding)
            closest = record.get("closest_body", {}) if collection == "jurisdictions" else {}
            closest_id = closest.get("body_id")
            if closest_id is not None and closest_id not in {b.get("id") for b in record.get("related_bodies", [])}:
                errors.append(f"{record['id']}: closest_body.body_id {closest_id!r} is not a related body of this jurisdiction")
            claims = record.get("claims", [])
            if sum(c["kind"] == "development" for c in claims) > 1:
                errors.append(f"{record['id']}: a jurisdiction has at most one development claim")
            roles = [c for c in claims if c["kind"] == "function" and closest_id is not None and c.get("body_id") == closest_id]
            leads = sum(bool(c.get("lead")) for c in claims)
            if collection == "jurisdictions" and any(c["kind"] == "function" and "date" in c for c in claims):
                errors.append(f"{record['id']}: only an institute's function claim has a date of its own")
            if collection == "institutes":  # the strongest example of a function, which the state's page shows first
                marked = [c.get("code") for c in claims if c.get("lead")]
                errors += [f"{record['id']}: at most one claim on {code} is marked lead" for code in sorted({str(c) for c in marked if marked.count(c) > 1})]
            elif leads > 1:
                errors.append(f"{record['id']}: at most one claim is marked lead")
            elif roles and not leads:
                errors.append(f"{record['id']}: the closest body has role claims, so one of them is marked lead")
            functions = record.get("check", {}).get("functions")
            if functions and collection == "jurisdictions":
                errors.append(
                    f"{record['id']}: check.functions is for institutes only"
                )
            elif functions:
                for code in functions["codes"]:
                    if code not in current:
                        errors.append(
                            f"{record['id']}: check.functions code {code!r} is not a current function code"
                        )
            bodies = {b.get("id") for b in record.get("related_bodies", [])}
            own_names = [entry.get(key, "") for entry in (record, *record.get("related_bodies", []), *record.get("people", []))
                         for key in ("name", "name_en", "short_name")]
            for k, claim in enumerate(record.get("claims", [])):
                where = f"{record['id']} claim {claim['id']}"
                if claim["id"] in seen:
                    errors.append(f"{where}: claim id is used twice; claim ids are never reused")
                seen.add(claim["id"])
                if claim["kind"] == "function":
                    code = claim["code"]
                    if code not in vocabulary:
                        errors.append(f"{where}: unknown function code {code!r}")
                    elif code not in current:
                        errors.append(f"{where}: function code {code!r} is retired")
                    if collection == "jurisdictions" and claim.get("body_id") not in bodies:
                        errors.append(
                            f"{where}: body_id {claim.get('body_id')!r} is not a related body of this jurisdiction"
                        )
                if claim["kind"] == "fact":
                    # No page section shows a bare fact, and a catch-all block confused readers (owner, 16 Dec 2026).
                    errors.append(
                        f"{where}: a fact claim has no home: make it a function entry or part of a timeline step, "
                        "Funding, Staff or a note, or remove it"
                    )
                leaves = {
                    key: binding.get(f"/{collection}/{n}/claims/{k}/{key}", [])
                    for key in CLAIM_LEAVES[claim["kind"]]
                }
                if claim["kind"] == "development":
                    errors += check_development(where, record, claim, vocabularies, leaves)
                else:
                    text = claim["text"].strip()
                    if not text.rstrip(CLOSERS).endswith(SENTENCE_END) or SENTENCE_BREAK.search(text):
                        errors.append(f"{where}: text is one sentence, ending with its full stop")
                    if not opens_with_subject(text, own_names + [publishers.get(sid, "") for sid in claim.get("source_ids", [])]):
                        errors.append(f"{where}: text opens with {text.split()[:1]}, not with its subject (\"It is to ...\", \"It published ...\")")
                if claim.get("lead") and collection == "jurisdictions":
                    if not any(role is claim for role in roles):
                        errors.append(f"{where}: lead marks a role claim of the closest body (closest_body.body_id)")
                    errors += check_lead(where, claim, leaves)
                for key, excerpts in leaves.items():
                    clauses = []
                    if collection == "jurisdictions" and claim["kind"] == "function" and key == "text":
                        clauses = [(source, excerpt) for source, excerpt in excerpts if AI_ACT_TEXT.search(source.get("url", ""))]
                        own = [pair for pair in excerpts if pair not in clauses]
                        if clauses and own:
                            excerpts = own
                            errors += check_clause_quotes(where, claim, own)
                    if len(excerpts) > 1:
                        errors.append(
                            f"{where}: {key} has {len(excerpts)} bound excerpts; a claim has exactly one quote"
                            + (" of its own beside the AI Act's" if clauses else "")
                        )
    return errors
