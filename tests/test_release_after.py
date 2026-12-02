"""The release coordinator stops on failures and keeps dry runs and credentials isolated."""

import copy
import io
import json
import subprocess
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

import pytest

from scripts import release_after as ra
from test_zenodo_metadata import ARCHIVE, ARCHIVE_MD5, COMMIT, DRAFT_ARCHIVE, MEMBERS, DraftZenodo, make_archive, md5

SHA = "a" * 40
OTHER = "b" * 40
TOKEN = "sentinel-token-never-print"
NOW = 1795510800
DATA = {
    "dataset": {"version": "1.1.2", "as_of": "2026-11-23", "citation": "Unchanged.",
                "doi": "10.5281/zenodo.12345", "repository": "https://github.com/example/tracker"},
    "changelog": [{"version": "1.1.2", "summary": "Release summary.", "changes": ["One change.", "Another change."]}],
}
UV = ["uv", "run", "--locked"]
DIFF = UV + ["scripts/zenodo_metadata.py"]
MISSING = "refused: 0 Zenodo versions of concept 12345 carry version '1.1.2'; expected one\n"


class Runner:
    def __init__(self):
        self.data = copy.deepcopy(DATA)
        self.main = SHA
        self.ancestor = True
        self.release = True
        self.published = NOW - 60
        self.target = SHA
        self.local_branch = False
        self.remote_branch = False
        self.zenodo = [(0, "metadata matches; nothing to do", "")]
        self.apply = (0, "published; record 12345 now matches", "")
        self.fail = None
        self.calls = []
        self.time = NOW
        self.sleeps = []
        self.created_notes = None
        self.drafts = DraftZenodo(self.data["dataset"])
        self.drafts.hits = []
        self.hooks = None
        self.deliveries = []
        self.delivery_details = {}
        self.archive_failure = False

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.time += seconds

    def __call__(self, argv, *, cwd, env, capture_output, text, check):
        assert isinstance(argv, list) and capture_output and text and not check
        self.calls.append((argv.copy(), cwd, env.copy()))
        code, out, err = 0, "", ""
        if argv == self.fail:
            return subprocess.CompletedProcess(argv, 7, "", "synthetic failure")
        if argv in (["git", "show", "HEAD:data/aisi.json"], ["git", "show", "origin/next:data/aisi.json"]):
            out = json.dumps(self.data, indent=2) + "\n"
        elif argv == ["git", "rev-parse", "HEAD"]:
            out = SHA
        elif argv == ["git", "rev-parse", "origin/main"]:
            out = self.main
        elif argv[:3] == ["git", "merge-base", "--is-ancestor"]:
            code = 0 if self.ancestor else 1
        elif argv in (["git", "fetch", "origin", "main", "next", "--tags"], ["git", "fetch", "origin", "--tags"]):
            pass
        elif argv[:4] == UV + ["scripts/ci_run.py"]:
            out = "CI passed"
        elif argv[:4] == UV + ["scripts/smoke_site.py"]:
            out = "PASS live site"
        elif argv == UV + ["scripts/release_tag.py"]:
            out = "v1.1.2\n"
        elif argv[:3] == ["gh", "release", "view"]:
            if self.release:
                out = json.dumps({"tagName": "v1.1.2", "isDraft": False,
                                  "publishedAt": datetime.fromtimestamp(self.published, timezone.utc).isoformat()})
            else:
                code, err = 1, "release not found\n"
        elif argv[:3] == ["gh", "release", "create"]:
            self.created_notes = (cwd / argv[argv.index("--notes-file") + 1]).read_text()
            self.release = True
            self.published = self.time
        elif argv[:3] == ["git", "ls-remote", "--tags"]:
            # The peeled commit must win over the annotated tag's object id.
            out = f"{OTHER}\trefs/tags/v1.1.2\n{self.target}\trefs/tags/v1.1.2^{{}}\n"
        elif argv == DIFF:
            code, out, err = self.zenodo.pop(0) if len(self.zenodo) > 1 else self.zenodo[0]
        elif argv == DIFF + ["--apply"]:
            code, out, err = self.apply
        elif argv[:5] in (DIFF + ["--drafts"], DIFF + ["--publish-draft"]):
            data = cwd / "helper-data.json"
            data.write_text(json.dumps(self.data))
            stdout, stderr = io.StringIO(), io.StringIO()
            with pytest.MonkeyPatch.context() as patch, redirect_stdout(stdout), redirect_stderr(stderr):
                patch.setenv("ZENODO_TOKEN", env["ZENODO_TOKEN"])
                code = ra.zm.main(argv[4:], request=self.drafts, data_path=data)
            out, err = stdout.getvalue(), stderr.getvalue()
        elif argv[:2] == ["gh", "api"]:
            if self.hooks is None:
                code, err = 1, "HTTP 403: repository admin rights required"
            elif argv[2] == "repos/example/tracker/hooks":
                out = json.dumps(self.hooks)
            elif argv[2] == "repos/example/tracker/hooks/42/deliveries":
                out = json.dumps(self.deliveries)
            else:
                out = json.dumps(self.delivery_details[argv[2].rsplit("/", 1)[-1]])
        elif argv[:3] == ["gh", "release", "download"]:
            if self.archive_failure:
                code, err = 1, f"archive unavailable {TOKEN}"
            else:
                (Path(argv[argv.index("--dir") + 1]) / "archive.zip").write_bytes(ARCHIVE)
        elif argv[:2] == ["git", "show-ref"]:
            code = 0 if self.local_branch else 1
        elif argv[:3] == ["git", "ls-remote", "--heads"]:
            out = f"{SHA}\trefs/heads/dev-1.1.3\n" if self.remote_branch else ""
        elif argv[:3] == ["git", "worktree", "add"]:
            self.local_branch = True
            path = cwd / argv[-2] / "data/aisi.json"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(self.data, indent=2) + "\n")
        elif argv == UV + ["scripts/build.py", "--update-readme"]:
            assert json.loads((cwd / "data/aisi.json").read_text())["dataset"]["version"] == "1.1.3-dev"
        elif argv == ["git", "add", "-A"]:
            assert cwd.name == "dev"
        elif argv == ["git", "diff", "--cached", "--stat"]:
            out = "data/aisi.json | 2 +-"
        else:
            raise AssertionError(f"unexpected command: {argv}")
        return subprocess.CompletedProcess(argv, code, out, err)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    monkeypatch.setattr(ra.zm.urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected real HTTP call"))
    monkeypatch.setattr(ra.zm.urllib.request.OpenerDirector, "open", lambda *a, **k: pytest.fail("unexpected real HTTP call"))


@pytest.fixture
def scenario(tmp_path):
    token_file = tmp_path / "zenodo-token.fixture"
    token_file.write_text(f'# token fixture\nIGNORED=value\nexport ZENODO_TOKEN="{TOKEN}" # comment\n')
    runner = Runner()
    work = tmp_path / "work"

    def run(*args, **kwargs):
        # Retain output for callers while asserting that every scenario keeps the token private.
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            result = ra.main(["--work", str(work), "--token-file", str(token_file), *args], root=tmp_path, runner=runner,
                             sleep=runner.sleep, clock=lambda: runner.time, **kwargs)
        assert TOKEN not in stdout.getvalue() + stderr.getvalue()
        assert all(TOKEN not in " ".join(argv) for argv, _, _ in runner.calls)
        print(stdout.getvalue(), end="")
        print(stderr.getvalue(), end="", file=ra.sys.stderr)
        return result

    return runner, work, token_file, run


def commands(runner):
    return [argv for argv, _, _ in runner.calls]


def test_dry_run_only_probes_and_never_reads_token(scenario, monkeypatch, capsys):
    runner, work, token_file, run = scenario
    runner.zenodo = [(1, "creators differ", "")]
    monkeypatch.setattr(ra, "read_token", lambda path: pytest.fail("dry run read the token"))
    assert run() == 0
    assert not work.exists()
    calls = commands(runner)
    assert DIFF in calls
    assert UV + ["scripts/smoke_site.py", "--version", "1.1.2"] in calls
    assert not any(c[:3] in (["gh", "release", "create"], ["git", "worktree", "add"]) for c in calls)
    assert DIFF + ["--apply"] not in calls
    assert ["git", "add", "-A"] not in calls
    assert ["git", "fetch", "origin", "--tags"] not in calls
    assert UV + ["scripts/build.py", "--update-readme"] not in calls
    ci, = [c for c in calls if "scripts/ci_run.py" in c]
    assert ci[-4:] == ["--timeout", "5", "--interval", "1"]
    output = capsys.readouterr().out
    assert "1. Live site" in output and "7. Summary" in output
    assert "would run (--apply" in output
    assert f"Token file {token_file}: exists (not read)" in output
    assert "Within three days" in output
    assert "$ git fetch origin --tags" in output
    assert "5. Tags: would run (fetch tags)" in output


@pytest.mark.parametrize("token_exists", [True, False])
def test_fresh_release_dry_run_defers_zenodo(scenario, token_exists, monkeypatch, capsys):
    runner, work, token_file, run = scenario
    runner.release = False
    runner.zenodo = [(2, "", MISSING)]
    if not token_exists:
        token_file.rename(token_file.with_suffix(".unused"))
    monkeypatch.setattr(ra, "read_token", lambda path: pytest.fail("dry run read the token"))
    assert run() == 0
    assert not any("scripts/zenodo_metadata.py" in c for c in commands(runner))
    assert ["git", "fetch", "origin", "--tags"] not in commands(runner)
    assert not runner.sleeps
    assert not work.exists()
    output = capsys.readouterr().out
    assert "would run (after the GitHub release: wait for Zenodo to archive it, diff, --apply, verify)" in output
    assert f"Token file {token_file}: {'exists' if token_exists else 'missing'} (not read)" in output
    zenodo_commands = [line for line in output.splitlines() if line.startswith("  $ ") and "scripts/zenodo_metadata.py" in line]
    assert zenodo_commands == ["  $ " + ra.shlex.join(c) for c in (DIFF, DIFF + ["--apply"], DIFF)]


def test_act_requires_explicit_work_before_any_probe(scenario, capsys):
    runner, work, token_file, _ = scenario
    with pytest.raises(SystemExit) as exc:
        ra.main(["--act", "--token-file", str(token_file)], root=work.parent, runner=runner)
    assert exc.value.code == 2
    assert "--act requires --work" in capsys.readouterr().err
    assert not runner.calls
    assert not work.exists()


def test_default_work_is_printed_but_not_created(scenario, monkeypatch, capsys):
    runner, work, token_file, _ = scenario
    monkeypatch.setattr(ra.tempfile, "gettempdir", lambda: str(work.parent))
    monkeypatch.setattr(ra.uuid, "uuid4", lambda: type("Id", (), {"hex": "fixed"})())
    assert ra.main(["--token-file", str(token_file)], root=work.parent, runner=runner) == 0
    planned = work.parent / "aisi-release-fixed"
    assert str(planned) in capsys.readouterr().out
    assert not planned.exists()


@pytest.mark.parametrize("failure", ["development", "main", "ancestry", "ci", "fetch"])
def test_precondition_failure_stops_before_live_site(scenario, failure, capsys):
    runner, work, _, run = scenario
    if failure == "development":
        runner.data["dataset"]["version"] = "1.1.3-dev"
    elif failure == "main":
        runner.main = OTHER
    elif failure == "ancestry":
        runner.ancestor = False
    elif failure == "fetch":
        runner.fail = ["git", "fetch", "origin", "main", "next", "--tags"]
    else:
        runner.fail = UV + ["scripts/ci_run.py", "wait", SHA, "--branch", "main"]
    assert run("--act") == 1
    assert not work.exists()
    assert not any("scripts/smoke_site.py" in c for c in commands(runner))
    assert "precondition" in capsys.readouterr().err
    if failure == "development":
        assert commands(runner) == [["git", "show", "HEAD:data/aisi.json"]]


@pytest.mark.parametrize("step,command", [
    (1, UV + ["scripts/smoke_site.py", "--version", "1.1.2"]),
    (3, UV + ["scripts/release_tag.py"]),
    (4, DIFF),
    (4, DIFF + ["--apply"]),
    (5, ["git", "fetch", "origin", "--tags"]),
    (6, UV + ["scripts/build.py", "--update-readme"]),
    (6, ["git", "add", "-A"]),
    (6, ["git", "diff", "--cached", "--stat"]),
])
def test_act_stops_at_first_failed_subprocess(scenario, step, command, capsys):
    runner, _, _, run = scenario
    runner.fail = command
    if "--apply" in command:
        runner.zenodo = [(1, "differs", "")]
    assert run("--act") == 1
    assert commands(runner)[-1] == command
    error = capsys.readouterr().err
    assert f"STOPPED at step {step} ({ra.STEPS[step - 1]})" in error
    assert f"{ra.shlex.join(command)} exited 7" in error


def test_failed_release_creation_stops_before_zenodo(scenario, capsys):
    runner, work, _, run = scenario
    runner.release = False
    runner.fail = ["gh", "release", "create", "v1.1.2", "--target", SHA, "--title", "v1.1.2",
                   "--notes-file", str(work / "notes-1.1.2.md")]
    assert run("--act") == 1
    assert commands(runner)[-1] == runner.fail
    assert "STOPPED at step 3" in capsys.readouterr().err


@pytest.mark.parametrize("target,code", [(SHA, 0), (OTHER, 1)])
def test_existing_github_release_target(scenario, target, code, capsys):
    runner, _, _, run = scenario
    runner.target = target
    assert run() == code
    assert not any(c[:3] == ["gh", "release", "create"] for c in commands(runner))
    output = capsys.readouterr()
    if code:
        assert "not HEAD" in output.err
        assert DIFF not in commands(runner)
    else:
        assert "already done (GitHub release tag points at HEAD)" in output.out


def test_github_probe_failure_is_not_absence(scenario, capsys):
    runner, _, _, run = scenario
    base_runner = runner.__call__

    def unavailable(argv, **kwargs):
        if argv[:3] == ["gh", "release", "view"]:
            runner.calls.append((argv, kwargs["cwd"], kwargs["env"]))
            return subprocess.CompletedProcess(argv, 1, "", "network unavailable")
        return base_runner(argv, **kwargs)

    assert ra.main(["--token-file", str(scenario[2])], root=scenario[1].parent, runner=unavailable) == 1
    assert not any(c[:3] == ["gh", "release", "create"] for c in commands(runner))
    assert "could not establish" in capsys.readouterr().err


def test_poll_apply_verify_and_token_isolation(scenario, monkeypatch, capsys):
    runner, work, token_file, run = scenario
    runner.release = False
    runner.zenodo = [(2, "", MISSING), (1, f"differs {TOKEN}", f"diagnostic {TOKEN}"),
                     (1, f"old record {TOKEN}", ""), (0, "matches", "")]
    runner.apply = (0, f"published; record 12345 now matches {TOKEN}", f"echo {TOKEN}")
    monkeypatch.setenv("ZENODO_TOKEN", "inherited-sentinel")
    assert run("--act") == 0
    assert runner.sleeps == [30, 60]
    assert runner.created_notes == "Release summary.\n\n- One change.\n- Another change.\n"
    assert (work / "notes-1.1.2.md").read_text() == runner.created_notes
    apply_calls = []
    for argv, _, env in runner.calls:
        assert TOKEN not in " ".join(argv)
        assert "inherited-sentinel" not in " ".join(argv)
        if argv == DIFF + ["--apply"]:
            apply_calls.append(argv)
            assert env["ZENODO_TOKEN"] == TOKEN
        else:
            assert "ZENODO_TOKEN" not in env
    assert len(apply_calls) == 1
    captured = capsys.readouterr()
    assert TOKEN not in captured.out + captured.err
    assert "inherited-sentinel" not in captured.out + captured.err
    assert "[redacted]" in captured.out
    calls = commands(runner)
    assert ["git", "fetch", "origin", "--tags"] in calls
    create_index = next(i for i, c in enumerate(calls) if c[:3] == ["gh", "release", "create"])
    assert calls[create_index + 1][:3] == ["gh", "release", "view"]
    assert "Reviewed-by" in captured.out and "base=origin/next" in captured.out


def test_zenodo_polls_after_uv_setup_lines(scenario):
    runner, _, _, run = scenario
    setup = "Using CPython 3.12.8\nCreating virtual environment at: .venv\nInstalled 10 packages in 1s\n"
    runner.zenodo = [(2, "", setup + MISSING + "\n \t\n"), (0, "matches", "")]
    assert run("--act") == 0
    assert runner.sleeps == [30]
    assert commands(runner).count(DIFF) == 2


@pytest.mark.parametrize("contents", [None, "IGNORED=foo\n", "ZENODO_TOKEN=\n", 'ZENODO_TOKEN="unterminated\n'])
def test_missing_or_invalid_token_stops_before_zenodo(scenario, contents, capsys):
    runner, work, token_file, run = scenario
    if contents is None:
        token_file.rename(token_file.with_suffix(".unused"))
    else:
        token_file.write_text(contents)
    assert run("--act") == 1
    assert DIFF not in commands(runner)
    assert ["git", "fetch", "origin", "--tags"] not in commands(runner)
    assert str(token_file) in capsys.readouterr().err
    assert not (work / "dev").exists()


@pytest.mark.parametrize("assignment", ["ZENODO_TOKEN=plain # comment", "export ZENODO_TOKEN='plain'", 'ZENODO_TOKEN="plain"'])
def test_token_file_syntax(tmp_path, assignment):
    path = tmp_path / "token.fixture"
    path.write_text(f"# comment\nOTHER=ignored\n{assignment}\n")
    assert ra.read_token(path) == "plain"


@pytest.mark.parametrize("error,age", [("refused: unexpected edit draft", 10),
                                     (MISSING.replace("0 Zenodo", "2 Zenodo"), 10),
                                     (MISSING + "another failure\n", 10), ("prefix " + MISSING, 10), ("", 10)])
def test_zenodo_refusals_are_not_polled(scenario, error, age, capsys):
    runner, _, _, run = scenario
    runner.published = NOW - age
    runner.zenodo = [(2, "", error)]
    assert run("--act") == 1
    assert not runner.sleeps
    assert commands(runner)[-1] == DIFF
    assert "STOPPED at step 4" in capsys.readouterr().err


def test_zenodo_polling_is_bounded(scenario):
    runner, _, _, run = scenario
    runner.published = NOW
    runner.zenodo = [(2, "", MISSING)]
    assert run("--act") == 1
    assert runner.sleeps == [30] * 20
    assert commands(runner)[-1] == DIFF + ["--drafts"]


def test_zenodo_verification_still_differs_after_one_lag_wait(scenario, capsys):
    runner, _, _, run = scenario
    runner.zenodo = [(1, "differs", "")]
    assert run("--act") == 1
    assert runner.sleeps == [60]
    assert commands(runner).count(DIFF + ["--apply"]) == 1
    assert commands(runner).count(DIFF) == 3
    assert commands(runner)[-1] == DIFF
    assert "still differs" in capsys.readouterr().err


def test_apply_failure_does_not_retry(scenario):
    runner, _, _, run = scenario
    runner.zenodo = [(1, "differs", "")]
    runner.apply = (1, "after publishing, the record still differs", TOKEN)
    assert run("--act") == 1
    assert not runner.sleeps
    assert commands(runner)[-1] == DIFF + ["--apply"]


@pytest.mark.parametrize("field,value", [("summary", " "), ("changes", [])])
def test_invalid_release_notes_stop_before_release(scenario, field, value, capsys):
    runner, work, _, run = scenario
    runner.data["changelog"][0][field] = value
    assert run("--act") == 1
    assert not work.exists()
    assert UV + ["scripts/release_tag.py"] not in commands(runner)
    assert "STOPPED at step 2" in capsys.readouterr().err


@pytest.mark.parametrize("where", ["local_branch", "remote_branch"])
def test_existing_development_branch_is_refused(scenario, where, capsys):
    runner, work, _, run = scenario
    setattr(runner, where, True)
    assert run() == 1
    assert not work.exists()
    assert not any(c[:3] == ["git", "worktree", "add"] for c in commands(runner))
    output = capsys.readouterr()
    assert "dev-1.1.3: already done or in progress" in output.err
    assert "would refuse" in output.out


def test_rerun_reuses_notes_and_refuses_occupied_dev_branch(scenario, capsys):
    runner, work, _, run = scenario
    assert run("--act") == 0
    notes = (work / "notes-1.1.2.md").read_bytes()
    runner.calls.clear()
    assert run("--act") == 1
    assert (work / "notes-1.1.2.md").read_bytes() == notes
    assert not any(c[:3] == ["git", "worktree", "add"] for c in commands(runner))
    assert "already done (notes match HEAD changelog)" in capsys.readouterr().out


def test_conflicting_notes_are_not_overwritten(scenario):
    runner, work, _, run = scenario
    work.mkdir()
    notes = work / "notes-1.1.2.md"
    notes.write_text("Other notes\n")
    assert run("--act") == 1
    assert notes.read_text() == "Other notes\n"
    assert UV + ["scripts/release_tag.py"] not in commands(runner)


def test_development_edit_preserves_every_other_byte(tmp_path):
    path = tmp_path / "aisi.json"
    raw = json.dumps(DATA, ensure_ascii=False, indent=2).replace("\n", "\r\n").encode() + b"\r\n"
    path.write_bytes(raw)
    ra.edit_development_version(path, "1.1.2", "1.1.3-dev")
    changed = path.read_bytes()
    assert changed == raw.replace(b'"version": "1.1.2"', b'"version": "1.1.3-dev"', 1)
    before, after = json.loads(raw), json.loads(changed)
    assert after["dataset"].pop("version") == "1.1.3-dev"
    assert before["dataset"].pop("version") == "1.1.2"
    assert before == after


def test_development_edit_refuses_wrong_base_without_writing(tmp_path):
    path = tmp_path / "aisi.json"
    raw = json.dumps(DATA, indent=2).encode()
    path.write_bytes(raw)
    with pytest.raises(ra.Refusal, match="expected 1.1.1"):
        ra.edit_development_version(path, "1.1.1", "1.1.2-dev")
    assert path.read_bytes() == raw


def test_act_requires_token_file_before_any_probe(scenario, capsys):
    runner, work, _, _ = scenario
    with pytest.raises(SystemExit) as exc:
        ra.main(["--act", "--work", str(work)], root=work.parent, runner=runner)
    assert exc.value.code == 2
    assert "--act requires --token-file" in capsys.readouterr().err
    assert not runner.calls


def test_dry_run_without_token_file_says_so_and_would_not_apply(scenario, capsys):
    runner, work, _, _ = scenario
    runner.zenodo = [(1, "creators differ", "")]
    assert ra.main(["--work", str(work)], root=work.parent, runner=runner, sleep=runner.sleep,
                   clock=lambda: runner.time) == 1
    output = capsys.readouterr()
    assert "Token file: not given (--act needs --token-file)" in output.out
    assert "cannot apply without a Zenodo token file" in output.err
    assert DIFF + ["--apply"] not in commands(runner)


def test_no_default_token_path_in_the_script():
    assert ".config" not in Path(ra.__file__).read_text(encoding="utf-8")


def missing_release(runner, *, found=True):
    runner.published = NOW - 601
    runner.zenodo = [(2, "", MISSING)]
    runner.drafts.hits = [runner.drafts.draft] if found else []


def test_missing_archive_reports_matching_draft_and_confirmation(scenario, capsys):
    runner, work, token_file, run = scenario
    missing_release(runner)
    runner.drafts.draft["metadata"]["title"] = f"Synthetic {TOKEN}"
    assert run("--act") == 1
    output = capsys.readouterr().out
    assert "draft found: 67890" in output
    assert "concept id: 12345" in output and "1.1.2" in output
    for field in ("title", "publication_date", "creators", "rights", "related_identifiers", "tracker.zip", "size", "checksum"):
        assert field in output
    assert ARCHIVE_MD5 in output
    assert md5(DRAFT_ARCHIVE) in output
    assert ARCHIVE_MD5 != md5(DRAFT_ARCHIVE)
    assert f"GitHub source archive: {len(ARCHIVE)} bytes, {ARCHIVE_MD5}" in output
    assert output.count(f"comment (commit SHA): {COMMIT}") == 2
    digests = [line.rsplit("content digest (sha256): ", 1)[1] for line in output.splitlines() if "content digest (sha256): " in line]
    assert len(digests) == 2 and digests[0] == digests[1]
    assert "version, release tag URL and archive match" in output
    digest = next(line.rsplit(": ", 1)[1] for line in output.splitlines() if "diagnosis digest (sha256):" in line)
    rerun = UV + ["scripts/release_after.py", "--act", "--work", str(work), "--token-file", str(token_file),
                  "--publish-draft", "67890", "--expect-digest", digest]
    assert ra.shlex.join(rerun) in output
    assert not runner.sleeps
    assert all(method == "GET" for method, _ in runner.drafts.calls)
    assert runner.drafts.downloads == [("GET", "/records/67890/draft/files/tracker.zip/content")]
    assert not (work / "dev").exists()


@pytest.mark.parametrize("field", ["version", "content", "related_identifiers"])
def test_publish_refuses_mismatched_draft(scenario, field, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    if field == "version":
        runner.drafts.draft["metadata"][field] = "9.9.9"
    elif field == "content":
        runner.drafts.content = make_archive(members=MEMBERS | {"src/example.txt": b"modified\n" * 500})
    else:
        runner.drafts.draft["metadata"][field] = [{"identifier": "https://github.com/example/tracker/tree/v9.9.9"}]
    assert run("--act", "--publish-draft", "67890", "--expect-digest", ra.zm.draft_digest(runner.drafts.draft)) == 1
    output = capsys.readouterr()
    assert "draft not published" in output.err
    if field == "content":
        assert "archive content digest does not match GitHub" in output.err
    assert all(method == "GET" for method, _ in runner.drafts.calls)
    assert not any("--publish-draft" in c for c in commands(runner))


def test_missing_archive_no_draft_is_distinct(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner, found=False)
    assert run("--act") == 1
    output = capsys.readouterr().out
    assert "no draft found for concept 12345" in output
    assert "--publish-draft" not in output
    assert not any(c[:3] == ["gh", "release", "download"] for c in commands(runner))


@pytest.mark.parametrize("fault", ["http", "shape"])
def test_missing_archive_lookup_could_not_check(scenario, fault, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    if fault == "http":
        runner.drafts.error = f"HTTP 500: {TOKEN}"
    else:
        runner.drafts.draft.pop("parent")
    assert run("--act") == 1
    output = capsys.readouterr().out
    assert "Zenodo drafts: could not check" in output
    assert ("HTTP 500" if fault == "http" else "unexpected draft shape") in output
    assert "no draft found" not in output


@pytest.mark.parametrize("give_token_path", [True, False])
def test_missing_archive_dry_run_never_reads_token(scenario, give_token_path, monkeypatch, capsys):
    runner, work, token_file, _ = scenario
    missing_release(runner)
    monkeypatch.setattr(ra, "read_token", lambda path: pytest.fail("dry run read token"))
    args = ["--work", str(work)] + (["--token-file", str(token_file)] if give_token_path else [])
    assert ra.main(args, root=work.parent, runner=runner, clock=lambda: runner.time, sleep=runner.sleep) == 1
    output = capsys.readouterr().out
    assert "could not check: dry run reads no token" in output
    if not give_token_path:
        assert "no token file given" in output
    assert not runner.drafts.calls and not runner.sleeps and not work.exists()


def test_publish_wrong_id_refused(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    assert run("--act", "--publish-draft", "11111", "--expect-digest", ra.zm.draft_digest(runner.drafts.draft)) == 1
    assert "11111 is not a draft found for concept 12345" in capsys.readouterr().err
    assert all(method == "GET" for method, _ in runner.drafts.calls)


def test_publish_rereads_then_resumes_metadata(scenario, monkeypatch, capsys):
    runner, work, _, run = scenario
    missing_release(runner)
    runner.zenodo = [(2, "", MISSING), (1, "metadata differs", ""), (0, "matches", "")]
    monkeypatch.setenv("ZENODO_TOKEN", "inherited-sentinel")
    digest = ra.zm.draft_digest(runner.drafts.draft)
    assert run("--act", "--publish-draft", "67890", "--expect-digest", digest) == 0
    assert runner.drafts.calls == [("GET", "/user/records?q=is_published:false"),
                                  ("GET", "/records/67890/draft"),
                                  ("GET", "/records/67890/draft/files/tracker.zip/content"),
                                  ("GET", "/user/records?q=is_published:false"),
                                  ("GET", "/records/67890/draft"),
                                  ("GET", "/records/67890/draft"),
                                  ("GET", "/records/67890/draft/files/tracker.zip/content"),
                                  ("POST", "/records/67890/draft/actions/publish")]
    calls = commands(runner)
    published = next(i for i, c in enumerate(calls) if "--publish-draft" in c)
    assert calls[published][-2:] == ["--expect-digest", digest]
    assert f"diagnosis digest (sha256): {digest}" in capsys.readouterr().out
    assert calls[published + 1:published + 4] == [DIFF, DIFF + ["--apply"], DIFF]
    assert (work / "dev").exists()
    for argv, _, env in runner.calls:
        if argv[:4] == DIFF and any(flag in argv for flag in ("--drafts", "--publish-draft", "--apply")):
            assert env["ZENODO_TOKEN"] == TOKEN
        else:
            assert "ZENODO_TOKEN" not in env


def test_publish_refuses_change_on_last_read(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    runner.drafts.change_on_read = lambda draft, count: draft["files"]["entries"]["tracker.zip"].update(checksum="md5:" + "0" * 32) if count == 3 else None
    assert run("--act", "--publish-draft", "67890", "--expect-digest", ra.zm.draft_digest(runner.drafts.draft)) == 1
    assert "draft changed since diagnosis" in capsys.readouterr().err
    assert all(method == "GET" for method, _ in runner.drafts.calls)
    assert DIFF + ["--apply"] not in commands(runner)


def test_publish_refuses_changed_file_on_final_download(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    runner.drafts.change_on_download = lambda content, count: (
        make_archive(members=MEMBERS | {"src/example.txt": b"modified\n" * 500}) if count == 2 else content
    )
    assert run("--act", "--publish-draft", "67890", "--expect-digest", ra.zm.draft_digest(runner.drafts.draft)) == 1
    output = capsys.readouterr()
    assert "version, release tag URL and archive match" in output.out
    assert "archive content digest does not match GitHub" in output.err
    assert len(runner.drafts.downloads) == 2
    assert all(method == "GET" for method, _ in runner.drafts.calls)
    assert DIFF + ["--apply"] not in commands(runner)


@pytest.mark.parametrize("fault", ["redirect", "not_zip"])
def test_draft_file_failure_is_printed_and_blocks_publish(scenario, fault, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    if fault == "redirect":
        runner.drafts.file_error = f"authenticated request refused HTTP 302 redirect {TOKEN}"
    else:
        runner.drafts.content = b"not a ZIP"
    assert run("--act", "--publish-draft", "67890", "--expect-digest", ra.zm.draft_digest(runner.drafts.draft)) == 1
    output = capsys.readouterr()
    assert "draft found: 67890" in output.out
    assert "archive contents: could not check" in output.out
    assert "could not compare archive contents: draft:" in output.err
    assert ("HTTP 302 redirect" if fault == "redirect" else "central directory") in output.err
    assert all(method == "GET" for method, _ in runner.drafts.calls)
    assert not any("--publish-draft" in c for c in commands(runner))


def test_publish_refuses_change_from_helper_first_read_onwards(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    digest = ra.zm.draft_digest(runner.drafts.draft)
    runner.drafts.change_on_read = lambda draft, count: draft["metadata"].update(title="Unreviewed title") if count >= 2 else None
    assert run("--act", "--publish-draft", "67890", "--expect-digest", digest) == 1
    output = capsys.readouterr()
    assert f"diagnosis digest (sha256): {digest}" in output.out
    assert "draft changed since diagnosis" in output.err
    publish, = [c for c in commands(runner) if "--publish-draft" in c]
    assert publish[-2:] == ["--expect-digest", digest]
    assert runner.drafts.reads == 3
    assert all(method == "GET" for method, _ in runner.drafts.calls)
    assert DIFF + ["--apply"] not in commands(runner)


@pytest.mark.parametrize("changed", [False, True])
def test_publish_confirmation_binds_to_original_diagnosis(scenario, changed, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    old_digest = ra.zm.draft_digest(runner.drafts.draft)
    assert run("--act") == 1
    assert f"diagnosis digest (sha256): {old_digest}" in capsys.readouterr().out
    if changed:
        runner.drafts.draft["metadata"]["title"] = "Updated before the confirmation run"
    new_digest = ra.zm.draft_digest(runner.drafts.draft)
    runner.zenodo = [(2, "", MISSING), (1, "metadata differs", ""), (0, "matches", "")]
    assert run("--act", "--publish-draft", "67890", "--expect-digest", old_digest) == (1 if changed else 0)
    output = capsys.readouterr()
    assert (new_digest != old_digest) == changed
    assert f"diagnosis digest (sha256): {new_digest}" in output.out
    if changed:
        assert "draft changed since the diagnosis you confirmed; review the new diagnosis" in output.err
        assert not any("--publish-draft" in c for c in commands(runner))
        assert all(method == "GET" for method, _ in runner.drafts.calls)
        assert DIFF + ["--apply"] not in commands(runner)
    else:
        publish, = [c for c in commands(runner) if "--publish-draft" in c]
        assert publish[-2:] == ["--expect-digest", old_digest]
        assert [c for c in runner.drafts.calls if c[0] == "POST"] == [("POST", "/records/67890/draft/actions/publish")]


@pytest.mark.parametrize("becomes_visible", [True, False])
def test_publish_visibility_wait_is_bounded_and_never_republishes(scenario, becomes_visible):
    runner, _, _, run = scenario
    missing_release(runner)
    if becomes_visible:
        runner.zenodo = [(2, "", MISSING), (2, "", MISSING), (1, "differs", ""), (0, "matches", "")]
    assert run("--act", "--publish-draft", "67890", "--expect-digest", ra.zm.draft_digest(runner.drafts.draft)) == (0 if becomes_visible else 1)
    assert runner.sleeps == ([30] if becomes_visible else [30] * 4)
    assert [c for c in runner.drafts.calls if c[0] == "POST"] == [("POST", "/records/67890/draft/actions/publish")]
    assert commands(runner).count(DIFF + ["--drafts"]) == 1
    assert commands(runner).count(DIFF + ["--apply"]) == (1 if becomes_visible else 0)


def test_archive_download_failure_blocks_publish(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    runner.archive_failure = True
    assert run("--act", "--publish-draft", "67890", "--expect-digest", ra.zm.draft_digest(runner.drafts.draft)) == 1
    assert "Archive comparison: could not check" in capsys.readouterr().out
    assert all(method == "GET" for method, _ in runner.drafts.calls)


def test_archive_download_failure_still_reports_metadata_mismatch(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    runner.archive_failure = True
    runner.drafts.draft["metadata"]["version"] = "9.9.9"
    assert run("--act") == 1
    output = capsys.readouterr().out
    assert "Archive comparison: could not check" in output
    assert "version '9.9.9' does not match '1.1.2'" in output


@pytest.mark.parametrize("args", [["--publish-draft", "67890"], ["--act", "--publish-draft", "67890"]])
def test_publish_requires_act_and_token_before_any_probe(scenario, args, capsys):
    runner, work, _, _ = scenario
    with pytest.raises(SystemExit) as exc:
        ra.main(["--work", str(work), *args, "--expect-digest", "a" * 64], root=work.parent, runner=runner)
    assert exc.value.code == 2
    assert "--publish-draft requires --act and --token-file" in capsys.readouterr().err
    assert not runner.calls


@pytest.mark.parametrize("args", [["--publish-draft", "67890"], ["--expect-digest", "a" * 64]])
def test_publish_and_digest_must_be_given_together(scenario, args, capsys):
    runner, work, token_file, _ = scenario
    with pytest.raises(SystemExit) as exc:
        ra.main(["--act", "--work", str(work), "--token-file", str(token_file), *args], root=work.parent, runner=runner)
    assert exc.value.code == 2
    assert "--publish-draft and --expect-digest must be given together" in capsys.readouterr().err
    assert not runner.calls


@pytest.mark.parametrize("digest", ["", "invalid", "a" * 63, "a" * 65, "A" * 64])
def test_publish_requires_lowercase_sha256_digest(scenario, digest, capsys):
    runner, work, token_file, _ = scenario
    with pytest.raises(SystemExit) as exc:
        ra.main(["--act", "--work", str(work), "--token-file", str(token_file),
                 "--publish-draft", "67890", "--expect-digest", digest], root=work.parent, runner=runner)
    assert exc.value.code == 2
    assert "--expect-digest needs a lowercase SHA-256 hex digest" in capsys.readouterr().err
    assert not runner.calls


def test_webhook_delivery_is_matched_to_this_release(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner, found=False)
    runner.hooks = [[{"id": 9, "name": "web", "config": {"url": "https://example.org/hook"}}],
                    [{"id": 42, "name": "web", "config": {"url": "https://zenodo.org/hooks/receivers/github/events"}}]]
    runner.deliveries = [[{"id": 10, "event": "release", "delivered_at": "2026-11-23T12:00:00Z"}],
                         [{"id": 11, "event": "release", "delivered_at": "2026-11-23T13:00:00Z"}]]
    runner.delivery_details = {
        "10": {"request": {"payload": {"action": "published", "release": {"tag_name": "v1.1.2"}}},
               "status_code": 500, "delivered_at": "2026-11-23T12:00:00Z"},
        "11": {"request": {"payload": {"action": "published", "release": {"tag_name": "v9.9.9"}}},
               "status_code": 200, "delivered_at": "2026-11-23T13:00:00Z"},
    }
    assert run("--act") == 1
    assert "release v1.1.2, delivery 10, HTTP 500 at 2026-11-23T12:00:00Z" in capsys.readouterr().out
    api_calls = [c for c in commands(runner) if c[:2] == ["gh", "api"]]
    assert api_calls == [["gh", "api", "repos/example/tracker/hooks", "--paginate", "--slurp"],
                         ["gh", "api", "repos/example/tracker/hooks/42/deliveries", "--paginate", "--slurp"],
                         ["gh", "api", "repos/example/tracker/hooks/42/deliveries/11"],
                         ["gh", "api", "repos/example/tracker/hooks/42/deliveries/10"]]


def test_webhook_permission_failure_does_not_hide_draft(scenario, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    assert run("--act") == 1
    output = capsys.readouterr().out
    assert "GitHub webhook: could not check: HTTP 403" in output
    assert "draft found: 67890" in output


@pytest.mark.parametrize("hooks,expected", [({}, "unexpected paginated GitHub response shape"),
                                           ([[]], "no Zenodo hook visible")])
def test_webhook_unavailable_is_reported_without_hiding_draft(scenario, hooks, expected, capsys):
    runner, _, _, run = scenario
    missing_release(runner)
    runner.hooks = hooks
    assert run("--act") == 1
    output = capsys.readouterr().out
    assert "GitHub webhook: could not check" in output and expected in output
    assert "draft found: 67890" in output
