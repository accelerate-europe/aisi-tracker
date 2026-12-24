# Quoted, coded claims (1.1.0)

Design for 1.1.0's shared structure: functions, body roles and lead developments as one kind of record, generated summaries, and freshness. Status: fully approved by the owner on 14 November 2026 (see [For your approval](#for-your-approval); item 2 was decided differently from the proposal, item 3 as a provisional list, item 6 with a new pattern 2). It extends the [download contract](schema-1.0.md) and adds no breaking change. Cites to today's code are to the `next` branch this document was committed on.

## The model in five lines

1. Every fact a reader sees has one home: a structured field, or a **claim**: one sentence, one bound quote, and a code where a code fits.
2. A function of an institute, the role of a related body and a state's lead development are all claims, in one `claims[]` list per record.
3. Summaries, the closest body's explanation, related-body role text and "How we checked" are generated; authors write claims, codes and `check.log`, never these texts.
4. Negative findings come only from `check`, worded with their date; no claim may state one.
5. Each quote carries the date it was last found in its source; a claim whose source fails long enough leaves the summary.

What a record shows is one rule for every state (section 3). How often a source is re-read is internal and never changes what a record shows.

## 1. Data shapes

### Authored

A claim sits in `jurisdictions[].claims[]` or `institutes[].claims[]`:

| Field | Kinds | Meaning |
| --- | --- | --- |
| `id` | all | `claims-` plus a new UUID hex; permanent, never reused. `claims` joins `ID_COLLECTIONS` (`scripts/references.py:20-31`), so excerpts bind it by identity. |
| `kind` | all | `function`, `development` or `fact` ([kinds](#claim-kinds)). |
| `code` | function, development | A code from `dataset.vocabularies.function` or `.development`; none for `fact`. |
| `basis` | function | `mandate` (a founding, legal, plan or announcement text assigns it, or states it in the present tense as the body's role; a recommendation does not assign: owner, 8 December) or `activity` (a text shows it done; for an institute, work that exists: a named piece of work or programme, or work the text reports as done). Evidence of both is two claims. |
| `body_id` | function on a jurisdiction | The `related_bodies` id the claim is about. A function claim on an institute is about the institute and has no `body_id`. |
| `text` | all | One sentence saying no more than its quote. For a development, the clause that completes the one generated sentence of pattern 3 (lower-case start, no date). |
| `act`, `date` | development | Who did what to which instrument ("the government adopted the national AI strategy to 2030") and the act's date. |
| `source_ids` | all | The sources behind the claim. Its quotation comes from one of them; on a function claim others may stand beside it, listed in `citations.display`, and the page shows them all at the sentence. |

Binding is as for any field today: an excerpt's `supports` names the leaf by stable selector, for example `["jurisdictions", {"id": "SI"}, "claims", {"id": "claims-…"}, "text"]` (authored form, `scripts/references.py:193-198`), published as an RFC 6901 pointer (`schema/aisi.schema.json:2354-2363`). Required leaves: `text` (exactly one excerpt), and for a development `act` and `date`.

Other authored additions:
- `check.log`: `[{date, text}]`, our search and reading notes ("Searched in Slovenian and English.", "The national gazette blocks automated readers."). It is the only home for the search log; it states nothing about the world.
- `check.functions` (institutes only): `{date, codes}`, the function codes the institute was coded against and when. This is the record of the search behind every "not found".
- `outputs[].functions` (institutes only): the function codes the output shows, judged on its bound text against section 2; `[]` means none, with the reason in `outputs[].functions_note`. Every output is judged: validation refuses one without the list, or with an empty list and no reason. `uv run --locked scripts/function_gaps.py [--json]` reports credited outputs showing a function without a live activity entry, and live activity entries whose bound text source belongs to a reviewed output that omits their code. On data that has not passed validation, an output without the list falls back to its type for the first direction only. It reports a function whose earliest credited work or signed agreement is older than its first dated entry, which is when `since` is withheld; an agreement is not held against it where a live entry's source is also quoted for the agreement's `state`. Validation refuses an active function without a `since`. It also reports an institute with a signed agreement with a foreign government or institute (an `agreements[]` entry with state `signed` and counterparty type `government` or `institute`) but no live `international_cooperation` activity entry; an empty cell can be the right result, so the line asks for a look, not an entry. Every build includes the counts and disagreements in its release warnings; they never fail a check. The pure report function uses the supplied claims' `expired` flags (absent means live); the CLI publishes the authored data first to apply the tracked re-read states, and the build uses its published data.
- `lead` (true) on one role claim of the closest body: the claim pattern 2 quotes (section 3). Its `text` names the speaker and carries the English of its bound quote in quotation marks.
- `designation_step` on an AI Act authority whose `designation_state` is `proposed`: `{text, date}`, the latest formal step of the bill or draft ("bill tabled"), bound to an excerpt (bills rule, section 3).
- `closest_body.body_id`: the `related_bodies` id of the closest body, so its function claims attach; `closest_body.gap` gets a required excerpt (the act it concerns for `remit`, the body's own text for `designation`).
- `dataset.vocabularies.function` and `.development`: code → `{label, definition}`, function codes also `group` (as decided on 14 November), `short` and `summary`, plus `deprecated: true` and `replaced_by: [codes]` on a retired code. The function's `summary` is the short reader's sentence under it in an expanded grouped row; `definition` stays the coding rule, shown on hover in the grid and in How this is coded.
- `dataset.provisional`: the fields and vocabularies that may still change in a minor version (below).
- `anchors` (optional) on any excerpt: a list of one to three spans `{text, kind, gloss?, language?, source_id?}`, each verbatim and at most 500 characters (owner, 15 November; the quote keeps its 300), that together name the institute or body the quote is about, as legal quoting adds a bracketed referent and a pinpoint. A span comes from the same saved copy as the quote unless its `source_id` names another source (below). `kind` is `definition` (the clause that defines a short name, "... ('the Office')"), `heading` (a heading or list lead-in that governs the quoted item), `provision` (an article or section title) or `membership` (the sentence that says a unit, department, lab or programme belongs to the body); from the quote's own copy, at most one `definition` or `membership` and at most one `heading` or `provision`. Two is the cap there because the chain has at most two links: one from the quote to its governing lead-in or provision, one from a short name or a unit to the body. A longer chain means the excerpt should be widened, or the claim waits.
- An anchor from another saved copy (owner, 15 November, R3: "Yes, when a public text states the link"; functions only, section 2): at most one per excerpt, in addition to the two above, with `source_id` set to the source whose saved copy holds it. It is a `definition` or a `membership`, never a `heading` or `provision`, as a heading governs only the text below it in its own document. The named source must be cited by the same record (in the `source_ids` of the claim the excerpt supports or of its record) and have a saved copy (`snapshot`); otherwise the build fails. A `source_id` naming the excerpt's own source is an error (leave it out), so a same-copy heading cannot skip the placement check. Example: a lab's page says what the lab does, and the institute's own page says "the lab is part of the institute"; the second sentence is the lab quote's `membership` anchor, with the institute page's source id. Two spans are needed when the heading itself uses a short name: Article 3(1)(c) of the decision establishing the AI Office, "monitoring the emergence of unforeseen risks stemming from general-purpose AI models", takes the `heading` "The Office shall perform the following tasks stemming from the forthcoming Regulation" and the `definition` "The European Artificial Intelligence Office (the ‘Office’) is established." A non-English span has its own `gloss`, judged by the span's own `language` where given, else by the language of the source whose copy holds it. Anchors have no URL of their own and do not change the excerpt's identity; the page shows an anchor from another copy with that source's title. Downloads and the API carry them from 1.1.0; the page shows the anchors wherever a claim's quote is shown, so a reader sees every span. Owner, 14 November ("Yes, build the anchor field"); see the attribution rule (section 2).

**A migrated record** is a jurisdiction whose authored input has no `summary`. In it `summary`, `notes`, `related_bodies[].role`, `closest_body.note` and its institute's `none_disclosed` funding descriptions are generated and may not be authored; every remaining free-text leaf of the record and its institute (`mandate`, field `notes` and `description`) carries a bound excerpt. A `none_disclosed` funding description comes from its structured `coverage`, with the wordings in `scripts/summaries.py`; it stays required in the published schema. A record with an authored `summary` is legacy and builds as today. After 1.2.0 the authored schema refuses `summary` (item 21).

### Published

All new fields are additive; every existing field keeps its name, type and CSV column.

- `summary`, `notes`, `related_bodies[].role`, `closest_body.note`: same names and types (`schema/aisi.schema.json:757-760, 780-782, 932-934`), values generated for migrated records. `summary` stays required (`schema/aisi.schema.json:660`); the CSV columns stay (`scripts/build.py:650-651, 921`). They join the derived fields in `authored_schema` (`scripts/references.py:205-215`).
- `claims[]` as authored, plus generated `reread` `{state, last_found, since}` (the worst of its required leaves, section 4) and `expired` (true when the claim has left the summary).
- `sources[].excerpts[].reread` `{state, last_found, since}`: per quote.
- `institutes[].functions[]`: one row per current code, in vocabulary order: `{code, value, claim_ids, since, newest}`, `value` one of `mandate`, `activity`, `both`, `not_found`, `not_coded`. From 1.1.3 (owner, 24 November 2026, "Keep all, show since + newest"), `claim_ids`, `since` and `newest` are generated from each claim's date (section 2, Current evidence); their order and nulls are in the schema descriptions. The page shows since and the newest entry with each active function, and lists the three most recent activity entries with the rest folded as "{n} earlier".
- New tables `functions.csv` (one row per institute and code) and `claims.csv` (one row per claim, with `reread_state` and `last_found`; without it a CSV user would see body roles and developments only as generated prose). A new code adds rows, never columns.

**Not found and not coded.** For an institute and a current code: a claim gives `mandate`, `activity` or `both`; no claim and the code in `check.functions.codes` gives `not_found`; the code not in that list gives `not_coded` (for example every institute, the day a code is added). Related bodies are not coded against the whole list, so for them only claims are published and an absent code means nothing. A cell the two readers dispute is decided by a third read from the full passage (section 5; owner, 15 November, R2: "Adjudicate from the full passage", replacing the decision of 14 November that such a cell gets no claim): it gets a claim or `not_found` on that decision. Only a cell the third reader marks unresolvable gets no claim (`not_found`) and a question in that institute's confirmation request.

**Status blocks.** The functions display groups institutes by status, each block headed by the status word from the one mapping the page uses (owner, 19 December, in place of "not yet established", item 13).

**Provisional and retired codes.** `dataset.provisional` lists `institutes[].functions`, `institutes[].outputs[].functions` with `functions_note`, `vocabularies.function` (which holds the role codes too) and `vocabularies.development`; the `claims[]` shape itself is not provisional. While listed, their codes may be added, split, renamed or removed in a minor, with a changelog line and `replaced_by`. A retired code stays in the vocabulary with `deprecated: true` and `replaced_by`, is never reused, may not be used by a claim or in an output's `functions`, and gets no `functions[]` row. README.md:48, docs/release.md:7, AGENTS.md:40 and `scripts/agent_files.py:173` each gain "except fields and vocabularies listed in `dataset.provisional`" (item 12). The list leaves provisional when the owner signs it off.

### Worked examples

Real records; new ids are fresh UUIDs; excerpt texts are verbatim from the cited private copies.

**A function: UK AISI tests models.** Authored, in `institutes[gb-aisi]`:

```json
{
"claims": [{"id": "claims-3f271759be5d4ae9bef2ea6015a0d1ec", "kind": "function", "code": "model_testing",
            "basis": "activity", "text": "With the US institute, it ran a joint pre-deployment evaluation of Anthropic's latest model.",
            "source_ids": ["us-claude35-2024"]}],
"check": {"…": "…", "functions": {"date": "2026-11-14", "codes": ["model_testing", "…all 18…"]}}
}
```

The existing `us-claude35-2024` excerpt "The U.S. Artificial Intelligence Safety Institute (US AISI) and the UK Artificial Intelligence Safety Institute (UK AISI) conducted a joint pre-deployment evaluation of Anthropic’s latest model" gains the selector `["institutes", {"id": "gb-aisi"}, "claims", {"id": "claims-3f27…"}, "text"]`. Published `functions[]` includes `{"code": "model_testing", "value": "activity", "claim_ids": ["claims-3f27…"]}` and, with no foresight claim (round 4: not found), `{"code": "foresight", "value": "not_found", "claim_ids": []}`. A new code added later reads `not_coded` until the UK is coded against it. By hand: one sentence; one excerpt on `text`; code current; basis allowed for a function; no `body_id` on an institute; meets the test "ran or commissioned tests of AI models that a text reports in enough detail to show real tests" (the quote names the UK institute as doing it, says what kind of test it was and identifies the model by developer and release; the same source's title names it), so activity. The institute's own "we rigorously test leading AI systems" would not do: it gives no detail of the tests.

**A body role with a gap: Poland's NASK centre.** Authored, in `jurisdictions[PL]`:

```json
{
"claims": [
  {"id": "claims-e0228007a6d742798ba085b873fc1e98", "kind": "function", "code": "research", "basis": "activity",
   "body_id": "related_bodies-8e2bf69316145732aea04a2f9bbd82eb",
   "text": "It says it does \"research on the security, explainability, and interpretability of fundamental models\".",
   "source_ids": ["pl-r8-research-teams"]},
  {"id": "claims-9af9576c5e7c45198d8ea7fba5891114", "kind": "function", "code": "evaluation_methods", "basis": "activity",
   "body_id": "related_bodies-8e2bf69316145732aea04a2f9bbd82eb", "lead": true,
   "text": "It says it develops \"methods for generating, analyzing and auditing models\".", "source_ids": ["pl-r8-research-teams"]}],
"closest_body": {"name": "NASK AI Safety Research Centre", "stage": "exists", "gap": "remit",
                 "body_id": "related_bodies-8e2bf69316145732aea04a2f9bbd82eb", "source_ids": ["pl-nask", "pl-r8-resolution130", "pl-r8-research-teams"]}
}
```

Bindings: "research on the security, explainability, and interpretability of fundamental models" → first `text`; "We develop methods for generating, analyzing and auditing models" → second `text`; Resolution 130's "zbudowanie wokół Ośrodka Badań nad Bezpieczeństwem Sztucznej Inteligencji organizacji" (building an organisation around the centre) → `closest_body/gap`, the government act that concerns the body without assigning it evaluation; "w NASK powstał Ośrodek Badań nad Bezpieczeństwem Sztucznej Inteligencji." → `name` and `stage`, as today. Generated: the body's `role` is the two texts and `closest_body.note` the one the summary does not quote; the summary is pattern 2 (section 3), quoting the claim marked `lead`. Both texts name their speaker, because the source is NASK's own page. Today's hand-written note, with its several facts and our negatives, is gone: the OpenAI agreement and the AITAS lab become further claims if kept, and "not a government assignment" is the gap code. The excerpts that bind today's `summary` and `closest_body/note` are rebound to the claims, and in a migrated record the required closest-body leaves become `name`, `stage` and `gap` instead of `note` (`scripts/method_checks.py:39-42`). By hand: both claims name an existing body id; codes are function codes allowed for bodies; each `text` has one excerpt; `gap` has its excerpt; no `text` states an absence.

**A lead development: Slovenia's strategy.** Authored, in `jurisdictions[SI]`:

```json
{
"claims": [{"id": "claims-e5ef5cd2a96443e88c374befa55b7c68", "kind": "development", "code": "testing_duty",
            "date": "2026-03-05", "act": "the government adopted the national AI strategy to 2030",
            "text": "plans national safety-test procedures for algorithms",
            "source_ids": ["si-gov-novice-2026-03-05", "si-nsai2030"]}]
}
```

New excerpts (neither source has one today): on `si-gov-novice-2026-03-05` (published 2026-03-05), "Vlada Republike Slovenije je na današnji seji sprejela Nacionalno strategijo za umetno inteligenco do leta 2030 (NsUI 2030)." with gloss "At today's session the Government adopted the National AI Strategy to 2030." → `act` and `date` (a primary source published on the act's date carries that date, rule of 14 November); on `si-nsai2030`, "Introduction of national procedures and safety tests for the review, testing and updating of algorithms, along with response mechanisms for cases of violations, bias or misuse of AI systems." → `text`. Generated pattern 3: "On 5 March 2026 the government adopted the national AI strategy to 2030, which plans national safety-test procedures for algorithms." By hand against the level 2 bar: domestic primary sources (origin SI, government); an adopted act; dated within three years of `check.last_checked` 2026-10-16; plans testing of AI systems; one development in the record; no status.

## 2. Code lists (proposals)

Each code has a one-line test a reviewer applies to the bound quote. Owner wording; all provisional.

### Claim kinds

| Kind | Where | Test |
| --- | --- | --- |
| `function` | institutes; related bodies via `body_id` | The quote shows the body doing, or being assigned, what the code's test names. |
| `development` | jurisdictions without a status, at most one | The quote is the act itself and the act passes the level 2 bar (section 3). |
| `fact` | jurisdictions with a status, and institutes | A quoted fact with no field and no code (Germany's "first phase", Spain's first team by the end of 2026). Shown in the record's list, never in the summary. |

### Functions (18 codes: round 4 wording, plus two added on 14 November)

General rules (round 4 brief R1-R7, abridged): being hosted inside a ministry, a committee seat or one staff member's role never meets a test; conditional wording ("may include", "will explore") is not a mandate; nor is a recommendation ("should", "suggested functions", "provide resources to the institute to ..."): a task stays a mandate only where a text assigns it or states it in the present tense as the body's role (owner, 8 December); work counts only where the text names the body as doing, leading, hosting, chairing or coordinating it; residual research last.

**Current evidence** (owner, 24 November, "Keep all, show since + newest"; this wording is the hub's, to be confirmed by the owner on the preview). We keep every entry. When an institute publishes newer work on a function, we add a new entry and leave the older ones in place. The page shows the newest entry first. 'Active since at least' is the date of the oldest dated entry. An entry is dated by the publication date of its source, or, where that source reports an agreement, by the day of the agreement, signed or announced, so that one act has one date on the page (hub, 22 December; `claim_checks.agreement_days`). So work done before that date cites the earliest source that reports it, in the existing entry or in a separate activity entry (hub, 9 December). The page leaves that date out when we know of older work that has no entry yet.

**Wording** (owner, 24 November). An entry says what the institute does, or what task it was given. A function or fact entry is a full sentence with its subject ("It is to evaluate ...", "It published ..."), which may follow an introduction ("Under the government's 2027 budget proposal, it is to ..."), never one that starts with the verb (owner, 16 December). It does not say who reports this. The source mark next to the entry shows who published it. There are two exceptions. If someone other than the publisher is speaking, the entry names that speaker. If an entry reports work as done but names no instance of it, the entry starts with 'It says', because we have no concrete example that confirms it; an entry that names the work or programme states it plainly. A task that rests only on the institute's own description page, the page its record gives as its website, also starts with 'It says' (owner, 25 November).

**Activity and empty cells** (owner, 25 November). An institute's activity entry shows work that exists: either a named piece of work or programme, or work the text reports as done. A description of what the institute is for, focuses on or plans to do is not activity, whoever publishes it. Tense is a cue, not the test: "has conducted workshops" reports work done, while "focuses on", "examines issues such as", "monitors", "serves as a platform" or "develops tests" describe a remit. When the sources hold no such work, there is no activity entry ([the staff question](#5-checks)). Where a function test also accepts a text that describes or tasks the institute, such as risk monitoring's "a text describes it as monitoring or tracking AI capabilities or risks on an ongoing basis" or a test's "a text tasks it", that clause shows the institute has the task: the entry's basis is mandate, never activity. A related body keeps the closest-candidate rule, under which a self-described function can count.

**Attribution** (owner, 14 November). A quote counts as being about the institute or body when it names it, or when its excerpt's `anchors` name it: verbatim spans from the same saved copy (or, for functions, a link from another copy, below), namely the clause that defines a short name, the heading or list lead-in that governs the quoted item, or the title of the article or section it sits in. A short name ("the Office", "Das Institut") names the institute only through a `definition` anchor, and only in the institute's founding text or the government's own text about it. So a lead-in or provision that uses a short name attributes the quote only together with the `definition` anchor for that name from the same copy (for functions, also from another copy the record cites, below); a lead-in that names the institute in full needs none. An anchor from another document counts only for functions and only as the recorded link below; for status and every other claim a quote cannot borrow its referent from a second source. Who speaks is a separate rule: an institute's own "we will" page is not a mandate, with or without anchors. Examples from step D: Article 3(1) of the Commission decision establishing the AI Office (two anchors, section 1); the items under "Serán funciones del Instituto" in Spain's plan.

**Own names and country names** (owner, 25 November). The `definition` rule above covers generic names ("the Office", "Das Institut", "the AISI") in founding or government texts. An institute's own name or acronym (CAISI, J-AISI, Korea AISI) in its own publications, in a network report's contribution heading ("Contributed by Korea AISI"), or as a document's byline or author line (the cover of NIST AI 800-1) identifies the actor and needs no `definition` anchor. In a network report, a country name ("France ran a variation of the test") counts for that country's institute only when the same report, or its list of participants, names that institute as the country's participant; a contribution heading counts only for the section it governs.

Two hub defaults from the real copies, for the owner to confirm:
- A `definition` anchor is an explicit defining clause, or the document's first introduction of the body by its full name when the document speaks of no other body the short name could mean. In the German ministries' announcement, "richten das AISI Deutschland in Berlin ein" is the definition for a later "Das Institut ...". The commit review checks the "no other body" condition against the copy, as it checks that a heading governs its quote. There is no distance limit; the verifier reports the distance.
- A page being about the institute is not attribution. A lead-in that does not name the institute ("Zu den Kernaufgaben zählen insbesondere:" on the BSI's page for AISI Deutschland) attributes its items only through recorded text: the excerpt is widened to hold the lead-in and the item as one contiguous span, and anchored with a `heading` that names the institute, such as the page's main heading or title line. A page title counts as a heading only when it is in the verifier's text view of the copy.

A second route, a builder proposal from the BSI copy, also for the owner to confirm: the `heading` anchor is the lead-in together with the sentence immediately before it, when that sentence is in the same paragraph, names the institute as its subject, and the lead-in's tasks or functions are that subject's ("Das AISI Deutschland bündelt technische, strategische und sicherheitspolitische Expertise in einer zentralen Einrichtung. Zu den Kernaufgaben zählen insbesondere:"). The item's excerpt then need not include the lead-in. If neither route has a span in the copy, the claim waits.

**A link a public text states** (owner, 15 November, R3: "Yes, when a public text states the link"; for functions only, never for status). A quote is also about the institute when a public saved copy states the link that ties it to the institute:
- work of a unit, department, lab or programme counts for the institute when a saved copy says that unit belongs to it (a `membership` anchor);
- a parent organisation's or host's text about the institute counts as about the institute;
- a heading higher up that names the institute governs the items of the sub-sections below it when no heading in between names another body (a parent heading: a `heading` anchor that ends before the quote, which the verifier already accepts; the commit review checks that no heading in between names another body);
- a `definition` of a short name, or the statement of a unit's membership, may come from another saved copy cited by the same record (section 1).

The link is recorded as an anchor, with the `source_id` of the copy it is found in when that is not the quote's own, so it stays checkable: at most one such anchor from another copy, in addition to the two from the quote's own copy. The chain is still at most two links: the quote to its heading, and the heading or unit to the institute. A heading that uses a unit's short name, that name's `definition` from the same copy and the unit's `membership` from another copy fit the anchor limits; whether resolving the short name counts as a third link is a hub default awaiting the owner: allowed, as R3 allows the anchor from another copy in addition to the two.

| Slug | Label | Test |
| --- | --- | --- |
| `model_testing` | Model testing | It ran or commissioned tests (evaluations) of AI models that a text reports in enough detail to show real tests (how many, of what kind of model or test, or by what method), or a text assigns it testing AI models or systems. Tests for one application or field count only when they test AI risks or safety. |
| `evaluation_methods` | Evaluation methods and tools | It develops or publishes test methods, benchmarks, protocols or software; running existing benchmarks is model testing. Work for one application or field counts only when it tests AI risks or safety. |
| `research` | Research | It conducts or funds research on AI safety or security, or on a named AI-risk topic or programme, or a text gives it that task, and the work meets no other test. Research on AI in general does not count. |
| `standards_guidance` | Standards and guidelines | It publishes standards, codes or guidance addressed to AI developers, providers or deployers, or a text gives it the task of developing AI standards, codes or guidance, with or without a named addressee. Rules only for its own staff or only for the government's own use, and only helping with others' texts, do not count. |
| `regulatory_enforcement` | Rule enforcement | It enforces AI rules itself: investigates, sanctions or holds legal powers over providers. |
| `regulatory_support` | Regulator support | A text gives it a role supporting regulators or the implementation of AI regulation. |
| `risk_monitoring` | Capability and risk monitoring | It reports regularly on what AI can do or what risks emerge (a periodic, numbered or continuing series, or a monitoring mandate), or a text describes it as monitoring or tracking AI capabilities or risks on an ongoing basis; one paper does not count. |
| `foresight` | Foresight | It publishes, or is tasked with, explicit forecasts, scenarios or early-warning indicators about future developments; threat models of current misuse do not count. |
| `policy_advice` | Policy advice | It advises government or parliament on AI policy or legislation, or a text tasks it to: advice, recommendations, options or policy research addressed to them, published or not; general reporting on capabilities and risks is risk monitoring, and support for rules already in force is regulator support; the addressee may be implied when a government text tasks a government body. |
| `incident_response` | National incident role | It holds a standing national role, without an end date, in collecting, reporting or responding to AI incidents. |
| `international_cooperation` | International cooperation | It takes part for its jurisdiction in international networks, joint testing or agreements with foreign counterparts. A text that tasks it to work with foreign counterparts gives the task (mandate); an example (activity) needs a named network, joint test or agreement (owner, 25 November). |
| `convening` | Convening | It hosts, chairs or coordinates a national consortium or standing partnership, or is designated the national hub or contact point. |
| `capacity_building` | Capacity building | A named programme or mandate clause builds named kinds of domestic organisations' ability to understand, evaluate or safely use advanced AI. |
| `talent` | Talent | It trains, educates or funds people outside its own staff, or a text tasks it with nurturing talent; education or training confined to its own staff does not count. |
| `adoption` | Adoption and competitiveness | A text gives it a role in promoting AI uptake, commercialisation or the domestic industry. |
| `public_access_continuity` | Access and continuity for public bodies | It secures access to frontier models or compute for other public bodies, or assesses the jurisdiction's dependence on frontier AI. |
| `certification` | Certification and conformity | It certifies AI models, systems or products, or assesses their conformity with rules or standards, or a text tasks it to; testing done to certify or assess conformity is this code, not model testing. |
| `sandbox` | Regulatory sandbox | It runs, or a text tasks it to set up or run, a regulatory sandbox where AI is developed or tested under a regulator's supervision. |

**Coding the application-or-field condition** (`model_testing`, `evaluation_methods`; owner, 28 November). Judge the condition, both the field and whether the work tests AI risks or safety, by the work reported (its source and title too), not by the quote alone. A text that assigns testing, or such methods work, without naming an application or field meets the condition. A language is not a field. Examples that fail unless they test AI risks or safety: a clinical chatbot comparison, a speech-recognition benchmark, a medical benchmark.

Groups (hub default, provisional until the owner's final sign-off of the list; from the code list of 13 November, without the "AE extension" reader label): Testing and science (`model_testing`, `evaluation_methods`, `research`); Rules (`standards_guidance`, `regulatory_enforcement`, `regulatory_support`, `certification`, `sandbox`); Informing government (`risk_monitoring`, `foresight`, `policy_advice`, `incident_response`); Ecosystem (`international_cooperation`, `convening`, `capacity_building`, `talent`, `adoption`, `public_access_continuity`).

Codes 17 and 18 were added on 14 November, so that one list serves institutes and related bodies alike (the owner's decision on item 2). Their place beside the two regulatory codes: running a sandbox or certifying is coded as `sandbox` or `certification`, not as `regulatory_enforcement` or `regulatory_support`; one quote carries two codes only when it meets both tests on its own words (for example "market surveillance and the regulatory sandbox"). Designating or notifying conformity-assessment bodies stays `regulatory_support`. Before the list is called tested, the two new codes need the short panel test on the six coded institutes (12 cells), as for any wording change; after that the evidence standard applies. The `policy_advice` test follows the owner's wording of 16 November, fitted to the one-sentence house form with both exclusions retained, and his later ruling that day on an implied addressee; the `talent` test is his rewording of the same day. The condition on `model_testing` and `evaluation_methods` follows his ruling of 28 November that both count only work on AI risk or safety, or on general-purpose models, for institutes too; on 28 November he chose a short public definition, with the coder's detail kept in the coding note above.

A related body's role code is simply a function code; there is no separate role list and no body-only code. The difference between an institute and a near miss stays in the status rule (`qualifying-body`), which reads in function terms: certification, a sandbox, enforcement or support of regulation, alone or together, do not qualify a body. An AI Act authority's role claim is usually `regulatory_enforcement`, with the sector limit in its `text`; its AI Act roles stay in `authority_roles`.

Not in the list, pending the AE team's replies (by 20 November): evaluator qualification and accreditation. If added, it is one more code; every institute reads `not_coded` until coded.

### Gap codes (closest body)

The two of today, unchanged (`schema/aisi.schema.json:1170-1175`; rule `closest-candidate`); no new code is needed. Pattern 2 does not print the gap; it stays in the data and in the review of each closest body:

| Code | Meaning | Test |
| --- | --- | --- |
| `remit` | a government act concerns the body but gives it no qualifying role | A quoted government act creates, funds, plans, proposes or recognises the body, and no quote assigns it a qualifying role. |
| `designation` | the body does qualifying work without a government act concerning it | The quotes show qualifying work, self-described or documented, and no government act concerning the body is cited. |

### Development codes

| Slug | Label | Test |
| --- | --- | --- |
| `public_body` | Named public body or programme | The quoted act creates, funds or assigns a named public body or national programme for AI. |
| `testing_duty` | Testing duty | The quoted act requires or plans testing, assessment or certification of AI systems. |

One code per limb of the level 2 bar, so every act that passes the bar has a code by construction; an act that meets both limbs is coded `testing_duty`, the closer one to the tracker's subject. A looser bar would add codes; the list is provisional.

## 3. What a record shows, and the six patterns

### The rule, the same for every state

A state without a status shows, in this order: the finding; the closest body, if the existing `closest-candidate` rule gives one; AI Act authorities; other related bodies that have at least one role claim; and at most one lead development. Testable form:

1. A jurisdiction without a status has at most one `development` claim and no `fact` claim.
2. A related body requires `source_ids` in a Europe-scope record; AI Act authorities require them in any scope. In a migrated record, a related body is published only with at least one role claim or an AI Act `kind`; the closest body is exempt from the role-claim requirement and then shows its name only.
3. A development passes the level 2 bar: a quote from a domestic primary source (government, parliament, gazette, or a public body acting under a government act) for an act in force or an operating body, dated within three years before `check.last_checked`, that creates, funds or assigns a named public body or national programme for AI, or requires or plans testing, assessment or certification of AI systems. Drafts, bills, announcements and strategies naming neither fail. The build enforces the source type and origin and the three-year window; the reviewer judges the rest.
4. No region, priority or re-read cadence enters this rule.
5. Bills and other drafts (owner, 14 November): the text states the latest formal step with its date ("tabled on 24 September 2026", "rejected in committee on 4 November 2026"); it never says that a bill "proposes" something, or that it is "dead", unless a quoted vote or withdrawal supports it. This applies to claim texts and a development's `act` (review), and to generated wording: a body's stage `proposed` and an authority's `designation_state` `proposed` hold only while the latest quoted step is pending, and pattern 4's proposed form names that step from `designation_step`.

### The patterns

Words in braces are fields; nothing else varies. A state without a status gets pattern 1, then the first of 2, 3, 4 that applies. A state with a status gets 5, and 6 when it has an institute with a `mandate_short` (NL and SE have none).

| # | Pattern | Fields |
| --- | --- | --- |
| 1 | No qualifying institute identified as of {month}. | `check.last_checked` |
| 2 | Closest body: {name}. {lead claim text}. For a body that does not exist yet: The closest body is the planned {name}. We found no sign that it has been set up. (proposed: The closest body is the proposed {name}. We found no sign that the proposal has been adopted; under study: The closest body is under study: {name}. We found no sign that the plan has been carried out) {lead claim text}. The stage is the body's, not our choice of the body (owner, 17 November and 23 December). | `closest_body` name and stage, its `lead` role claim |
| 3 | On {date} {act}, which {text}. | the development claim |
| 4 | {body} is {state}'s AI Act {roles}. / {body} is proposed as {state}'s AI Act {roles} ({designation_step text} on {date}). / {body} is listed as {state}'s AI Act {roles}, but no national designation is confirmed. Then " It is one of {n} AI Act bodies recorded for {state}." when the state has more than one; n is a word from one to nine and a figure from 10 (owner, 17 November). The line names its state and no place on the page, as it is reused in the map record, downloads and API (owner, 1 December). | the AI Act authority holding the single point of contact, else the most roles, ties by name; `designation_state`, `authority_roles` |
| 5 | {short name}, set up on {established}, is {legal form} ({host} for a unit): the form and host are today's, never the set-up's (owner, 1 December). / {Status} since {status_since}: {event short}. | institute, status event `short` (`scripts/build.py:805`) |
| 6 | It is tasked with {mandate_short, first letter lower-case}, for an established institute; The institute would be tasked with {mandate_short, first letter lower-case}, below established (owner, 8 December), where "It" would read as the status event (owner, 1 December). `mandate_short` states only assigned tasks as an -ing phrase (owner, 3 December; recommendations excluded, owner, 8 December), so it needs no modality; whether the institute is established is shown by the page's mark (owner, 8 December). | `mandate_short` |

Fixed in the patterns, from the first run on real data: the host in brackets avoids "within Cabinet Office" without an article; authority names come first; the event `short` loses its own full stop. Pattern 2 is the owner's choice of 14 November: the stage prefix where the body does not exist yet, the name, and one attributed quote of what the body does, which is the officials' near-miss explanation (item 17). It gives no reason why the body is not counted; that is said once, where the page states what qualifies, and the line links there. The generated `closest_body.note` is the body's role sentences other than the one pattern 2 quotes, so the page does not say the lead twice (hub default of 15 November, awaiting the owner); the body's `role` keeps all of them. When none is left, the note is the body's name as a sentence (hub default, so the published `note` stays non-empty without a schema change), and the page shows no note that is only the name. A pattern drops out when the quotes behind its fields have expired (section 4) and the next applies; patterns 1 and 5 never drop, and pattern 2 keeps an expired lead claim, marked, as section 4 says.

**Which quote, and how it reads** (owner, 14 November). The lead claim is the body's role claim closest to model testing, whoever says it: `model_testing`, then `evaluation_methods`, `certification`, `sandbox`, `risk_monitoring`, `foresight`, then the rest in list order; review checks the choice. Its `text` always names the speaker ("It says it", "the ministry reports", "the approved national project says"), so a self-description reads as one. The line shows the English in quotation marks: the excerpt's gloss, or the excerpt itself when it is in English. The original-language quote is in the data and on hover. A body with no role claim gets the stage prefix and name only.

The eleven closest bodies, from excerpts already in the data (claims and `lead` marks to be authored at migration; hover text after the line):

| | Line after the finding | Lead claim, source | Note |
| --- | --- | --- | --- |
| PL | Closest body: NASK AI Safety Research Centre. It says it develops "methods for generating, analyzing and auditing models". | `evaluation_methods`, mandate (a self-description naming no output), `pl-r8-research-teams` (English original) | the government text (Resolution 130) is vaguer; the rule prefers the claim closest to testing |
| SK | The closest body is the planned AI CyberLab. We found no sign that it has been set up. The approved national project says it "will test the platform and models". | `model_testing`, mandate, `sk-r6-cyberlab-project-approval`; hover "bude testovať platformu a modely" | |
| CY | The closest body is the proposed European AI Certification Lab. We found no sign that the proposal has been adopted. The draft national AI strategy names "A sandbox for pre-certification of high-risk and foundation models". | `certification`, mandate, `cy-r4-draft-ai-strategy-2032` (English original) | the draft has since been adopted (10 November): stage and source go stale, handled by section 4 and the data fix |
| CN | Closest body: China AI Safety and Development Association (CnAISDA). A Tsinghua research centre reports that it will continue advancing "frontier AI safety evaluation research". | `research`, mandate, `cn-ciss-frontier-dialogue-2026`; hover "前沿人工智能安全领域的评估研究" | the source names the "China AI Development and Safety Research Network", which the record identifies with CnAISDA |
| TW | Closest body: AI Product and System Evaluation Center (AIEC). The Ministry of Digital Affairs reports that its "initial LLM evaluation items cover ten areas". | `evaluation_methods`, activity, `tw-moda-aiec-2023`; hover "建立語言模型(Large Language Model, LLM)的初步評測項目" | a status question, with the data session. Its 2026 evaluation results name no tested model, so they cannot carry `model_testing` |
| ID | Closest body: AI Safety Institute Indonesia (AISII). | none: "Evaluates AI behavior in Bahasa Indonesia and local languages" (`id-aisii`) meets no function test, as it names no tested model | name only until a quote meets a test |
| TH | Closest body: AI Governance Practice Center (AIGPC), ETDA. ETDA says it "plans to work with Singapore to develop test prompts". | `evaluation_methods`, mandate (ETDA's own announcement), `th-etda-aigpc-2027`; hover "ETDA เตรียมร่วมกับประเทศสิงคโปร์พัฒนาชุดคำสั่งทดสอบ" | a status question, with the data session. The "Ethical LLM" test names a model category, not a tested model, so it cannot carry `model_testing` |
| KZ | Closest body: Kazakhstan AI Safety Institute (KAISI). It said it was building infrastructure "to develop and test risk mitigations". | `research`, activity, `kz-kaisi` (English original; archive copy) | the source is gone (domain removed by 2 November): `source_gone` under section 4 |
| PA | The closest body is the planned Instituto Nacional de Ciberseguridad (INC). We found no sign that it has been set up. The adopted national AI strategy plans for it to "monitor adversarial attacks against national AI models". | `risk_monitoring`, mandate, `pa-gaceta-30592a`; hover "monitorear ataques adversariales contra modelos nacionales de IA" | |
| AE | Closest body: National AI Test and Validation Lab. A joint government release says it is to help "UAE government entities and private sector organizations test, validate and certify AI models, agents and applications for security, safety and trustworthiness". | `certification`, mandate, `ae-zawya-2026` (English original, read via an aggregator) | |
| MZ | The closest body is the proposed Centro Nacional de Testes, Avaliação e Auditoria de IA / Sandbox Regulatório Nacional de IA. We found no sign that the proposal has been adopted. | none yet: the draft's aim "Desenvolver capacidade nacional de avaliação de modelos importados, abertos, proprietários" (`mz-enia-draft-2026`) is not assigned to the centre in the quote | name only until an excerpt ties a function to the centre |

"How we checked" (`site/index.html:1533-1550`) is built from `check.searches` and `check.log` instead of `notes`; the page's finding regex (`site/index.html:1316`) learns the "as of {month}" opener.

### The 32 Europe-scope lines

Generated by a throwaway script from the fields on `next` when this was written, patterns 2 and 3 written by hand where the claims do not exist yet. All checks are dated October 2026 today; the month moves with each re-check.

| | Line | Note |
| --- | --- | --- |
| GB | UK AISI, set up on 2 November 2023, is a unit within an existing body (Cabinet Office). It tests frontier AI models for security and safety risks. | |
| FR | INESIA, set up on 31 January 2025, is a network of existing bodies. It builds public expertise in evaluating and securing advanced AI, and supports AI Act implementation. | |
| DE | AISI Deutschland, set up on 31 August 2026, is a network of existing bodies. It analyses leading AI models, especially their cyber capabilities and risks. | "first phase" becomes a `fact` claim |
| ES | Planned since 21 September 2026: IA360 plan commits to an AI Security Institute within AESIA. The institute will evaluate the most advanced models before and after deployment. | first team by end of 2026: `fact` |
| NO | Proposed since 7 October 2026: Budget proposes NOK 30m and an AI safety mandate for KI Norge. The institute would add AI safety and model evaluation to KI Norge's remit. | contact point: `convening` claim |
| NL | Exploring since 1 June 2026: Cabinet confirms an interdepartmental exploration of an independent AI safety institute. | parliament's motion: `fact` |
| SE | Exploring since 26 November 2024: Advisory recommendation for a Swedish AI safety institute. | SEK 30m and location: `fact` |
| CH | No qualifying institute identified as of October 2026. | convention timetable fails level 2 (an announcement) |
| IT | No qualifying institute identified as of October 2026. National Cybersecurity Agency (ACN) is Italy's AI Act single point of contact and market-surveillance authority. It is one of six AI Act bodies recorded for Italy. | |
| PL | No qualifying institute identified as of October 2026. Closest body: NASK AI Safety Research Centre. It says it develops "methods for generating, analyzing and auditing models". | worked example |
| IE | No qualifying institute identified as of October 2026. AI Office of Ireland is Ireland's AI Act single point of contact. It is one of 11 AI Act bodies recorded for Ireland. | |
| AT | No qualifying institute identified as of October 2026. Data Protection Authority is listed as Austria's AI Act market-surveillance authority, but no national designation is confirmed. | |
| FI | No qualifying institute identified as of October 2026. Traficom is Finland's AI Act single point of contact, market-surveillance authority and notifying authority. It is one of 10 AI Act bodies recorded for Finland. | |
| DK | No qualifying institute identified as of October 2026. Danish Agency for Digital Government is Denmark's AI Act single point of contact, market-surveillance authority and notifying authority. It is one of three AI Act bodies recorded for Denmark. | |
| BE | No qualifying institute identified as of October 2026. Belgian Institute for Postal Services and Telecommunications (IBPT/BIPT) is proposed as Belgium's AI Act market-surveillance authority and notifying authority. | strategy proposal fails level 2 |
| CZ | No qualifying institute identified as of October 2026. Czech Telecommunication Office (ČTÚ) is proposed as Czechia's AI Act single point of contact and market-surveillance authority. It is one of two AI Act bodies recorded for Czechia. | |
| EE | No qualifying institute identified as of October 2026. Consumer Protection and Technical Regulatory Authority (TTJA) is proposed as Estonia's AI Act single point of contact and market-surveillance authority. | near miss only if the data pass gives a closest body |
| PT | No qualifying institute identified as of October 2026. ANACOM is proposed as Portugal's AI Act single point of contact and market-surveillance authority. | |
| IS | No qualifying institute identified as of October 2026. On 2 July 2025 the government presented its first AI Action Plan, which creates a new centre for AI and language technology. | act date and verb to confirm against the plan |
| LI | No qualifying institute identified as of October 2026. | administration strategy names no body: fails |
| LU | No qualifying institute identified as of October 2026. National Commission for Data Protection (CNPD) is proposed as Luxembourg's AI Act single point of contact and market-surveillance authority. It is one of nine AI Act bodies recorded for Luxembourg. | |
| GR | No qualifying institute identified as of October 2026. On 20 July 2026 Law 5321/2026 was published in the gazette, which sets up a Centre for Coordination and Expertise for AI within the telecoms regulator EETT. | quote on the centre to bind |
| HR | No qualifying institute identified as of October 2026. | plan presented, not adopted: fails |
| SI | No qualifying institute identified as of October 2026. On 5 March 2026 the government adopted the national AI strategy to 2030, which plans national safety-test procedures for algorithms. | worked example |
| SK | No qualifying institute identified as of October 2026. The closest body is the planned AI CyberLab. We found no sign that it has been set up. The approved national project says it "will test the platform and models". | |
| HU | No qualifying institute identified as of October 2026. Minister of Science and Technology (minister responsible for enterprise development in AI matters) is Hungary's AI Act single point of contact and market-surveillance authority. It is one of two AI Act bodies recorded for Hungary. | long name: a data fix |
| RO | No qualifying institute identified as of October 2026. ANCOM is proposed as Romania's AI Act single point of contact and market-surveillance authority. It is one of five AI Act bodies recorded for Romania. | Senate bill B597 fails (a bill) |
| BG | No qualifying institute identified as of October 2026. Communications Regulation Commission is proposed as Bulgaria's AI Act single point of contact. It is one of 12 AI Act bodies recorded for Bulgaria. | stale: the bill was rejected on 4 November; one code to fix in the data pass |
| LT | No qualifying institute identified as of October 2026. Communications Regulatory Authority (RRT) is Lithuania's AI Act single point of contact and market-surveillance authority. It is one of two AI Act bodies recorded for Lithuania. | |
| LV | No qualifying institute identified as of October 2026. Consumer Rights Protection Centre (PTAC) is Latvia's AI Act single point of contact and market-surveillance authority. It is one of three AI Act bodies recorded for Latvia. | the AI Centre may be the closest body: data pass |
| CY | No qualifying institute identified as of October 2026. The closest body is the proposed European AI Certification Lab. We found no sign that the proposal has been adopted. The draft national AI strategy names "A sandbox for pre-certification of high-risk and foundation models". | stale: the strategy was adopted on 10 November, so "Planned" and the adopted text once the data is fixed |
| MT | No qualifying institute identified as of October 2026. Malta Digital Innovation Authority is Malta's AI Act single point of contact, market-surveillance authority and notifying authority. It is one of two AI Act bodies recorded for Malta. | |

## 4. Freshness and expiry

**What the monitor records.** It already logs, per source and run, each bound quote's text hash and whether the cited and the checked copy carry it (`scripts/monitor_sources.py:248-258, 539-551`, in the private `checks/checks.jsonl`, `docs/source-snapshots.md:63`), and the run's class per source (`scripts/monitor_sources.py:1-26, 80`). The hash is the excerpt identity the dataset uses (`scripts/references.py:34-38`). Nothing more is needed per quote. New: an export, `monitor_sources.py --rereads`, writes the tracked file `data/rereads.json` (keyed by source id, then quote hash, because the identity is source-scoped and 31 quote texts recur across sources → `state`, `last_found`, `since`, `last_attempt`); it is the only writer, and the file travels with DATA commits like the README blocks. The build joins it into `excerpts[].reread` and `claims[].reread`; CI needs no private store. A quote with no monitor row takes its source's `snapshot.retrieved` as `last_found`.

**States**, per quote. A failure state starts at the first attempt that shows it (`since`) and holds until an attempt finds the quote again; a later blocked, failed or missing attempt never resets or clears it. A confirmed loss (`quote_gone`, `source_gone`) replaces an access failure (`blocked_or_failed`) and keeps its own start date and shorter deadline through later access failures. `last_found` only moves when the quote is found.

On the page a source list gives the sentence below as a line of its own under the source (owner, 1 and 19 December). Where a source is named outside a source list (owner, 18 November), only a failed state shows: "· last read {last_found}" ends the line (for `quote_gone`, "· quote last found {last_found}"), followed by "· archived copy" where a copy exists, and a screen reader reads the sentence. "Last read", not "last found", wherever the source itself could not be read.

| State | Set by | Page says | Deadline (dates against `dataset.as_of`) |
| --- | --- | --- | --- |
| `confirmed` | the quote is in the checked copy (`in_checked_copy`, any live route) | Last read {last_found}. | none |
| `quote_gone` | the cited copy carried the quote and a readable new copy does not (`substantive`, `quote_lost`) | Not found in the source on {since}; last found {last_found}; under review. | triage within 7 days; leaves the summary after one month |
| `source_gone` | `gone` (404, 410, host gone) | Source offline since {since}; last read {last_found}. | as `quote_gone` |
| `blocked_or_failed` | `blocked`, `failed`, or `archived` (a Wayback copy is not a re-read) | Source could not be read since {since}; last read {last_found}. | other routes tried; stays, labelled, up to six months, then leaves the summary |
| `not_attempted` | `confirmed` so far, but no attempt (or only `skipped`) for 14 days | Last read {last_found}. | never expires; a maintenance alert |

A quote with `anchors` is re-read span by span, each with its own hash, and counts as `confirmed` only when every span is found; the excerpt takes the worst of its spans' states, by the same order as `worst` below (state, then the earliest `since`, then the earliest `last_found`), so its deadline is the earliest one. When the quote is found and only an anchor is gone, the excerpt is `quote_gone` from the day the anchor went missing, `last_found` is the last day that anchor was found, and the deadline is the same as for a lost quote, because the quote no longer shows whom it is about. An anchor from another copy is re-read with the source it names and counts the same way. A leaf's state is the best of its excerpts' states; a claim's is the worst of its required leaves (`text`, and for a development `act` and `date`), and the same holds for the leaves a pattern uses. "Verified" is never said. An expired claim leaves the summary but stays in the record's list with its label, and returns at the next confirmed re-read. One exception (owner, 15 November, "Keep last quote, marked"): a closest body's `lead` claim that expired as `source_gone` or `blocked_or_failed` stays in pattern 2 and in the body's `role`, followed by its state in the wording above ("Source offline since {since}; last read {last_found}."). A `lead` claim that expired as `quote_gone` leaves like any other claim, because a readable source that no longer carries the quote may mean the fact changed (hub default, awaiting the owner). A closest body left with no live role claim, or that never had one, shows its stage prefix and name alone (section 3); either way the build does not fail but lists the record in the release warnings for the next sweep. A development also leaves when its date is more than three years before `as_of`.

**Maintenance alerts** (release warnings, `scripts/build.py:999, 1094`, and the weekly digest): a `quote_gone` or `source_gone` older than 7 days; a `blocked_or_failed` older than five months; a quote with no attempt for 14 days, whatever its state; `data/rereads.json` older than 8 days at a release; each claim that expired since the last release.

**Cadence** stays internal (item 19): the monitor re-reads every source weekly; status states keep the news re-check within three days after each release (`docs/release.md:74`); the "often" group (Europe scope, a closest candidate, a live lead development, or a documented use) is swept quarterly, the rest yearly. Nothing on the page depends on the group. A source that stays online with old text (Maldives) is caught only by the sweep, which is decided but not running and waits on the sources-study decisions (item 22).

## 5. Checks

**Structural (build errors):**
- A claim's `text` has exactly one excerpt of its own; a development's `act` and `date` have one each (added to `required_excerpt_pointers`, `scripts/method_checks.py:23-103`, reported at `scripts/method_checks.py:453-454`). A fact without a quote cannot be written.
- One exception, for clause numbers (owner, 21 December): where the quote of a state's function claim cites an article or annex of the AI Act by number, the claim may also bind the AI Act's own words on that clause, one excerpt per clause, so its text can say what the clause covers. The second source must be the act itself, recognised by its CELEX number (`AI_ACT_TEXT` in `scripts/claim_checks.py`): the text as adopted for an act of 2025 that cites it, the consolidated text for a page that is current. `source_ids` lists the quote's own source first, and the page shows the claim's own quote first and names the second source under its quote. An institute's claims keep exactly one quote. Review checks that the clause quoted is the clause cited.
- `text` is one sentence (a development's generated sentence is); the opening word of a function or fact entry is checked against the Wording rule of section 2.
- A closest body in a migrated record has at most one role claim marked `lead`, and none only when it has no role claim; the lead claim's text contains a quoted span that is in its excerpt's gloss, or in the excerpt itself when it has no gloss (case ignored).
- The gap of a closest body that names its related body (`closest_body.body_id`) needs a bound excerpt in a migrated record only. A record that still authors its summary may set `body_id` and carry role claims (one marked `lead`) without one: its gap stays explained by its authored note, as no quote can show an absence. Hub default, 15 November, awaiting the owner; it lets TW, CN and TH carry activity claims in 1.1.0 before they are migrated in 1.2.0.
- Codes exist and are not retired; `kind`, `code`, `basis` and `body_id` combine as section 1 says; `fact` and `development` sit only where section 3 allows; `check.functions` codes are current.
- A development cites a primary source whose origin is the jurisdiction and is dated within three years before `check.last_checked`.
- A migrated record authors none of the generated texts; its remaining free-text leaves are bound, so the `unquoted_claims` kinds (`scripts/method_checks.py:351-391`) are errors for it, warnings elsewhere until 1.2.0. Its generated `none_disclosed` funding descriptions need no quote; a bound excerpt may remain as evidence. One exception (hub default, awaiting the owner): an institute row note that the row checks require as a dated search log (`head`, `reports_to` or `national_partners` not published, or partners stated with no cyber agency entry; `row_checks.search_log_rows`) cannot carry a quote, so in a migrated record it is left out of this rule, holds search notes only, and is listed in the release warnings. In 1.2.0 these logs move to `check.log`, read there by the row checks and the page.
- Patterns: a unit test per pattern and per fixed defect; the Europe lines as fixtures.

**Review (other model family, each new or changed claim with its quote):** the quote carries the sentence and no more; the sentence states no absence (a "nothing found" belongs only to the generated finding from `check`; this is the mixed "quoted fact plus our negative" sentence behind three of the eight sample errors, and a word list cannot catch it reliably, so the build only lists claims with negative words to help the reviewer; one exception by the owner, 23 December: Cyprus, where a reader could take the quoted testing for an institute's, adds what the same strategy does not say); the code is not stronger than the quote (activity versus mandate, enforcement versus support, the function test met); a public account by the institute, its host or its parent (a web page, testimony, a speech, an official's quoted statement) counts as an institute's activity only when it reports work done or names a programme the institute runs, and an account of its remit, focus or plans does not (owner, 25 November, narrowing R1 of 15 November); a speaker other than the publisher is named in the sentence; a development is an act in force, not a draft or the body's own description; the gap's act concerns the body; `check.log`, and a search-log row note left out of the quote rule, state nothing about the world; the quote is about the institute or body under the attribution rule (section 2), by naming it or through its anchors. A disputed claim goes to a third read, below.

**The staff question** (owner, 25 November). Every new or changed function entry is reviewed with one question: would a staff member of this institute recognise it as an example of this task specifically, not of a neighbouring task and not a general self-description? An empty cell is a valid answer; the review reports the nearest miss and does not code it.

**Review roles** (hub clarification, to be confirmed by the owner): the blind re-derivation of each cell by the other model family is the review of code and basis; the commit review checks the remaining points (the quote carries the sentence and no more, the sentence states no absence, an anchor governs its quote, an anchor from another copy states the link it records, and the structure); a dispute is a disagreement between the two designated readers of a cell, the author (Claude) and the blind reader (Codex, without the author's codes), applying the same rules.

**Disputes** (owner, 15 November, R2: "Adjudicate from the full passage"; replaces "a disputed claim is removed"): a dispute is decided by a third read. A fresh reader of either model family, who wrote neither verdict, gets both readers' reasons and the whole section around the quote (from its heading to the next heading of the same level) and decides under the same rules, with a one-line written reason. The claim goes in or stays out on that decision. The owner sees the list of adjudications at each release; only a case the third reader marks unresolvable goes to the institute as a question. This applies to the disputes found before 15 November too. The adjudication list is process, kept with the review files, not published data.

**Anchors (verifier):** when an excerpt is added or edited, the verifier checks it against the saved copy: each anchor without a `source_id` must be found in the same copy the quote was found in, and a `heading` or `provision` anchor must end before the quote starts in that copy's text; a `definition` or `membership` anchor may sit anywhere in the copy. An anchor that is missing from that copy, found only in another copy, or a heading or provision after the quote is an error, as a quote missing from its copy is. An anchor with a `source_id` (owner, 15 November, R3) is checked against that source's saved copy instead, and missing from it is the same error; there is no placement check, as there is no order across documents, and the report lists it with its source id for the review. A later re-read that no longer finds an anchor is not this error but the re-read state of section 4. More anchors than section 1 allows, two of the same group from the quote's own copy, a second anchor from another copy, or a `heading` or `provision` from another copy is an error that says to widen the excerpt instead. The verifier reports the distance in characters from each heading or provision to the quote; it cannot tell whether a heading governs the quote (it may sit three sections up), so "the anchor governs the quote" is a named point of the commit review, checked against the saved copy. Nothing requires an anchor, and a `lead` claim's quoted span must still be in the excerpt's gloss or text, not in an anchor.

**Measured** by the [blind sample](../release.md#blind-sample); the release runbook sets its cadence, scoring and reporting.

## 6. Build plan

Each step is one branch, merged to `next` on its own with CI green and review, and releasable alone. Once the spec is fully approved, the hub holds a standing Go to merge reviewed, CI-green 1.1.0 work into `next`; main, the release, the deploy and Zenodo stay with the owner.

| Step | Content | Needs | Page after it |
| --- | --- | --- | --- |
| A1. Shapes, first part | `claims` identity (`ID_COLLECTIONS`) and authored-schema plumbing; the claim with kinds `function` (institutes and, through `body_id`, related bodies) and `fact`; `dataset.vocabularies.function` with the 18 codes, marked provisional; `dataset.provisional` and the clause in four places; `check.functions`, `institutes[].functions[]`, `functions.csv`; `check.log`; the required excerpt on `text`; the structural checks for those kinds; `claims.csv`; API and `llms.txt` lines | nothing open: items 1, 2 and 3 are decided | unchanged |
| A2. Shapes, the rest | the `development` kind and its vocabulary; `closest_body.body_id`, the `lead` mark and the gap excerpt; `designation_step` | A1 (all items approved) | unchanged |
| B. Generator | the six patterns, notes from `check.log`, role and closest note from claims, migrated-record rule, "How we checked" from `check`, finding regex | A2 | unchanged (nothing migrated) |
| C. Freshness | `--rereads` export, `data/rereads.json`, states, expiry, alerts | A1 | "Last read {date}." and the state labels in every source list |
| D. Functions data | the 15 institutes coded with quotes against the provisional list, cross-model review, disputed cells to a third read (section 5), only unresolvable ones to the confirmation list (owner, 15 November, R2) | A1 | downloads and API only |
| E. Functions table | presentation A on Compare | D, the AE team's reply on presentation | the table, in one block per status |
| F. Europe migration | the 32 records and the six European institutes (49 fields, 121 sentences): R deleted, L to `check.log`, Q to claims, N researched or dropped, unsourced bodies deleted, closest-body ids and gap quotes, at most one development each (SI, GR, IS), `fact` claims for status records and their list on the page; each claim's quote shown with its anchors | B, C; the 1.0.10 data fixes (BG, CY, LT) first | 32 generated lines, claims lists, labels |

A1 started first, on the owner's Go of 14 November, before items 4, 5 and 7 were answered; it is built so that A2 only adds. A2, C and D follow from A1; then B; E and F follow. C and D need only A1, so they can run beside A2 and B; E and F follow. If the owner adds evaluator accreditation or changes the list after the AE team's replies (asked by 20 November), it is a provisional-list change: one code added or renamed with `replaced_by`, and every institute reads `not_coded` for a new code until coded. 1.1.0 ships after F. Then 1.2.0: the other 10 status records and 153 states, the authored schema refuses `summary`, and the unquoted-claims check becomes an error everywhere.

**Effort, honestly:** agent-days, each with its review and CI rounds: A1 and A2 1.5 together, B 2, C 1.5 to 2, D 1.5, E 1 to 1.5, F 1.5 to 2, so 9 to 10.5 in all; with three streams in parallel about two calendar weeks. Earlier estimates (one session for the code; 1.5 to 2 days for functions) left out the freshness step, the review rounds and the page. Owner time: about one hour for the approvals below, 20 minutes each for the visual passes of C, E and F, and one read of the 32 lines at F.

## Traceability (decided items 12 to 22)

| Item | Where |
| --- | --- |
| 12 functions shipped so the list can change | §1 published, provisional and retired codes; §2 |
| 13 no status word in the functions display (replaced on 19 December) | §1 status blocks; §6 E |
| 14 one home per fact, one shared structure | model; §1 authored |
| 15 generated summaries, negatives from `check`, `check.log` | §1 migrated record; §3 patterns; §5 review of absences |
| 16 one rule, level 2 | §3 the rule |
| 17 near misses from role plus gap | §1 PL example; §2 gap codes; §3 pattern 2 |
| 18 freshness, expiry by reason | §4 |
| 19 cadence internal | §4 cadence |
| 20 approval once, then review and sample | §5; For your approval |
| 21 migration, additive, provisional vocabularies | §1; §6 |
| 22 known limit | §4 cadence |

## For your approval

All seven items were answered on 14 November; the answers are kept here as the record.

1. **Uncoded facts.** APPROVED (14 November): for states with a status only, each with its own quote, listed below the summary, never in it.
2. **One code list for institutes and bodies.** DECIDED (14 November), differently from the proposal: "Certification and conformity" and "Regulatory sandbox" become ordinary functions 17 and 18 for institutes and bodies alike, with no body-only codes; a body's role code is a function code. The two new tests need the 12-cell panel test before the list is called tested.
3. **The functions.** APPROVED (14 November) as the provisional starting list, now 18 with item 2, with the tests in section 2; the build may start on it. Your final sign-off, including evaluator accreditation, follows the AE team's replies (asked by 20 November).
4. **Two development codes**: "Named public body or programme" and "Testing duty". APPROVED (14 November): one per limb of the level 2 bar, provisional.
5. **Gap codes stay as today**: `remit` and `designation` (not printed by pattern 2), kept stable in the schema rather than moved into a provisional list. APPROVED (14 November). Your decision of 14 November put gap codes in a provisional list on the assumption that new ones were needed; none are, because the body's function codes say what it does instead.
6. **The six summary lines.** APPROVED (14 November); pattern 2 by your choice of the same day: the quoted-fact line alone, the quote closest to model testing with its speaker named, English in the line and the original on hover (section 3):
   - "No qualifying institute identified as of October 2026."
   - "Closest body: NASK AI Safety Research Centre. It says it develops "methods for generating, analyzing and auditing models"."
   - "On 5 March 2026 the government adopted the national AI strategy to 2030, which plans national safety-test procedures for algorithms."
   - "Traficom is its AI Act single point of contact, market-surveillance authority and notifying authority; nine other AI Act bodies are listed below."
   - Pattern 5, with the founding date and present form now separated: "UK AISI was set up on 2 November 2023. The institute is a unit within an existing body (Cabinet Office)." or "Exploring since 1 June 2026: Cabinet confirms …"
   - "It tests frontier AI models for security and safety risks."
7. **Freshness wording**, APPROVED (14 November): "Source last re-read 10 November 2026." / "Not found in the source on {date}; last found {date}; under review." / "Source offline since {date}; last found {date}." / "Source could not be re-read since {date}; last found {date}."

On 1 Dec 2026 the owner replaced "Source last re-read {date}." with "Last re-read {date}."; since 19 Dec 2026 every state says "read", never "re-read" ("Last read {date}."); the page's Re-read line principle in [site/index.html](../../site/index.html) records the current rule.

The 32 lines in section 3 are a draft to look at if you like; your one read of them is at the migration step, as decided.
