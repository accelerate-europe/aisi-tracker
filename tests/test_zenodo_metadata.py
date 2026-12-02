"""Recorded published responses (24 October 2026) and hand-built draft responses; no network."""

import copy
import hashlib
import io
import json
import struct
import zipfile
from pathlib import Path

import pytest

from scripts import agent_files, zenodo_metadata as zm

FIXTURES = Path(__file__).parent / "fixtures" / "zenodo"
ROOT = Path(__file__).resolve().parents[1]
DATASET = {
    "version": "1.0.1",
    "publisher": "Accelerate Europe",
    "maintainers": [{"name": "Jason Hoelscher-Obermaier", "affiliation": "Accelerate Europe; Transformative KI Österreich", "orcid": "0000-0003-4773-9059"}],
    "license": "CC BY 4.0",
    "doi": "10.5281/zenodo.23600431",
    "repository": "https://github.com/accelerate-europe/aisi-tracker",
}
COMMIT = "a" * 40
MEMBERS = {"": b"", "src/": b"", "src/example.txt": b"original\n" * 500, "README.md": b"Release info\n" * 50}


def make_archive(folder="tracker-1.0.1", *, members=None, comment=COMMIT.encode(), year=2026, level=1, reverse=False, modes=None):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.comment = comment
        for path, content in sorted((MEMBERS if members is None else members).items(), reverse=reverse):
            info = zipfile.ZipInfo(f"{folder}/{path}", date_time=(year, 1, 2, 3, 4, 6))
            info.create_system = 3
            info.external_attr = (modes or {}).get(path, 0o40755 if info.is_dir() else 0o100644) << 16
            archive.writestr(info, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=level)
    return stream.getvalue()


def md5(content):
    return "md5:" + hashlib.md5(content, usedforsecurity=False).hexdigest()


ARCHIVE = make_archive()
DRAFT_ARCHIVE = make_archive("accelerate-europe-tracker-aaaaaaa", year=2025, level=9, reverse=True)
ARCHIVE_MD5 = md5(ARCHIVE)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(zm.urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected real HTTP call"))
    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", lambda *a, **k: pytest.fail("unexpected real HTTP call"))


class DraftZenodo:
    """Assumed RDM draft shapes, deliberately synthetic rather than live recordings."""

    def __init__(self, dataset=DATASET):
        self.draft = {
            "id": "67890", "parent": {"id": zm.concept_id(dataset["doi"])}, "is_published": False,
            "metadata": {
                "version": dataset["version"], "title": "Synthetic archive", "publication_date": "2026-11-23",
                "creators": [{"person_or_org": {"name": "Synthetic creator", "type": "personal"}}],
                "rights": [{"id": "cc-by-4.0"}],
                "related_identifiers": [{"identifier": f"{dataset['repository']}/tree/v{dataset['version']}"}],
            },
            "files": {"enabled": True, "entries": {"tracker.zip": {"size": len(DRAFT_ARCHIVE), "checksum": md5(DRAFT_ARCHIVE)}}},
        }
        self.hits = [self.draft]
        self.calls = []
        self.reads = 0
        self.change_on_read = lambda draft, count: None
        self.error = None
        self.content = DRAFT_ARCHIVE
        self.file_error = None
        self.downloads = []
        self.change_on_download = lambda content, count: content

    def __call__(self, method, path, body=None, *, as_bytes=False):
        self.calls.append((method, path))
        if self.error:
            raise zm.Refusal(self.error)
        if (method, path) == ("GET", "/user/records?q=is_published:false"):
            return {"hits": {"hits": copy.deepcopy(self.hits)}, "links": {}}
        if (method, path) == ("GET", "/records/67890/draft"):
            self.reads += 1
            draft = copy.deepcopy(self.draft)
            self.change_on_read(draft, self.reads)
            return draft
        if method == "GET" and path.startswith("/records/67890/draft/files/") and path.endswith("/content"):
            assert as_bytes and body is None
            self.downloads.append((method, path))
            if self.file_error:
                raise zm.Refusal(self.file_error)
            return self.change_on_download(self.content, len(self.downloads))
        if (method, path) == ("POST", "/records/67890/draft/actions/publish"):
            return copy.deepcopy(self.draft) | {"is_published": True}
        raise AssertionError(f"unexpected draft request: {method} {path}")


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


class FakeZenodo:
    """Serves the recorded listing and records; edit calls follow the InvenioRDM draft flow."""

    def __init__(self, records: dict | None = None, draft_changes: dict | None = None, put_errors: list | None = None):
        self.records = records or {r: fixture(f"record-{r}") for r in ("23614941", "23600432")}
        self.draft_changes, self.put_errors, self.calls, self.put_body = draft_changes or {}, put_errors, [], None

    def __call__(self, method: str, path: str, body: dict | None = None) -> dict:
        self.calls.append((method, path))
        rid = path.split("/")[2] if path.startswith("/records/") else None
        if (method, path) == ("GET", "/records/23600431/versions/latest"):
            return copy.deepcopy(self.records["23614941"])
        if method == "GET" and path.startswith("/records/23614941/versions?"):
            listing = fixture("versions")
            listing["hits"]["hits"] = [copy.deepcopy(self.records[h["id"]]) for h in listing["hits"]["hits"]]
            return listing
        if (method, path) == ("POST", f"/records/{rid}/draft"):
            return copy.deepcopy(self.records[rid]) | copy.deepcopy(self.draft_changes)
        if (method, path) == ("PUT", f"/records/{rid}/draft"):
            self.put_body = body
            return {"id": rid, "metadata": body["metadata"]} | ({"errors": self.put_errors} if self.put_errors else {})
        if (method, path) == ("POST", f"/records/{rid}/draft/actions/publish"):
            self.records[rid]["metadata"] = self.put_body["metadata"]
            return self.records[rid]
        if (method, path) == ("GET", f"/records/{rid}"):
            return copy.deepcopy(self.records[rid])
        raise AssertionError(f"unexpected call {method} {path}")


def test_desired_metadata_shape():
    desired = agent_files.zenodo_rdm_metadata(DATASET, "1.0.0")
    assert desired["creators"] == [
        {"person_or_org": {"type": "organizational", "name": "Accelerate Europe"}},
        {"person_or_org": {"type": "personal", "family_name": "Hoelscher-Obermaier", "given_name": "Jason",
                           "identifiers": [{"scheme": "orcid", "identifier": "0000-0003-4773-9059"}]},
         "affiliations": [{"name": "Accelerate Europe; Transformative KI Österreich"}]},
    ]
    assert desired["resource_type"] == {"id": "dataset"} and desired["publisher"] == "Accelerate Europe"
    assert desired["version"] == "1.0.0"
    assert desired["rights"] == [{"id": "cc-by-4.0"}, {"id": "mit"}]
    assert [s["subject"] for s in desired["subjects"]] == agent_files.ZENODO_KEYWORDS
    assert {r["identifier"] for r in desired["related_identifiers"]} == {
        "https://aisi.accelerate-europe.org/", "https://github.com/accelerate-europe/aisi-tracker/tree/v1.0.0"}


def test_related_identifiers_match_zenodo_json():
    dataset = json.loads((ROOT / "data" / "aisi.json").read_text(encoding="utf-8"))["dataset"]
    # Compare metadata formats for a stable release, independent of the checkout's version.
    dataset["version"] = DATASET["version"]
    legacy = json.loads(agent_files.zenodo_json({"dataset": dataset}))["related_identifiers"]
    rdm = agent_files.zenodo_rdm_metadata(dataset, dataset["version"])["related_identifiers"]
    assert [(r["relation_type"]["id"], r["identifier"], r["resource_type"]["id"]) for r in rdm] == [
        (r["relation"].lower(), r["identifier"], r["resource_type"]) for r in legacy]


def test_diff_on_recorded_1_0_1():
    diffs = zm.differences(agent_files.zenodo_rdm_metadata(DATASET, "1.0.1"), fixture("record-23614941")["metadata"])
    assert [d.split(":")[0] for d in diffs] == ["creators", "rights"]


def test_diff_on_recorded_1_0_0():
    diffs = zm.differences(agent_files.zenodo_rdm_metadata(DATASET, "1.0.0"), fixture("record-23600432")["metadata"])
    assert [d.split(":")[0] for d in diffs] == ["creators", "publisher", "subjects"]


def test_matching_record_has_no_diff_despite_generated_fields_and_order():
    desired = agent_files.zenodo_rdm_metadata(DATASET, "1.0.1")
    metadata = copy.deepcopy(fixture("record-23614941")["metadata"]) | copy.deepcopy(desired)
    # As Zenodo returns it: generated person name, vocabulary titles, related identifiers reordered.
    metadata["creators"][1]["person_or_org"]["name"] = "Hoelscher-Obermaier, Jason"
    metadata["rights"][1] |= {"title": {"en": "MIT License"}, "props": {"scheme": "spdx"}}
    metadata["related_identifiers"].reverse()
    assert zm.differences(desired, metadata) == []


def test_find_version_and_refusals():
    fake = FakeZenodo()
    assert zm.find_version(fake, "23600431", "1.0.0")["id"] == "23600432"
    with pytest.raises(zm.Refusal, match="0 Zenodo versions"):
        zm.find_version(fake, "23600431", "9.9.9")
    fake.records["23600432"]["parent"]["id"] = "999"
    with pytest.raises(zm.Refusal, match="belongs to concept 999"):
        zm.find_version(fake, "23600431", "1.0.0")


def test_apply_runs_the_edit_flow_and_keeps_other_fields():
    fake = FakeZenodo()
    desired = agent_files.zenodo_rdm_metadata(DATASET, "1.0.1")
    before = fixture("record-23614941")
    assert zm.apply(fake, before, desired, log=lambda _: None) == []
    assert fake.calls == [("POST", "/records/23614941/draft"), ("PUT", "/records/23614941/draft"),
                          ("POST", "/records/23614941/draft/actions/publish"), ("GET", "/records/23614941")]
    body = fake.put_body
    assert set(body) <= set(zm.DRAFT_KEYS) and "metadata" in body and "access" in body
    for field in zm.MANAGED:
        assert body["metadata"][field] == desired[field]
    for field in ("title", "description", "additional_descriptions", "publication_date"):
        assert body["metadata"][field] == before["metadata"][field]


def test_apply_refuses_a_version_mismatch():
    fake = FakeZenodo()
    with pytest.raises(zm.Refusal, match="not '1.0.1'"):
        zm.apply(fake, fixture("record-23600432"), agent_files.zenodo_rdm_metadata(DATASET, "1.0.1"))
    assert fake.calls == []


@pytest.mark.parametrize("change, named", [
    ({"metadata": fixture("record-23614941")["metadata"] | {"title": "Edited by hand"}}, "metadata.title"),
    ({"access": {"record": "restricted", "files": "restricted"}}, "access"),
    ({"custom_fields": {"code:codeRepository": "https://example.org/other"}}, "custom_fields"),
    ({"files": fixture("record-23614941")["files"] | {"enabled": False}}, "files"),
    ({"files": fixture("record-23614941")["files"] | {"default_preview": "other.zip"}}, "files"),
    ({"pids": {"doi": {"identifier": "10.5281/zenodo.1"}}}, "doi"),
])
def test_apply_refuses_an_open_draft_with_other_changes(change, named):
    fake = FakeZenodo(draft_changes=change)
    with pytest.raises(zm.Refusal, match=f"already has an edit draft changing {named}"):
        zm.apply(fake, fixture("record-23614941"), agent_files.zenodo_rdm_metadata(DATASET, "1.0.1"))
    assert [c[0] for c in fake.calls] == ["POST"]


def test_apply_does_not_publish_a_draft_with_errors():
    fake = FakeZenodo(put_errors=[{"field": "metadata.rights.1.id", "messages": ["unknown"]}])
    with pytest.raises(zm.Refusal, match="not published"):
        zm.apply(fake, fixture("record-23614941"), agent_files.zenodo_rdm_metadata(DATASET, "1.0.1"))
    assert ("POST", "/records/23614941/draft/actions/publish") not in fake.calls


def test_main_exit_codes(tmp_path, monkeypatch, capsys):
    data = tmp_path / "aisi.json"
    data.write_text(json.dumps({"dataset": DATASET}), encoding="utf-8")
    monkeypatch.delenv("ZENODO_TOKEN", raising=False)
    assert zm.main(["--apply"], data_path=data) == 2
    assert zm.main([], request=FakeZenodo(), data_path=data) == 1
    assert "record 23614941" in capsys.readouterr().out
    fake = FakeZenodo()
    fake.records["23600432"]["metadata"] |= agent_files.zenodo_rdm_metadata(DATASET, "1.0.0")
    assert zm.main(["--version", "v1.0.0"], request=fake, data_path=data) == 0
    assert zm.main(["--version", "2.0.0"], request=FakeZenodo(), data_path=data) == 2
    assert zm.main(["--apply"], request=FakeZenodo(), data_path=data) == 0


@pytest.mark.parametrize("as_bytes", [False, True])
@pytest.mark.parametrize("echoes,padding,tail", [
    (0, 1990, "FAKE-TOKEN-123"),
    (2, 1976, "FAKE-TOKEN-123"),
    (20, 1976, "FAKE-TOKEN-123"),
    (2, 1976, "FAKE-TOKEN-"),
    (0, 1990, "FAKE-TOKEN"),
    (0, 1999, "F"),
])
def test_http_errors_never_show_the_token(monkeypatch, as_bytes, echoes, padding, tail):
    token = "FAKE-TOKEN-123"
    body = token * echoes + "x" * padding + tail

    def fail(*args, **kwargs):
        raise zm.urllib.error.HTTPError("https://zenodo.org/api/records/1", 401, "unauthorised", {}, io.BytesIO(body.encode()))

    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", fail)
    with pytest.raises(zm.Refusal) as exc:
        zm.http_client(token)("GET", "/records/1", as_bytes=as_bytes)
    assert "FAKE-TOK" not in str(exc.value) and "HTTP 401" in str(exc.value)
    detail = str(exc.value).split("HTTP 401: ", 1)[1]
    assert len(detail) <= 2000
    assert not any(detail.endswith(token[:length]) for length in range(1, len(token) + 1))


def test_http_error_body_read_is_bounded(monkeypatch):
    reads = []

    class Body(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 64 * 1024
            content = super().read(size)
            reads.append(len(content))
            return content

    def fail(*args, **kwargs):
        raise zm.urllib.error.HTTPError(zm.API + "/records/1", 401, "unauthorised", {}, Body(b"x" * (128 * 1024)))

    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", fail)
    with pytest.raises(zm.Refusal, match="HTTP 401"):
        zm.http_client("FAKE-TOKEN-123")("GET", "/records/1")
    assert sum(reads) == 64 * 1024


@pytest.mark.parametrize("method,newurl,follows", [
    ("GET", zm.API + "/records/24760056", True),  # versions/latest answers with a 301 inside the API
    ("GET", "https://zenodo.org/records/24760056", False),  # the web page, outside the API
    ("GET", "https://example.org/api/records/1", False),
    ("GET", "http://zenodo.org/api/records/1", False),
    ("POST", zm.API + "/records/1/draft", False),
])
def test_authenticated_redirects_follow_only_get_inside_the_api(method, newurl, follows):
    handler = zm.RefuseAuthenticatedRedirects()
    req = zm.urllib.request.Request(zm.API + "/records/1/versions/latest", method=method,
                                    headers={"Authorization": "Bearer FAKE-TOKEN-123"})
    if follows:
        new = handler.redirect_request(req, None, 301, "Moved", {}, newurl)
        assert new.full_url == newurl
    else:
        with pytest.raises(zm.Refusal, match="HTTP 301 redirect"):
            handler.redirect_request(req, None, 301, "Moved", {}, newurl)


def test_apply_rereads_while_zenodo_serves_the_record_from_before_the_publish():
    fake = FakeZenodo()
    desired = agent_files.zenodo_rdm_metadata(DATASET, "1.0.1")
    before = fixture("record-23614941")
    old = copy.deepcopy(before) | {"updated": "2026-10-24T10:00:00+00:00"}
    reads, naps = [], []
    publish = fake.__call__

    def lagging(method, path, body=None):
        if method == "POST" and path.endswith("/actions/publish"):
            return publish(method, path, body) | {"updated": "2026-10-24T10:05:00+00:00"}
        if (method, path) == ("GET", "/records/23614941"):
            reads.append(path)
            fresh = publish(method, path, body) | {"updated": "2026-10-24T10:05:00+00:00"}
            return old if len(reads) < 3 else fresh
        return publish(method, path, body)

    assert zm.apply(lagging, before, desired, log=lambda _: None, sleep=naps.append) == []
    assert len(reads) == 3 and naps == [zm.LAG_POLL, zm.LAG_POLL]
    # A record that stays old past the limit is reported, not waited on for ever.
    reads.clear()
    naps.clear()
    publish = FakeZenodo().__call__
    stuck = lambda m, p, b=None: old if (m, p) == ("GET", "/records/23614941") else lagging(m, p, b)  # noqa: E731
    assert zm.apply(stuck, before, desired, log=lambda _: None, sleep=naps.append)
    assert sum(naps) == zm.LAG_SECONDS


def test_draft_lookup_paginates_and_filters_parent():
    fake = DraftZenodo()
    other = copy.deepcopy(fake.draft) | {"parent": {"id": "999"}}
    calls = []

    def pages(method, path, body=None):
        calls.append((method, path))
        if path == "/user/records?q=is_published:false":
            return {"hits": {"hits": [other]}, "links": {"next": zm.API + "/user/records?q=is_published:false&page=2"}}
        if path == "/user/records?q=is_published:false&page=2":
            return {"hits": {"hits": [fake.draft]}, "links": {}}
        return fake(method, path, body)

    assert zm.find_drafts(pages, "23600431") == [fake.draft]
    assert [m for m, _ in calls] == ["GET", "GET", "GET"]
    assert calls[-1] == ("GET", "/records/67890/draft")


@pytest.mark.parametrize("page", [
    [], {}, {"hits": []}, {"hits": {"hits": {}}},
    {"hits": {"hits": [{"id": "67890", "conceptrecid": "23600431"}]}},
    {"hits": {"hits": []}, "links": {"next": "https://example.org/api/user/records"}},
    {"hits": {"hits": []}, "links": {"next": zm.API + "/records/1/versions"}},
    {"hits": {"hits": []}, "links": {"next": "/user/records?q=is_published:false"}},
])
def test_draft_lookup_refuses_unexpected_shapes_and_pagination(page):
    with pytest.raises(zm.Refusal, match="unexpected"):
        zm.find_drafts(lambda *a: page, "23600431")


def test_draft_lookup_no_draft():
    fake = DraftZenodo()
    fake.hits = []
    assert zm.find_drafts(fake, "23600431") == []
    assert fake.calls == [("GET", "/user/records?q=is_published:false")]


def test_archive_fingerprint_and_matching_draft(tmp_path):
    path = tmp_path / "release.zip"
    path.write_bytes(ARCHIVE)
    fingerprint = zm.archive_fingerprint(path)
    assert fingerprint["comment"] == COMMIT
    assert len(fingerprint["digest"]) == 64
    fake = DraftZenodo()
    fake.draft["archive_fingerprint"] = zm.draft_archive_fingerprint(fake, fake.draft)
    assert fake.draft["archive_fingerprint"] == fingerprint
    assert ARCHIVE != DRAFT_ARCHIVE
    assert ARCHIVE_MD5 != md5(DRAFT_ARCHIVE)
    assert len(ARCHIVE) != len(DRAFT_ARCHIVE)
    assert zm.draft_mismatches(fake.draft, "23600431", "1.0.1", DATASET["repository"], fingerprint) == []
    fake.draft["metadata"]["related_identifiers"] = [{"identifier": DATASET["repository"] + "/releases/tag/v1.0.1"}]
    assert zm.draft_mismatches(fake.draft, "23600431", "1.0.1", DATASET["repository"], fingerprint) == []


def test_fingerprint_hashes_streamed_payloads_and_skips_directories(tmp_path, monkeypatch):
    archive = tmp_path / "release.zip"
    content = b"payload" * 400_000
    archive.write_bytes(make_archive(members={"": b"", "src/": b"", "src/file": content}))
    opened, reads = [], []
    open_member, read_payload = zipfile.ZipFile.open, zipfile.ZipExtFile.read

    def checked_open(source, entry, *args, **kwargs):
        assert not entry.is_dir()
        opened.append(entry.filename)
        return open_member(source, entry, *args, **kwargs)

    def checked_read(payload, size=-1):
        assert 0 < size <= 1024 * 1024
        chunk = read_payload(payload, size)
        reads.append(len(chunk))
        return chunk

    monkeypatch.setattr(zipfile.ZipFile, "open", checked_open)
    monkeypatch.setattr(zipfile.ZipExtFile, "read", checked_read)
    manifest = [["", 0o40755, True, 0, None], ["src/", 0o40755, True, 0, None],
                ["src/file", 0o100644, False, len(content), hashlib.sha256(content).hexdigest()]]
    expected = hashlib.sha256(json.dumps(manifest, separators=(",", ":")).encode()).hexdigest()
    assert zm.archive_fingerprint(archive) == {"comment": COMMIT, "digest": expected}
    assert opened == ["tracker-1.0.1/src/file"]
    assert len(reads) >= 3 and sum(reads) == len(content)


@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_relative_paths_are_refused_before_reading(tmp_path, monkeypatch, reverse):
    archive = tmp_path / "duplicates.zip"
    payloads = [b"first content", b"second content"]
    if reverse:
        payloads.reverse()
    with zipfile.ZipFile(archive, "w") as source:
        source.comment = COMMIT.encode()
        with pytest.warns(UserWarning, match="Duplicate name"):
            for content in payloads:
                source.writestr("root/repeated.txt", content)
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *a, **k: pytest.fail("duplicate payload read"))
    fingerprint = zm.archive_fingerprint(archive)
    assert fingerprint == {"reason": "archive contains duplicate relative paths"}
    fake = DraftZenodo()
    fake.draft["archive_fingerprint"] = fingerprint
    errors = zm.draft_mismatches(fake.draft, "23600431", "1.0.1", DATASET["repository"], None)
    assert any("could not compare archive contents: draft: archive contains duplicate relative paths" in error for error in errors)


def corrupted_payload_archive():
    content = bytearray(make_archive(members={"file": b"payload" * 100}))
    with zipfile.ZipFile(io.BytesIO(content)) as source:
        entry, = source.infolist()
        central_start = source.start_dir
        name_size, extra_size = struct.unpack_from("<HH", content, entry.header_offset + 26)
        payload_start = entry.header_offset + 30 + name_size + extra_size
    central = content[central_start:]
    # DEFLATE block type 3 is invalid; the central directory still advertises the original CRC and size.
    content[payload_start] |= 0x06
    assert content[central_start:] == central
    return bytes(content)


def two_folder_archive():
    stream = io.BytesIO(ARCHIVE)
    with zipfile.ZipFile(stream, "a") as archive:
        # A fixed time, so the bytes (and the parameters built from them) are the same in every collecting worker.
        archive.writestr(zipfile.ZipInfo("second-folder/extra.txt", date_time=(2026, 1, 2, 3, 4, 6)), b"extra")
    return stream.getvalue()


@pytest.mark.parametrize("content,reason", [
    (make_archive(members=MEMBERS | {"src/example.txt": b"modified\n" * 500}), "content digest"),
    (make_archive(members=MEMBERS | {"extra.txt": b"extra"}), "content digest"),
    (make_archive(modes={"src/example.txt": 0o100755}), "content digest"),
    (make_archive(modes={"src/example.txt": 0o120777}), "content digest"),
    (corrupted_payload_archive(), "could not read ZIP member payload"),
    (make_archive(comment=b"b" * 40), "commit comment"),
    (two_folder_archive(), "single top-level folder"),
    (b"not a ZIP", "central directory"),
    (ARCHIVE[:-60], "central directory"),
], ids=["modified-payload", "extra-member", "executable-mode", "symlink-mode", "corrupted-payload",
        "wrong-comment", "two-folders", "not-a-zip", "truncated"])
def test_archive_mismatches_block_publish(tmp_path, content, reason):
    archive = tmp_path / "github.zip"
    archive.write_bytes(ARCHIVE)
    fake = DraftZenodo()
    fake.content = content
    fake.draft["archive_fingerprint"] = zm.draft_archive_fingerprint(fake, fake.draft)
    errors = zm.draft_mismatches(fake.draft, "23600431", "1.0.1", DATASET["repository"], zm.archive_fingerprint(archive))
    assert any(reason in error for error in errors)
    with pytest.raises(zm.Refusal, match=reason):
        zm.publish_draft(fake, "23600431", "1.0.1", DATASET["repository"], "67890", archive, zm.draft_digest(fake.draft))
    assert all(method == "GET" for method, _ in fake.calls)


@pytest.mark.parametrize("comment", [b"", b"a" * 39, b"a" * 41, b"z" * 40, b"\xff" * 40])
def test_archive_invalid_commit_comment(tmp_path, comment):
    archive = tmp_path / "bad-comment.zip"
    archive.write_bytes(make_archive(comment=comment))
    assert "ASCII 40-hex commit SHA" in zm.archive_fingerprint(archive)["reason"]


@pytest.mark.parametrize("name", ["root.txt", "/absolute/file", "root/../escape", "root/./file", "root//file", "root\\file", "root/nul\x00tail"])
def test_archive_rejects_members_outside_one_folder(tmp_path, name):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as source:
        source.comment = COMMIT.encode()
        source.writestr(name, b"data")
    # zipfile truncates NUL names when writing, so model a corrupt central-directory name.
    if "\x00" in name:
        archive.write_bytes(archive.read_bytes().replace(b"root/nul", b"root/\x00ul"))
    assert "single top-level folder" in zm.archive_fingerprint(archive)["reason"]


def test_archive_requires_members(tmp_path):
    archive = tmp_path / "empty.zip"
    archive.write_bytes(make_archive(members={}))
    assert "single top-level folder" in zm.archive_fingerprint(archive)["reason"]


def test_archive_member_count_is_bounded(tmp_path):
    archive = tmp_path / "too-many.zip"
    with zipfile.ZipFile(archive, "w") as source:
        source.comment = COMMIT.encode()
        for index in range(zm.MAX_ARCHIVE_MEMBERS + 1):
            source.writestr(f"root/{index}.txt", b"")
    assert "20,000 member limit" in zm.archive_fingerprint(archive)["reason"]


@pytest.mark.parametrize("members,reason", [
    ({"file": b"123456789"}, "member exceeds"),
    ({"first": b"1234", "second": b"56789"}, "total uncompressed"),
])
def test_declared_uncompressed_limit_refuses_before_reading(tmp_path, monkeypatch, members, reason):
    archive = tmp_path / "oversize-payload.zip"
    archive.write_bytes(make_archive(members=members))
    monkeypatch.setattr(zm, "MAX_UNCOMPRESSED_BYTES", 8)
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *a, **k: pytest.fail("oversize payload read"))
    assert reason in zm.archive_fingerprint(archive)["reason"]


def test_actual_uncompressed_bytes_are_bounded_while_reading(tmp_path, monkeypatch):
    archive = tmp_path / "wrong-size.zip"
    archive.write_bytes(make_archive(members={"file": b"a"}))
    monkeypatch.setattr(zm, "MAX_UNCOMPRESSED_BYTES", 8)
    reads = []

    class Payload(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 9
            chunk = super().read(size)
            reads.append(len(chunk))
            return chunk

    monkeypatch.setattr(zipfile.ZipFile, "open", lambda *a, **k: Payload(b"x" * 100))
    assert "total uncompressed size limit" in zm.archive_fingerprint(archive)["reason"]
    assert sum(reads) == 9


def test_exact_uncompressed_limit_is_allowed(tmp_path, monkeypatch):
    archive = tmp_path / "at-limit.zip"
    archive.write_bytes(make_archive(members={"first": b"1234", "second": b"5678"}))
    monkeypatch.setattr(zm, "MAX_UNCOMPRESSED_BYTES", 8)
    assert zm.archive_fingerprint(archive)["comment"] == COMMIT


def test_payload_crc_is_verified(tmp_path):
    content = bytearray(make_archive(members={"file": b"payload"}))
    with zipfile.ZipFile(io.BytesIO(content)) as source:
        entry, = source.infolist()
        struct.pack_into("<I", content, source.start_dir + 16, entry.CRC ^ 1)
    archive = tmp_path / "wrong-crc.zip"
    archive.write_bytes(content)
    assert "Bad CRC-32" in zm.archive_fingerprint(archive)["reason"]


def test_oversize_file_is_a_mismatch_without_opening_zip(tmp_path, monkeypatch):
    fake = DraftZenodo()
    fake.draft["archive_fingerprint"] = zm.draft_archive_fingerprint(fake, fake.draft)
    archive = tmp_path / "oversize.zip"
    with archive.open("wb") as stream:
        stream.truncate(zm.MAX_ARCHIVE_BYTES + 1)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **k: pytest.fail("oversize ZIP opened"))
    fingerprint = zm.archive_fingerprint(archive)
    assert "200 MB size limit" in fingerprint["reason"]
    errors = zm.draft_mismatches(fake.draft, "23600431", "1.0.1", DATASET["repository"], fingerprint)
    assert errors == ["could not compare archive contents: GitHub: archive exceeds the 200 MB size limit"]


@pytest.mark.parametrize("side", ["draft", "GitHub"])
@pytest.mark.parametrize("fingerprint", [None, {}, {"reason": "download refused"}, {"comment": COMMIT, "digest": "invalid"}])
def test_missing_or_invalid_fingerprint_fails_closed(tmp_path, side, fingerprint):
    archive = tmp_path / "release.zip"
    archive.write_bytes(ARCHIVE)
    expected = zm.archive_fingerprint(archive)
    draft = DraftZenodo().draft | {"archive_fingerprint": expected}
    if side == "draft":
        draft["archive_fingerprint"] = fingerprint
    else:
        expected = fingerprint
    errors = zm.draft_mismatches(draft, "23600431", "1.0.1", DATASET["repository"], expected)
    assert len(errors) == 1 and errors[0].startswith(f"could not compare archive contents: {side}:")
    if fingerprint and fingerprint.get("reason"):
        assert "download refused" in errors[0]


@pytest.mark.parametrize("change,reason", [
    (lambda d: d["metadata"].update(version="9.9.9"), "version"),
    (lambda d: d["files"]["entries"]["tracker.zip"].update(checksum="md5:" + "0" * 32), "changed since diagnosis"),
    (lambda d: d["files"]["entries"]["tracker.zip"].update(checksum="sha256:unknown"), "checksum format"),
    (lambda d: d["files"]["entries"]["tracker.zip"].update(size=999), "changed since diagnosis"),
    (lambda d: d["files"].update(enabled=False), "exactly one"),
    (lambda d: d["files"].update(entries={"tracker.tar": {}}), "file shape"),
    (lambda d: d["files"].update(entries={}), "exactly one"),
    (lambda d: d["files"]["entries"].update(extra={}), "exactly one"),
    (lambda d: d["metadata"].update(related_identifiers=[]), "release tag URL"),
    (lambda d: d.update(parent={"id": "999"}), "identity"),
    (lambda d: d.update(is_published=True), "unpublished|is_published"),
    (lambda d: d.update(errors=["incomplete"]), "validation errors"),
    (lambda d: d["metadata"].update(title="Unreviewed title"), "changed since diagnosis"),
])
def test_publish_rereads_and_refuses_changed_or_mismatched_draft(tmp_path, change, reason):
    fake = DraftZenodo()
    fake.change_on_read = lambda draft, count: change(draft) if count == 2 else None
    archive = tmp_path / "archive.zip"
    archive.write_bytes(ARCHIVE)
    with pytest.raises(zm.Refusal, match=reason):
        zm.publish_draft(fake, "23600431", "1.0.1", DATASET["repository"], "67890", archive, zm.draft_digest(fake.draft))
    assert not any(method != "GET" for method, _ in fake.calls)


def test_publish_wrong_id_never_mutates(tmp_path):
    fake = DraftZenodo()
    with pytest.raises(zm.Refusal, match="not the unique draft"):
        zm.publish_draft(fake, "23600431", "1.0.1", DATASET["repository"], "11111", tmp_path / "unused.zip", zm.draft_digest(fake.draft))
    assert all(method == "GET" for method, _ in fake.calls)


def test_publish_ambiguous_version_never_mutates(tmp_path):
    fake = DraftZenodo()
    other = copy.deepcopy(fake.draft) | {"id": "67891"}
    fake.hits.append(other)

    def request(method, path, body=None):
        if (method, path) == ("GET", "/records/67891/draft"):
            return other
        return fake(method, path, body)

    with pytest.raises(zm.Refusal, match="not the unique draft"):
        zm.publish_draft(request, "23600431", "1.0.1", DATASET["repository"], "67890", tmp_path / "unused.zip", zm.draft_digest(fake.draft))
    assert all(method == "GET" for method, _ in fake.calls)


def test_publish_matching_draft_has_only_one_write(tmp_path):
    fake = DraftZenodo()
    archive = tmp_path / "archive.zip"
    archive.write_bytes(ARCHIVE)
    zm.publish_draft(fake, "23600431", "1.0.1", DATASET["repository"], "67890", archive, zm.draft_digest(fake.draft))
    assert fake.calls == [("GET", "/user/records?q=is_published:false"),
                          ("GET", "/records/67890/draft"), ("GET", "/records/67890/draft"),
                          ("GET", "/records/67890/draft/files/tracker.zip/content"),
                          ("POST", "/records/67890/draft/actions/publish")]


def test_publish_downloads_again_after_diagnosis_even_if_metadata_is_unchanged(tmp_path):
    archive = tmp_path / "github.zip"
    archive.write_bytes(ARCHIVE)
    fake = DraftZenodo()
    fake.draft["archive_fingerprint"] = zm.draft_archive_fingerprint(fake, fake.draft)
    digest = zm.draft_digest(fake.draft)
    fake.change_on_download = lambda content, count: make_archive(members=MEMBERS | {"extra.txt": b"new"})
    with pytest.raises(zm.Refusal, match="content digest"):
        zm.publish_draft(fake, "23600431", "1.0.1", DATASET["repository"], "67890", archive, digest)
    assert zm.draft_digest(fake.draft) == digest
    assert len(fake.downloads) == 2
    assert fake.calls[-2:] == [("GET", "/records/67890/draft"), ("GET", "/records/67890/draft/files/tracker.zip/content")]
    assert all(method == "GET" for method, _ in fake.calls)


@pytest.mark.parametrize("error", ["HTTP 403", "authenticated Zenodo request refused HTTP 302 redirect"])
def test_publish_file_download_failure_never_posts(tmp_path, error):
    archive = tmp_path / "github.zip"
    archive.write_bytes(ARCHIVE)
    fake = DraftZenodo()
    fake.file_error = error
    with pytest.raises(zm.Refusal, match="could not compare archive contents: draft: could not check.*" + error):
        zm.publish_draft(fake, "23600431", "1.0.1", DATASET["repository"], "67890", archive, zm.draft_digest(fake.draft))
    assert all(method == "GET" for method, _ in fake.calls)


@pytest.mark.parametrize("response", [None, [], {}, {"id": "67890", "is_published": False},
                                      {"id": "999", "is_published": True},
                                      {"id": "67890", "is_published": True, "errors": ["failed"]}])
def test_unexpected_publish_response_stops_without_another_write(tmp_path, response):
    fake = DraftZenodo()
    archive = tmp_path / "archive.zip"
    archive.write_bytes(ARCHIVE)
    writes = []

    def request(method, path, body=None, **kwargs):
        if method == "POST":
            writes.append(path)
            return response
        return fake(method, path, body, **kwargs)

    with pytest.raises(zm.Refusal, match="unexpected publish response"):
        zm.publish_draft(request, "23600431", "1.0.1", DATASET["repository"], "67890", archive, zm.draft_digest(fake.draft))
    assert writes == ["/records/67890/draft/actions/publish"]


def test_draft_cli_without_token_or_on_http_error(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data.json"
    data.write_text(json.dumps({"dataset": DATASET}))
    fake = DraftZenodo()
    monkeypatch.delenv("ZENODO_TOKEN", raising=False)
    assert zm.main(["--drafts"], request=fake, data_path=data) == 2
    assert not fake.calls
    assert "no token supplied" in capsys.readouterr().err
    monkeypatch.setenv("ZENODO_TOKEN", "fake-secret")
    fake.error = "HTTP 500: fake-secret"
    assert zm.main(["--drafts"], request=fake, data_path=data) == 2
    captured = capsys.readouterr()
    assert "HTTP 500" in captured.err and "fake-secret" not in captured.out + captured.err


@pytest.mark.parametrize("error", [None, "HTTP 403: fake-secret", "authenticated request refused HTTP 302 redirect"])
def test_drafts_cli_downloads_with_get_and_reports_fingerprint_or_reason(tmp_path, monkeypatch, capsys, error):
    data = tmp_path / "data.json"
    data.write_text(json.dumps({"dataset": DATASET}))
    monkeypatch.setenv("ZENODO_TOKEN", "fake-secret")
    monkeypatch.setattr(zm.tempfile, "tempdir", str(tmp_path))
    fake = DraftZenodo()
    fake.file_error = error
    digest = zm.draft_digest(fake.draft)
    assert zm.main(["--drafts"], request=fake, data_path=data) == 0
    captured = capsys.readouterr()
    assert "fake-secret" not in captured.out + captured.err
    draft, = json.loads(captured.out)
    assert zm.draft_digest(draft) == digest
    if error:
        assert "could not check draft archive" in draft["archive_fingerprint"]["reason"]
    else:
        assert draft["archive_fingerprint"]["comment"] == COMMIT
        assert len(draft["archive_fingerprint"]["digest"]) == 64
    assert fake.downloads == [("GET", "/records/67890/draft/files/tracker.zip/content")]
    assert all(method == "GET" for method, _ in fake.calls)
    assert not list(tmp_path.glob("zenodo-archive-*"))


def test_draft_file_url_preserves_slashes_and_quotes_key(monkeypatch):
    draft = DraftZenodo().draft
    entry, = draft["files"]["entries"].values()
    draft["files"]["entries"] = {"accelerate-europe/aisi tracker-v1.3.0?#%.zip": entry}
    calls = []

    def response(opener, req, timeout):
        calls.append((req.get_method(), req.full_url))
        assert req.get_header("Authorization") == "Bearer synthetic"
        assert req.get_header("Accept") == "application/octet-stream"
        assert req.data is None
        return io.BytesIO(DRAFT_ARCHIVE)

    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", response)
    assert zm.draft_archive_fingerprint(zm.http_client("synthetic"), draft)["comment"] == COMMIT
    assert calls == [("GET", zm.API + "/records/67890/draft/files/accelerate-europe/aisi%20tracker-v1.3.0%3F%23%25.zip/content")]


@pytest.mark.parametrize("path", ["https://example.org/api/file", "https://zenodo.org.evil/api/file", "https://zenodo.org/elsewhere", "http://zenodo.org/api/file"])
@pytest.mark.parametrize("as_bytes", [False, True])
def test_client_refuses_non_api_urls_before_request(path, as_bytes):
    with pytest.raises(zm.Refusal, match="unexpected Zenodo API URL"):
        zm.http_client("synthetic")("GET", path, as_bytes=as_bytes)


@pytest.mark.parametrize("method,body", [("POST", None), ("GET", {"x": 1})])
def test_bytes_client_allows_only_bodyless_get(method, body):
    with pytest.raises(zm.Refusal, match="GET without a body"):
        zm.http_client("synthetic")(method, "/records/1", body, as_bytes=True)


def test_download_size_limit_is_enforced_while_reading(monkeypatch):
    monkeypatch.setattr(zm, "MAX_ARCHIVE_BYTES", 64)
    reads = []

    class Response(io.BytesIO):
        def read(self, size=-1):
            assert 0 < size <= 65
            data = super().read(size)
            reads.append(len(data))
            return data

    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", lambda *a, **k: Response(DRAFT_ARCHIVE))
    result = zm.draft_archive_fingerprint(zm.http_client("synthetic"), DraftZenodo().draft)
    assert "200 MB size limit" in result["reason"]
    assert sum(reads) == 65


def test_interrupted_download_reports_reason_without_token(monkeypatch):
    token = "fake-secret"

    def fail(*args, **kwargs):
        raise zm.HTTPException("interrupted " + token)

    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", fail)
    result = zm.draft_archive_fingerprint(zm.http_client(token), DraftZenodo().draft)
    assert "could not check" in result["reason"] and token not in result["reason"]


def test_http_draft_request_uses_rdm_accept_and_bearer(monkeypatch):
    def response(opener, req, timeout):
        assert req.full_url == zm.API + "/user/records?q=is_published:false"
        assert req.get_header("Accept") == "application/vnd.inveniordm.v1+json"
        assert req.get_header("Authorization") == "Bearer synthetic"
        return io.BytesIO(b'{"hits":{"hits":[]},"links":{}}')

    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", response)
    assert zm.find_drafts(zm.http_client("synthetic"), "23600431") == []


def test_draft_digest_ignores_json_object_order_and_response_envelope():
    draft = DraftZenodo().draft
    reordered = json.loads(json.dumps(draft, sort_keys=True))
    reordered.update(updated="later", links={"self": "changed"}, archive_fingerprint={"comment": COMMIT, "digest": "b" * 64})
    assert zm.draft_digest(draft) == zm.draft_digest(reordered)


@pytest.mark.parametrize("key", zm.DRAFT_KEYS)
def test_draft_digest_covers_every_publishable_field(key):
    draft = DraftZenodo().draft
    changed = copy.deepcopy(draft)
    changed[key] = {"changed": "different"}
    assert zm.draft_digest(changed) != zm.draft_digest(draft)


@pytest.mark.parametrize("digest", [None, "invalid", "a" * 63, "A" * 64])
def test_publish_cli_requires_valid_diagnosis_digest(digest, tmp_path, capsys):
    args = ["--publish-draft", "67890", "--archive", str(tmp_path / "unused.zip")]
    if digest is not None:
        args += ["--expect-digest", digest]
    with pytest.raises(SystemExit) as exc:
        zm.main(args, request=DraftZenodo(), data_path=tmp_path / "must-not-be-read.json")
    assert exc.value.code == 2
    assert "--expect-digest" in capsys.readouterr().err


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("target", ["https://example.org/redirect", "https://zenodo.org/records/other"])
@pytest.mark.parametrize("as_bytes", [False, True])
def test_authenticated_opener_refuses_redirects_without_disclosing_target(monkeypatch, status, target, as_bytes):
    # A GET redirect inside the API is followed (test_authenticated_redirects_follow_only_get_inside_the_api);
    # any other target, including Zenodo's web pages, stops before the token is sent anywhere.
    token = "synthetic-redirect-secret"
    target += "?token=" + token
    attempts = []

    def redirect(opener, req, timeout):
        attempts.append(req.full_url)
        assert req.get_header("Authorization") == "Bearer " + token
        # Exercise the actual handler installed by build_opener, without opening a socket.
        handler, = [h for h in opener.handlers if isinstance(h, zm.urllib.request.HTTPRedirectHandler)]
        return handler.redirect_request(req, None, status, "Found", {}, target)

    monkeypatch.setattr(zm.urllib.request.OpenerDirector, "open", redirect)
    with pytest.raises(zm.Refusal) as exc:
        zm.http_client(token)("GET", "/records/1", as_bytes=as_bytes)
    assert f"HTTP {status}" in str(exc.value)
    assert token not in str(exc.value) and target not in str(exc.value)
    assert attempts == [zm.API + "/records/1"]
