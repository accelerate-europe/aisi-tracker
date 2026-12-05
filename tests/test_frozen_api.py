import hashlib
import json

import pytest

from scripts import frozen_api


def fake_site(root, version="1.4.2"):
    api = root / "api/v1"
    (api / "institutes").mkdir(parents=True)
    (api / "index.json").write_text(json.dumps({"dataset": {"version": version}}))
    (api / "institutes/x.json").write_text('{"record": {}}\n')
    (api / "index.html").write_text("<p>v1</p>")
    return root


@pytest.fixture
def frozen_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(frozen_api, "FROZEN", tmp_path / "frozen")
    monkeypatch.setattr(frozen_api, "ROOT", tmp_path)
    return tmp_path / "frozen"


def data(version, *released):
    return {"dataset": {"version": version}, "changelog": [{"version": v} for v in released]}


def test_majors_one_freezes_nothing():
    assert frozen_api.frozen_majors("1.9.0-dev") == []
    assert frozen_api.frozen_majors("2.0.0-dev") == [1]
    assert frozen_api.frozen_majors("3.1.0") == [2]


def test_archive_is_reproducible(tmp_path):
    site = fake_site(tmp_path / "site")
    first, version = frozen_api.archive_bytes(site, 1)
    (site / "api/v1/index.html").touch()  # a new mtime changes nothing
    assert frozen_api.archive_bytes(site, 1) == (first, version) and version == "1.4.2"


def test_archive_refuses_a_development_build(tmp_path):
    with pytest.raises(ValueError):
        frozen_api.archive_bytes(fake_site(tmp_path / "site", "1.5.0-dev"), 1)


def test_build_needs_the_copy_of_the_last_release(tmp_path, frozen_dir):
    assert "needs the frozen" in frozen_api.frozen_errors(data("2.0.0-dev", "1.4.2"))[0]
    frozen_api.freeze(fake_site(tmp_path / "site"), 1)
    assert frozen_api.frozen_errors(data("2.0.0-dev", "1.3.0", "1.4.2")) == []
    assert "last 1.x release is 1.10.0" in frozen_api.frozen_errors(data("2.0.0-dev", "1.4.2", "1.10.0"))[0]
    assert frozen_api.frozen_errors(data("1.5.0-dev", "1.10.0")) == []


def test_an_altered_archive_fails(tmp_path, frozen_dir):
    frozen_api.freeze(fake_site(tmp_path / "site"), 1)
    archive = frozen_api.archive_path(1)
    archive.write_bytes(archive.read_bytes() + b"\0")
    assert "SHA-256 differs" in frozen_api.frozen_errors(data("2.0.0-dev", "1.4.2"))[0]


def test_unpack_writes_the_files_unchanged(tmp_path, frozen_dir):
    site = fake_site(tmp_path / "site")
    frozen_api.freeze(site, 1)
    build = tmp_path / "build"
    written = frozen_api.unpack(data("2.0.0-dev"), build)
    assert sorted(written) == ["api/v1/index.html", "api/v1/index.json", "api/v1/institutes/x.json"]
    for name in written:
        assert (build / name).read_bytes() == (site / name).read_bytes()
    manifest = json.loads(frozen_api.manifest_path(1).read_text())
    assert manifest["sha256"] == hashlib.sha256(frozen_api.archive_path(1).read_bytes()).hexdigest()
