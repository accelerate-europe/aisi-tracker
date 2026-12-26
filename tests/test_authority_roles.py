"""One set of AI Act role words: the generated summaries (pattern 4) and the page's AI Act lines read the same words."""

import json
from pathlib import Path

from scripts import build, summaries


def test_published_role_words_are_the_generators(dataset):
    published = build.export_dataset(dataset)
    assert published["dataset"]["display"]["authority_roles"] == summaries.ROLE_WORDS
    roles = {r for j in published["jurisdictions"] for b in j.get("related_bodies", []) for r in b.get("authority_roles") or []}
    assert roles <= set(summaries.ROLE_WORDS)  # every role in the data has its words


def test_published_basis_words_are_the_generators(dataset):
    published = build.export_dataset(dataset)
    assert published["dataset"]["display"]["designation_bases"] == summaries.BASIS_WORDS
    bases = {b["designation_basis"] for j in published["jurisdictions"] for b in j.get("related_bodies", [])
             if b.get("designation_state") == "designated"}
    assert bases <= set(summaries.BASIS_WORDS)  # every basis a designated authority has is worded


def test_every_basis_the_schema_allows_has_its_words():
    schema = json.loads((Path(__file__).parents[1] / "schema/aisi.schema.json").read_text())

    def enums(node):
        if isinstance(node, dict):
            if "designation_basis" in node and isinstance(node["designation_basis"], dict) and "enum" in node["designation_basis"]:
                yield node["designation_basis"]["enum"]
            for value in node.values():
                yield from enums(value)
        elif isinstance(node, list):
            for value in node:
                yield from enums(value)

    found = list(enums(schema))
    assert found  # the field is still declared with an enum
    found.append(schema["$defs"]["role_designation_basis"]["enum"])
    for values in found:
        assert set(values) - {"none_yet"} == set(summaries.BASIS_WORDS)  # none_yet is no basis: such a body is not designated
