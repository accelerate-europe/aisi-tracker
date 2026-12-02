"""Finish a release after the owner's Go has moved main, stopping at the first failure.

    uv run --locked scripts/release_after.py [--act --work DIR --token-file FILE]

The default prints the plan and probes the release without changing it. --act writes
notes, creates the GitHub release, updates Zenodo and stages the next development
version in a separate worktree. It never commits or pushes. See docs/release.md.
--act requires --work so development files have an explicit destination.
Missing-archive diagnosis compares ZIP commit comments and members' relative paths, Unix
modes, directory flags, uncompressed sizes and SHA-256 payload hashes. GitHub and Zenodo use different top-level
folders, so their ZIP sizes and MD5 checksums are printed only as information.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

try:
    from . import zenodo_metadata as zm
    from .versioning import parse_version, require_release
except ImportError:
    import zenodo_metadata as zm
    from versioning import parse_version, require_release

ROOT = Path(__file__).resolve().parents[1]
STEPS = ("Live site", "Release notes", "GitHub release", "Zenodo", "Tags",
         "Next development version", "Summary")
UV = ["uv", "run", "--locked"]
NEWS = ("Within three days, reopen the news and publications pages of every institute, "
        "record a check.partial entry for each and add anything new (docs/release.md step 7).")


class Refusal(Exception):
    """A failed check which must prevent every later step."""


def release_notes(data: dict, version: str) -> str:
    entries = [entry for entry in data["changelog"] if entry["version"] == version]
    if len(entries) != 1:
        raise Refusal(f"expected one changelog entry for {version}, found {len(entries)}")
    entry, = entries
    summary, changes = entry.get("summary"), entry.get("changes")
    if not isinstance(summary, str) or not summary.strip():
        raise Refusal(f"changelog {version} has an empty summary")
    if not isinstance(changes, list) or not changes or not all(isinstance(c, str) and c.strip() for c in changes):
        raise Refusal(f"changelog {version} needs non-empty changes")
    return "\n".join([summary, "", *("- " + change for change in changes)]) + "\n"


def development_bytes(raw: bytes, release: str, version: str) -> bytes:
    """Replace one value, preserving all other bytes and checking the parsed difference."""
    before = json.loads(raw)
    if before["dataset"]["version"] != release:
        raise Refusal(f"origin/next carries {before['dataset']['version']}, expected {release}")
    expected = json.loads(raw)
    expected["dataset"]["version"] = version
    candidates = []
    # The changelog also has version lines; accept only the edit of dataset.version.
    for match in re.finditer(rb'(?m)^[ \t]*"version"[ \t]*:[ \t]*"([^"\r\n]*)"', raw):
        if match[1] != release.encode():
            continue
        changed = raw[:match.start(1)] + version.encode() + raw[match.end(1):]
        if json.loads(changed) == expected:
            candidates.append(changed)
    if len(candidates) != 1:
        raise Refusal("cannot identify one dataset.version line without changing other JSON values")
    changed, = candidates
    return changed


def edit_development_version(path: Path, release: str, version: str) -> None:
    path.write_bytes(development_bytes(path.read_bytes(), release, version))


def read_token(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        raise Refusal(f"cannot read Zenodo token file {path}") from None
    values = []
    for line in lines:
        match = re.match(r"^\s*(?:export\s+)?ZENODO_TOKEN\s*=(.*)$", line)
        if match:
            try:
                parts = shlex.split(match[1], comments=True)
            except ValueError:
                raise Refusal(f"invalid ZENODO_TOKEN in {path}") from None
            if len(parts) != 1 or not parts[0]:
                raise Refusal(f"empty or invalid ZENODO_TOKEN in {path}")
            values.extend(parts)
    if len(values) != 1:
        raise Refusal(f"expected one ZENODO_TOKEN key in {path}")
    token, = values
    return token


def archive_missing(result, version: str) -> bool:
    last_line = next((line.strip() for line in reversed(result.stderr.splitlines()) if line.strip()), "")
    return result.returncode == 2 and re.fullmatch(
        r"refused: 0 Zenodo versions of concept \d+ carry version "
        + re.escape(repr(version)) + r"; expected one", last_line) is not None


def archive_description(fingerprint: dict | None) -> str:
    if not fingerprint or fingerprint.get("reason"):
        reason = fingerprint.get("reason") if fingerprint else "missing fingerprint"
        return f"could not check: {reason}"
    return f"comment (commit SHA): {fingerprint['comment']}, content digest (sha256): {fingerprint['digest']}"


class ReleaseAfter:
    def __init__(self, *, root, act, work, runner, token_file, sleep, clock, publish_draft=None, expect_digest=None):
        self.root, self.act, self.work = root, act, work
        self.runner, self.token_file = runner, token_file
        self.sleep, self.clock = sleep, clock
        self.publish_draft = publish_draft
        self.expect_digest = expect_digest
        self.step = 0
        self.precondition = 1
        self.outcomes = {}
        # Only the explicitly authenticated Zenodo helpers receive the token.
        self.env = dict(os.environ)
        inherited = self.env.pop("ZENODO_TOKEN", "")
        self.secrets = [inherited] if inherited else []

    def scrub(self, value: str) -> str:
        for secret in self.secrets:
            value = value.replace(secret, "[redacted]")
        return value

    def say(self, value: str, *, error=False):
        print(self.scrub(value), file=sys.stderr if error else sys.stdout, flush=True)

    def command(self, argv, *, cwd=None):
        suffix = f" (in {cwd})" if cwd is not None else ""
        self.say(f"  $ {shlex.join(argv)}{suffix}")

    def call(self, argv, *, allowed=(0,), cwd=None, token=None, echo=True):
        self.command(argv, cwd=cwd)
        env = self.env.copy()
        if token is not None:
            env["ZENODO_TOKEN"] = token
        try:
            result = self.runner(argv, cwd=cwd or self.root, env=env,
                                 capture_output=True, text=True, check=False)
        except OSError as exc:
            raise Refusal(f"{shlex.join(argv)} could not start: {exc}") from None
        # Scrub before retaining output as well as before printing it.
        result = subprocess.CompletedProcess(argv, result.returncode,
                                            self.scrub(result.stdout or ""), self.scrub(result.stderr or ""))
        if echo or result.returncode not in allowed:
            if result.stdout.strip():
                self.say(result.stdout.rstrip())
            if result.stderr.strip():
                self.say(result.stderr.rstrip(), error=True)
        if result.returncode not in allowed:
            self.failed(argv, result)
        return result

    def failed(self, argv, result, reason=""):
        suffix = f" ({reason})" if reason else ""
        raise Refusal(f"{shlex.join(argv)} exited {result.returncode}{suffix}")

    def begin(self, step):
        self.step = step
        self.say(f"{step}. {STEPS[step - 1]}")

    def outcome(self, text):
        self.outcomes[self.step] = text
        self.say(f"  {text}")

    def preconditions(self):
        self.say("Precondition 1: HEAD carries a release version")
        data = json.loads(self.call(["git", "show", "HEAD:data/aisi.json"], echo=False).stdout)
        version = data["dataset"]["version"]
        require_release(version)
        self.precondition = 2
        self.say("Precondition 2: HEAD is origin/main and an ancestor of origin/next")
        self.call(["git", "fetch", "origin", "main", "next", "--tags"])
        sha = self.call(["git", "rev-parse", "HEAD"], echo=False).stdout.strip()
        main = self.call(["git", "rev-parse", "origin/main"], echo=False).stdout.strip()
        if sha != main:
            raise Refusal(f"HEAD {sha} does not equal origin/main {main}")
        self.call(["git", "merge-base", "--is-ancestor", sha, "origin/next"])
        self.precondition = 3
        self.say("Precondition 3: CI passed on main for HEAD")
        command = UV + ["scripts/ci_run.py", "wait", sha, "--branch", "main"]
        if not self.act:
            command += ["--timeout", "5", "--interval", "1"]
        self.call(command)
        return data, version, sha

    def github_release(self, tag, sha, notes):
        view = ["gh", "release", "view", tag, "--json", "tagName,publishedAt,isDraft"]
        result = self.call(view, allowed=(0, 1), echo=False)
        if result.returncode == 1:
            # Authentication and network failures must never become permission to create.
            if (result.stderr.strip() or result.stdout.strip()).lower() != "release not found":
                self.failed(view, result, "could not establish whether the release exists")
            create = ["gh", "release", "create", tag, "--target", sha,
                      "--title", tag, "--notes-file", str(notes)]
            if not self.act:
                self.command(create)
                self.outcome("would run (create GitHub release)")
                return None
            self.call(create)
            result = self.call(view, echo=False)
            outcome = "done (created GitHub release)"
        else:
            outcome = "already done (GitHub release tag points at HEAD)"
        release = json.loads(result.stdout)
        if release["tagName"] != tag or release["isDraft"] or not release["publishedAt"]:
            raise Refusal(f"{tag} is not the expected published GitHub release")
        refs = self.call(["git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}"], echo=False)
        targets = dict(line.split()[::-1] for line in refs.stdout.splitlines() if line)
        target = targets.get(f"refs/tags/{tag}^{{}}") or targets.get(f"refs/tags/{tag}")
        if target != sha:
            raise Refusal(f"release {tag} points at {target or 'no remote tag'}, not HEAD {sha}")
        self.outcome(outcome)
        return datetime.fromisoformat(release["publishedAt"].replace("Z", "+00:00")).timestamp()

    def github_json(self, path, *, paginate=False):
        command = ["gh", "api", path] + (["--paginate", "--slurp"] if paginate else [])
        result = self.call(command, allowed=(0, 1, 4), echo=False)
        if result.returncode:
            raise Refusal(result.stderr.strip() or f"gh api exited {result.returncode}")
        value = json.loads(result.stdout)
        if paginate:
            if not isinstance(value, list) or not all(isinstance(page, list) for page in value):
                raise Refusal("unexpected paginated GitHub response shape")
            return [item for page in value for item in page]
        return value

    def webhook_diagnosis(self, repository, tag):
        # These are GETs only. Never redeliver a webhook or delete/re-create a release:
        # Zenodo can retain the hidden draft after either operation fails.
        try:
            repo = urlsplit(repository)
            if repo.scheme != "https" or repo.netloc != "github.com" or len(repo.path.strip("/").split("/")) != 2:
                raise Refusal("dataset.repository is not a GitHub repository URL")
            base = f"repos/{repo.path.strip('/')}/hooks"
            hooks = self.github_json(base, paginate=True)
            zenodo = [h for h in hooks if h.get("name") == "zenodo" or
                      urlsplit(h.get("config", {}).get("url", "")).hostname == "zenodo.org"]
            if not zenodo:
                self.say("  GitHub webhook: could not check: no Zenodo hook visible (repository admin rights may be needed)")
                return
            deliveries = []
            for hook in zenodo:
                path = f"{base}/{hook['id']}/deliveries"
                deliveries.extend((d, path) for d in self.github_json(path, paginate=True) if d["event"] == "release")
            # Delivery summaries do not identify the tag; confirm it from the request payload.
            for delivery, path in sorted(deliveries, key=lambda item: (item[0]["delivered_at"], item[0]["id"]), reverse=True):
                detail = self.github_json(f"{path}/{delivery['id']}")
                payload = detail["request"]["payload"]
                if payload["release"]["tag_name"] == tag and payload["action"] in ("published", "released"):
                    self.say(f"  GitHub webhook: release {tag}, delivery {delivery['id']}, HTTP {detail['status_code']} at {detail['delivered_at']}")
                    return
            self.say(f"  GitHub webhook: no delivery for release {tag} found in the available history")
        except (Refusal, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.say(f"  GitHub webhook: could not check: {exc} (repository admin rights may be needed)")

    def source_archive(self, repository, tag):
        # A fresh directory avoids reusing a stale archive on a later recovery attempt.
        folder = Path(tempfile.mkdtemp(prefix="archive-", dir=self.work))
        self.call(["gh", "release", "download", tag, "--repo", repository,
                   "--archive=zip", "--dir", str(folder)])
        files = list(folder.iterdir())
        if len(files) != 1 or files[0].is_symlink() or not files[0].is_file() or files[0].suffix != ".zip":
            raise Refusal("archive download did not produce exactly one source zip")
        archive, = files
        return archive

    def missing_archive(self, dataset, tag, token):
        self.say("  Missing Zenodo archive: diagnosing without creating a version or changing drafts")
        self.webhook_diagnosis(dataset["repository"], tag)
        if not self.act:
            reason = "dry run reads no token"
            if self.token_file is None:
                reason += "; no token file given"
            self.say(f"  Zenodo drafts: could not check: {reason}")
            raise Refusal("Zenodo archive missing; draft diagnosis needs --act and --token-file")
        if token is None:
            self.say("  Zenodo drafts: could not check: no token file given")
            raise Refusal("Zenodo archive missing; no token for draft diagnosis")
        command = UV + ["scripts/zenodo_metadata.py", "--drafts"]
        try:
            result = self.call(command, allowed=(0, 2), token=token, echo=False)
            if result.returncode:
                raise Refusal(result.stderr.strip() or "draft lookup failed")
            drafts = json.loads(result.stdout)
            concept = zm.concept_id(dataset["doi"])
            if not isinstance(drafts, list) or any(zm.draft_identity(d)[1] != concept for d in drafts):
                raise Refusal("unexpected draft lookup shape or concept")
        except (Refusal, zm.Refusal, ValueError, KeyError, TypeError) as exc:
            self.say(f"  Zenodo drafts: could not check: {exc}")
            raise Refusal("Zenodo archive missing; draft lookup could not be completed") from None
        if not drafts:
            self.say(f"  Zenodo drafts: no draft found for concept {concept}")
            raise Refusal("Zenodo archive missing; no existing draft to publish")
        digests = {str(draft["id"]): zm.draft_digest(draft) for draft in drafts}
        for draft in drafts:
            self.say(f"  Zenodo drafts: draft found: {draft['id']}")
            self.say(f"    concept id: {concept}")
            self.say(f"    diagnosis digest (sha256): {digests[str(draft['id'])]}")
            metadata = draft.get("metadata", {})
            if not isinstance(metadata, dict):
                metadata = {}
            for field in ("version", "title", "publication_date", "creators", "rights", "related_identifiers"):
                self.say(f"    {field}: {json.dumps(metadata.get(field), ensure_ascii=False)}")
            files = draft.get("files")
            entries = files.get("entries") if isinstance(files, dict) else None
            if isinstance(entries, dict):
                for name, entry in sorted(entries.items()):
                    self.say(f"    file {name}: {json.dumps(entry, ensure_ascii=False)}")
            else:
                self.say("    files: unexpected shape (need files.entries with size and checksum)")
            self.say(f"    archive contents: {archive_description(draft.get('archive_fingerprint'))}")
        archive, fingerprint = None, None
        try:
            archive = self.source_archive(dataset["repository"], tag)
            fingerprint = zm.archive_fingerprint(archive)
            size = archive.stat().st_size
            checksum = "MD5 not checked (over size limit)"
            if size <= zm.MAX_ARCHIVE_BYTES:
                with archive.open("rb") as stream:
                    checksum = "md5:" + hashlib.file_digest(stream, lambda: hashlib.md5(usedforsecurity=False)).hexdigest()
            self.say(f"  GitHub source archive: {size} bytes, {checksum}; {archive_description(fingerprint)}")
        except (Refusal, OSError) as exc:
            archive = None
            fingerprint = {"reason": str(exc)}
            self.say(f"  Archive comparison: could not check: {exc}")
        checks = {}
        for draft in drafts:
            errors = zm.draft_mismatches(draft, concept, dataset["version"], dataset["repository"], fingerprint)
            checks[str(draft["id"])] = errors
            self.say(f"  Draft {draft['id']} comparison: " + ("; ".join(errors) if errors else "version, release tag URL and archive match"))
            if not self.publish_draft:
                self.say("  To explicitly confirm publishing this draft (all comparisons must pass), rerun:")
                self.command(UV + ["scripts/release_after.py", "--act", "--work", str(self.work),
                                   "--token-file", str(self.token_file), "--publish-draft", str(draft["id"]),
                                   "--expect-digest", digests[str(draft["id"])]])
        if not self.publish_draft:
            raise Refusal("Zenodo archive missing; publishing an existing draft needs explicit --publish-draft <id> --expect-digest <hex>")
        if self.publish_draft not in checks:
            raise Refusal(f"draft {self.publish_draft} is not a draft found for concept {concept}")
        if digests[self.publish_draft] != self.expect_digest:
            raise Refusal("draft changed since the diagnosis you confirmed; review the new diagnosis")
        if checks[self.publish_draft]:
            raise Refusal("draft not published: " + "; ".join(checks[self.publish_draft]))
        # Carry the owner's confirmed digest through both the rerun and the helper's final read.
        # It never creates versions, deletes/discards drafts or files, or redelivers webhooks.
        self.call(UV + ["scripts/zenodo_metadata.py", "--publish-draft", self.publish_draft,
                        "--archive", str(archive), "--expect-digest", self.expect_digest], token=token)

    def zenodo(self, dataset, tag, published):
        version = dataset["version"]
        token = None
        if self.act:
            token = read_token(self.token_file)
            self.secrets.append(token)
        elif self.token_file is None:
            self.say("  Token file: not given (--act needs --token-file)")
        else:
            self.say(f"  Token file {self.token_file}: {'exists' if self.token_file.is_file() else 'missing'} (not read)")
        diff = UV + ["scripts/zenodo_metadata.py"]
        apply = diff + ["--apply"]
        if not self.act and published is None:
            self.command(diff)
            self.command(apply)
            self.command(diff)
            self.outcome("would run (after the GitHub release: wait for Zenodo to archive it, diff, --apply, verify)")
            return
        result = self.call(diff, allowed=(0, 1, 2))
        deadline = self.clock() + 600
        while result.returncode == 2:
            fresh = published is not None and 0 <= self.clock() - published < 600
            if not archive_missing(result, version):
                self.failed(diff, result, "Zenodo refused")
            if not self.act or self.publish_draft or not fresh or self.clock() + 30 > deadline:
                self.missing_archive(dataset, tag, token)
                # Publication can precede visibility in the version listing. Wait only for that
                # exact absence, without diagnosing again or repeating the publish action.
                for waited in range(0, zm.LAG_SECONDS + 1, 30):
                    result = self.call(diff, allowed=(0, 1, 2))
                    if not archive_missing(result, version) or waited == zm.LAG_SECONDS:
                        break
                    self.say("  Published draft is not yet listed; waiting 30 s")
                    self.sleep(30)
                if result.returncode == 2:
                    self.failed(diff, result, "published draft could not be verified; inspect Zenodo before rerunning")
                break
            self.say("  Zenodo has not archived the new release; waiting 30 s")
            self.sleep(30)
            result = self.call(diff, allowed=(0, 1, 2))
        if result.returncode == 0:
            self.outcome("already done (Zenodo metadata matches)")
            return
        if not self.act:
            self.command(apply)
            self.command(diff)
            if self.token_file is None or not self.token_file.is_file():
                raise Refusal(f"cannot apply without a Zenodo token file (--token-file; given: {self.token_file or 'none'})")
            self.outcome("would run (--apply, then verify; token key checked only with --act)")
            return
        applied = self.call(apply, token=token)
        verified = self.call(diff, allowed=(0, 1))
        if verified.returncode == 1 and "published; record " in applied.stdout and " now matches" in applied.stdout:
            self.say("  Zenodo still differs immediately after publishing; waiting 60 s once")
            self.sleep(60)
            verified = self.call(diff, allowed=(0, 1))
        if verified.returncode:
            self.failed(diff, verified, "Zenodo metadata still differs after applying")
        self.outcome("done (Zenodo applied and verified)")

    def development(self, version):
        next_version = parse_version(version).next_patch
        branch = f"dev-{next_version.removesuffix('-dev')}"
        dev = self.work / "dev"
        local = self.call(["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], allowed=(0, 1), echo=False)
        remote = self.call(["git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}"], echo=False)
        if local.returncode == 0 or remote.stdout.strip():
            raise Refusal(f"{branch}: already done or in progress (branch exists locally or on origin)")
        if dev.exists() or dev.is_symlink():
            raise Refusal(f"{dev}: already done or in progress (worktree path exists)")
        raw = self.call(["git", "show", "origin/next:data/aisi.json"], echo=False).stdout.encode()
        development_bytes(raw, version, next_version)
        commands = [
            (["git", "worktree", "add", "-b", branch, str(dev), "origin/next"], None),
            (UV + ["scripts/build.py", "--update-readme"], dev),
            (["git", "add", "-A"], dev),
            (["git", "diff", "--cached", "--stat"], dev),
        ]
        for index, (command, cwd) in enumerate(commands):
            if self.act:
                self.call(command, cwd=cwd)
            else:
                self.command(command, cwd=cwd)
            if index == 0:
                self.say(f"  Python: replace only dataset.version with {next_version} in {dev / 'data/aisi.json'}; verify the JSON difference")
                if self.act:
                    edit_development_version(dev / "data/aisi.json", version, next_version)
        self.outcome("done (development changes staged for review)" if self.act else "would run (prepare development worktree and stage changes)")
        self.say(f"  Next in {dev}: independent review of git diff --cached; commit with a Reviewed-by trailer; push {branch}; run CI by hand; merge into next after CI passes.")
        self.command(["gh", "workflow", "run", "pages.yml", "--ref", branch, "-f", "base=origin/next"], cwd=dev)
        self.say("  Wait for that commit's CI with scripts/ci_run.py before merging (docs/release.md).")

    def summary(self):
        self.say("7. Summary")
        for number, name in enumerate(STEPS[:-1], 1):
            self.say(f"  {number}. {name}: {self.outcomes.get(number, 'not reached')}")
        self.say(f"  Manual follow-up: {NEWS}")

    def run(self):
        try:
            data, version, sha = self.preconditions()
            self.say(f"{'Act' if self.act else 'Dry run'}; work directory: {self.work}" + ("" if self.act else " (created only with --act)"))
            self.begin(1)
            self.call(UV + ["scripts/smoke_site.py", "--version", version])
            self.outcome("already done (live site passed)")
            self.begin(2)
            notes = self.work / f"notes-{version}.md"
            body = release_notes(data, version)
            self.say(f"  Python: write changelog summary, blank line and '- ' changes to {notes}")
            if notes.is_symlink():
                raise Refusal(f"notes path is a symbolic link: {notes}")
            if notes.exists():
                if notes.read_bytes() != body.encode():
                    raise Refusal(f"existing notes differ from HEAD: {notes}")
                self.outcome("already done (notes match HEAD changelog)")
            elif self.act:
                self.work.mkdir(parents=True, exist_ok=True)
                with notes.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(body)
                self.outcome("done (release notes written)")
            else:
                self.outcome("would run (write release notes)")
            self.begin(3)
            tag = self.call(UV + ["scripts/release_tag.py"], echo=False).stdout.strip()
            if not tag or len(tag.splitlines()) != 1:
                raise Refusal("release_tag.py did not print one tag")
            published = self.github_release(tag, sha, notes)
            self.begin(4)
            self.zenodo(data["dataset"], tag, published)
            self.begin(5)
            fetch = ["git", "fetch", "origin", "--tags"]
            if self.act:
                self.call(fetch)
                self.outcome("already done (tags fetched)")
            else:
                self.command(fetch)
                self.outcome("would run (fetch tags)")
            self.begin(6)
            self.development(version)
        except (Refusal, zm.Refusal, OSError, ValueError, KeyError, TypeError) as exc:
            if self.step:
                self.outcomes[self.step] = f"{'stopped' if self.act else 'would refuse'} ({exc})"
                self.say(f"STOPPED at step {self.step} ({STEPS[self.step - 1]}): {exc}", error=True)
                self.summary()
            else:
                self.say(f"{'REFUSED' if self.act else 'would refuse'} at precondition {self.precondition}: {exc}", error=True)
            return 1
        self.summary()
        return 0


def main(argv=None, *, root=ROOT, runner=subprocess.run, sleep=time.sleep, clock=time.time):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--act", action="store_true", help="perform the plan, leaving development changes staged")
    parser.add_argument("--work", type=Path, help="notes and development worktree directory (required with --act; dry-run default: a new temporary path)")
    # The owner names the token file on each run, so the repository carries no host's private path.
    parser.add_argument("--token-file", type=Path, help="file holding ZENODO_TOKEN=... (required with --act; never read in a dry run)")
    parser.add_argument("--publish-draft", metavar="ID", help="explicitly confirm publishing a matching existing Zenodo draft (requires --act and --token-file)")
    parser.add_argument("--expect-digest", metavar="HEX", help="SHA-256 from the diagnosis you confirmed (required with --publish-draft)")
    args = parser.parse_args(argv)
    if (args.publish_draft is None) != (args.expect_digest is None):
        parser.error("--publish-draft and --expect-digest must be given together")
    if args.expect_digest is not None and not re.fullmatch(r"[0-9a-f]{64}", args.expect_digest):
        parser.error("--expect-digest needs a lowercase SHA-256 hex digest")
    if args.publish_draft and (not args.act or args.token_file is None):
        parser.error("--publish-draft requires --act and --token-file")
    if args.publish_draft is not None and not args.publish_draft.isdecimal():
        parser.error("--publish-draft needs a numeric record id")
    if args.act and args.work is None:
        parser.error("--act requires --work")
    if args.act and args.token_file is None:
        parser.error("--act requires --token-file")
    work = args.work or Path(tempfile.gettempdir()) / f"aisi-release-{uuid.uuid4().hex}"
    return ReleaseAfter(root=Path(root), act=args.act, work=work.absolute(), runner=runner,
                        token_file=args.token_file, sleep=sleep, clock=clock,
                        publish_draft=args.publish_draft, expect_digest=args.expect_digest).run()


if __name__ == "__main__":
    sys.exit(main())
