"""Every schema field has a reader or a reason it is not shown.

A key read anywhere in a reader counts as read: institutes[].head.notes passes
because funding and jurisdiction notes are read. A known name under a new parent
is invisible to this check; reading the changed records is the net for that.
A name in a comment with a leading dot or quotes also counts as read. This says
only that some reader reads the name, not that every record's value is drawn.
"""

import json
import re
from pathlib import Path

from scripts.display import NON_DISPLAY_FIELDS

ROOT = Path(__file__).resolve().parents[1]
# Add any new generator that draws records here, including future state pages.
READERS = (
    "site/index.html",
    "scripts/display.py",
    "scripts/published.py",
    "scripts/row_checks.py",
    "scripts/flag_checks.py",
    "scripts/summaries.py",
    "scripts/method_copy.py",
    "scripts/agent_files.py",
    "scripts/state_pages.py",
)


def schema_paths():
    schema = json.loads((ROOT / "schema/aisi.schema.json").read_text())

    def walk(node, path="", refs=frozenset()):
        if isinstance(node, list):
            for child in node:
                yield from walk(child, path, refs)
            return
        if not isinstance(node, dict):
            return
        if (ref := node.get("$ref")) and ref not in refs:
            target = schema
            for key in ref.removeprefix("#/").split("/"):
                target = target[key.replace("~1", "/").replace("~0", "~")]
            yield from walk(target, path, refs | {ref})
        for key, child in node.get("properties", {}).items():
            child_path = f"{path}.{key}" if path else key
            yield child_path
            yield from walk(child, child_path, refs)
        yield from walk(node.get("items"), path + "[]", refs)
        yield from walk(node.get("additionalProperties"), path + ".*", refs)
        for keyword in ("allOf", "anyOf", "oneOf"):
            for child in node.get(keyword, []):
                yield from walk(child, path, refs)
        for keyword in ("if", "then", "else"):
            yield from walk(node.get(keyword), path, refs)

    return set(walk(schema))


def declared(path):
    parts = path.split(".")
    return any(part.replace("[]", "") in NON_DISPLAY_FIELDS for part in parts if part != "*") or any(
        "." in field and (path == field or path.startswith(field + ".") or path.startswith(field + "[]"))
        for field in NON_DISPLAY_FIELDS
    )


def test_every_field_is_read_or_declared():
    paths = schema_paths()
    readers = "\n".join((ROOT / name).read_text() for name in READERS)
    for field in NON_DISPLAY_FIELDS:  # the list itself names fields without reading them
        readers = readers.replace(f'"{field}"', "")
    keys = {path.rsplit(".", 1)[-1] for path in paths}
    # Scan ordinary keys once; a key containing punctuation needs the literal pattern.
    read = set(re.findall(r"[.'\"](\w+)\b", readers))
    read.update(key for key in keys if not re.fullmatch(r"\w+", key)
                and re.search(r"[.'\"]" + re.escape(key) + r"\b", readers))
    missing = sorted(path for path in paths if path.rsplit(".", 1)[-1] not in read and not declared(path))
    assert not missing, (
        "Show it on the page, or add it to NON_DISPLAY_FIELDS in scripts/display.py with a reason:\n"
        + "\n".join(missing)
    )


def test_dotted_exclusions_are_schema_paths():
    assert not {field for field in NON_DISPLAY_FIELDS if "." in field} - schema_paths()


def test_exclusions_have_reasons():
    assert not [field for field, reason in NON_DISPLAY_FIELDS.items() if not reason.strip()]
