"""The frozen copy of the last major's API (stability policy, dataset.method and the API orientation).

When a breaking change moves the API to api/v<major>/, the last release of the previous major keeps its
api/v<major-1>/ files online as a static copy that is never updated. The repository holds only a manifest,
frozen/api-v<major-1>.json: the release the copy is from, its published address, its file list and the SHA-256 of
the files as one reproducible archive (sorted names, fixed times and owners). The build fetches the files from the
published address, rebuilds the archive and refuses any fetch failure or a SHA-256 that differs from the manifest; it
then writes the files unchanged. The fetched archive is kept in work/frozen/ for the next build. Validation refuses a
missing manifest, or one older than the last release of that major in the changelog, so a major cannot ship without
the copy of the last one.

Write the manifest from the built site of the last release of the old major (its Pages artifact), and check that the
published copy matches it:

  uv run --locked scripts/frozen_api.py freeze --site DIR
  uv run --locked scripts/frozen_api.py fetch
"""

import argparse
import gzip
import hashlib
import http.client
import io
import json
import re
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN = ROOT / "frozen"
CACHE = ROOT / "work" / "frozen"
PUBLISHED = "https://aisi.accelerate-europe.org/"  # agent_files.PUBLIC_URL, where the copy has been served since its release
MTIME = 0  # Fixed member times, so the same files always give the same archive.
USER_AGENT = "aisi-tracker-build (frozen API copy)"


def manifest_path(major: int) -> Path:
    return FROZEN / f"api-v{major}.json"


def cache_path(major: int) -> Path:
    return CACHE / f"api-v{major}.tar.gz"


def frozen_majors(version: str) -> list[int]:
    """The old majors whose API the build serves frozen: only the one before the current major."""
    major = int(version.split(".")[0])
    return [major - 1] if major >= 2 else []


def frozen_roots(version: str) -> list[str]:
    """Served folders holding a frozen copy, which previews and checks leave byte-identical."""
    return [f"api/v{major}/" for major in frozen_majors(version)]


def version_key(version: str) -> tuple[int, int, int]:
    return tuple(int(part) for part in version.split("-")[0].split("."))


def last_release(changelog: list[dict], major: int) -> str | None:
    """The newest released version of a major in the changelog, by version number."""
    versions = [e["version"] for e in changelog if re.fullmatch(rf"{major}\.\d+\.\d+", e["version"])]
    return max(versions, key=version_key, default=None)


def archive_bytes(files: dict[str, bytes]) -> bytes:
    """A reproducible gzip tar of {served path: bytes}: sorted names, fixed times, owners and modes."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name in sorted(files):
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(files[name]), MTIME, 0o644
            tar.addfile(info, io.BytesIO(files[name]))
    packed = io.BytesIO()
    with gzip.GzipFile(fileobj=packed, mode="wb", mtime=MTIME) as gz:
        gz.write(raw.getvalue())
    return packed.getvalue()


def site_files(site: Path, major: int) -> tuple[dict[str, bytes], str]:
    """The files of site/api/v<major>/ by served path, and the release they are from (refuses a development build)."""
    root = site / "api" / f"v{major}"
    version = json.loads((root / "index.json").read_text(encoding="utf-8"))["dataset"]["version"]
    if not re.fullmatch(rf"{major}\.\d+\.\d+", version):
        raise ValueError(f"{root}/index.json: version {version!r} is not a release of major {major}")
    return {p.relative_to(site).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}, version


def freeze(site: Path, major: int) -> dict:
    """Write the manifest for the built site of a release, and keep its archive in the cache."""
    files, version = site_files(site, major)
    data = archive_bytes(files)
    manifest = {"api": f"api/v{major}/", "release": version, "published": PUBLISHED + f"api/v{major}/",
                "sha256": hashlib.sha256(data).hexdigest(), "files": sorted(files)}
    FROZEN.mkdir(exist_ok=True)
    manifest_path(major).write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_path(major).write_bytes(data)
    return manifest


def read_manifest(major: int) -> dict:
    """The manifest, refusing any listed file outside api/v<major>/ (absolute, with "..", or another folder)."""
    manifest = json.loads(manifest_path(major).read_text(encoding="utf-8"))
    root = f"api/v{major}/"
    for name in manifest["files"]:
        if not name.startswith(root) or ".." in Path(name).parts or "\\" in name:
            raise ValueError(f"{manifest_path(major).name}: {name!r} is not a file under {root}")
    if manifest["api"] != root:
        raise ValueError(f"{manifest_path(major).name}: api is {manifest['api']!r}, not {root!r}")
    return manifest


def download(url: str, attempts: int = 3) -> bytes:
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.read()
        except (OSError, http.client.HTTPException):  # a truncated response is an HTTPException, not an OSError
            if attempt == attempts - 1:
                raise
            time.sleep(2 * (attempt + 1))
    raise AssertionError("unreachable")


def fetch(major: int, get=download) -> bytes:
    """The archive of the published copy, rebuilt from its files; any fetch failure or a SHA-256 that differs from
    the manifest fails, with no fallback."""
    manifest = read_manifest(major)
    base = manifest["published"].removesuffix(manifest["api"])
    files = {}
    for name in manifest["files"]:
        try:
            files[name] = get(base + name)
        except (OSError, http.client.HTTPException) as exc:
            raise RuntimeError(f"frozen copy: could not fetch {base + name}: {exc}") from exc
    data = archive_bytes(files)
    if (digest := hashlib.sha256(data).hexdigest()) != manifest["sha256"]:
        raise RuntimeError(f"frozen copy: the published api/v{major}/ gives SHA-256 {digest}, not the manifest's "
                           f"{manifest['sha256']}; it is never edited, so find out what changed it")
    CACHE.mkdir(parents=True, exist_ok=True)
    cache_path(major).write_bytes(data)
    return data


def archive(major: int, get=download) -> bytes:
    """The verified archive: the cached one if its SHA-256 matches the manifest, otherwise fetched."""
    path = cache_path(major)
    if path.is_file():
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() == read_manifest(major)["sha256"]:
            return data
    return fetch(major, get)


def frozen_errors(data: dict) -> list[str]:
    """Why the build cannot serve the frozen copies the current version needs (no network: the manifest only)."""
    errors = []
    for major in frozen_majors(data["dataset"]["version"]):
        if not manifest_path(major).is_file():
            errors.append(f"major {major + 1} needs the frozen api/v{major}/ manifest: run scripts/frozen_api.py freeze on the last {major}.x release")
            continue
        recorded = read_manifest(major)
        last = last_release(data.get("changelog", []), major)
        if last and recorded["release"] != last:
            errors.append(f"{manifest_path(major).relative_to(ROOT)} is release {recorded['release']}, but the last {major}.x release is {last}; refresh it from that release")
    return errors


def unpack(data: dict, build: Path, get=download) -> list[str]:
    """Write each frozen copy into the build unchanged; return the paths written, relative to the build."""
    written = []
    for major in frozen_majors(data["dataset"]["version"]):
        manifest = read_manifest(major)
        with tarfile.open(fileobj=io.BytesIO(archive(major, get)), mode="r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile() or member.name not in manifest["files"]:  # read_manifest confines the list to api/v<major>/
                    raise ValueError(f"frozen api/v{major}/: unexpected member {member.name}")
                target = build / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tar.extractfile(member).read())
                written.append(member.name)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("freeze", help="write the manifest from api/v<major>/ of a built site of the last release of that major")
    cmd.add_argument("--site", type=Path, required=True, help="built site directory of the last release of the old major")
    cmd.add_argument("--major", type=int, default=1, help="the old major to freeze (default 1)")
    cmd = sub.add_parser("fetch", help="fetch the published copy and check it against the manifest")
    cmd.add_argument("--major", type=int, default=1, help="the old major (default 1)")
    args = parser.parse_args()
    if args.command == "freeze":
        manifest = freeze(args.site, args.major)
        print(f"ok: {manifest_path(args.major).relative_to(ROOT)} ({manifest['release']}, {len(manifest['files'])} files)", file=sys.stderr)
    else:
        fetch(args.major)
        print(f"ok: the published api/v{args.major}/ matches {manifest_path(args.major).relative_to(ROOT)}", file=sys.stderr)


if __name__ == "__main__":
    main()
