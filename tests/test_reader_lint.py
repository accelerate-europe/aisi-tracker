"""The reader-text lint: mechanical classes are errors in a migrated record and counted warnings elsewhere; judgement
classes are listed for the reviewer (scripts/reader_text.py, docs/design/claims-1.1.md section 5)."""

import pytest

from scripts.reader_text import lint_errors, lint_reader_text, lint_warnings, stale

AS_OF = "2026-11-14"


def data(**record):
    """One jurisdiction with the given fields, as authored."""
    return {"dataset": {"as_of": AS_OF}, "jurisdictions": [{"id": "XX", **record}], "institutes": [], "changelog": []}


def classes(d, migrated=frozenset()):
    return sorted({hit[0] for hit in lint_reader_text(d, set(migrated))})


@pytest.mark.parametrize("text, found", [
    ("Several chapters commence 28 October 2026.", "commence 28 October 2026"),
    ("Several chapters commence on 28 October 2026.", "commence on 28 October 2026"),
    ("Its report is due 13 Nov 2026.", "is due 13 Nov 2026"),
    ("The law was still in draft in July 2026.", "still in draft in July 2026"),
    ("The act will take effect in October 2026.", "will take effect in October 2026"),
    ("The act is due to enter into force in July 2026.", "is due to enter into force in July 2026"),
    ("The act is scheduled to enter into force on 1 July 2026.", "is scheduled to enter into force on 1 July 2026"),
    ("The rules are set to take effect in August 2026.", "are set to take effect in August 2026"),
])
def test_future_wording_about_a_past_date(text, found):
    assert stale(text, AS_OF) == found


@pytest.mark.parametrize("text", [
    "The amendments are to take effect on 1 February 2027.",  # still ahead
    "The secretariat is to be based in Kuala Lumpur, as announced in January 2026.",  # the date is another clause's
    "The regulation took effect on 22 January 2026.",  # past tense
    "Displayed as in force from 1 June 2026.",
    "Its report is due in November 2026.",  # the month of as_of has not ended
    "It will open soon. Funding was approved in July 2026.",  # another sentence's date
    "It will evaluate models trained before 1 January 2025.",  # a date that is not the action's
    "The review was scheduled for February 2027.",  # a plan in the past tense is a warning, not this error
    "It will use data from July 2026.",  # the date describes the data
    "The act was scheduled to take effect in July 2026 and did so.",  # a past plan, not a pending one
    "The chapters were expected to commence on 28 October 2026.",
    "Parliament voted for the law to enter into force in March 2026.",
])
def test_future_wording_that_is_not_stale(text):
    assert stale(text, AS_OF) is None


def test_timeline_events_are_worded_as_of_their_date():
    d = data(timeline=[{"description": "The decision will enter into force on 21 February 2024."}])
    assert "future wording about a past date" not in classes(d)


@pytest.mark.parametrize("text", [
    "The resolution, PDF pages 145 and 158, concerns research.",
    "No role is assigned in the reviewed passages.",
    "The subsequently retrieved official journal confirms publication.",
    "This record supplies no amount.",
    "Its roles are described as pending in the cited sources.",
    "The only bodies found are AI Act authorities.",
])
def test_workshop_words(text):
    assert "workshop words" in classes(data(summary=text))


@pytest.mark.parametrize("text, found", [
    ("We checked the ministry's register.", "We checked"),
    ("The saved rendered copy shows the date.", "saved rendered copy"),
    ("Searches covered indexed public English sources.", "Searches covered"),
    ("A government account (primary) says so.", "(primary)"),
    ("A press report seen in search results gave a date.", "seen in search results"),
    ("Opened and read the ministry announcement.", "Opened and read"),
    ("The dated snapshot matters.", "dated snapshot"),
    ("No institute appears in indexed public sources.", "indexed public"),
    ("The page was read through a web reader.", "web reader"),
    ("The reader extract gives the date.", "reader extract"),
    ("Fresh access failed.", "Fresh access"),
    ("This supersedes the earlier access limit.", "earlier access limit"),
])
def test_how_we_checked(text, found):
    hits = [hit for hit in lint_reader_text(data(notes=text), set()) if "check" in hit[0]]
    assert hits == [("how we checked", "XX", "/jurisdictions/0/notes", found)]


@pytest.mark.parametrize("text, found", [
    ("The decree was not retrieved.", "retrieved"),
    ("The figure was re-checked in March.", "re-checked"),
    ("Enactment was not verified in the sources.", "not verified"),
    ("The full text was not read.", "was not read"),
    ("The full report could not be opened.", "could not be opened"),
    ("The agreement imposes access limitations on model weights.", "access limitations"),
    ("The bill was not read a second time in the Senate.", "was not read"),
    ("No body was found in this check.", "this check"),
    ("This supports the claim that it exists.", "This supports the claim"),
    ("The law requires search results to identify advertisements.", "search results"),
    ("Retained copies must be available to the regulator.", "Retained copies"),
    ("Applicants undergo an identity check; this check is mandatory.", "this check"),
    ("This supports a claim for compensation.", "This supports a claim"),
    ("Read the ministry's strategy and its annex.", "Read the"),
    ("What followed? Read the ministry's report.", "? Read the"),
    ("The press release returned HTTP 403.", "HTTP 403"),
    ("The queries were not a site-restricted search.", "site-restricted"),
    ("The probes were not a fluent full-language review.", "fluent full-language review"),
])
def test_verbs_that_also_name_real_acts_are_only_listed(text, found):
    hits = [hit for hit in lint_reader_text(data(notes=text), set()) if "check" in hit[0]]
    assert hits == [("possible check wording", "XX", "/jurisdictions/0/notes", found)]
    assert lint_errors(data(notes=text), {"XX"}) == []


@pytest.mark.parametrize("text", [
    "The bill was read a second time in the Senate.",
    "The bill was read for the first time on 2 May.",
    "This supports deployment assurance but not model evaluation.",
    "The institute reviewed all 100 recommendations.",
    "The regulator checks compliance with approved standards.",
    "The institute studies retrieval-augmented generation.",
    "The institute publishes model snapshots.",
    "The regulator reviewed documents from applicants.",
    "The committee reviewed provisions on transparency.",
    "The agreement imposes access limits on model weights.",
    "The bill was read and passed.",
    "Outputs are checked against benchmarks.",
    "The facility was opened in 2025.",
    "The audit found gaps; this audit covered 2025.",
])
def test_how_we_checked_leaves_findings(text):
    assert "how we checked" not in classes(data(notes=text))


def test_how_we_checked_is_an_error_only_in_a_migrated_record_and_spares_next_check():
    d = data(timeline=[{"description": "Searches covered indexed public sources."}],
             next_check={"reason": "Routine yearly re-check."},
             check={"log": [{"date": AS_OF, "text": "Searches covered indexed public sources."}]})
    assert lint_errors(d, {"XX"}) == ["/jurisdictions/0/timeline/0/description: how we checked: 'Searches covered'"]
    assert lint_errors(d, set()) == []
    assert lint_warnings(d, set())[0].startswith("reader text [how we checked]: 1 in 1 records")


def test_short_month():
    assert classes(data(summary="It reported on 26 Nov 2024.")) == ["short month"]
    assert classes(data(summary="It reported on 26 November 2024 and in May 2025.")) == []


def test_reading_notes_belong_in_check_log():
    d = data(check={"log": [{"date": "2026-11-01", "text": "Read PDF pages 145 and 158 in the retrieved copy."}]})
    assert classes(d) == []


@pytest.mark.parametrize("field", ["summary", "log"])
@pytest.mark.parametrize("text, found", [
    ("Read 2026-11-15-poland-centre.", "2026-11-15-poland-centre"),
    ("Research pass 2026-11-15-poland-centre searched the ministry.", "Research pass 2026-11-15-poland-centre"),
    ("RESEARCH PASS for the centre: 2026-11-15-poland-centre searched the ministry.", "RESEARCH PASS for the centre: 2026-11-15-poland-centre"),
    ("Read the announcement dated 2026-11-15.", None),
    ("Read source pl-nask-korea-aisi-2026.", None),
    ("Research pass searched the ministry on 2026-11-15.", None),
])
def test_research_pass_ids_in_reader_text(field, text, found):
    d = data(summary=text) if field == "summary" else data(check={"log": [{"date": AS_OF, "text": text}]})
    pointer = "/jurisdictions/0/summary" if field == "summary" else "/jurisdictions/0/check/log/0/text"
    hits = [hit for hit in lint_reader_text(d, set()) if hit[0] == "research pass id"]
    assert hits == ([] if found is None else [("research pass id", "XX", pointer, found)])


def test_research_pass_id_is_an_error_only_in_a_migrated_record():
    d = data(check={"log": [{"date": AS_OF, "text": "Read 2026-11-15-poland-centre."}]})
    assert lint_errors(d, {"XX"}) == ["/jurisdictions/0/check/log/0/text: research pass id: '2026-11-15-poland-centre'"]
    assert lint_warnings(d, {"XX"}) == []
    assert lint_errors(d, set()) == []
    assert lint_warnings(d, set())[0].startswith("reader text [research pass id]: 1 in 1 records")


def test_a_finding_in_check_log_is_listed():
    d = data(check={"log": [{"date": "2026-11-01", "text": "Article 5 designates the commission as single point of contact."}]})
    assert classes(d) == ["finding in check.log"]


def test_errors_only_in_a_migrated_record_warnings_elsewhere():
    log = {"log": [{"date": "2026-11-01", "text": "Searched on 26 Nov 2026 in Polish."}]}
    d = data(check=log)
    assert lint_errors(d, set()) == []
    assert lint_errors(d, {"XX"}) == ["/jurisdictions/0/check/log/0/text: short month: '26 Nov 2026'"]
    assert lint_warnings(d, {"XX"}) == []
    assert lint_warnings(d, set())[0].startswith("reader text [short month]: 1 in 1 records")


def test_generated_texts_of_a_migrated_record_are_not_linted():
    d = data(summary="The only bodies found are AI Act authorities.")
    assert classes(d, {"XX"}) == []
    assert classes(d) == ["workshop words"]


def test_claims_are_checked_outside_their_quotes():
    claim = {"id": "claims-1", "kind": "function", "text": 'It says it does "not test models" for the ministry.'}
    assert classes(data(claims=[claim])) == []
    claim["text"] = "It is not a government evaluator."
    assert classes(data(claims=[claim])) == ["negative wording in a claim"]


@pytest.mark.parametrize("span, opening", [
    ("not only evaluates models", "not only"),
    ("not only evaluates models but also develops tests", None),
    ("Either evaluates models", "Either"),
    ("either evaluates models OR develops tests", None),
    ("neither evaluates models", "neither"),
    ("neither evaluates models nor develops tests", None),
    ("BOTH bodies evaluate models", "BOTH"),
    ("both evaluates models and develops tests", None),
    ("strengthens not only our joint commitment to safe and trustworthy artificial intelligence", "not only"),
    ("but not only evaluates models", "not only"),
    ("either evaluation oratory", "either"),
    ("neither evaluation northern research", "neither"),
    ("both bodies analyse androids", "both"),
    ("bothered by eitherwise wording", None),
])
def test_correlatives_in_claim_quotes(span, opening):
    claim = {"id": "claims-1", "kind": "function", "text": f'The institute says it "{span}".'}
    d = data(claims=[claim])
    hits = lint_reader_text(d, {"XX"})
    assert hits == ([] if opening is None else [
        ("open correlative in a quote", "XX", "/jurisdictions/0/claims/0/text", f"{opening}: {span[:80]}")])
    assert lint_errors(d, {"XX"}) == []
    assert bool(lint_warnings(d, {"XX"})) is (opening is not None)


def test_correlative_partner_must_be_in_the_same_quote():
    claim = {"id": "claims-1", "kind": "function", "text": 'It “not only evaluates models” and develops “tools but also tests”.'}
    assert lint_reader_text(data(claims=[claim]), set()) == [
        ("open correlative in a quote", "XX", "/jurisdictions/0/claims/0/text", "not only: not only evaluates models")]


def test_each_open_correlative_is_reported():
    claim = {"id": "claims-1", "kind": "function", "text": 'It "either evaluates either models".'}
    assert lint_reader_text(data(claims=[claim]), set()) == [
        ("open correlative in a quote", "XX", "/jurisdictions/0/claims/0/text", "either: either evaluates either models")
    ] * 2


def test_correlatives_are_checked_only_inside_claim_quotes():
    d = data(summary='It "not only evaluates models".',
             check={"log": [{"date": AS_OF, "text": 'Read that it "neither evaluates models".'}]},
             claims=[{"id": "claims-1", "kind": "function", "text": 'It both evaluates models using "either tests or tools".'}])
    assert "open correlative in a quote" not in classes(d)


def test_correlatives_in_institute_claims():
    d = data(institute_id="xx-institute")
    d["institutes"] = [{"id": "xx-institute", "claims": [
        {"id": "claims-1", "kind": "function", "text": 'It “neither evaluates models”.'}]}]
    assert lint_reader_text(d, {"XX"}) == [
        ("open correlative in a quote", "XX", "/institutes/0/claims/0/text", "neither: neither evaluates models")]


def test_judgement_classes_are_warnings_even_when_migrated():
    d = data(related_bodies=[{"name": "A", "role": "It runs a lab, not a national body."}],
             claims=[{"id": "claims-1", "kind": "function", "text": "It does not assign testing."}])
    assert lint_errors(d, {"XX"}) == []
    assert any(line.startswith("reader text [negative wording in a claim]") for line in lint_warnings(d, {"XX"}))


def test_a_repeated_verdict_is_listed_once_per_record():
    d = data(summary="It does not assign testing.", notes="These texts do not establish a role. This does not qualify.")
    assert [hit for hit in lint_reader_text(d, set()) if hit[0] == "verdict repeated in one record"] == [
        ("verdict repeated in one record", "XX", "/jurisdictions/XX", "3 verdicts")]


@pytest.mark.parametrize("text, hit", [
    ("Resolution 130 plans a network; no national advanced-model evaluation role is assigned.", True),
    ("A national mandate to evaluate advanced models was not established.", True),
    ("It is a regional process, not a national body.", True),
    ("The national AI strategy plans testing of algorithms.", False),
    ("It evaluates frontier models for the ministry.", False),
])
def test_national_advanced_severe_risk_as_a_bar(text, hit):
    assert ("national, advanced or severe-risk as a bar" in classes(data(summary=text))) is hit


def test_bar_words_are_listed_in_claims_too_but_never_errors():
    claim = {"id": "claims-1", "kind": "function", "text": "It has no national mandate to test models."}
    d = data(claims=[claim])
    assert "national, advanced or severe-risk as a bar" in classes(d, {"XX"})
    assert lint_errors(d, {"XX"}) == []


def test_ordinary_prose_is_not_workshop_words():
    assert classes(data(summary="Both bodies found vulnerabilities in the model.")) == []


def test_a_plan_in_the_past_tense_is_a_warning():
    d = data(summary="Full commission operation was scheduled for November.")
    assert classes(d) == ["plan in the past tense"]
    assert lint_errors(d, {"XX"}) == [] and classes(d, {"XX"}) == []  # a migrated record's summary is generated


def test_judgement_classes_read_claim_texts_and_bar_words_read_the_log():
    claim = {"id": "claims-1", "kind": "function", "text": "Resolution 130 gives it a role, not a national body."}
    found = classes(data(claims=[claim]), {"XX"})
    assert {"bare act number", "', not X' tail", "national, advanced or severe-risk as a bar"} <= set(found)
    log = {"log": [{"date": "2026-11-01", "text": "Searched; no national mandate was found for the centre."}]}
    assert "national, advanced or severe-risk as a bar" in classes(data(check=log))


def test_the_report_lists_every_hit():
    from scripts.reader_text import lint_report
    d = data(summary="It reported on 26 Nov 2024.", notes="It ran on 3 Dec 2025 and 4 Jan 2026.", claims=[])
    report = lint_report(d, set())
    assert "## short month (2)" in report and "/jurisdictions/0/summary" in report and "/jurisdictions/0/notes" in report


def test_a_past_plan_in_a_migrated_claim_is_not_an_error():
    claim = {"id": "claims-1", "kind": "fact", "text": "The act was scheduled to take effect in July 2026 and did so."}
    d = data(claims=[claim])
    assert lint_errors(d, {"XX"}) == []
    assert classes(d, {"XX"}) == ["plan in the past tense"]


@pytest.mark.parametrize("text, found", [
    ("Under the report's vision for 2030, it is to provide situation reports.", "the report's"),
    ("Under the report’s vision for 2030, it is to provide situation reports.", "the report’s"),
    ("CRADA announced as signed on this date, for research on evaluation.", "on this date"),
    ("Study published; exploration under way by this date", "by this date"),
])
def test_a_reference_outside_the_text(text, found):
    d = data(timeline=[{"description": text}])
    assert [(h[0], h[3]) for h in lint_reader_text(d, set())] == [("reference outside the text", found)]
    assert lint_errors(d, {"XX"}) == [f"/jurisdictions/0/timeline/0/description: reference outside the text: {found!r}"]


@pytest.mark.parametrize("text", [
    "The 2026 report of the AI taskforce sets out the report's vision for 2030.",  # the report is named first
    "The IA360 plan's milestone is the end of 2026.",
    "The 2026 report of the AI taskforce sets out the report’s vision for 2030.",
    "The agreement was signed on 17 December 2026; research began on this date.",  # the text gives the date
    "The government's report sets out a vision.",
    "It was set up on that date in the act.",
])
def test_a_text_that_names_what_it_refers_to(text):
    assert "reference outside the text" not in classes(data(summary=text))


def test_check_log_may_refer_to_its_own_date():
    d = data(check={"log": [{"date": AS_OF, "text": "Read the page as it stood on this date."}]})
    assert "reference outside the text" not in classes(d)
