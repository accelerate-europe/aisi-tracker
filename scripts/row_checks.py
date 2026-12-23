"""Head, reporting line and national partners: invariants, evidence pointers and row selection.

Design in docs/design/schema-1.0.md ("Head, reporting line and national partners"); the
editorial rules are in dataset.method (Leadership, Reporting line, National partners).
The fields are optional per institute until the data lands, but once any institute has one
of them every institute has all three (rows are added to every institute together).
Reader labels come only from dataset.vocabularies (partner_relation, partner_cyber_none_published).
"""

import re

# Stable codes the checks and the page depend on. Labels never live here.
# Relation order in the row, strongest first; the codes are the schema enum.
RELATIONS = ("member", "works_with", "planned")
LINE_PARTNERS = 3  # the row's line shows three, then "and N more", when two or more would be hidden (page principle: Folds); the fold, data and downloads keep all
MAX_HOW_WORDS = 25
MAX_ROLE_WORDS = 6  # a member's short role (owner, 16 Dec 2026, item 33)
# Require exact excerpt bindings for every what descriptor and present cyber flag,
# and at most one flagged entry per institute. False is for legacy fixtures only.
STRICT_PARTNER_DETAILS = True
PARTNER_BOUND_FIELDS = ("name", "relation", "how", "role", "cyber_agency", "what")
ROWS = ("head", "reports_to", "national_partners")
NON_LATIN = re.compile(r"[Ͱ-ϿЀ-ԯ԰-֏֐-ۿऀ-෿฀-໿Ⴀ-ჿἀ-῿぀-ヿ㐀-鿿가-힯]")
SENTENCE_BREAK = re.compile(
    r"""(?:(?<=[a-z0-9]{2})|(?<=[A-Z0-9]{2}))["'’”)\]]*[.!?]["'’”)\]]*\s+["'‘“(\[]*[A-Z]"""
)  # across quotes/brackets too; dotted initials such as "U.S." are not word endings
DATED_NOTE = re.compile(r"\b(?:19|20)\d\d\b")


def search_log_rows(institute: dict) -> dict[str, str]:
    """The rows whose notes must be a dated search log, with the reason: a row not published, or national partners
    stated with no cyber_agency entry (the cyber agency searched). The only home of these two conditions."""
    rows = {field: "not_published" for field in ROWS if (institute.get(field) or {}).get("state") == "not_published"}
    partners = institute.get("national_partners") or {}
    if partners.get("state") == "stated" and not any(e.get("cyber_agency") for e in partners.get("entries", [])):
        rows["national_partners"] = "no_cyber_agency"
    return rows


def own_card_role(role: str, institute: dict) -> str:
    """The Head row sits on the institute's own page, so a role ending in that institute's name drops it
    ("General Manager, Australian AI Safety Institute" reads "General Manager"); the people record keeps the full role."""
    words = institute["name"].split()
    full = [n for n in (institute["name"], institute.get("short_name")) if n]
    endings = [", " + n for n in full] + [" of " + n for n in full] + [" of the " + " ".join(words[k:]) for k in range(1, len(words) - 1)]
    for ending in endings:
        if role.endswith(ending) and len(role) > len(ending):
            return role[: -len(ending)]
    return role


def partner_order(entries: list[dict]) -> list[dict]:
    """Shown order: cyber agency first, then member, works with, planned; authored order is the tie-break (sorted is stable)."""
    return sorted(
        entries,
        key=lambda e: (not e.get("cyber_agency"), RELATIONS.index(e["relation"])),
    )


def partner_name(entry: dict) -> str:
    """The name the row shows."""
    return entry.get("acronym") or entry.get("name_en") or entry["name"]


DOUBLED_PARENTHESES = re.compile(r"\)\s*\(|\(\(|\)\)")


def in_words(joined: str) -> str:
    """Bodies stored joined with "; " (schema) as a list in words: "A and B", "A, B and C"."""
    parts = joined.split("; ")
    return parts[0] if len(parts) < 2 else ", ".join(parts[:-1]) + " and " + parts[-1]


def with_aside(name: str, words: str) -> str:
    """A name with its descriptor in brackets; a name that already ends in brackets takes it after a comma,
    so the label never shows two bracket groups in a row ("National AI Committee (Safety and Trust
    Subcommittee), national AI policy committee")."""
    return f"{name}, {words}" if name.rstrip().endswith(")") else f"{name} ({words})"


def partner_text(entry: dict, vocabularies: dict) -> str:
    """Members need only their descriptor; other relation words come from the vocabulary."""
    if entry["relation"] == "member":
        return with_aside(partner_name(entry), entry["what"])
    relation = vocabularies["partner_relation"][entry["relation"]]["label"]
    return with_aside(partner_name(entry), f"{entry['what']}, {relation}")


# The set-up and framework lines of 15 Dec 2026 (docs/design/schema-1.0.md#set-up-and-framework-lines), each with the leaves its excerpts bind.
INSTITUTE_LINES = {"board": ("name", "text"), "publication_rule": ("text",), "ai_act_role": ("text",), "eu_position": ("text",)}
EU_ONLY = ("ai_act_role", "eu_position", "ai_office_links")


def line_pointers(d: dict) -> set[str]:
    required: set[str] = set()
    for n, record in enumerate(d["jurisdictions"]):
        prefix = f"/jurisdictions/{n}"
        required.update(f"{prefix}/timeline/{k}/by" for k, event in enumerate(record.get("timeline", [])) if "by" in event)
        if "next_step" in record:
            required.update(f"{prefix}/next_step/{key}" for key in ("date", "text"))
        required.update(f"{prefix}/related_bodies/{k}/setup_kind" for k, body in enumerate(record.get("related_bodies", [])) if "setup_kind" in body)
        required.update(f"{prefix}/national_framework/{k}/{key}" for k in range(len(record.get("national_framework", []))) for key in ("date", "text"))
    for n, institute in enumerate(d["institutes"]):
        prefix = f"/institutes/{n}"
        required.update(f"{prefix}/{field}/{key}" for field, keys in INSTITUTE_LINES.items() if field in institute for key in keys)
        required.update(f"{prefix}/ai_office_links/{k}/{key}" for k in range(len(institute.get("ai_office_links", []))) for key in ("date", "text"))
        if "host_kind" in institute:
            required.add(f"{prefix}/host_kind")
        required.update(f"{prefix}/function_notes/{k}/text" for k in range(len(institute.get("function_notes", []))))
    return required


def check_lines(d: dict) -> list[str]:
    """Where each set-up and framework line may stand; shape is the schema's."""
    errors: list[str] = []
    states = {j["id"]: j for j in d["jurisdictions"]}
    for record in d["jurisdictions"]:
        if "next_step" in record and (record.get("status") in ("established", "none_identified") or not record.get("status")):
            errors.append(f"{record['id']}: next_step is for a state where no institute is set up yet (status {record.get('status')})")
        if record.get("national_framework") and record.get("eu_member"):
            errors.append(f"{record['id']}: national_framework is for a state outside the EU; an EU state's lines are its institute's ai_act_role, eu_position and ai_office_links")
        if sum(bool(line.get("opening")) for line in record.get("national_framework", [])) > 2:
            errors.append(f"{record['id']}: national_framework marks at most two lines as opening")
        lines = [("next_step", record["next_step"])] if "next_step" in record else []
        lines += [("national_framework", line) for line in record.get("national_framework", [])]
        errors += [f"{record['id']}: {field} {line['id']} must have the id {field}-<32 hex>" for field, line in lines if not line["id"].startswith(field + "-")]
        errors += [f"{record['id']}: {field}: {line['text']!r} {LINE_RULE}" for field, line in lines if not line_text(line["text"])]
    for institute in d["institutes"]:
        iid, state = institute["id"], states.get(institute["jurisdiction_id"], {})
        if not state.get("eu_member") and (have := [f for f in EU_ONLY if f in institute]):
            errors.append(f"{iid}: {', '.join(have)} only for an institute in an EU member state")
        lists = [(f, line) for f in ("ai_office_links", "function_notes") for line in institute.get(f, [])]
        lines = [(f, institute[f]) for f in INSTITUTE_LINES if f in institute] + lists
        errors += [f"{iid}: {f} {line['id']} must have the id {f}-<32 hex>" for f, line in lists if not line["id"].startswith(f + "-")]
        noted = [line["code"] for line in institute.get("function_notes", [])]
        access = institute.get("model_access", {})
        on_record = access.get("access_events") or access.get("legal_power") or any(x["provides"] == "access" for x in access.get("developer_agreements", []))
        errors += [f"{iid}: function_notes {line['code']}: tells_access stands only on model_testing, with no access on record"
                   for line in institute.get("function_notes", []) if line.get("tells_access") and (on_record or line["code"] != "model_testing")]
        errors += [f"{iid}: function_notes {code}: one note at most, on a function of the vocabulary"
                   for code in sorted(set(noted)) if noted.count(code) > 1 or code not in d["dataset"].get("vocabularies", {}).get("function", {})]
        errors += [f"{iid}: {f}: {line['text']!r} {LINE_RULE}" for f, line in lines if not line_text(line["text"])]
    return errors


def named_bodies(d: dict) -> list[tuple[str, dict]]:
    """Every body a state's page names beside its institute, with the record that holds it: related bodies, the bodies in
    function cells, and the institute's partners and reporting line."""
    found = [(j["id"], body) for j in d.get("jurisdictions", []) for body in
             [*j.get("related_bodies", []), *(b for cell in j.get("function_coverage", {}).get("cells", []) for group in ("bodies", "sector_bodies") for b in cell.get(group, []))]]
    for institute in d.get("institutes", []):
        found += [(institute["id"], entry) for entry in institute.get("national_partners", {}).get("entries", [])]
        found += [(institute["id"], institute["reports_to"])] if "name" in institute.get("reports_to", {}) else []
    return found


def check_websites(d: dict) -> list[str]:
    """One body, one homepage: a body named in several places of a state's record carries the same website in each, and a
    line that joins several bodies ("; ") carries none."""
    errors: list[str] = []
    state_of = {i["id"]: i["jurisdiction_id"] for i in d["institutes"]}
    seen: dict[tuple[str, str], tuple[str, str | None]] = {}
    for of, body in named_bodies(d):
        if "; " in body["name"] and "website" in body:
            errors.append(f"{of}: {body['name']!r} names several bodies, so it has no website of its own")
        key = (state_of.get(of, of), re.sub(r"\s*\([^)]*\)", "", body["name"]).replace("’", "'").casefold())
        first = seen.setdefault(key, (of, body.get("website")))
        if first[1] != body.get("website"):
            errors.append(f"{of}: {body['name']!r} has the website {body.get('website')}, but {first[1]} elsewhere in the same state's record ({first[0]})")
    return errors


LINE_RULE = "must be one or two sentences, the last ending in a full stop"


def line_text(text: str) -> bool:
    """A line states the relation in its first sentence and may give details in a second (owner, 21 Dec 2026). The breaks are
    those claims use (SENTENCE_BREAK), so an abbreviation counts the same in both."""
    return text.rstrip("\"'’”)]").endswith((".", "!", "?")) and len(SENTENCE_BREAK.findall(text)) <= 1


def required_row_pointers(d: dict) -> set[str]:
    """Exact claim leaves that need a bound excerpt (unchanged-quotation rule: never a parent)."""
    required: set[str] = line_pointers(d)
    for n, institute in enumerate(d["institutes"]):
        prefix = f"/institutes/{n}"
        for field, value_key in (("head", "person_id"), ("reports_to", "name")):
            row = institute.get(field)
            if not row:
                continue
            if row["state"] == "stated":
                required.add(f"{prefix}/{field}/{value_key}")
        partners = institute.get("national_partners")
        if not partners:
            continue
        for k, entry in enumerate(partners.get("entries", [])):
            base = f"{prefix}/national_partners/entries/{k}"
            required.update(
                f"{base}/{key}"
                for key in PARTNER_BOUND_FIELDS
                if key in entry
                and (STRICT_PARTNER_DETAILS or key not in ("cyber_agency", "what"))
            )
    return required


SHARED_CLAUSE_WORDS = 4  # shorter clauses ("with the institute") repeat by nature


def how_clauses(how: str, named: dict[str, int], own: set[str] | None = None) -> set[str]:
    """A how text's sentences and clauses that name a partner, case-folded. Without own, each partner name becomes its
    partner's number (named maps every name, English name and acronym to its partner, so aliases read alike). With own
    (the entry's own names), every partner name becomes <body>, and only clauses naming another partner are kept."""
    found = set()
    tokens = {n: ("\2" if n in own else "\0") if own is not None else f"\1{index}\1" for n, index in named.items()}
    text = how
    if tokens:  # one pass, longest name first, before splitting: a name may hold punctuation ("Alpha, Inc.")
        # A name ending in a full stop ("Inc.") takes it along, so a sentence ending on such a name runs into the next:
        # a possible miss, never a false refusal (no partner name ends so as of 6 Dec 2026).
        written = sorted(tokens, key=len, reverse=True)  # matched as written (IGNORECASE cannot fold ß to ss), by group
        pattern = "|".join(f"(?P<n{index}>{re.escape(n)})" for index, n in enumerate(written))
        text = re.sub(r"(?<!\w)(?:" + pattern + r")(?!\w)", lambda m: tokens[written[int(m.lastgroup[1:])]], how, flags=re.IGNORECASE)
    text = text.casefold()
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for part in [sentence, *re.split(r",\s+|;\s+", sentence)]:
            if ("\0" if own is not None else "\1") not in part:  # a clause naming no partner is no shared fact
                continue
            text = re.sub(r"\s+", " ", re.sub(r"[^\w\0\1\2 ]", " ", part))
            text = text.replace("\0", "<body>").replace("\2", "<body>").replace("\1", "#").strip()
            if len(text.split()) >= SHARED_CLAUSE_WORDS:
                found.add(text)
    return found


def shared_how_errors(institutes: list[dict]) -> list[str]:
    """Each partner's how says its own part; a fact about several partners lives once, where the record holds it (a
    claim, the legal form), not restated in each how around the other's name. Identical hows pass inside one group (a source
    naming a group gives each body the same relation, and the group's sentence says it once) or when all are generic (the page
    shows neither); elsewhere the page would repeat the sentence under each body (owner, 16 Dec 2026)."""
    errors = []
    for institute in institutes:
        entries = (institute.get("national_partners") or {}).get("entries", [])
        group_of = {eid: g["id"] for g in (institute.get("national_partners") or {}).get("groups", []) for eid in g["entry_ids"]}
        by_how: dict[str, list[dict]] = {}
        for entry in entries:
            by_how.setdefault(entry["how"], []).append(entry)
        for how, same in by_how.items():
            if len(same) < 2 or all(e.get("how_generic") for e in same):
                continue
            held = {group_of.get(e["id"]) for e in same}
            if None in held or len(held) > 1:
                errors.append(
                    f"{institute['id']}: partners {', '.join(e['id'] for e in same)} share the how {how!r}; "
                    "put them in one national_partners group, or mark a generic how with how_generic"
                )
        names = {e["id"]: {n for n in (e.get("name"), e.get("name_en"), e.get("acronym")) if n} for e in entries}
        every = {n: index for index, e in enumerate(entries) for n in names[e["id"]]}
        holders: dict[str, list[dict]] = {}
        for entry in entries:
            # Two readings: names masked, for clauses that name another partner (a fact about both, whoever is named
            # first; a how naming only its own body says its own part), and names as partners, for a sentence repeated
            # word for word whichever partner it names.
            for clause in how_clauses(entry["how"], every, names[entry["id"]]) | how_clauses(entry["how"], every):
                holders.setdefault(clause, []).append(entry)
        for clause, held in sorted(holders.items()):
            if len({entry["how"] for entry in held}) > 1:
                errors.append(
                    f"{institute['id']}: partners {', '.join(e['id'] for e in held)} restate {clause!r} in different hows; "
                    "keep each partner's own part and state the shared fact once"
                )
    return errors


def group_errors(iid: str, partners: dict, seen: set[str]) -> list[str]:
    """Partners a source names together share one sentence, said once (owner, 16 Dec 2026): each group covers entries of one
    row (all members or all other partners), an entry sits in at most one group, and a generic entry in none. The group's
    sentence cites the quotes bound to its entries' how, so the two rest on the same quotes by construction."""
    errors = []
    entries = {e["id"]: e for e in partners.get("entries", [])}
    held: dict[str, str] = {}
    for group in partners.get("groups", []):
        where = f"{iid}: partner group {group['id']}"
        if group["id"] in seen:
            errors.append(f"{where}: group ids are not unique")
        seen.add(group["id"])
        unknown = [eid for eid in group["entry_ids"] if eid not in entries]
        if unknown:
            errors.append(f"{where} names unknown entries {unknown}")
        known = [entries[eid] for eid in group["entry_ids"] if eid in entries]
        if len({e["relation"] == "member" for e in known}) > 1:
            errors.append(f"{where} mixes members with other partners; a group stands in one row")
        for e in known:
            if e["id"] in held:
                errors.append(f"{where}: {e['id']} is already in {held[e['id']]}")
            held[e["id"]] = group["id"]
            if e.get("how_generic"):
                errors.append(f"{where}: {e['id']} has a generic how, which the page leaves out; it joins no group")
        words = len(group["how"].split())
        if words > MAX_HOW_WORDS:
            errors.append(f"{where}: how has {words} words; one sentence of at most {MAX_HOW_WORDS}")
        if SENTENCE_BREAK.search(group["how"].strip()):
            errors.append(f"{where}: how is one sentence; it has a sentence break inside")
        if not group["how"][:1].isupper() or any(group["how"].startswith(n) for e in known for n in (e["name"], e.get("name_en"), e.get("acronym")) if n):
            errors.append(f"{where}: how opens on its verb, capitalised; the page puts the names before it")
    return errors


def check_rows(d: dict) -> list[str]:
    """Cross-field checks JSON Schema cannot express; shape and states are the schema's."""
    errors: list[str] = []
    vocabularies = d["dataset"].get("vocabularies", {})
    institutes = d["institutes"]
    authored = {i["id"]: [f for f in ROWS if f in i] for i in institutes}
    if any(authored.values()):
        for iid, have in authored.items():
            missing = [f for f in ROWS if f not in have]
            if missing:
                errors.append(
                    f"{iid}: rows are added to every institute together; missing {', '.join(missing)}"
                )
    group_ids: set[str] = set()
    for institute in institutes:
        iid = institute["id"]
        head = institute.get("head")
        if head and head["state"] == "stated":
            person = next(
                (
                    p
                    for p in institute.get("people", [])
                    if p.get("id") == head["person_id"]
                ),
                None,
            )
            if person is None:
                errors.append(
                    f"{iid}: head.person_id {head['person_id']!r} is not a person of this institute"
                )
            elif person.get("until"):
                errors.append(
                    f"{iid}: head.person_id {head['person_id']!r} names a former appointment (until {person['until']})"
                )
        reports = institute.get("reports_to")
        if reports and reports["state"] == "stated":
            if NON_LATIN.search(reports["name"]) and not reports.get("name_en"):
                errors.append(
                    f"{iid}: reports_to.name in a non-Latin script needs name_en"
                )
            if reports.get("name_en", "").strip() == reports["name"].strip():
                errors.append(
                    f"{iid}: reports_to.name_en repeats the name; omit it when the name is English"
                )
            if ";" in reports["name"] and "; " not in reports["name"]:
                errors.append(
                    f"{iid}: reports_to.name joins bodies with ';' and no space; use '; '"
                )
        for field in ("head", "reports_to", "national_partners"):
            row = institute.get(field)
            if (
                row
                and row["state"] == "not_applicable"
                and institute["status"] == "established"
            ):
                errors.append(
                    f"{iid}: {field}: not_applicable requires no established institute"
                )
        for field, reason in search_log_rows(institute).items():
            if DATED_NOTE.search(institute[field].get("notes", "")):
                continue
            if reason == "not_published":
                errors.append(
                    f"{iid}: {field}.notes must say what was searched and when (a dated search log)"
                )
            else:
                errors.append(
                    f"{iid}: no partner entry has cyber_agency, so national_partners.notes must name the cyber agency searched and the date"
                )
        partners = institute.get("national_partners")
        if not partners:
            continue
        entries = partners.get("entries", [])
        if (
            STRICT_PARTNER_DETAILS
            and sum(bool(e.get("cyber_agency")) for e in entries) > 1
        ):
            errors.append(
                f"{iid}: national_partners allows at most one cyber_agency entry"
            )
        ids = [e["id"] for e in entries]
        if len(ids) != len(set(ids)):
            errors.append(f"{iid}: national_partners entry ids are not unique")
        errors.extend(group_errors(iid, partners, group_ids))
        host = institute["host"].casefold().strip()
        reports = institute.get("reports_to", {})
        parents = {
            part.casefold().strip()
            for key in ("name", "name_en")
            for part in reports.get(key, "").split(";")
        } - {""}
        for entry in entries:
            where = f"{iid}: partner {entry['id']}"
            shown = {
                entry["name"].casefold().strip(),
                entry.get("name_en", "").casefold().strip(),
                entry.get("acronym", "").casefold().strip(),
            }
            if host in shown:
                errors.append(
                    f"{where} is the institute's host; the host is never a partner entry"
                )
            if parents & shown:
                errors.append(
                    f"{where} is a reports_to body; the body the institute reports to is never a partner entry"
                )
            if NON_LATIN.search(entry["name"]) and not entry.get("name_en"):
                errors.append(f"{where}: name in a non-Latin script needs name_en")
            words = len(entry["how"].split())
            if words > MAX_HOW_WORDS:
                errors.append(
                    f"{where}: how has {words} words; one sentence of at most {MAX_HOW_WORDS}"
                )
            if "role" in entry:
                role = entry["role"]
                if entry["relation"] != "member":
                    errors.append(f"{where}: role is for members only")
                if len(role.split()) > MAX_ROLE_WORDS or role != role.strip() or role != role.lower() or role.rstrip().endswith("."):
                    errors.append(f"{where}: role is at most {MAX_ROLE_WORDS} words, lower case, with no full stop")
            if SENTENCE_BREAK.search(entry["how"].strip()):
                errors.append(
                    f"{where}: how is one sentence; it has a sentence break inside"
                )
            if (
                entry["relation"] == "member"
                and institute.get("legal_form") != "federation_of_existing_bodies"
            ):
                errors.append(
                    f"{where}: member is reserved for an institute whose legal_form is federation_of_existing_bodies"
                )
            label = with_aside(partner_name(entry), entry["what"])
            if DOUBLED_PARENTHESES.search(label):
                errors.append(f"{where}: the shown label doubles its parentheses: {label!r}")
    errors += shared_how_errors(institutes)
    if any(authored.values()):
        relation_vocabulary = set(vocabularies.get("partner_relation", {}))
        if relation_vocabulary != set(RELATIONS):
            errors.append(
                f"dataset.vocabularies.partner_relation must define exactly {', '.join(RELATIONS)}"
            )
        if not vocabularies.get("partner_cyber_none_published"):
            errors.append(
                "dataset.vocabularies.partner_cyber_none_published is required: the muted tail for an institute without a cyber agency partner"
            )
    return errors


def row_display(institute: dict, vocabularies: dict) -> dict | None:
    """Generated rows. Returns None when the institute has none of the fields."""
    if not any(f in institute for f in ROWS):
        return None
    out: dict = {}

    def ids(record, *fields):
        seen: list[str] = []
        for field in fields:
            for sid in record.get("citations", {}).get(field, []):
                if sid not in seen:
                    seen.append(sid)
        return seen

    head = institute.get("head")
    if head:
        text = None
        if head["state"] == "stated":
            person = next(
                p for p in institute["people"] if p["id"] == head["person_id"]
            )
            text = f"{person['name']}, {own_card_role(person['role'], institute)}"
        out["head"] = {
            "state": head["state"],
            "text": text,
            "cited": ids(head, "person_id") if head["state"] == "stated" else [],
        }
    reports = institute.get("reports_to")
    if reports:
        text = None
        if reports["state"] == "stated":
            text = in_words(reports.get("name_en") or reports["name"])
        out["reports_to"] = {
            "state": reports["state"],
            "text": text,
            "cited": ids(reports, "name") if reports["state"] == "stated" else [],
        }
        if reports["state"] == "stated" and reports.get("name_en"):
            out["reports_to"]["original"] = reports["name"]
    partners = institute.get("national_partners")
    if partners:
        entries = partner_order(partners.get("entries", []))
        members = [e for e in entries if e["relation"] == "member"]
        others = [e for e in entries if e["relation"] != "member"]
        # The cyber search covers all bodies, including members; wording has one home in the vocabulary.
        tail = (
            vocabularies["partner_cyber_none_published"]
            if partners["state"] == "stated" and not any(e.get("cyber_agency") for e in entries)
            else None
        )

        def body_row(bodies, tail=None):
            cap = LINE_PARTNERS if len(bodies) > LINE_PARTNERS + 1 else None  # a cut for one body would hide no more than its own name
            items = [
                {
                    "id": e["id"],
                    "text": partner_text(e, vocabularies),
                    "name": partner_name(e),
                    "how": e["how"],
                    "how_generic": bool(e.get("how_generic")),
                    "cited": ids(e, "name", "how"),
                }
                for e in bodies
            ]
            # A group's sentence stands once, after its bodies' names, in the order its first body takes (row_checks.group_errors).
            order = [e["id"] for e in bodies]
            groups = sorted(
                ({"id": g["id"], "how": g["how"], "item_ids": [eid for eid in order if eid in g["entry_ids"]]} for g in partners.get("groups", []) if set(g["entry_ids"]) <= set(order)),
                key=lambda g: order.index(g["item_ids"][0]),
            )
            # One citation group ends each row and covers its shown bodies in the shown order.
            cited_ids = [sid for e in bodies[:cap] for sid in ids(e, *PARTNER_BOUND_FIELDS)]
            return {
                "state": partners["state"],
                "items": items[:cap],
                "fold_items": items,
                "groups": groups,
                "tail": tail,
                "cited": list(dict.fromkeys(cited_ids)) if partners["state"] == "stated" else [],
            }

        if members:
            out["members"] = body_row(members)
        if not members or others or tail:
            out["partners"] = body_row(others, tail)
    return out
