"""Errors that used to exit 0, print a traceback, or hide git's message."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner, Result

from gitweave.cli import cli


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def ws(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    workspace = tmp_path / "ws"
    (workspace / ".workspace").mkdir(parents=True)
    (workspace / ".workspace" / "registry.yaml").write_text(
        'version: "1.0"\nrepos:\n  lib:\n    url: "https://example.com/lib.git"\n'
    )
    lib = workspace / "repos" / "lib"
    lib.mkdir(parents=True)
    _git(lib, "init", "-q", "-b", "main")
    (lib / "a.py").write_text("x = 1\n")
    _git(lib, "add", ".")
    _git(lib, "commit", "-qm", "init")
    for key, value in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t")):
        monkeypatch.setenv(key, value)
        monkeypatch.setenv(key.replace("AUTHOR", "COMMITTER"), value)
    monkeypatch.chdir(workspace)
    return workspace


def _run(*args: str) -> Result:
    return CliRunner().invoke(cli, list(args))


def test_diff_unknown_repo_exits_1(ws: Path) -> None:
    result = _run("diff", "--repo=nope")
    assert result.exit_code == 1
    assert "Repository 'nope' not found" in result.stderr


def test_diff_lists_untracked_files(ws: Path) -> None:
    (ws / "repos" / "lib" / "new.py").write_text("y = 1\n")
    result = _run("diff")
    assert result.exit_code == 0, result.output
    assert "new.py" in result.output
    assert "No changes" not in result.output


def test_diff_total_uses_singular_for_one(ws: Path) -> None:
    (ws / "repos" / "lib" / "a.py").write_text("x = 2\n")
    result = _run("diff")
    assert result.exit_code == 0, result.output
    assert "1 file," in result.output
    assert "+1 insertion," in result.output
    assert "-1 deletion" in result.output
    assert "deletions" not in result.output


def test_commit_exits_0_when_something_was_committed(ws: Path) -> None:
    (ws / "repos" / "lib" / "a.py").write_text("x = 2\n")
    result = _run("commit", "-a", "-m", "change", "-y")
    assert result.exit_code == 0, result.output


def test_suggest_rejects_a_confidence_outside_0_to_1(ws: Path) -> None:
    result = _run("suggest", "x", "--min-confidence=5")
    assert result.exit_code == 2


def test_commit_with_nothing_staged_says_so(ws: Path) -> None:
    (ws / "repos" / "lib" / "a.py").write_text("x = 2\n")
    result = _run("commit", "-m", "only unstaged", "-y")
    assert result.exit_code == 1, result.output  # like git: nothing committed is a failure
    assert "nothing staged" in result.output
    assert "returned non-zero exit status" not in result.output


def test_branch_in_a_repo_with_no_commits_is_a_clean_failure(ws: Path) -> None:
    (ws / ".workspace" / "registry.yaml").write_text(
        'version: "1.0"\nrepos:\n  lib:\n    url: "https://example.com/lib.git"\n'
        '  blank:\n    url: "https://example.com/blank.git"\n'
    )
    _git(ws / "repos", "init", "-q", "-b", "main", "blank")
    result = _run("branch", "feature/x", "-y")
    assert result.exit_code == 1
    assert "has no commits yet" in result.output
    assert "Traceback" not in result.output + result.stderr


def test_pass_through_on_a_broken_registry_is_a_clean_error(ws: Path) -> None:
    (ws / ".workspace" / "registry.yaml").write_text("repos: [unclosed\n")
    result = _run("log")
    assert result.exit_code == 1
    assert "Traceback" not in result.output + result.stderr
    assert "GitWeave Error" in result.stderr
