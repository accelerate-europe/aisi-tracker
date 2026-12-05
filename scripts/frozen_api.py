"""The frozen copy of the last major's API (stability policy, dataset.method and the API orientation).

When a breaking change moves the API to api/v<major>/, the last release of the previous major keeps its
api/v<major-1>/ files online as a static copy that is never updated. The copy lives in the repository as one
reproducible archive, frozen/api-v<major>.tar.gz, beside a manifest naming the release it was taken from and the
archive's SHA-256. The build unpacks it unchanged; it fails when the archive is missing, altered, or older than the
last release of that major in the changelog, so a major cannot ship without the copy of the last one.

Refresh the archive from the built site of the last release of the old major (its Pages artifact, or a build of its
tag):

  uv run --locked scripts/frozen_api.py freeze --site DIR
"""

import argparse
import gzip
import hashlib
import io
import json
import re
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN = ROOT / "frozen"
MTIME = 0  # Fixed member times, so the same files always give the same archive.


def archive_path(major: int) -> Path:
    return FROZEN / f"api-v{major}.tar.gz"


def manifest_path(major: int) -> Path:
    return FROZEN / f"api-v{major}.json"


def frozen_majors(version: str) -> list[int]:
    """The old majors whose API the build serves frozen: only the one before the current major."""
    major = int(version.split(".")[0])
    return [major - 1] if major >= 2 else []


def version_key(version: str) -> tuple[int, int, int]:
    return tuple(int(part) for part in version.split("-")[0].split("."))


def last_release(changelog: list[dict], major: int) -> str | None:
    """The newest released version of a major in the changelog, by version number."""
    versions = [e["version"] for e in changelog if re.fullmatch(rf"{major}\.\d+\.\d+", e["version"])]
    return max(versions, key=version_key, default=None)


def archive_bytes(site: Path, major: int) -> tuple[bytes, str]:
    """A reproducible gzip tar of site/api/v<major>/ (sorted names, fixed times and owners) and its release version."""
    root = site / "api" / f"v{major}"
    index = json.loads((root / "index.json").read_text(encoding="utf-8"))
    version = index["dataset"]["version"]
    if not re.fullmatch(rf"{major}\.\d+\.\d+", version):
        raise ValueError(f"{root}/index.json: version {version!r} is not a release of major {major}")
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            info = tarfile.TarInfo(path.relative_to(site).as_posix())
            data = path.read_bytes()
            info.size, info.mtime, info.mode = len(data), MTIME, 0o644
            tar.addfile(info, io.BytesIO(data))
    packed = io.BytesIO()
    with gzip.GzipFile(fileobj=packed, mode="wb", mtime=MTIME) as gz:
        gz.write(raw.getvalue())
    return packed.getvalue(), version


def freeze(site: Path, major: int) -> Path:
    data, version = archive_bytes(site, major)
    FROZEN.mkdir(exist_ok=True)
    archive_path(major).write_bytes(data)
    manifest = {"api": f"api/v{major}", "release": version, "sha256": hashlib.sha256(data).hexdigest()}
    manifest_path(major).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return archive_path(major)


def frozen_errors(data: dict) -> list[str]:
    """Why the build cannot serve the frozen copies the current version needs."""
    errors = []
    for major in frozen_majors(data["dataset"]["version"]):
        archive, manifest = archive_path(major), manifest_path(major)
        if not archive.is_file() or not manifest.is_file():
            errors.append(f"major {major + 1} needs the frozen api/v{major}/ copy: run scripts/frozen_api.py freeze on the last {major}.x release")
            continue
        recorded = json.loads(manifest.read_text(encoding="utf-8"))
        if hashlib.sha256(archive.read_bytes()).hexdigest() != recorded["sha256"]:
            errors.append(f"{archive.relative_to(ROOT)}: SHA-256 differs from {manifest.relative_to(ROOT)}; the frozen copy is never edited")
        last = last_release(data.get("changelog", []), major)
        if last and recorded["release"] != last:
            errors.append(f"{archive.relative_to(ROOT)} is release {recorded['release']}, but the last {major}.x release is {last}; refresh it from that release")
    return errors


def unpack(data: dict, build: Path) -> list[str]:
    """Write each frozen copy into the build unchanged; return the paths written, relative to the build."""
    written = []
    for major in frozen_majors(data["dataset"]["version"]):
        with tarfile.open(archive_path(major), mode="r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile() or not member.name.startswith(f"api/v{major}/") or ".." in Path(member.name).parts:
                    raise ValueError(f"{archive_path(major).name}: unexpected member {member.name}")
                target = build / member.name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(tar.extractfile(member).read())
                written.append(member.name)
    return written


def frozen_roots(version: str) -> list[str]:
    """Served folders holding a frozen copy, which previews and checks leave byte-identical."""
    return [f"api/v{major}/" for major in frozen_majors(version)]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("freeze", help="archive api/v<major>/ of a built site of the last release of that major")
    cmd.add_argument("--site", type=Path, required=True, help="built site directory of the last release of the old major")
    cmd.add_argument("--major", type=int, default=1, help="the old major to freeze (default 1)")
    args = parser.parse_args()
    path = freeze(args.site, args.major)
    print(f"ok: {path.relative_to(ROOT)} ({json.loads(manifest_path(args.major).read_text())['release']})", file=sys.stderr)


if __name__ == "__main__":
    main()
