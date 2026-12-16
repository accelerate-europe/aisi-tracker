"""Head, reporting line and national partners: schema, gate checks and generated outputs, on synthetic data only.

Every gate check is held by a mutation: the fixture passes, one guarded behaviour is broken, and the
specific message appears. Nothing here reads the real dataset.
"""

import copy

import pytest
from bs4 import BeautifulSoup
from jsonschema import Draft202012Validator

from scripts import agent_files, build, check_page, row_checks
from scripts.published import publish
from scripts.references import authored_schema, pointer_ancestors
from scripts.row_checks import check_rows, partner_order

VOCABULARIES = {
    "partner_relation": {
        "member": {"label": "member", "definition": "Synthetic."},
        "works_with": {"label": "works with", "definition": "Synthetic."},
        "planned": {"label": "planned", "definition": "Synthetic."},
    },
    "partner_cyber_none_published": "cyber agency not published",
}
BASE = "/institutes/0"


def entry(key, relation="works_with", **extra):
    return {
        "id": f"np-test-{key}",
        "name": f"Synthetic body {key}",
        "acronym": key.upper(),
        "what": "synthetic public body",
        "relation": relation,
        "how": f"Works with the institute on synthetic evaluation task {key}.",
        "source_ids": ["gb-source"],
        **extra,
    }


@pytest.fixture
def rows(dataset):
    d = copy.deepcopy(dataset)
    d["dataset"]["vocabularies"].update(copy.deepcopy(VOCABULARIES))
    institute = d["institutes"][0]
    institute["head"] = {
        "state": "stated",
        "person_id": "test-lead",
        "source_ids": ["gb-source"],
    }
    institute["reports_to"] = {
        "state": "stated",
        "name": "Test ministry",
        "source_ids": ["gb-source"],
    }
    institute["national_partners"] = {
        "state": "stated",
        "entries": [
            entry("lab", "planned"),
            entry("sca", cyber_agency=True),
        ],
    }
    d["sources"][0]["excerpts"][0]["supports"] += [
        f"{BASE}/head/person_id",
        f"{BASE}/reports_to/name",
        f"{BASE}/national_partners/entries/1/cyber_agency",
        *(
            f"{BASE}/national_partners/entries/{k}/{f}"
            for k in (0, 1)
            for f in ("name", "relation", "how", "what")
        ),
    ]
    return d


def prune(d):
    """Drop excerpt pointers that no longer resolve after a test replaced the claims they supported."""
    for source in d["sources"]:
        for excerpt in source.get("excerpts", []):
            keep = []
            for pointer in excerpt["supports"]:
                try:
                    pointer_ancestors(d, pointer)
                    keep.append(pointer)
                except (ValueError, KeyError, IndexError):
                    pass
            excerpt["supports"] = keep
    return d


def problems(d):
    """Schema errors of the authored contract, then every consistency error."""
    schema = build.json.loads(build.SCHEMA.read_text())
    errors = [
        e.message
        for e in Draft202012Validator(
            authored_schema(schema), format_checker=Draft202012Validator.FORMAT_CHECKER
        ).iter_errors(d)
    ]
    return errors or build.check_consistency(d, require_roster=True, complete=True)


def test_fixture_passes(rows):
    assert problems(rows) == []


def drop_support(pointer):
    def mutate(d):
        d["sources"][0]["excerpts"][0]["supports"].remove(pointer)

    return mutate


def partners(d):
    return d["institutes"][0]["national_partners"]


def not_published(d, field="head"):
    d["institutes"][0][field] = {
        "state": "not_published",
        "notes": "Searched the leadership page on 20 October 2026, in English.",
    }
    return prune(d)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        # valid enums: three states, three relations, nothing else
        (lambda d: d["institutes"][0]["head"].update(state="maybe"), "is not one of"),
        (lambda d: d["institutes"][0]["head"].update(state="unclear"), "is not one of"),
        (
            lambda d: partners(d)["entries"][1].update(relation="friend"),
            "is not one of",
        ),
        (
            lambda d: partners(d)["entries"][1].update(relation="formal_partnership"),
            "is not one of",
        ),
        # dropped fields are rejected, not ignored
        (
            lambda d: partners(d)["entries"][1].update(domain="cyber_security"),
            "Additional properties are not allowed ('domain'",
        ),
        (
            lambda d: d["institutes"][0]["reports_to"].update(verb="piloté par"),
            "Additional properties are not allowed ('verb'",
        ),
        (
            lambda d: d["institutes"][0]["reports_to"].update(joint=False),
            "Additional properties are not allowed ('joint'",
        ),
        # the head resolves to a person of this institute, and is not a former appointment
        (
            lambda d: d["institutes"][0]["head"].update(person_id="somebody-else"),
            "is not a person of this institute",
        ),
        (
            lambda d: d["institutes"][0]["people"][0].update(until="2025-01"),
            "former appointment",
        ),
        # every stated value, relation and how has a bound excerpt
        (
            drop_support(f"{BASE}/head/person_id"),
            f"required claim has no excerpt: {BASE}/head/person_id",
        ),
        (
            drop_support(f"{BASE}/reports_to/name"),
            f"required claim has no excerpt: {BASE}/reports_to/name",
        ),
        (
            drop_support(f"{BASE}/national_partners/entries/1/relation"),
            "entries/1/relation",
        ),
        (
            drop_support(f"{BASE}/national_partners/entries/0/how"),
            "entries/0/how",
        ),
        (
            drop_support(f"{BASE}/national_partners/entries/0/name"),
            "entries/0/name",
        ),
        (
            lambda d: d["dataset"]["vocabularies"].pop("partner_cyber_none_published"),
            "partner_cyber_none_published is required",
        ),
        # no cyber agency means notes that name the search
        (
            lambda d: partners(d)["entries"][1].pop("cyber_agency"),
            "no partner entry has cyber_agency",
        ),
        (
            lambda d: partners(d).update(
                entries=[entry("lab")],
                notes="Searched, nothing found.",
            ),
            "no partner entry has cyber_agency",
        ),
        (
            lambda d: partners(d)["entries"][1].update(cyber_agency=False),
            "True was expected",
        ),
        # ids and sources resolve and stay unique
        (
            lambda d: partners(d)["entries"][1].update(
                id=partners(d)["entries"][0]["id"]
            ),
            "duplicate stable record identity",
        ),
        (
            lambda d: d["institutes"][0]["head"].update(source_ids=["no-such-source"]),
            "unknown source id",
        ),
        (
            lambda d: partners(d)["entries"][1].update(source_ids=["no-such-source"]),
            "unknown source id",
        ),
        # what is two to six words, how at most 25
        (lambda d: partners(d)["entries"][1].update(what="agency"), "does not match"),
        (
            lambda d: partners(d)["entries"][1].update(what="a b c d e f g"),
            "does not match",
        ),
        (
            lambda d: partners(d)["entries"][1].update(how=" ".join(["word"] * 26)),
            "how has 26 words",
        ),
        # a short role is for members only, at most six words, lower case, no full stop (owner, 16 Dec 2026, item 33)
        (lambda d: partners(d)["entries"][1].update(role="the cybersecurity side"), "role is for members only"),
        (lambda d: partners(d)["entries"][1].update(role="one two three four five six seven"), "role is at most 6 words"),
        (lambda d: partners(d)["entries"][1].update(role="The cybersecurity side"), "does not match '^[^A-Z.]+$'"),
        (lambda d: partners(d)["entries"][1].update(role="the cybersecurity side."), "does not match '^[^A-Z.]+$'"),
        (lambda d: partners(d)["entries"][1].update(role="the Safety side"), "does not match '^[^A-Z.]+$'"),
        (
            lambda d: partners(d)["entries"][1].pop("how"),
            "'how' is a required property",
        ),
        (
            lambda d: partners(d)["entries"][1].update(
                how="Works with it. It also helps."
            ),
            "how is one sentence",
        ),
        (
            lambda d: d["institutes"][0].update(
                head={"state": "not_applicable", "source_ids": ["gb-source"]}
            ),
            "False schema does not allow",
        ),
        # member only for a federation of existing bodies
        (
            lambda d: partners(d)["entries"][1].update(relation="member"),
            "member is reserved for an institute whose legal_form is federation_of_existing_bodies",
        ),
        (
            lambda d: relation_vocabulary(d).pop("planned"),
            "partner_relation must define exactly",
        ),
        # the host is never a partner
        (
            lambda d: partners(d)["entries"][1].update(name="Test ministry"),
            "the host is never a partner entry",
        ),
        # nor is the body it reports to
        (
            lambda d: (
                d["institutes"][0]["reports_to"].update(
                    name="Other ministry; Third body"
                ),
                partners(d)["entries"][1].update(name="third BODY "),
            ),
            "the body the institute reports to is never a partner entry",
        ),
        # states
        (
            lambda d: d["institutes"][0]["head"].update(state="not_published"),
            "False schema does not allow",
        ),
        (
            lambda d: d["institutes"][0]["reports_to"].update(
                state="not_published", name="x"
            ),
            "False schema does not allow",
        ),
        (
            lambda d: d["institutes"][0].update(head={"state": "not_published"}),
            "'notes' is a required property",
        ),
        (
            lambda d: d["institutes"][0].update(
                head={
                    "state": "not_published",
                    "notes": "Searched the leadership page.",
                }
            ),
            "must say what was searched and when",
        ),
        (
            lambda d: d["institutes"][0].update(
                reports_to={
                    "state": "stated",
                    "name": "A;B",
                    "source_ids": ["gb-source"],
                }
            ),
            "use '; '",
        ),
        (lambda d: partners(d)["entries"][1].update(name="人工智能"), "needs name_en"),
    ],
)
def test_gate_mutations(rows, mutation, message):
    assert problems(rows) == []
    mutation(rows)
    assert any(message in e for e in problems(rows)), problems(rows)


def relation_vocabulary(d):
    return d["dataset"]["vocabularies"]["partner_relation"]


@pytest.mark.parametrize(
    "how",
    (
        "Works with NCSC. It evaluates models.",
        "Works with AI! It evaluates models.",
        "Works with NCSC? It evaluates models.",
        'Works with "NCSC." It evaluates models.',
        "Works with the agency (NCSC.) It evaluates models.",
        "Works with the agency (NCSC). It evaluates models.",
        'Works with "NCSC". It evaluates models.',
        'Works with "the agency." It evaluates models.',
        "Works with G7. It evaluates models.",
        'Works with NCSC. "It evaluates models."',
        "Works with NCSC. (It evaluates models.)",
    ),
)
def test_how_rejects_sentence_break_after_acronym(rows, how):
    partners(rows)["entries"][1]["how"] = how
    assert any("how is one sentence" in error for error in problems(rows))


@pytest.mark.parametrize(
    "how",
    (
        "Works with the U.S. AI Safety Institute on testing.",
        "Works with the U.K. AI Safety Institute on testing.",
        "Works with Dr. Smith on testing.",
        "Works with NCSC on testing.",
        "Works with the (U.S.) AI Safety Institute on testing.",
    ),
)
def test_how_preserves_abbreviations_and_acronyms(rows, how):
    partners(rows)["entries"][1]["how"] = how
    assert problems(rows) == []


def test_member_passes_for_a_federation(rows):
    rows["institutes"][0]["legal_form"] = "federation_of_existing_bodies"
    partners(rows)["entries"][1]["relation"] = "member"
    assert problems(rows) == []


def test_a_name_ending_in_brackets_takes_its_descriptor_after_a_comma(rows):
    for body in partners(rows)["entries"]:
        del body["acronym"]
        body["name"] += " (Synthetic subcommittee)"
    assert check_rows(rows) == []
    assert [item["text"] for item in publish(rows)["institutes"][0]["display"]["rows"]["partners"]["items"]] == [
        "Synthetic body sca (Synthetic subcommittee), synthetic public body, works with",
        "Synthetic body lab (Synthetic subcommittee), synthetic public body, planned",
    ]
    assert row_checks.with_aside("SCA", "synthetic public body") == "SCA (synthetic public body)"


def test_a_descriptor_in_brackets_is_refused(rows):
    partners(rows)["entries"][1]["what"] = "(synthetic) public body"
    assert check_rows(rows) == [
        "gb-test: partner np-test-sca: the card label doubles its parentheses: 'SCA ((synthetic) public body)'"
    ]


def test_member_error_names_the_institute_and_entry(rows):
    partners(rows)["entries"][1]["relation"] = "member"
    assert check_rows(rows) == [
        "gb-test: partner np-test-sca: member is reserved for an institute whose legal_form is federation_of_existing_bodies"
    ]


def test_non_federation_keeps_partners_without_members(rows):
    shown = publish(rows)["institutes"][0]["display"]["rows"]
    assert "members" not in shown
    assert [item["text"] for item in shown["partners"]["items"]] == [
        "SCA (synthetic public body, works with)",
        "LAB (synthetic public body, planned)",
    ]


def test_federation_splits_members_and_works_with_partners(rows):
    rows["institutes"][0]["legal_form"] = "federation_of_existing_bodies"
    partners(rows)["entries"][0]["relation"] = "works_with"
    partners(rows)["entries"][1]["relation"] = "member"
    detail_source(rows, "what", index=1)
    published = publish(rows)
    shown = published["institutes"][0]["display"]["rows"]
    assert [item["text"] for item in shown["members"]["items"]] == ["SCA (synthetic public body)"]
    assert [item["text"] for item in shown["partners"]["items"]] == ["LAB (synthetic public body, works with)"]
    for key, name in (("members", "SCA"), ("partners", "LAB")):
        assert [item["name"] for item in shown[key]["fold_items"]] == [name]
        assert shown[key]["fold_items"] == shown[key]["items"]
        assert shown[key]["tail"] is None  # the member supplies the cyber agency
    assert shown["members"]["cited"] == ["gb-source", "detail-source"]
    assert shown["partners"]["cited"] == ["gb-source"]
    tables = build.tables(published)
    assert {item["relation"] for item in tables["national_partners"]} == {"member", "works_with"}


def test_members_show_three_then_a_count_and_members_only_omit_partners(rows):
    rows["institutes"][0]["legal_form"] = "federation_of_existing_bodies"
    for body in partners(rows)["entries"]:
        body["relation"] = "member"
    partners(rows)["entries"] += [entry(f"x{k}", "member") for k in range(6)]
    rows["sources"][0]["excerpts"][0]["supports"] += [
        f"{BASE}/national_partners/entries/{k}/{field}"
        for k in range(2, 8)
        for field in ("name", "relation", "how", "what")
    ]
    detail_source(rows, "how", index=7)
    shown = publish(rows)["institutes"][0]["display"]["rows"]
    assert "partners" not in shown
    members = shown["members"]
    # The line shows three, then "and 5 more" (page principle: Folds); the fold and the data keep every member.
    assert [item["name"] for item in members["items"]] == ["SCA", "LAB", "X0"]
    assert [item["name"] for item in members["fold_items"]] == ["SCA", "LAB", "X0", "X1", "X2", "X3", "X4", "X5"]
    assert all(item["text"] == f"{item['name']} (synthetic public body)" for item in members["fold_items"])
    assert members["cited"] == ["gb-source"]
    assert members["fold_items"][-1]["cited"] == ["gb-source", "detail-source"]


def test_members_only_without_cyber_keep_a_tail_only_partners_row(rows):
    rows["institutes"][0]["legal_form"] = "federation_of_existing_bodies"
    for body in partners(rows)["entries"]:
        body["relation"] = "member"
        body.pop("cyber_agency", None)
    partners(rows)["notes"] = "Cyber agency searched on 20 October 2026 (en)."
    shown = publish(prune(rows))["institutes"][0]["display"]["rows"]
    assert shown["members"]["tail"] is None
    assert shown["partners"] == {
        "state": "stated", "items": [], "fold_items": [], "groups": [], "tail": "cyber agency not published", "cited": []
    }


def test_more_partners_than_the_line_shows_stay_in_the_data(rows):
    partners(rows)["entries"] += [entry(f"x{k}") for k in range(8)]
    rows["sources"][0]["excerpts"][0]["supports"] += [
        f"{BASE}/national_partners/entries/{k}/{f}"
        for k in range(2, 10)
        for f in ("name", "relation", "how", "what")
    ]
    assert (
        problems(rows) == []
    )  # no schema or check cap: the card caps, the data keeps all
    published = publish(rows)
    assert len(published["institutes"][0]["national_partners"]["entries"]) == 10
    shown = published["institutes"][0]["display"]["rows"]["partners"]["items"]
    assert len(shown) == 3  # three, then "and 7 more" on the page
    # cyber agency, then the works_with entries in authored order; planned LAB falls beyond the cap
    assert [i["name"] for i in shown] == ["SCA", "X0", "X1"]
    folded = published["institutes"][0]["display"]["rows"]["partners"]["fold_items"]
    assert [i["name"] for i in folded] == [
        "SCA", "X0", "X1", "X2", "X3", "X4", "X5", "X6", "X7", "LAB"
    ]
    Draft202012Validator(build.json.loads(build.SCHEMA.read_text())).validate(published)
    tables = build.tables(build.export_dataset(rows))
    assert len(tables["national_partners"]) == 10


def test_other_states_pass_with_their_required_fields(rows):
    note = "Searched the leadership page and the ministry site on 20 October 2026, in English."
    rows["institutes"][0]["head"] = {"state": "not_published", "notes": note}
    rows["institutes"][0]["reports_to"] = {"state": "not_published", "notes": note}
    rows["institutes"][0]["national_partners"] = {
        "state": "not_published",
        "notes": note,
    }
    assert problems(prune(rows)) == []


@pytest.mark.parametrize("field", ("head", "reports_to", "national_partners"))
def test_not_applicable_rejected_for_established_institute(rows, field):
    rows["institutes"][0][field] = {"state": "not_applicable"}
    assert any(
        f"{field}: not_applicable requires no established institute" in error
        for error in problems(prune(rows))
    )


@pytest.mark.parametrize("status", ("exploring", "planned", "none_identified"))
def test_not_applicable_passes_without_established_institute(rows, status):
    # Kenya is exploring: a proposal does not establish an institute.
    institute = rows["institutes"][0]
    institute["status"] = status
    for field in ("head", "reports_to", "national_partners"):
        institute[field] = {"state": "not_applicable"}
    assert check_rows(rows) == []


def test_not_applicable_uses_primary_timeline_status(rows):
    rows["institutes"][0].pop("status")
    rows["jurisdictions"][0].pop("status")
    rows["jurisdictions"][0].pop("status_since")
    rows["institutes"][0]["head"] = {"state": "not_applicable"}
    assert any(
        "head: not_applicable requires no established institute" in error
        for error in problems(prune(rows))
    )


def test_rows_arrive_for_every_institute_together(rows):
    second = copy.deepcopy(rows["institutes"][0])
    second["id"] = "gb-other"
    for key in ("head", "reports_to", "national_partners"):
        del second[key]
    rows["institutes"].append(second)
    errors = check_rows(rows)
    assert any(
        "rows are added to every institute together; missing head, reports_to, national_partners"
        in e
        for e in errors
    )
    for key in ("head", "reports_to", "national_partners"):
        del rows["institutes"][0][key]
    assert check_rows(rows) == []  # none authored: the fields stay optional


def test_existing_data_without_rows_is_unchanged(dataset):
    published = publish(copy.deepcopy(dataset))
    assert "rows" not in published["institutes"][0]["display"]
    assert not {"head", "reports_to", "national_partners"} & set(
        published["institutes"][0]
    )


def test_display_rows_order_words_and_tail(rows):
    rows["institutes"][0]["legal_form"] = "federation_of_existing_bodies"
    partners(rows)["entries"].append(entry("reg", "member"))
    partners(rows)["entries"].append(entry("pla", "planned"))
    rows["sources"][0]["excerpts"][0]["supports"] += [
        f"{BASE}/national_partners/entries/{k}/{f}"
        for k in (2, 3)
        for f in ("name", "relation", "how", "what")
    ]
    shown = publish(rows)["institutes"][0]["display"]["rows"]
    assert shown["head"]["text"] == "Synthetic lead, Director"
    assert shown["reports_to"]["text"] == "Test ministry"
    assert (
        [i["text"] for i in shown["partners"]["items"]]
        == [
            "SCA (synthetic public body, works with)",  # cyber agency first, whatever its relation
            "LAB (synthetic public body, planned)",  # authored order breaks the tie between the two planned
            "PLA (synthetic public body, planned)",
        ]
    )
    assert [i["text"] for i in shown["members"]["items"]] == ["REG (synthetic public body)"]
    assert shown["partners"]["items"][0]["how"].startswith("Works with the institute")
    assert shown["partners"]["tail"] is None
    partners(rows)["entries"] = [
        e for e in partners(rows)["entries"] if not e.get("cyber_agency")
    ]
    partners(rows)["notes"] = "Cyber agency searched on 20 October 2026 (en)."
    tail = publish(prune(rows))["institutes"][0]["display"]["rows"]["partners"]["tail"]
    assert tail == "cyber agency not published"
    rows["dataset"]["vocabularies"]["partner_cyber_none_published"] = (
        "digital security agency none published"
    )
    assert (
        publish(prune(rows))["institutes"][0]["display"]["rows"]["partners"]["tail"]
        == "digital security agency none published"
    )


@pytest.mark.parametrize("english", [None, "English ministry"])
def test_reports_to_producer_preserves_original_separately(rows, english):
    reports = rows["institutes"][0]["reports_to"]
    reports["name"] = "Ministère <local> (ML)"
    if english:
        reports["name_en"] = english
    published = publish(rows)
    institute = published["institutes"][0]
    shown = institute["display"]["rows"]["reports_to"]
    assert shown["text"] == (english or reports["name"])
    assert shown.get("original") == (reports["name"] if english else None)
    assert shown["cited"] == ["gb-source"]
    assert institute["reports_to"]["name"] == reports["name"]  # downloads retain both authored forms
    assert institute["reports_to"].get("name_en") == english


def test_labels_come_only_from_the_vocabulary(rows):
    relation_vocabulary(rows)["works_with"]["label"] = "cooperates with"
    items = publish(rows)["institutes"][0]["display"]["rows"]["partners"]["items"]
    assert items[0]["text"] == "SCA (synthetic public body, cooperates with)"


def test_partner_order_cyber_then_relation_then_authored_order():
    entries = [
        entry("a", "planned"),
        entry("b", "works_with"),
        entry("c", "member"),
        entry("d", "planned", cyber_agency=True),
        entry("e", "works_with"),
        entry("f", "member"),
    ]
    assert [e["id"][-1] for e in partner_order(entries)] == list("dcfbea")


def test_citations_follow_the_bound_excerpts(rows):
    shown = publish(rows)["institutes"][0]["display"]["rows"]
    assert shown["head"]["cited"] == ["gb-source"]
    assert shown["partners"]["cited"] == ["gb-source"]
    rows["sources"][0]["excerpts"][0]["supports"].remove(f"{BASE}/head/person_id")
    assert publish(rows)["institutes"][0]["display"]["rows"]["head"]["cited"] == []


def detail_source(d, field, index=1):
    """A source supporting only one partner detail, distinct from its relation source."""
    pointer = f"{BASE}/national_partners/entries/{index}/{field}"
    for existing in d["sources"]:
        for excerpt in existing.get("excerpts", []):
            excerpt["supports"] = [p for p in excerpt["supports"] if p != pointer]
    source = copy.deepcopy(d["sources"][0])
    source.update(id="detail-source", url="https://example.test/detail")
    source.pop("output_lineage", None)
    source.pop("output_role", None)
    source["excerpts"] = [
        {
            "text": "Synthetic body details.",
            "supports": [f"{BASE}/national_partners/entries/{index}/{field}"],
        }
    ]
    d["sources"].append(source)
    partners(d)["entries"][index]["source_ids"].append("detail-source")


def test_cyber_requires_exact_binding_in_strict_mode(rows, monkeypatch):
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", True)
    pointer = f"{BASE}/national_partners/entries/1/cyber_agency"
    detail_source(rows, "cyber_agency")
    assert problems(rows) == []
    rows["sources"][-1]["excerpts"][0]["supports"] = [
        f"{BASE}/national_partners/entries/1"
    ]
    assert any(
        f"required claim has no excerpt: {pointer}" in error
        for error in problems(rows)
    )


def test_unbound_cyber_flag_rejected_in_strict_mode(rows, monkeypatch):
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", True)
    rows["sources"][0]["excerpts"][0]["supports"].remove(
        f"{BASE}/national_partners/entries/1/cyber_agency"
    )
    assert problems(rows) == [
        f"required claim has no excerpt: {BASE}/national_partners/entries/1/cyber_agency"
    ]


def test_at_most_one_cyber_agency_in_strict_mode(rows, monkeypatch):
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", True)
    detail_source(rows, "cyber_agency")
    assert problems(rows) == []
    partners(rows)["entries"][0]["cyber_agency"] = True
    rows["sources"][0]["excerpts"][0]["supports"].append(
        f"{BASE}/national_partners/entries/0/cyber_agency"
    )
    assert problems(rows) == [
        "gb-test: national_partners allows at most one cyber_agency entry"
    ]


def test_cyber_compatibility_mode_allows_pending_data(rows, monkeypatch):
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", False)
    # Legacy fixtures may have multiple flags without exact bindings.
    partners(rows)["entries"][0]["cyber_agency"] = True
    assert problems(rows) == []


def test_cyber_source_is_cited_even_in_compatibility_mode(rows, monkeypatch):
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", False)
    detail_source(rows, "cyber_agency")
    assert problems(rows) == []
    cited = publish(rows)["institutes"][0]["display"]["rows"]["partners"]["cited"]
    assert "detail-source" in cited


def test_cyber_source_required_by_page_oracle(rows):
    detail_source(rows, "cyber_agency")
    assert any(
        "Partners: citations" in error
        for error in page_errors(rows, card(good_rows()))
    )
    fixed = good_rows().replace(
        cite() + "</span>", cite("gb-source", "detail-source") + "</span>", 1
    )
    assert page_errors(rows, card(fixed)) == []


def test_what_requires_exact_binding_in_strict_mode(rows, monkeypatch):
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", True)
    detail_source(rows, "cyber_agency")
    assert problems(rows) == []
    pointer = f"{BASE}/national_partners/entries/1/what"
    rows["sources"][0]["excerpts"][0]["supports"].remove(pointer)
    rows["sources"][0]["excerpts"][0]["supports"].append(
        f"{BASE}/national_partners/entries/1"
    )
    assert any(
        f"required claim has no excerpt: {pointer}" in error
        for error in problems(rows)
    )
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", False)
    assert problems(rows) == []


@pytest.mark.parametrize("strict", (False, True))
def test_what_only_source_is_cited(rows, monkeypatch, strict):
    monkeypatch.setattr(row_checks, "STRICT_PARTNER_DETAILS", strict)
    rows["sources"][0]["excerpts"][0]["supports"].remove(
        f"{BASE}/national_partners/entries/1/what"
    )
    detail_source(rows, "what")
    assert problems(rows) == []
    published = publish(rows)["institutes"][0]
    assert published["national_partners"]["entries"][1]["citations"]["what"] == [
        "detail-source"
    ]
    assert "detail-source" in published["display"]["rows"]["partners"]["cited"]


def test_what_only_source_required_by_page_oracle(rows):
    rows["sources"][0]["excerpts"][0]["supports"].remove(
        f"{BASE}/national_partners/entries/1/what"
    )
    detail_source(rows, "what")
    assert any(
        "Partners: citations" in error
        for error in page_errors(rows, card(good_rows()))
    )
    fixed = good_rows().replace(
        cite() + "</span>", cite("gb-source", "detail-source") + "</span>", 1
    )
    assert page_errors(rows, card(fixed)) == []


def test_csv_columns(rows):
    tables = build.tables(build.export_dataset(rows))
    assert (
        list(tables["national_partners"][0]) == build.EMPTY_COLUMNS["national_partners"]
    )
    institute = tables["institutes"][0]
    assert institute["head_person_id"] == "test-lead"
    assert institute["reports_to"] == "Test ministry"
    assert "reports_to_joint" not in institute
    by_id = {r["id"]: r for r in tables["national_partners"]}
    assert by_id["np-test-sca"]["cyber_agency"] is True
    assert by_id["np-test-lab"]["cyber_agency"] in ("", None, False)
    assert by_id["np-test-lab"]["relation"] == "planned"
    assert by_id["np-test-lab"]["how"].startswith("Works with the institute")


def test_api_record_carries_the_rows_and_their_excerpts(rows):
    published = publish(rows)
    record = agent_files.record_file(published, "institutes", 0)
    assert record["record"]["head"]["person_id"] == "test-lead"
    assert record["record"]["national_partners"]["entries"][0]["how"]
    pointers = [
        p for s in record["sources"] for e in s["excerpts"] for p in e["supports"]
    ]
    assert "/record/head/person_id" in pointers
    assert "/record/national_partners/entries/0/how" in pointers
    assert agent_files.api_root(published) == "api/v1"


def test_orientation_names_the_new_rows(rows):
    text = agent_files.llms_txt(publish(rows))
    assert "`cyber_agency`" in text


# The rendered-page gate: hand-written HTML, expected words worked out by the oracle from the data.


def card(rows_html):
    return f"""<article class="card" data-j="GB" id="c-gb"><div class="row" data-track="4"><div class="k">Form</div><div class="v">Unit</div></div>{rows_html}
    <div class="row" data-track="8"><div class="k">Mandate</div><div class="v">Evaluate</div></div></article>"""


def cite(n="gb-source", *more):
    anchors = ",".join(
        f'<a class="cn" data-source-id="{sid}" href="u">{number}</a>'
        for number, sid in enumerate((n, *more), 1)
    )
    return f'<span class="cites">{anchors}</span>'


HOW_SCA = "works with the institute on synthetic evaluation task sca."
HOW_LAB = "works with the institute on synthetic evaluation task lab."


def fold(*pairs):
    items = "".join(
        f'<li><span class="pname">{n}{cite()}</span> <span class="phow">{h[:1].lower() + h[1:]}</span></li>'
        for n, h in pairs
    )
    label = f"The {len(pairs)} partners" if len(pairs) > 1 else f"About {pairs[0][0]}"  # the page's foldLabel
    return f'<details class="more quiet partner-how value-aside"><summary>{label}</summary><ul>{items}</ul></details>'


def good_rows():
    return (
        f'<div class="row" data-track="5"><div class="k">Head</div><div class="v">Synthetic lead, Director{cite()}</div></div>'
        f'<div class="row" data-track="6"><div class="k">Reports to</div><div class="v">Test ministry{cite()}</div></div>'
        '<div class="row" data-track="7"><div class="k">Partners</div><div class="v">'
        '<span class="partners"><span class="meta-item"><span class="partner">SCA (synthetic public body)</span></span><span class="sep-gap"> </span>'
        f'<span class="meta-item"><span class="partner">LAB (synthetic public body, planned)</span>{cite()}</span></span>'
        + fold(("SCA", HOW_SCA), ("LAB", HOW_LAB))
        + "</div></div>"
    )


def members_card(rows, html=None):
    """Move the hand-worked SCA/LAB fixture into Form, with one members fold."""
    rows["institutes"][0]["legal_form"] = "federation_of_existing_bodies"
    for body in partners(rows)["entries"]:
        body["relation"] = "member"
    soup = BeautifulSoup(card(good_rows()) if html is None else html, "html.parser")
    partner_row = soup.select_one('.row[data-track="7"]').extract()
    members = soup.new_tag("div", attrs={"class": "members value-aside"})
    names = soup.new_tag("span", attrs={"class": "member-names"})
    items = soup.new_tag("ul", attrs={"class": "member-list"})
    for index, item in enumerate(partner_row.select(".partner")):
        item.string = item.get_text().replace(", works with)", ")").replace(", planned)", ")")
        if index:
            separator = soup.new_tag("span", attrs={"class": "sep-gap"})
            separator.string = " "
            names.append(separator)
        name = soup.new_tag("span", attrs={"class": "meta-item"})
        name.string = item.get_text().split(" (")[0]
        names.append(name)
        li = soup.new_tag("li")
        li.append(item.extract())
        li.append(BeautifulSoup(cite(), "html.parser"))
        items.append(li)
    names.append(partner_row.select_one(".partners .cites").extract())
    members.append(names)
    detail = soup.new_tag("details", attrs={"class": "more quiet member-details value-aside"})
    summary = soup.new_tag("summary")
    count = len(items.select("li"))
    summary.string = f"The {count} members" if count > 1 else "About " + names.select_one(".meta-item").get_text()
    detail.append(summary)
    detail.append(items)
    how = partner_row.select_one(".partner-how").extract()
    how.name = "div"
    how["class"] = ["partner-how"]
    how.select_one("summary").decompose()  # inside the members fold the explanations follow the list under the fold's own label
    detail.append(how)
    members.append(detail)
    soup.select_one('.row[data-track="4"] .v').append(members)
    return str(soup)


@pytest.fixture
def members_fold(monkeypatch):
    """The members fold's rules do not depend on the count: with the inline limit at one, the two-member fixture takes the fold."""
    monkeypatch.setattr(check_page, "CARD_MEMBERS_INLINE", 1)


def members_inline(rows):
    """Up to three members, one line each with what it does in the network and one citation group (owner, 16 Dec 2026, item 3)."""
    soup = BeautifulSoup(members_card(rows), "html.parser")
    lines = "".join(f'<li class="running-text">{name} (synthetic public body)<span class="member-how">: {how}</span>{cite()}</li>' for name, how in (("SCA", HOW_SCA), ("LAB", HOW_LAB)))
    soup.select_one(".members").replace_with(BeautifulSoup(f'<ul class="members member-list value-aside" role="list">{lines}</ul>', "html.parser"))
    return str(soup)


def test_page_oracle_members_inline_up_to_three(rows):
    html = members_inline(rows)
    assert page_errors(rows, html) == []
    for broken, message in (
        (html.replace(HOW_SCA, "a different task.", 1), "Members: a line reads"),
        (html.replace('<span class="member-how">: ' + HOW_SCA + "</span>", "", 1), "Members: a line reads"),
        (html.replace(cite() + "</li>", "</li>", 1), "one citation group"),
        (html.replace('(synthetic public body)<span class="member-how">', "(synthetic public body)" + cite() + '<span class="member-how">', 1), "one citation group"),
        (html.replace('<ul class="members member-list value-aside" role="list">', '<ul class="members member-list value-aside" role="list"><span class="member-names">SCA</span>', 1), "no names line or fold"),
    ):
        assert any(message in e for e in page_errors(rows, broken)), message


def test_page_oracle_members_inline_drops_a_generic_how_per_line(rows):
    """A generic sentence (how_generic) is dropped from its own line even when another member says something specific."""
    html = members_inline(rows)
    next(e for e in partners(rows)["entries"] if e["acronym"] == "SCA")["how_generic"] = True
    html = html.replace('<span class="member-how">: ' + HOW_SCA + "</span>", "", 1)
    assert page_errors(rows, html) == []


def oracle_data(rows):
    published = publish(rows)
    published["jurisdictions"][0]["id"] = "GB"
    return published


def page_errors(rows, html):
    return check_page.check_leadership_rows(html, oracle_data(rows))


def test_page_oracle_accepts_the_expected_card(rows):
    assert page_errors(rows, card(good_rows())) == []


def test_page_oracle_accepts_members_only_and_rejects_an_extra_partners_row(rows, members_fold):
    html = members_card(rows)
    assert page_errors(rows, html) == []
    extra = BeautifulSoup(card(good_rows()), "html.parser").select_one('.row[data-track="7"]')
    assert any("card rows" in e for e in page_errors(rows, html.replace("</article>", str(extra) + "</article>")))


def test_page_oracle_members_line_shows_three_then_a_count(rows):
    html = BeautifulSoup(members_card(rows), "html.parser")
    partners(rows)["entries"] += [entry(f"x{k}", "member") for k in range(6)]
    rows["sources"][0]["excerpts"][0]["supports"] += [
        f"{BASE}/national_partners/entries/{k}/{field}"
        for k in range(2, 8)
        for field in ("name", "relation", "how", "what")
    ]
    names = ["SCA", "LAB", "X0", "X1", "X2", "X3", "X4", "X5"]  # cyber first, then authored order
    line = ('<span class="member-names">' + '<span class="sep-gap"> </span>'.join(f'<span class="meta-item">{name}</span>' for name in names[:3])
            + '<span class="sep-gap"> </span><span class="meta-item"><span class="more-count">and 5 more</span></span>' + cite() + '</span>')
    html.select_one(".member-names").replace_with(BeautifulSoup(line, "html.parser"))
    items = '<ul class="member-list">' + "".join(f'<li>{name} (synthetic public body){cite()}</li>' for name in names) + '</ul>'
    html.select_one(".member-list").replace_with(BeautifulSoup(items, "html.parser"))
    html.select_one(".member-details > summary").string = "The 8 members"
    hows = fold(*[(name, f"Works with the institute on synthetic evaluation task {name.lower()}.") for name in names])
    html.select_one(".partner-how ul").replace_with(BeautifulSoup(hows, "html.parser").select_one("ul"))
    assert page_errors(rows, str(html)) == []
    html.select_one(".member-list li:last-child").decompose()
    assert any("Members: shows" in e for e in page_errors(rows, str(html)))


def test_page_oracle_keeps_each_fold_with_its_own_bodies(rows, members_fold):
    html = BeautifulSoup(members_card(rows), "html.parser")
    partners(rows)["entries"].append(entry("other"))
    rows["sources"][0]["excerpts"][0]["supports"] += [
        f"{BASE}/national_partners/entries/2/{field}" for field in ("name", "relation", "how", "what")
    ]
    partner_row = (
        '<div class="row" data-track="7"><div class="k">Partners</div><div class="v">'
        f'<span class="partners"><span class="partner">OTHER (synthetic public body)</span>{cite()}</span>'
        + fold(("OTHER", "works with the institute on synthetic evaluation task other."))
        + '</div></div>'
    )
    html.select_one('.row[data-track="6"]').insert_after(BeautifulSoup(partner_row, "html.parser"))
    assert page_errors(rows, str(html)) == []
    member_hows, partner_hows = html.select(".partner-how ul")
    partner_hows.replace_with(copy.copy(member_hows))
    assert any("Partners: fold-out shows" in e for e in page_errors(rows, str(html)))


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("SCA (synthetic public body)", "SCA (synthetic public body, member)", "Members: shows"),
        ("SCA (synthetic public body)", "LAB (synthetic public body)", "Members: shows"),
        (HOW_SCA, "a different task.", "Members: fold-out shows"),
    ],
)
def test_page_oracle_members_mutations(rows, members_fold, old, new, message):
    html = members_card(rows)
    assert old in html
    assert any(message in e for e in page_errors(rows, html.replace(old, new, 1)))


def test_page_oracle_members_require_row_and_fold_citations(rows, members_fold):
    html = BeautifulSoup(members_card(rows), "html.parser")
    html.select_one(".member-names .cites").decompose()
    assert any("Members: citations []" in e for e in page_errors(rows, str(html)))
    html = BeautifulSoup(members_card(rows), "html.parser")
    html.select_one(".pname .cites").decompose()
    assert any("Members: fold-out citations" in e for e in page_errors(rows, str(html)))
    html = BeautifulSoup(members_card(rows), "html.parser")
    html.select_one(".member-list .cites").decompose()
    assert any("Members: gloss citations" in e for e in page_errors(rows, str(html)))


def test_page_oracle_members_only_tail_is_on_partners(rows, members_fold):
    html = BeautifulSoup(members_card(rows), "html.parser")
    partners(rows)["entries"][1].pop("cyber_agency")
    partners(rows)["notes"] = "Cyber agency searched on 20 October 2026 (en)."
    prune(rows)
    # No cyber priority now: the authored LAB precedes SCA, on the line and in the fold.
    members = html.select_one(".members")
    line = members.select_one(".member-names")
    first, second = line.select(".meta-item")
    first.string, second.string = second.get_text(), first.get_text()
    for ul in members.select("ul"):
        ul.insert(0, ul.select("li")[1].extract())
    tail_row = '<div class="row" data-track="7"><div class="k">Partners</div><div class="v"><span class="partners"><span class="partners-none">cyber agency not published</span></span></div></div>'
    html.select_one('.row[data-track="6"]').insert_after(BeautifulSoup(tail_row, "html.parser"))
    assert page_errors(rows, str(html)) == []
    tail = html.select_one(".partners-none").extract()
    line.append(tail)
    errors = page_errors(rows, str(html))
    assert any("Members: the muted tail" in e for e in errors)
    assert any("Partners: the muted tail" in e for e in errors)


def test_reports_to_shows_the_english_name_alone(rows):
    """Originals by layer (Naming, owner, 4 Dec 2026): Reports to is summary text, the English name with no original."""
    rows["institutes"][0]["reports_to"].update(name="Ministère local", name_en="Test ministry")
    name = '<span>Test <span class="cite-glue">ministry' + cite() + '</span></span>'
    html = card(good_rows().replace('Test ministry' + cite(), name))
    assert page_errors(rows, html) == []
    for broken in (
        html.replace('<span>Test <span', '<span class="original-text" aria-description="Ministère local" tabindex="0">Test <span'),  # the former tip route
        html.replace('<span>Test <span', '<span aria-description="Ministère local">Test <span'),
        html.replace('<span>Test <span', '<span tabindex="0">Test <span'),  # a focus stop alone
        html.replace('</span></span>', '</span></span> <span class="original small">Ministère local</span>', 1),
    ):
        assert any('Reports to: summary text shows the English name alone' in e for e in page_errors(rows, broken))


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("Synthetic lead, Director", "Synthetic lead", "Head: shows"),
        ("Test ministry", "Other ministry", "Reports to: shows"),
        ("SCA (synthetic public body)", "SCA (synthetic public body, works with)", "Partners: shows"),
        (
            "SCA (synthetic public body)",
            "SCA (synthetic public body, member)",
            "Partners: shows",
        ),
        (
            "SCA (synthetic public body)",
            "SCA (works with)",
            "Partners: shows",
        ),
        (
            '<span class="partner">SCA (synthetic public body)',
            '<span class="partner">LAB (synthetic public body, planned)',
            "Partners: shows",
        ),
        ('<a class="cn" data-source-id="gb-source" href="u">1</a>', "", "citations"),
        # the how sentence belongs in the fold-out, not on the line
        (
            "SCA (synthetic public body)",
            "SCA (synthetic public body) " + HOW_SCA,
            "Partners: shows",
        ),
        (HOW_LAB, "Another sentence.", "fold-out shows"),
    ],
)
def test_page_oracle_mutations(rows, old, new, message):
    html = card(good_rows()).replace(old, new, 1)
    assert any(message in e for e in page_errors(rows, html)), page_errors(rows, html)


def test_page_oracle_fold_out_follows_card_order(rows):
    html = card(
        good_rows().replace(
            fold(("SCA", HOW_SCA), ("LAB", HOW_LAB)),
            fold(("LAB", HOW_LAB), ("SCA", HOW_SCA)),
        )
    )
    assert any("fold-out shows" in e for e in page_errors(rows, html))


@pytest.mark.parametrize("generic", [False, True])
@pytest.mark.parametrize("label", ["Members", "Partners"])
def test_page_oracle_groups_by_the_data_with_cited_names(rows, members_fold, generic, label):
    # Bodies a source names together share their group's one sentence; generic ones are named together without one (owner, 16 Dec 2026).
    singular, plural = "Is one of the bodies the institute brings together.", "Are the bodies the institute brings together, SCA chief among them."
    for partner in partners(rows)["entries"]:
        partner["how"] = singular
        if generic:
            partner["how_generic"] = True
    if not generic:
        partners(rows)["groups"] = [{"id": "npg-test", "how": plural, "entry_ids": [e["id"] for e in partners(rows)["entries"]]}]
    said = "" if generic else plural[:1].lower() + plural[1:]
    grouped = (
        '<details class="more quiet partner-how value-aside"><summary>The 2 partners</summary><ul><li>'
        f'<span class="pname">SCA{cite()}</span> and <span class="pname">LAB{cite()}</span>'
        + (f' <span class="phow">{said}</span>' if said else "")
        + "</li></ul></details>"
    )
    html = card(good_rows().replace(fold(("SCA", HOW_SCA), ("LAB", HOW_LAB)), grouped))
    if label == "Members":
        html = members_card(rows, html)
    assert page_errors(rows, html) == []
    assert check_page.check_citation_ends(BeautifulSoup(html, "html.parser")) == []
    # A citation for the group cannot substitute for the second name's own citation.
    missing = html.replace(f"LAB{cite()}</span>", "LAB</span>")
    assert any("fold-out citations" in e for e in page_errors(rows, missing))
    if said:
        singular_said = html.replace(said, singular[:1].lower() + singular[1:])
        assert any("fold-out shows" in e for e in page_errors(rows, singular_said))
    repeated = BeautifulSoup(html, "html.parser")
    repeated.select_one(".partner-how ul").replace_with(BeautifulSoup(fold(("SCA", singular), ("LAB", singular)), "html.parser").select_one("ul"))
    assert any("fold-out shows" in e for e in page_errors(rows, str(repeated)))


def test_page_oracle_groups_nothing_the_data_does_not_group(rows):
    # The page matches no text: identical hows outside a group read once per body (row_checks refuses them in the data).
    singular = "Works with the institute on synthetic evaluation tasks."
    for partner in partners(rows)["entries"]:
        partner["how"] = singular
    html = card(good_rows().replace(fold(("SCA", HOW_SCA), ("LAB", HOW_LAB)), fold(("SCA", singular), ("LAB", singular))))
    assert page_errors(rows, html) == []


def test_page_oracle_card_line_shows_three_then_a_count(rows):
    partners(rows)["entries"] += [entry(f"x{k}") for k in range(6)]
    rows["sources"][0]["excerpts"][0]["supports"] += [
        f"{BASE}/national_partners/entries/{k}/{f}"
        for k in range(2, 8)
        for f in ("name", "relation", "how", "what")
    ]
    names = ["SCA", "X0", "X1", "X2", "X3", "X4", "X5", "LAB"]
    original = str(BeautifulSoup(good_rows(), "html.parser").select_one(".partners"))
    line = '<span class="partners">' + '<span class="sep-gap"> </span>'.join(
        f'<span class="meta-item"><span class="partner">{n} (synthetic public body{", planned" if n == "LAB" else ""})</span></span>'
        for n in names
    ) + cite() + '</span>'
    html = card(
        good_rows()
        .replace(
            original,
            line,
        )
        .replace(
            fold(("SCA", HOW_SCA), ("LAB", HOW_LAB)),
            fold(
                *[
                    (
                        n,
                        f"Works with the institute on synthetic evaluation task {n.lower()}.",
                    )
                    for n in names
                ]
            ),
        )
    )
    assert any(
        "Partners: shows" in e for e in page_errors(rows, html)
    )  # eight on the line: five too many, and no count
    kept = names[:3]
    line = '<span class="partners">' + '<span class="sep-gap"> </span>'.join(
        f'<span class="meta-item"><span class="partner">{n} (synthetic public body)</span></span>'
        for n in kept
    ) + '<span class="sep-gap"> </span><span class="meta-item"><span class="more-count">and 5 more</span></span>' + cite() + '</span>'
    ok = card(
        good_rows()
        .replace(
            original,
            line,
        )
        .replace(
            fold(("SCA", HOW_SCA), ("LAB", HOW_LAB)),
            fold(
                *[
                    (
                        n,
                        f"Works with the institute on synthetic evaluation task {n.lower()}.",
                    )
                    for n in names
                ]
            ),
        )
    )
    assert page_errors(rows, ok) == []
    truncated = BeautifulSoup(ok, "html.parser")
    truncated.select("details.partner-how li")[-1].decompose()
    assert any("fold-out shows" in e for e in page_errors(rows, str(truncated)))

    # X5 is seventh in display order: its how source must occur only in the fold.
    rows["sources"][0]["excerpts"][0]["supports"].remove(
        f"{BASE}/national_partners/entries/7/how"
    )
    detail_source(rows, "how", index=7)
    assert problems(rows) == []
    shown = publish(rows)["institutes"][0]["display"]["rows"]["partners"]
    assert shown["cited"] == ["gb-source"]
    folded = {item["id"]: item for item in shown["fold_items"]}
    assert folded["np-test-x5"]["cited"] == ["gb-source", "detail-source"]
    assert any("fold-out citations" in e for e in page_errors(rows, ok))
    cited = ok.replace(
        f"X5{cite()}</span>",
        f"X5{cite('gb-source', 'detail-source')}</span>",
    )
    assert page_errors(rows, cited) == []


def test_page_oracle_tail_and_dash(rows):
    partners(rows)["entries"] = [
        e for e in partners(rows)["entries"] if not e.get("cyber_agency")
    ]
    partners(rows)["notes"] = "Cyber agency searched on 20 October 2026 (en)."
    prune(rows)
    html = card(
        good_rows()
        .replace(
            '<span class="meta-item"><span class="partner">SCA (synthetic public body)</span></span><span class="sep-gap"> </span>', ""
        )
        .replace(fold(("SCA", HOW_SCA), ("LAB", HOW_LAB)), fold(("LAB", HOW_LAB)))
    )
    assert any(
        "expected" in e and "cyber agency not published" in e
        for e in page_errors(rows, html)
    )
    html = html.replace(
        cite() + "</span></span>",
        '</span><span class="sep-gap"> </span><span class="meta-item"><span class="partners-none">cyber agency not published</span>'
        + cite()
        + "</span></span>",
        1,
    )
    assert page_errors(rows, html) == []
    rows["institutes"][0]["reports_to"] = {"state": "not_applicable"}
    prune(rows)
    assert any(
        "not applicable must be the muted dash" in e for e in page_errors(rows, html)
    )
    na = '<span class="missing na"><span aria-hidden="true">–</span><span class="vh">Not applicable</span></span>'
    fixed = html.replace(f"Test ministry{cite()}", na)
    assert page_errors(rows, fixed) == []


def test_page_oracle_every_card_needs_the_rows_once_any_has_them(rows):
    second = copy.deepcopy(rows["institutes"][0])
    second.update(id="gb-other", jurisdiction_id="FR")
    for key in ("head", "reports_to", "national_partners"):
        del second[key]
    published = oracle_data(rows)
    published["institutes"].append(second)
    html = (
        card(good_rows())
        + '<article class="card" data-j="FR" id="c-fr"><div class="row" data-track="4"><div class="k">Form</div><div class="v">x</div></div></article>'
    )
    assert any(
        "every institute needs all three rows" in e
        for e in check_page.check_leadership_rows(html, published)
    )


def test_page_without_rows_is_accepted_when_the_data_has_none(dataset):
    published = publish(copy.deepcopy(dataset))
    assert check_page.check_leadership_rows(card(""), published) == []
    soup = BeautifulSoup(card(""), "html.parser")
    assert soup.select_one("#c-gb")


def test_rule_tables_report_the_rows(rows):
    from pathlib import Path

    from scripts.rule_tables import Report

    report = Report(publish(rows), Path("work/reports/rule-tables.md"), [], None)
    text = report.rows()
    assert "stated: Synthetic lead" in text
    assert "stated: Test ministry" in text
    assert "stated: 2 entries (planned 1; works_with 1); cyber agency present" in text
    partners(rows)["entries"].pop(1)
    partners(rows)["notes"] = "Cyber agency searched on 20 October 2026 (en)."
    assert (
        "no cyber agency" in Report(publish(prune(rows)), Path("x.md"), [], None).rows()
    )


def test_rule_tables_without_rows_say_not_recorded(dataset):
    from pathlib import Path

    from scripts.rule_tables import Report

    text = Report(publish(copy.deepcopy(dataset)), Path("x.md"), [], None).rows()
    assert text.count("not recorded") == 3


def test_head_must_be_a_person_of_the_same_institute(rows):
    other = copy.deepcopy(rows["institutes"][0])
    other["id"] = "gb-other"
    other["people"] = [
        {
            "id": "other-lead",
            "name": "Other lead",
            "role": "Director",
            "title_status": "published",
            "source_ids": ["gb-source"],
        }
    ]
    other["head"]["person_id"] = "other-lead"
    rows["institutes"].append(other)
    assert not any(e.startswith("gb-other: head") for e in check_rows(rows))
    rows["institutes"][0]["head"]["person_id"] = (
        "other-lead"  # a person, but of another institute
    )
    assert any(
        "gb-test: head.person_id 'other-lead' is not a person of this institute" in e
        for e in check_rows(rows)
    )


def test_page_oracle_notices_a_dropped_partners_citation(rows):
    html = BeautifulSoup(card(good_rows()), "html.parser")
    html.select_one(".partners .cites").decompose()
    assert any("Partners: citations []" in e for e in page_errors(rows, str(html)))


def test_partners_without_acronym_sort_ties_by_authored_order():
    zentral = entry("z", "member")
    zentral.pop("acronym")
    zentral.update(name="Zentralstelle", name_en="Agency for A")
    plain = entry("bb", "member")
    assert [e["id"] for e in partner_order([zentral, plain])] == [
        "np-test-z",
        "np-test-bb",
    ]
    assert [e["id"] for e in partner_order([plain, zentral])] == [
        "np-test-bb",
        "np-test-z",
    ]


BETA = {"name": "Beta", "name_en": "Beta, Inc."}


@pytest.mark.parametrize(("beta", "hows", "fails"), [
    # The DE kind: one shared fact restated around the other member's name.
    (BETA, ["Forms the virtual nucleus with Beta in a first phase, taking on security.", "Forms the virtual nucleus with Alpha in a first phase, taking on safety."], True),
    # A name holding punctuation, overlapping a shorter one, is masked whole before clauses are split.
    (BETA, ["Forms the virtual nucleus with Beta in a first phase, taking on security.", "Forms the virtual nucleus with Alpha, Inc. in a first phase, taking on safety."], True),
    # Identical hows outside a group would read once per body (owner, 16 Dec 2026): put them in a group, or mark them generic.
    (BETA, ["Is listed among the institute's partners.", "Is listed among the institute's partners."], True),
    (BETA, ["Takes on the security side of the division of tasks with Beta.", "Takes on the safety side of the division of tasks with Alpha."], False),
    # The same fact told collectively, each naming both.
    (BETA, ["Alpha and Beta form the institute's virtual nucleus. Handles security.", "Beta and Alpha form the institute's virtual nucleus. Handles safety."], True),
    # A sentence repeated word for word is caught whichever partner it names.
    (BETA, ["Beta leads the institute's testing work. Provides advice.", "Beta leads the institute's testing work. Runs evaluations."], True),
    # Aliases of one partner read alike; names match as written (ß) and by group (İ against I).
    ({"name": "Groß Research", "acronym": "GR"}, ["GR leads the institute's testing work. Provides advice.", "Groß Research leads the institute's testing work. Runs evaluations."], True),
    ({"name": "Groß Research"}, ["Forms the virtual nucleus with Groß Research, providing advice.", "Forms the virtual nucleus with Alpha, running evaluations."], True),
    ({"name": "İstanbul Research"}, ["İstanbul Research runs independent evaluations.", "Istanbul Research runs independent evaluations, with Alpha."], True),
    # Hows that differ only by naming their own body pass.
    (BETA, ["Works with the institute on synthetic evaluation task alpha.", "Works with the institute on synthetic evaluation task beta."], False),
    # A shared phrase that names no partner is no shared fact.
    (BETA, ["Runs model evaluations, as part of the national network.", "Provides compute, as part of the national network."], False),
    # A name's closing full stop is part of the name, never a sentence break that detaches distinct verbs.
    (BETA, ["Audits Beta, Inc. AI systems for public services.", "Develops Alpha, Inc. AI systems for public services."], False),
])
def test_partner_hows_do_not_restate_a_shared_fact(beta, hows, fails):
    entries = [{"id": "np-a", "name": "Alpha", "name_en": "Alpha, Inc.", "how": hows[0]}, {"id": "np-b", **beta, "how": hows[1]}]
    assert bool(row_checks.shared_how_errors([{"id": "x", "national_partners": {"entries": entries}}])) == fails


@pytest.mark.parametrize(("change", "fails"), [
    (lambda p: p.update(groups=[{"id": "npg-x", "how": "Are listed together.", "entry_ids": ["np-a", "np-b"]}]), False),
    (lambda p: [e.update(how_generic=True) for e in p["entries"]], False),
    (lambda p: p["entries"][0].update(how_generic=True), True),
    (lambda p: None, True),
])
def test_identical_hows_pass_in_one_group_or_all_generic(change, fails):
    partners = {"entries": [{"id": "np-a", "name": "Alpha", "how": "Is listed."}, {"id": "np-b", "name": "Beta", "how": "Is listed."}]}
    change(partners)
    assert bool(row_checks.shared_how_errors([{"id": "x", "national_partners": partners}])) == fails


@pytest.mark.parametrize(("group", "member_b", "generic_b", "message"), [
    ({"id": "npg-x", "how": "Are listed together.", "entry_ids": ["np-a", "np-b"]}, False, False, None),
    ({"id": "npg-x", "how": "Are listed together.", "entry_ids": ["np-a", "np-z"]}, False, False, "names unknown entries"),
    ({"id": "npg-x", "how": "Are listed together.", "entry_ids": ["np-a", "np-b"]}, True, False, "mixes members"),
    ({"id": "npg-x", "how": "Are listed together.", "entry_ids": ["np-a", "np-b"]}, False, True, "generic how"),
    ({"id": "npg-x", "how": "Alpha and Beta are listed.", "entry_ids": ["np-a", "np-b"]}, False, False, "opens on its verb"),
    ({"id": "npg-x", "how": "Are listed. Twice.", "entry_ids": ["np-a", "np-b"]}, False, False, "one sentence"),
    ({"id": "npg-x", "how": "Are " + " ".join(["listed"] * 25) + ".", "entry_ids": ["np-a", "np-b"]}, False, False, "26 words"),
])
def test_partner_groups(group, member_b, generic_b, message):
    entries = [
        {"id": "np-a", "name": "Alpha", "relation": "works_with", "how": "Is listed."},
        {"id": "np-b", "name": "Beta", "relation": "member" if member_b else "works_with", "how": "Is listed.", **({"how_generic": True} if generic_b else {})},
    ]
    errors = row_checks.group_errors("x", {"entries": entries, "groups": [group, group] if message is None else [group]}, set())
    if message is None:  # the same group twice: ids repeat and each entry is in two groups
        assert any("not unique" in e for e in errors) and any("already in" in e for e in errors)
        assert row_checks.group_errors("x", {"entries": entries, "groups": [group]}, set()) == []
    else:
        assert any(message in e for e in errors), errors
