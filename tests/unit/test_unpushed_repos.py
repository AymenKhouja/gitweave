"""Tests for picking repos with commits that no remote has yet."""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest
from gitweave.git.operations import GitOperations

if TYPE_CHECKING:
    from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


@pytest.fixture
def ws(tmp_path: Path) -> tuple[GitOperations, Path]:
    """Workspace with repos/app cloned from a bare origin, on main and in sync."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "a.txt").write_text("a\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    _git(seed, "push", "-q", "origin", "main")
    repos = tmp_path / "ws" / "repos"
    repos.mkdir(parents=True)
    _git(repos, "clone", "-q", str(origin), "app")
    return GitOperations(tmp_path / "ws"), repos / "app"


def _commit(app: Path, text: str) -> None:
    (app / "a.txt").write_text(text)
    _git(app, "commit", "-qam", text.strip())


def test_in_sync_repo_is_not_unpushed(ws: tuple[GitOperations, Path]) -> None:
    ops, _ = ws
    assert ops.get_unpushed_repos() == []


def test_new_branch_without_commits_is_not_unpushed(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    _git(app, "checkout", "-q", "-b", "feature/empty")
    assert ops.get_unpushed_repos() == []


def test_new_branch_with_commit_is_unpushed(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    _git(app, "checkout", "-q", "-b", "feature/x")
    _commit(app, "x\n")
    assert ops.get_unpushed_repos() == ["app"]


def test_commit_after_remote_branch_deleted_is_unpushed(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    _git(app, "checkout", "-q", "-b", "feature/x")
    _commit(app, "x\n")
    _git(app, "push", "-q", "-u", "origin", "feature/x")
    _git(app, "push", "-q", "origin", "--delete", "feature/x")
    _git(app, "fetch", "-q", "--prune")
    _commit(app, "y\n")
    assert ops.get_unpushed_repos() == ["app"]


def test_push_without_set_upstream_sets_it_for_new_branch(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    _git(app, "checkout", "-q", "-b", "feature/x")
    _commit(app, "x\n")

    ops.push("app")

    assert _git(app, "rev-parse", "--abbrev-ref", "@{upstream}").strip() == "origin/feature/x"
    assert ops.get_unpushed_repos() == []


def test_squash_merged_and_deleted_branch_is_not_unpushed(
    ws: tuple[GitOperations, Path],
) -> None:
    ops, app = ws
    _git(app, "checkout", "-q", "-b", "feature/x")
    _commit(app, "x\n")
    _git(app, "push", "-q", "-u", "origin", "feature/x")
    # Squash-merge on the server, then delete the branch there
    _git(app, "checkout", "-q", "main")
    _git(app, "merge", "-q", "--squash", "feature/x")
    _git(app, "commit", "-qm", "x (squashed)")
    _git(app, "push", "-q", "origin", "main")
    _git(app, "push", "-q", "origin", "--delete", "feature/x")
    _git(app, "checkout", "-q", "feature/x")
    _git(app, "fetch", "-q", "--prune")

    assert ops.get_unpushed_repos() == []


def test_unpushed_checks_only_the_given_remote(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    fork = app.parent.parent.parent / "fork.git"
    _git(app.parent, "init", "-q", "--bare", str(fork))
    _git(app, "remote", "add", "fork", str(fork))
    _git(app, "checkout", "-q", "-b", "feature/x")
    _commit(app, "x\n")
    _git(app, "push", "-q", "-u", "origin", "feature/x")

    assert ops.get_unpushed_repos() == []
    assert ops.get_unpushed_repos(remote="fork") == ["app"]


def test_rejected_push_raises(ws: tuple[GitOperations, Path], tmp_path: Path) -> None:
    from gitweave.core.exceptions import RemoteOperationError

    ops, app = ws
    _commit(app, "mine\n")
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(tmp_path / "origin.git"), str(other))
    (other / "a.txt").write_text("theirs\n")
    _git(other, "commit", "-qam", "theirs")
    _git(other, "push", "-q", "origin", "main")

    with pytest.raises(RemoteOperationError):
        ops.push("app")


def test_landed_branch_still_unpushed_to_another_remote(
    ws: tuple[GitOperations, Path],
) -> None:
    ops, app = ws
    fork = app.parent.parent.parent / "fork.git"
    _git(app.parent, "init", "-q", "--bare", str(fork))
    _git(app, "remote", "add", "fork", str(fork))
    _git(app, "checkout", "-q", "-b", "feature/x")
    _commit(app, "x\n")
    _git(app, "push", "-q", "-u", "origin", "feature/x")
    _git(app, "checkout", "-q", "main")
    _git(app, "merge", "-q", "--squash", "feature/x")
    _git(app, "commit", "-qm", "x (squashed)")
    _git(app, "push", "-q", "origin", "main")
    _git(app, "push", "-q", "origin", "--delete", "feature/x")
    _git(app, "checkout", "-q", "feature/x")
    _git(app, "fetch", "-q", "--prune", "origin")

    assert ops.get_unpushed_repos(remote="origin") == []
    assert ops.get_unpushed_repos(remote="fork") == ["app"]


def test_push_on_detached_head_raises_clear_error(ws: tuple[GitOperations, Path]) -> None:
    from gitweave.core.exceptions import RemoteOperationError

    ops, app = ws
    _git(app, "checkout", "-q", "--detach")
    with pytest.raises(RemoteOperationError, match="detached"):
        ops.push("app")


def _remote_moves_on(tmp_path: Path) -> None:
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(tmp_path / "origin.git"), str(other))
    (other / "a.txt").write_text("theirs\n")
    _git(other, "commit", "-qam", "theirs")
    _git(other, "push", "-q", "origin", "main")


def test_rejected_push_hint_says_pull_when_only_behind(
    ws: tuple[GitOperations, Path], tmp_path: Path
) -> None:
    from gitweave.core.exceptions import RemoteOperationError

    ops, app = ws
    _remote_moves_on(tmp_path)
    _git(app, "fetch", "-q")  # local main is now strictly behind origin/main
    with pytest.raises(RemoteOperationError, match="commits you don.t: pull"):
        ops.push("app")


def test_rejected_push_hint_says_diverged_after_amend(ws: tuple[GitOperations, Path]) -> None:
    from gitweave.core.exceptions import RemoteOperationError

    ops, app = ws
    _commit(app, "mine\n")
    _git(app, "push", "-q", "origin", "main")
    _git(app, "commit", "-q", "--amend", "-m", "mine, reworded")
    with pytest.raises(RemoteOperationError, match="diverged"):
        ops.push("app")
