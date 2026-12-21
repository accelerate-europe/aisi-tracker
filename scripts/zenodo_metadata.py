"""Check, and with --apply set, the Zenodo metadata of a released version that .zenodo.json cannot carry.

Zenodo's GitHub integration archives each release from .zenodo.json, but its loader treats every
creator as a person, so the record lacks Accelerate Europe as organisational creator and its
citation reads "Hoelscher-Obermaier, J. (2026)" instead of the canonical "Accelerate Europe (2026)".
It also takes one licence only. This script compares the live record of one version with
agent_files.zenodo_rdm_metadata (the same dataset fields as .zenodo.json) and, with --apply, edits
the record to match. It manages creators, publisher, resource type, version, rights, subjects
(keywords) and related identifiers; title, description, notes, dates and files stay as they are.
For an earlier version it uses the current maintainers and publisher with that version's number.

    uv run --locked scripts/zenodo_metadata.py                  # diff for dataset.version
    uv run --locked scripts/zenodo_metadata.py --version 1.0.0  # diff for another release
    uv run --locked scripts/zenodo_metadata.py --apply          # needs ZENODO_TOKEN; edit, publish, verify

Diff mode exits 0 when the record matches, 1 when it differs, 2 on errors or refusals. --apply
refuses when the record's version is not the requested one, when the record already has an edit
draft with other changes, or when Zenodo reports validation errors on the draft; it then re-reads
the published record and exits 0 only when nothing differs. Zenodo's public API can serve the old record
for about a minute after publishing: while the re-read record's `updated` is older than the publish,
--apply reads it again for up to 2 minutes; a later diff showing old values right after "published"
is that lag, so wait a minute before diffing again.

release_after.py also uses --drafts to read unpublished user records and --publish-draft ID
with --archive PATH and --expect-digest HASH to publish the draft whose diagnosis the owner confirmed. These use the RDM
user-record listing and draft endpoints; the draft response shapes have synthetic tests only.
Archive checks compare the ZIP comment (commit SHA) and the members' paths below one top-level
folder, Unix modes, directory flags, uncompressed sizes and SHA-256 payload hashes. Duplicate
paths are refused, and streaming the payloads verifies their CRC-32 values within a 1 GB total
uncompressed limit. Byte equality is not expected:
GitHub and Zenodo name that folder differently. Draft files are fetched with authenticated GETs;
redirects that leave the API (or follow a non-GET request) and unreadable or oversized archives fail
closed, including on the final publish check.
Threat model: the draft comes from Zenodo's own GitHub integration and the owner confirms the
digest of the draft they reviewed, so the archive check guards against accidental mismatches
(wrong tag or release, a corrupt or incomplete upload), not a hand-crafted ZIP. Out of scope by
design: trailing compressed data beyond a member's declared size, modes read without the creator
system, unverified directory entries, and equivalent but differently spelled paths.
They never create versions or delete/discard drafts or files.

API, Zenodo's InvenioRDM REST API (checked on 24 October 2026 against the public JSON of record
23614941 with Accept: application/vnd.inveniordm.v1+json):
- https://inveniordm.docs.cern.ch/reference/rest_api_drafts_records/ : GET /api/records/{id}/versions/latest,
  GET /api/records/{id}/versions (anonymous page size at most 25), POST /api/records/{id}/draft
  (edit a published record), PUT /api/records/{id}/draft (the whole draft: access, files,
  metadata, custom_fields, pids), POST /api/records/{id}/draft/actions/publish.
- https://inveniordm.docs.cern.ch/reference/metadata/ : creators (person_or_org type "personal" or
  "organizational", identifiers scheme "orcid", affiliations by name), publisher, rights,
  subjects, related_identifiers.
- https://developers.zenodo.org/#authentication : personal access token as "Authorization: Bearer";
  scopes deposit:write (edit) and deposit:actions (publish, edit, discard).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from http.client import HTTPException
from pathlib import Path
from typing import Callable

try:
    from .agent_files import zenodo_rdm_metadata
    from .versioning import require_release
except ImportError:
    from agent_files import zenodo_rdm_metadata
    from versioning import require_release

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "aisi.json"
API = "https://zenodo.org/api"
UA = "aisi-tracker/1.0 zenodo_metadata (contact@accelerate-europe.org)"
MANAGED = ("resource_type", "creators", "contributors", "publisher", "version", "rights", "subjects", "related_identifiers")
DRAFT_KEYS = ("access", "files", "metadata", "custom_fields", "pids")
MAX_ARCHIVE_BYTES = 200_000_000
MAX_ARCHIVE_MEMBERS = 20_000
MAX_UNCOMPRESSED_BYTES = 1_000_000_000

# as_bytes=True is a bounded GET; path is relative to API or an absolute API URL.
Request = Callable[..., dict | bytes]


class Refusal(Exception):
    """A condition under which the script stops without changing anything further."""


class RefuseAuthenticatedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # urllib forwards Authorization on a redirect. Zenodo answers versions/latest with a 301 to the
        # record inside its own API, so a GET may follow a redirect that stays under API; anything else
        # (another host, a non-GET request) stops before the token goes anywhere.
        if req.get_method() == "GET" and newurl.startswith(API + "/"):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        raise Refusal(f"authenticated Zenodo request refused HTTP {code} redirect")


def http_client(token: str | None) -> Request:
    opener = urllib.request.build_opener(RefuseAuthenticatedRedirects()) if token else urllib.request.build_opener()

    def request(method: str, path: str, body: dict | None = None, *, as_bytes: bool = False) -> dict | bytes:
        url = path if path.startswith("https://") else API + path
        # Pagination must not send the bearer token to another service.
        if not url.startswith(API + "/"):
            raise Refusal("unexpected Zenodo API URL")
        if as_bytes and (method != "GET" or body is not None):
            raise Refusal("archive download requires a GET without a body")
        headers = {"Accept": "application/octet-stream" if as_bytes else "application/vnd.inveniordm.v1+json", "User-Agent": UA}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with opener.open(req, timeout=60) as response:
                if as_bytes:
                    content = bytearray()
                    while chunk := response.read(min(1024 * 1024, MAX_ARCHIVE_BYTES - len(content) + 1)):
                        content.extend(chunk)
                        if len(content) > MAX_ARCHIVE_BYTES:
                            raise Refusal("archive exceeds the 200 MB size limit")
                    return bytes(content)
                text = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read(64 * 1024).decode("utf-8", "replace")
            if token:  # never print the token, even if an error response echoes it; redact before cutting
                detail = detail.replace(token, "[token]")
            detail = detail[:2000]
            if token:
                # Either the body read or the display cut can leave a partial token at the end.
                for length in range(min(len(detail), len(token)), 0, -1):
                    if detail.endswith(token[:length]):
                        detail = detail[:-length]
                        break
            message = f"{method} {url}: HTTP {exc.code}: {detail}"
            raise Refusal(message.replace(token, "[token]") if token else message) from None
        except (OSError, HTTPException, Refusal) as exc:
            message = str(exc)
            raise Refusal(message.replace(token, "[token]") if token else message) from None
        return json.loads(text) if text else {}
    return request


def concept_id(doi: str) -> str:
    prefix = "10.5281/zenodo."
    if not doi.startswith(prefix):
        raise Refusal(f"dataset.doi {doi!r} is not a Zenodo DOI")
    return doi[len(prefix):]


def find_version(request: Request, concept: str, version: str) -> dict:
    """The published record of `version` under the concept record, from the version listing."""
    latest = request("GET", f"/records/{concept}/versions/latest")
    path, matches = f"/records/{latest['id']}/versions?size=25&page=1", []
    while path:
        page = request("GET", path)
        matches += [hit for hit in page["hits"]["hits"] if hit["metadata"].get("version") == version]
        path = page.get("links", {}).get("next")
    if len(matches) != 1:
        raise Refusal(f"{len(matches)} Zenodo versions of concept {concept} carry version {version!r}; expected one")
    record = matches[0]
    if record.get("parent", {}).get("id") != concept:
        raise Refusal(f"record {record['id']} belongs to concept {record.get('parent', {}).get('id')}, not {concept}")
    return record


def draft_identity(record: dict) -> tuple[str, str]:
    """Require the RDM identity and unpublished flag, including on a fresh draft read."""
    try:
        rid, parent = str(record["id"]), str(record["parent"]["id"])
        if not rid.isdecimal() or not parent.isdecimal() or record["is_published"] is not False:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise Refusal("unexpected draft shape: need id, parent.id and is_published=false") from None
    return rid, parent


def find_drafts(request: Request, concept: str) -> list[dict]:
    """Read unpublished user records across all pages; never create a version to find a draft."""
    path, seen, matches = "/user/records?q=is_published:false", set(), {}
    while path:
        if path in seen:
            raise Refusal("unexpected draft listing shape: repeated next page")
        seen.add(path)
        page = request("GET", path)
        try:
            hits = page["hits"]["hits"]
            if not isinstance(hits, list):
                raise TypeError
            next_page = page.get("links", {}).get("next")
            if next_page:
                parsed = urllib.parse.urlsplit(next_page)
                if parsed.netloc and (parsed.scheme != "https" or parsed.netloc != "zenodo.org"):
                    raise ValueError
                if parsed.path not in ("/api/user/records", "/user/records") or parsed.fragment:
                    raise ValueError
                next_page = "/user/records?" + parsed.query
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Refusal("unexpected draft listing shape: need hits.hits and an API links.next URL") from None
        for hit in hits:
            rid, parent = draft_identity(hit)
            if parent == concept:
                # Search results may omit fields, so use the draft endpoint for the report.
                draft = request("GET", f"/records/{rid}/draft")
                if draft_identity(draft) != (rid, concept):
                    raise Refusal(f"draft {rid} changed identity during lookup")
                matches[rid] = draft
        path = next_page
    return [matches[rid] for rid in sorted(matches)]


def archive_fingerprint(path: Path) -> dict:
    """Hash bounded, CRC-verified payloads and their metadata, ignoring the wrapper folder."""
    try:
        if path.stat().st_size > MAX_ARCHIVE_BYTES:
            return {"reason": "archive exceeds the 200 MB size limit"}
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ARCHIVE_MEMBERS:
                return {"reason": "archive exceeds the 20,000 member limit"}
            try:
                comment = archive.comment.decode("ascii")
            except UnicodeDecodeError:
                return {"reason": "ZIP comment must be an ASCII 40-hex commit SHA"}
            if not re.fullmatch(r"[0-9a-fA-F]{40}", comment):
                return {"reason": "ZIP comment must be an ASCII 40-hex commit SHA"}
            folders, paths, members = set(), set(), []
            declared_size = 0
            for entry in entries:
                name = entry.orig_filename
                parts = name.rstrip("/").split("/")
                if ("/" not in name or "\\" in name or "\x00" in name
                        or any(part in ("", ".", "..") for part in parts)):
                    return {"reason": "archive members must lie under one single top-level folder"}
                folder, relative = name.split("/", 1)
                folders.add(folder)
                if relative in paths:
                    return {"reason": "archive contains duplicate relative paths"}
                paths.add(relative)
                if entry.file_size > MAX_UNCOMPRESSED_BYTES:
                    return {"reason": "archive member exceeds the 1 GB uncompressed size limit"}
                declared_size += entry.file_size
                if declared_size > MAX_UNCOMPRESSED_BYTES:
                    return {"reason": "archive exceeds the 1 GB total uncompressed size limit"}
                members.append((relative, entry))
            if len(folders) != 1:
                return {"reason": "archive members must lie under one single top-level folder"}
            manifest, total_size = [], 0
            for relative, entry in members:
                payload_digest = None
                if not entry.is_dir():
                    digest, member_size = hashlib.sha256(), 0
                    try:
                        with archive.open(entry) as payload:
                            while chunk := payload.read(min(1024 * 1024, MAX_UNCOMPRESSED_BYTES - total_size + 1)):
                                total_size += len(chunk)
                                if total_size > MAX_UNCOMPRESSED_BYTES:
                                    return {"reason": "archive exceeds the 1 GB total uncompressed size limit"}
                                member_size += len(chunk)
                                digest.update(chunk)
                    except Exception as exc:
                        # ZIP codecs raise different exceptions for corrupt or unsupported payloads.
                        return {"reason": f"could not read ZIP member payload: {exc}"}
                    if member_size != entry.file_size:
                        return {"reason": "ZIP member payload size does not match its declared size"}
                    payload_digest = digest.hexdigest()
                manifest.append((relative, entry.external_attr >> 16, entry.is_dir(), entry.file_size, payload_digest))
            canonical = json.dumps(sorted(manifest), separators=(",", ":"), ensure_ascii=False, allow_nan=False)
            return {"comment": comment, "digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest()}
    except (OSError, ValueError, zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
        return {"reason": f"could not read ZIP central directory: {exc}"}


def draft_archive_key(draft: dict) -> str:
    files = draft.get("files")
    entries = files.get("entries") if isinstance(files, dict) else None
    if not isinstance(entries, dict) or len(entries) != 1 or files.get("enabled") is not True:
        raise Refusal("expected exactly one enabled release archive in files.entries")
    name, entry = next(iter(entries.items()))  # Exactly one entry is required above.
    if not isinstance(name, str) or not name.endswith(".zip") or not isinstance(entry, dict):
        raise Refusal("unexpected release archive file shape")
    return name


def draft_archive_fingerprint(request: Request, draft: dict) -> dict:
    """Keep a failed file read in the diagnosis without hiding the draft's metadata."""
    try:
        rid, _ = draft_identity(draft)
        key = urllib.parse.quote(draft_archive_key(draft), safe="/")
        content = request("GET", f"/records/{rid}/draft/files/{key}/content", as_bytes=True)
        if not isinstance(content, bytes):
            raise Refusal("archive download did not return bytes")
        if len(content) > MAX_ARCHIVE_BYTES:
            raise Refusal("archive exceeds the 200 MB size limit")
        with tempfile.NamedTemporaryFile(prefix="zenodo-archive-", suffix=".zip") as archive:
            archive.write(content)
            archive.flush()
            return archive_fingerprint(Path(archive.name))
    except (Refusal, OSError, HTTPException, ValueError) as exc:
        return {"reason": f"could not check draft archive: {exc}"}


def draft_mismatches(draft: dict, concept: str, version: str, repository: str,
                     archive: dict | None) -> list[str]:
    """Fail closed when the draft cannot be tied to the release and its source archive."""
    _, parent = draft_identity(draft)
    errors = []
    content = draft.get("archive_fingerprint")
    for label, fingerprint in (("GitHub", archive), ("draft", content)):
        if (not isinstance(fingerprint, dict) or fingerprint.get("reason")
                or not re.fullmatch(r"[0-9a-fA-F]{40}", str(fingerprint.get("comment", "")))
                or not re.fullmatch(r"[0-9a-f]{64}", str(fingerprint.get("digest", "")))):
            reason = fingerprint.get("reason", "missing or invalid fingerprint") if isinstance(fingerprint, dict) else "missing fingerprint"
            errors.append(f"could not compare archive contents: {label}: {reason}")
    if not errors:
        if content["comment"] != archive["comment"]:
            errors.append("archive commit comment does not match GitHub")
        if content["digest"] != archive["digest"]:
            errors.append("archive content digest does not match GitHub")
    if parent != concept:
        errors.append(f"concept {parent} does not match {concept}")
    metadata = draft.get("metadata")
    if not isinstance(metadata, dict):
        return errors + ["unexpected draft shape: missing metadata"]
    if metadata.get("version") != version:
        errors.append(f"version {metadata.get('version')!r} does not match {version!r}")
    # Existing GitHub archives use /tree/vX; the release page also names that exact tag.
    urls = {f"{repository.rstrip('/')}/{route}/v{version}" for route in ("tree", "releases/tag")}
    related = metadata.get("related_identifiers")
    if not isinstance(related, list) or not any(isinstance(r, dict) and r.get("identifier") in urls for r in related):
        errors.append("related identifiers do not name the GitHub release tag URL")
    try:
        name = draft_archive_key(draft)
    except Refusal as exc:
        return errors + [str(exc)]
    entry = draft["files"]["entries"][name]
    checksum = entry.get("checksum")
    if not isinstance(checksum, str) or not re.fullmatch(r"md5:[0-9a-f]{32}", checksum):
        errors.append("unexpected archive checksum format (expected md5:<hex>)")
    if type(entry.get("size")) is not int:
        errors.append("unexpected archive size (expected an integer byte count)")
    if draft.get("errors"):
        errors.append("Zenodo reports validation errors on the draft")
    return errors


def draft_digest(draft: dict) -> str:
    """Bind the helper's final read to the diagnosis across the process boundary."""
    state = {key: draft.get(key) for key in DRAFT_KEYS}
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def publish_draft(request: Request, concept: str, version: str, repository: str,
                  rid: str, archive: Path, expect_digest: str) -> None:
    drafts = find_drafts(request, concept)
    matches = [d for d in drafts if isinstance(d.get("metadata"), dict) and d["metadata"].get("version") == version]
    if len(matches) != 1 or str(matches[0]["id"]) != rid:
        raise Refusal(f"draft {rid} is not the unique draft found for concept {concept} and version {version}")
    fingerprint = archive_fingerprint(archive)
    fresh = request("GET", f"/records/{rid}/draft")
    if draft_identity(fresh) != (rid, concept):
        raise Refusal(f"draft {rid} changed identity before publishing")
    fresh["archive_fingerprint"] = draft_archive_fingerprint(request, fresh)
    errors = draft_mismatches(fresh, concept, version, repository, fingerprint)
    if draft_digest(fresh) != expect_digest:
        errors.append("draft changed since diagnosis; inspect it again")
    if errors:
        raise Refusal("draft not published: " + "; ".join(errors))
    # Explicit confirmation only: no new version, draft/file deletion or discard, webhook
    # redelivery, or GitHub release deletion/re-creation. POST /versions can create an empty draft.
    published = request("POST", f"/records/{rid}/draft/actions/publish")
    if not isinstance(published, dict) or str(published.get("id")) != rid or published.get("is_published") is not True or published.get("errors"):
        raise Refusal("unexpected publish response; check Zenodo before any further action")


def _vocab(value: dict) -> dict:
    """A vocabulary entry by id; an entry without an id (free text) is kept whole."""
    return {"id": value["id"]} if "id" in value else value


def _person(value: dict) -> dict:
    # Zenodo generates "name" for a person from given and family name; compare the parts.
    keys = ("type", "given_name", "family_name", "identifiers") if value.get("type") == "personal" else ("type", "name", "identifiers")
    return {k: value[k] for k in keys if value.get(k)}


def managed(metadata: dict) -> dict:
    """The managed fields of record metadata in the shape zenodo_rdm_metadata produces. Related
    identifiers are compared as a set (sorted); creators, rights and subjects keep their order."""
    out = {
        "resource_type": _vocab(metadata["resource_type"]) if metadata.get("resource_type") else None,
        "creators": [{"person_or_org": _person(c["person_or_org"])}
                     | ({"affiliations": [{k: a[k] for k in ("id", "name") if k in a} for a in c["affiliations"]]} if c.get("affiliations") else {})
                     for c in metadata.get("creators", [])],
        "contributors": [{"person_or_org": _person(c["person_or_org"])} | ({"role": _vocab(c["role"])} if c.get("role") else {})
                         | ({"affiliations": [{k: a[k] for k in ("id", "name") if k in a} for a in c["affiliations"]]} if c.get("affiliations") else {})
                         for c in metadata.get("contributors", [])],
        "publisher": metadata.get("publisher"),
        "version": metadata.get("version"),
        "rights": [_vocab(r) for r in metadata.get("rights", [])],
        "subjects": [{"id": s["id"]} if "id" in s else {"subject": s["subject"]} for s in metadata.get("subjects", [])],
        "related_identifiers": sorted(
            ({"identifier": r["identifier"], "scheme": r.get("scheme")}
             | {"relation_type": _vocab(r["relation_type"])}
             | ({"resource_type": _vocab(r["resource_type"])} if r.get("resource_type") else {})
             for r in metadata.get("related_identifiers", [])),
            key=lambda r: json.dumps(r, sort_keys=True)),
    }
    return out


def differences(desired: dict, metadata: dict) -> list[str]:
    """One line per managed field whose live value differs from the desired one."""
    live, want = managed(metadata), managed(desired)
    dump = lambda v: json.dumps(v, ensure_ascii=False, sort_keys=True)  # noqa: E731
    return [f"{field}:\n  live:    {dump(live[field])}\n  desired: {dump(want[field])}" for field in MANAGED if live[field] != want[field]]


def _state(record: dict) -> dict:
    """What publishing an edit draft would carry over: metadata, access, custom fields, the DOI and
    the file options with the files by key and checksum (count and size follow from those)."""
    files = record.get("files") or {}
    options = {k: v for k, v in files.items() if k not in ("entries", "count", "total_bytes")}
    return {
        "metadata": record.get("metadata"),
        "access": record.get("access"),
        "custom_fields": record.get("custom_fields"),
        "doi": (record.get("pids") or {}).get("doi", {}).get("identifier"),
        "files": options | {"entries": {k: e.get("checksum") for k, e in (files.get("entries") or {}).items()}},
    }


def draft_payload(draft: dict, desired: dict) -> dict:
    """The PUT body: the draft as Zenodo returned it, with the managed metadata fields replaced."""
    body = {key: draft[key] for key in DRAFT_KEYS if key in draft}
    body["metadata"] = {**draft["metadata"], **{field: desired[field] for field in MANAGED}}
    return body


# Zenodo's public API can serve the record as it was before the edit for about a minute after publishing.
LAG_SECONDS, LAG_POLL = 120, 10


def _when(stamp: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp) if stamp else None
    except ValueError:
        return None


def apply(request: Request, record: dict, desired: dict, log: Callable[[str], None] = print,
          sleep: Callable[[float], None] = time.sleep) -> list[str]:
    """Edit, update and publish the record; returns the differences left on the re-read record. While the
    re-read record is older than the publish (its `updated` before the published one's), it is read again
    every LAG_POLL seconds for up to LAG_SECONDS: an old copy then is lag, not a failed edit."""
    rid, version = record["id"], desired["version"]
    if record["metadata"].get("version") != version:
        raise Refusal(f"record {rid} has version {record['metadata'].get('version')!r}, not {version!r}")
    draft = request("POST", f"/records/{rid}/draft")
    if draft.get("id") != rid or draft["metadata"].get("version") != version:
        raise Refusal(f"edit draft of {rid} is {draft.get('id')} with version {draft['metadata'].get('version')!r}; nothing changed")
    have, want = _state(draft), _state(record)
    pending = sorted(f"metadata.{k}" for k in set(have["metadata"]) | set(want["metadata"]) if have["metadata"].get(k) != want["metadata"].get(k))
    pending += [k for k in ("access", "custom_fields", "doi", "files") if have[k] != want[k]]
    if pending:
        raise Refusal(f"record {rid} already has an edit draft changing {', '.join(pending)}; publish or discard it on zenodo.org first")
    saved = request("PUT", f"/records/{rid}/draft", draft_payload(draft, desired))
    if saved.get("errors"):
        raise Refusal(f"Zenodo rejected the draft of {rid}, not published (the edit draft stays open on zenodo.org): {json.dumps(saved['errors'], ensure_ascii=False)}")
    log(f"updated the edit draft of {rid}; publishing")
    published = _when(request("POST", f"/records/{rid}/draft/actions/publish").get("updated"))
    waited = 0
    while True:
        live = request("GET", f"/records/{rid}")
        left = differences(desired, live["metadata"])
        served = _when(live.get("updated"))
        stale = published is not None and served is not None and served < published
        if not left or not stale or waited >= LAG_SECONDS:
            return left
        log(f"Zenodo still serves the record as updated {live.get('updated')}, before the publish at {published.isoformat()}; reading again in {LAG_POLL} s")
        sleep(LAG_POLL)
        waited += LAG_POLL


def main(argv: list[str] | None = None, request: Request | None = None, data_path: Path | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--version", help="release version, e.g. 1.0.1 (default: dataset.version)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="edit and publish the record (needs ZENODO_TOKEN); never touches files")
    mode.add_argument("--drafts", action="store_true", help="JSON of unpublished drafts for this concept (needs ZENODO_TOKEN)")
    mode.add_argument("--publish-draft", metavar="ID", help="publish this existing draft after release/archive checks (needs ZENODO_TOKEN)")
    ap.add_argument("--archive", type=Path, help="GitHub source zip fetched by release_after.py; required with --publish-draft")
    ap.add_argument("--expect-digest", help="SHA-256 of the draft diagnosis confirmed by the owner; required with --publish-draft")
    args = ap.parse_args(argv)
    if bool(args.publish_draft) != bool(args.archive):
        ap.error("--publish-draft and --archive must be given together")
    if bool(args.publish_draft) != bool(args.expect_digest):
        ap.error("--publish-draft and --expect-digest must be given together")
    if args.expect_digest and not re.fullmatch(r"[0-9a-f]{64}", args.expect_digest):
        ap.error("--expect-digest needs a lowercase SHA-256 hex digest")
    if args.publish_draft and not args.publish_draft.isdecimal():
        ap.error("--publish-draft needs a numeric record id")
    # Run at the pinned release commit, as release_tag.py does; working-tree edits cannot change the metadata.
    raw = data_path.read_text(encoding="utf-8") if data_path is not None else subprocess.run(
        ["git", "-C", str(DATA.parent.parent), "show", "HEAD:data/aisi.json"],
        capture_output=True, text=True, check=True,
    ).stdout
    dataset = json.loads(raw)["dataset"]
    version = (args.version or dataset["version"]).removeprefix("v")
    try:
        require_release(dataset["version"])
        require_release(version)
    except ValueError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    token = os.environ.get("ZENODO_TOKEN") or None
    def emit(message, *, error=False):
        print(message.replace(token, "[redacted]") if token else message,
              file=sys.stderr if error else sys.stdout)

    if (args.drafts or args.publish_draft) and not token:
        emit("could not check: no token supplied by --token-file (ZENODO_TOKEN is required)", error=True)
        return 2
    if args.apply and not token and request is None:
        print("--apply needs ZENODO_TOKEN in the environment (a Zenodo personal access token)", file=sys.stderr)
        return 2
    request = request or http_client(token)
    try:
        concept = concept_id(dataset["doi"])
        if args.drafts:
            drafts = find_drafts(request, concept)
            for draft in drafts:
                draft["archive_fingerprint"] = draft_archive_fingerprint(request, draft)
            emit(json.dumps(drafts, ensure_ascii=False))
            return 0
        if args.publish_draft:
            publish_draft(request, concept, version, dataset["repository"], args.publish_draft, args.archive, args.expect_digest)
            emit(f"published draft {args.publish_draft}; continue with the metadata diff, --apply and verify")
            return 0
        desired = zenodo_rdm_metadata(dataset, version)
        record = find_version(request, concept, version)
        emit(f"Zenodo version {version}: record {record['id']} (https://zenodo.org/records/{record['id']})")
        diffs = differences(desired, record["metadata"])
        if not diffs:
            emit("metadata matches; nothing to do")
            return 0
        emit("\n".join(diffs))
        if not args.apply:
            return 1
        left = apply(request, record, desired, log=emit)
    except (Refusal, OSError, ValueError, KeyError, TypeError) as exc:
        emit(f"refused: {exc}", error=True)
        return 2
    if left:
        emit("after publishing, the record still differs:\n" + "\n".join(left))
        return 1
    emit(f"published; record {record['id']} now matches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
