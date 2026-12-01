"""Missing-browser outcomes without starting Chromium."""

import subprocess

import pytest

from tests.walk import test_browser


@pytest.mark.parametrize("required, outcome", [
    (None, pytest.skip.Exception),
    ("", pytest.skip.Exception),
    ("0", pytest.skip.Exception),
    ("1", pytest.fail.Exception),
])
def test_missing_chromium_fails_only_when_required(tmp_path, monkeypatch, required, outcome):
    if required is None:
        monkeypatch.delenv("AISI_REQUIRE_CHROMIUM", raising=False)
    else:
        monkeypatch.setenv("AISI_REQUIRE_CHROMIUM", required)
    result = subprocess.CompletedProcess([], 3, stdout="", stderr="Chromium missing\n")
    monkeypatch.setattr(test_browser.subprocess, "run", lambda *args, **kwargs: result)
    with pytest.raises((pytest.skip.Exception, pytest.fail.Exception), match="Chromium missing") as raised:
        test_browser.walk_fixture(tmp_path, "<!doctype html><title>Fixture</title>")
    assert isinstance(raised.value, outcome)
