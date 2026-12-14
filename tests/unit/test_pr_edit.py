"""Tests for ``gitweave pr edit``: which repos it accepts and its exit code."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner, Result

from gitweave.cli import cli

OPS = "gitweave.providers.github.operations.GitHubOperations"


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    workspace = tmp_path / "ws"
    (workspace / ".workspace").mkdir(parents=True)
    (workspace / ".workspace" / "registry.yaml").write_text(
        'version: "1.0"\nrepos:\n  lib:\n    url: "https://example.com/lib.git"\n'
    )
    (workspace / "repos" / "lib").mkdir(parents=True)
    return workspace


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    ops = MagicMock()
    ops.get_current_branch.return_value = "feature/x"
    ops.get_pr_for_branch.return_value = MagicMock(number=7, title="t", url="u")
    for name in ("get_current_branch", "get_pr_for_branch", "update_pr_title", "update_pr_body"):
        monkeypatch.setattr(f"{OPS}.{name}", getattr(ops, name))
    return ops


def _edit(workspace: Path, *args: str) -> Result:
    cwd = Path.cwd()
    os.chdir(workspace)
    try:
        return CliRunner().invoke(cli, ["pr", "edit", *args])
    finally:
        os.chdir(cwd)


def test_edit_repo_whose_git_dir_is_a_file(ws: Path, gh: MagicMock, tmp_path: Path) -> None:
    # submodules, worktrees and --separate-git-dir keep a `.git` file, not a folder
    subprocess.run(
        ["git", "init", "-q", "--separate-git-dir", str(tmp_path / "lib.git"), "repos/lib"],
        cwd=ws,
        check=True,
    )
    assert (ws / "repos" / "lib" / ".git").is_file()
    result = _edit(ws, "lib", "--title", "New")
    assert result.exit_code == 0, result.output
    gh.update_pr_title.assert_called_once_with("lib", 7, "New")


def test_edit_missing_repo_exits_non_zero(ws: Path, gh: MagicMock) -> None:
    result = _edit(ws, "nope", "--title", "New")
    assert result.exit_code == 1
    assert "Repository 'nope' not found" in result.output


def test_edit_without_anything_to_change_exits_non_zero(ws: Path) -> None:
    result = _edit(ws, "lib")
    assert result.exit_code == 1
    assert "Must provide --title, --body, or --interactive" in result.output


@pytest.fixture
def lib_repo(ws: Path) -> Path:
    subprocess.run(["git", "init", "-q", "repos/lib"], cwd=ws, check=True)
    return ws / "repos" / "lib"


def test_edit_without_a_pr_exits_non_zero(ws: Path, lib_repo: Path, gh: MagicMock) -> None:
    gh.get_pr_for_branch.return_value = None
    result = _edit(ws, "lib", "--title", "New")
    assert result.exit_code == 1
    assert "No PR found for branch 'feature/x' in lib" in result.output


@pytest.mark.parametrize("failing", ["get_current_branch", "update_pr_title", "update_pr_body"])
def test_edit_gh_failure_exits_non_zero(
    ws: Path, lib_repo: Path, gh: MagicMock, failing: str
) -> None:
    getattr(gh, failing).side_effect = RuntimeError("gh: HTTP 502")
    result = _edit(ws, "lib", "--title", "New", "--body", "Body")
    assert result.exit_code == 1
    assert "HTTP 502" in result.output


def test_can_create_pr_accepts_a_git_file(ws: Path, tmp_path: Path) -> None:
    from gitweave.providers.github.operations import GitHubOperations

    git_dir = tmp_path / "lib.git"
    subprocess.run(
        ["git", "init", "-q", "--separate-git-dir", str(git_dir), "repos/lib"], cwd=ws, check=True
    )
    _, reason = GitHubOperations(ws).can_create_pr("lib")
    assert "Not a git repository" not in (reason or "")
