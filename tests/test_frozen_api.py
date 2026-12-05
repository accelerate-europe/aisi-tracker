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
    monkeypatch.setattr(frozen_api, "CACHE", tmp_path / "work/frozen")
    monkeypatch.setattr(frozen_api, "ROOT", tmp_path)
    return tmp_path / "frozen"


def served(site):
    """A stand-in for the published host: the site's files by URL; anything else fails like a network error."""
    def get(url):
        path = site / url.removeprefix(frozen_api.PUBLISHED)
        if not path.is_file():
            raise OSError(f"404 {url}")
        return path.read_bytes()
    return get


def data(version, *released):
    return {"dataset": {"version": version}, "changelog": [{"version": v} for v in released]}


def test_majors_one_freezes_nothing():
    assert frozen_api.frozen_majors("1.9.0-dev") == []
    assert frozen_api.frozen_majors("2.0.0-dev") == [1]
    assert frozen_api.frozen_roots("3.1.0") == ["api/v2/"]


def test_archive_is_reproducible(tmp_path):
    files, version = frozen_api.site_files(fake_site(tmp_path / "site"), 1)
    assert frozen_api.archive_bytes(files) == frozen_api.archive_bytes(dict(reversed(list(files.items()))))
    assert version == "1.4.2" and sorted(files) == ["api/v1/index.html", "api/v1/index.json", "api/v1/institutes/x.json"]


def test_a_development_build_is_refused(tmp_path):
    with pytest.raises(ValueError):
        frozen_api.site_files(fake_site(tmp_path / "site", "1.5.0-dev"), 1)


def test_validation_needs_the_manifest_of_the_last_release(tmp_path, frozen_dir):
    assert "needs the frozen" in frozen_api.frozen_errors(data("2.0.0-dev", "1.4.2"))[0]
    frozen_api.freeze(fake_site(tmp_path / "site"), 1)
    assert frozen_api.frozen_errors(data("2.0.0-dev", "1.3.0", "1.4.2")) == []
    assert "last 1.x release is 1.10.0" in frozen_api.frozen_errors(data("2.0.0-dev", "1.4.2", "1.10.0"))[0]
    assert frozen_api.frozen_errors(data("1.5.0-dev", "1.10.0")) == []


def test_unpack_fetches_and_writes_the_published_files_unchanged(tmp_path, frozen_dir):
    site = fake_site(tmp_path / "site")
    manifest = frozen_api.freeze(site, 1)
    frozen_api.cache_path(1).unlink()
    build = tmp_path / "build"
    written = frozen_api.unpack(data("2.0.0-dev"), build, served(site))
    assert sorted(written) == manifest["files"]
    for name in written:
        assert (build / name).read_bytes() == (site / name).read_bytes()
    assert hashlib.sha256(frozen_api.cache_path(1).read_bytes()).hexdigest() == manifest["sha256"]


def test_a_changed_or_missing_published_file_fails_with_no_fallback(tmp_path, frozen_dir):
    site = fake_site(tmp_path / "site")
    frozen_api.freeze(site, 1)
    frozen_api.cache_path(1).unlink()
    (site / "api/v1/index.html").write_text("<p>edited</p>")
    with pytest.raises(RuntimeError, match="SHA-256"):
        frozen_api.unpack(data("2.0.0-dev"), tmp_path / "build", served(site))
    (site / "api/v1/index.html").unlink()
    with pytest.raises(RuntimeError, match="could not fetch"):
        frozen_api.unpack(data("2.0.0-dev"), tmp_path / "build", served(site))


def test_an_altered_cache_is_fetched_again(tmp_path, frozen_dir):
    site = fake_site(tmp_path / "site")
    frozen_api.freeze(site, 1)
    frozen_api.cache_path(1).write_bytes(b"not the archive")
    assert frozen_api.unpack(data("2.0.0-dev"), tmp_path / "build", served(site))


@pytest.mark.parametrize("name", ["/tmp/example", "index.html", "api/v1/../../index.html", "api/v2/index.json"])
def test_a_manifest_naming_a_file_outside_its_folder_is_refused(tmp_path, frozen_dir, name):
    frozen_api.freeze(fake_site(tmp_path / "site"), 1)
    manifest = frozen_api.read_manifest(1)
    manifest["files"].append(name)
    frozen_api.manifest_path(1).write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="is not a file under api/v1/"):
        frozen_api.unpack(data("2.0.0-dev"), tmp_path / "build", served(tmp_path / "site"))


def test_a_truncated_response_is_retried_then_reported(monkeypatch):
    import http.client

    calls = []

    def truncated(request, timeout):
        calls.append(request.full_url)
        raise http.client.IncompleteRead(b"partial")

    monkeypatch.setattr(frozen_api.urllib.request, "urlopen", truncated)
    monkeypatch.setattr(frozen_api.time, "sleep", lambda seconds: None)
    with pytest.raises(http.client.HTTPException):
        frozen_api.download("https://example.invalid/api/v1/index.json")
    assert len(calls) == 3


def test_the_sitemap_check_leaves_out_the_frozen_api_and_nothing_else(tmp_path):
    from scripts import check_page

    for page in ("index.html", "method.html", "api/v2/index.html", "api/v1/index.html"):
        (tmp_path / page).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / page).write_text("<html></html>")
    (tmp_path / "data").mkdir()
    (tmp_path / "data/aisi.json").write_text(json.dumps({"dataset": {"version": "2.0.0-dev"}}))
    (tmp_path / "robots.txt").write_text("User-agent: *\nAllow: /\n")

    def sitemap(*paths):
        locs = "".join(f"<url><loc>https://example.org/{p}</loc></url>" for p in paths)
        (tmp_path / "sitemap.xml").write_text(f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>')
        return [e for e in check_page.check_crawl_files(tmp_path) if e.startswith("sitemap.xml")]

    assert sitemap("", "method.html", "api/v2/") == []
    assert sitemap("", "method.html", "api/v2/", "api/v1/")
    assert sitemap("", "method.html")
