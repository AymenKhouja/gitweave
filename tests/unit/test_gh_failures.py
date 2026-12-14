"""A failing gh (signed out, offline) is an error, never "no PRs"."""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner

from gitweave.cli import cli
from gitweave.core.exceptions import GitHubError
from gitweave.providers.github.operations import GitHubOperations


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
        'version: "1.0"\nrepos:\n'
        '  lib:\n    url: "https://example.com/lib.git"\n'
        '  app:\n    url: "https://example.com/app.git"\n    depends_on: [lib]\n'
    )
    for name in ("lib", "app"):
        repo = workspace / "repos" / name
        repo.mkdir(parents=True)
        _git(repo, "init", "-q", "-b", "feature/x")
        _git(repo, "commit", "-q", "--allow-empty", "-m", "init")
    # a gh that is installed but failing, like one whose login expired
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    gh = bin_dir / "gh"
    gh.write_text("#!/bin/sh\necho 'HTTP 401: Bad credentials' >&2\nexit 1\n")
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.chdir(workspace)
    return workspace


def test_pr_lookup_raises_with_gh_s_message(ws: Path) -> None:
    with pytest.raises(GitHubError, match="Bad credentials"):
        GitHubOperations(ws).get_pr_for_branch("lib", "feature/x")


def test_gh_on_path_counts_as_installed_even_when_failing(ws: Path) -> None:
    assert GitHubOperations(ws).check_gh_installed() is True


def test_pr_list_does_not_say_no_prs_when_gh_fails(ws: Path) -> None:
    result = CliRunner().invoke(cli, ["pr", "list"])
    assert result.exit_code == 1
    assert "No open PRs found" not in result.output
    assert "Bad credentials" in result.output
    assert "lib: [lib]" not in result.output  # the repo is named once per line


@pytest.mark.parametrize("args", [["pr", "merge", "-y"], ["pr", "review-status"]])
def test_pr_commands_fail_instead_of_finding_nothing(ws: Path, args: list[str]) -> None:
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 1, result.output
    assert "No PRs found" not in result.output
    assert "Bad credentials" in result.output
