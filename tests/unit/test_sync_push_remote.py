"""Sync after a remote branch is deleted, registry-only repo scans, and push errors.

Uses real temp git repos: a bare ``origin.git`` and a workspace with a
registry listing ``app``.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from click.testing import CliRunner
from gitweave.cli.commands.sync import sync
from gitweave.core.exceptions import RemoteOperationError
from gitweave.git.operations import GitOperations

from git import GitCommandError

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


def _commit(repo: Path, text: str) -> None:
    (repo / "a.txt").write_text(text)
    _git(repo, "commit", "-qam", text.strip())


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Retry back-off sleeps, recorded instead of slept."""
    calls: list[float] = []
    monkeypatch.setattr("gitweave.utils.retry.time.sleep", calls.append)
    return calls


@pytest.fixture
def ws(tmp_path: Path) -> tuple[GitOperations, Path]:
    """Workspace whose registry lists ``app``, cloned from a bare origin on main."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    seed = tmp_path / "seed"
    _git(tmp_path, "clone", "-q", str(origin), str(seed))
    _git(seed, "checkout", "-q", "-b", "main")
    (seed / "a.txt").write_text("a\n")
    _git(seed, "add", ".")
    _git(seed, "commit", "-qm", "init")
    _git(seed, "push", "-q", "origin", "main")

    root = tmp_path / "ws"
    (root / ".workspace").mkdir(parents=True)
    (root / ".workspace" / "registry.yaml").write_text(
        f'version: "1.0"\nrepos:\n  app:\n    url: "{origin}"\n'
    )
    (root / "repos").mkdir()
    _git(root / "repos", "clone", "-q", str(origin), "app")
    return GitOperations(root), root / "repos" / "app"


def _push_then_delete_on_remote(app: Path) -> None:
    """A feature branch pushed with upstream, then deleted on the server (merged PR)."""
    _git(app, "checkout", "-q", "-b", "feature/x")
    _commit(app, "x\n")
    _git(app, "push", "-q", "-u", "origin", "feature/x")
    origin = app.parent.parent.parent / "origin.git"
    _git(origin, "branch", "-D", "feature/x")


# --- 1. sync on a branch deleted on the remote ---------------------------------


def test_plain_fetch_keeps_the_stale_upstream(ws: tuple[GitOperations, Path]) -> None:
    """Why sync needs --prune: without it the deleted branch still looks pullable."""
    ops, app = ws
    _push_then_delete_on_remote(app)

    ops.fetch("app")

    assert ops.pull_skip_reason("app") is None


def test_pruning_fetch_shows_the_deleted_upstream_as_gone(
    ws: tuple[GitOperations, Path],
) -> None:
    ops, app = ws
    _push_then_delete_on_remote(app)

    ops.fetch("app", prune=True)

    assert ops.pull_skip_reason("app") == (
        "upstream 'origin/feature/x' no longer exists on the remote"
    )


def test_pruning_fetch_keeps_tags_and_other_remotes(ws: tuple[GitOperations, Path]) -> None:
    """--prune drops only this remote's stale branches, like plain `git fetch --prune`."""
    ops, app = ws
    _push_then_delete_on_remote(app)
    origin = app.parent.parent.parent / "origin.git"
    _git(app, "tag", "v1")
    _git(app, "push", "-q", "origin", "v1")
    _git(origin, "tag", "-d", "v1")
    fork = app.parent.parent.parent / "fork.git"
    _git(app.parent, "init", "-q", "--bare", str(fork))
    _git(app, "remote", "add", "fork", str(fork))
    _git(app, "push", "-q", "fork", "feature/x")
    _git(app, "fetch", "-q", "fork")
    _git(fork, "branch", "-D", "feature/x")

    ops.fetch("app", prune=True)

    refs = _git(app, "for-each-ref", "--format=%(refname)").split()
    assert "refs/remotes/origin/feature/x" not in refs
    assert "refs/remotes/origin/main" in refs
    assert "refs/remotes/fork/feature/x" in refs
    assert "refs/tags/v1" in refs


def test_sync_skips_a_branch_deleted_on_the_remote(
    ws: tuple[GitOperations, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, app = ws
    _push_then_delete_on_remote(app)
    monkeypatch.chdir(app.parent.parent)

    result = CliRunner().invoke(sync, ["--no-wiki", "--yes"])

    assert result.exit_code == 0, result.output
    assert "no longer exists on the remote" in result.output


# --- 2. only registered repos are scanned ---------------------------------------


@pytest.fixture
def stray(ws: tuple[GitOperations, Path]) -> Path:
    """A clone in repos/ that the registry does not list, unpushed and dirty."""
    _, app = ws
    origin = app.parent.parent.parent / "origin.git"
    _git(app.parent, "clone", "-q", str(origin), "stray")
    path = app.parent / "stray"
    _commit(path, "stray\n")
    (path / "untracked.txt").write_text("u\n")
    return path


@pytest.mark.usefixtures("stray")
def test_unregistered_clone_is_not_auto_pushed(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    _commit(app, "mine\n")

    assert ops.get_unpushed_repos() == ["app"]


@pytest.mark.usefixtures("stray")
def test_unregistered_clone_is_not_listed_as_modified(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    (app / "a.txt").write_text("edited\n")

    assert ops.get_modified_repos() == ["app"]


def test_registered_repo_missing_on_disk_is_skipped(ws: tuple[GitOperations, Path]) -> None:
    ops, app = ws
    registry = app.parent.parent / ".workspace" / "registry.yaml"
    registry.write_text(registry.read_text() + '  gone:\n    url: "/nowhere.git"\n')
    _commit(app, "mine\n")

    assert ops.get_unpushed_repos() == ["app"]
    assert ops.get_modified_repos() == []


# --- 3. push retries only network failures and shows git's whole message ---------


def test_push_refused_by_git_fails_once_with_git_s_full_message(
    ws: tuple[GitOperations, Path], sleeps: list[float]
) -> None:
    """A branch made with `git switch -c feat origin/main` tracks main: git refuses."""
    ops, app = ws
    _git(app, "switch", "-q", "-c", "feat", "origin/main")
    _commit(app, "feat\n")
    plain = subprocess.run(
        ["git", "push", "--dry-run", "origin"],
        cwd=app,
        capture_output=True,
        text=True,
        check=False,
    )

    with pytest.raises(RemoteOperationError) as raised:
        ops.push("app")

    assert sleeps == []
    reason = raised.value.reason
    assert reason == plain.stderr.strip()
    assert "git push origin HEAD:main" in reason
    assert "Cmd('git')" not in reason


def test_push_of_tracked_branch_pushes_what_plain_git_push_would(
    ws: tuple[GitOperations, Path],
) -> None:
    ops, app = ws
    _commit(app, "mine\n")

    ops.push("app")

    assert _git(app, "rev-parse", "origin/main") == _git(app, "rev-parse", "HEAD")
    assert _git(app, "for-each-ref", "--format=%(refname)", "refs/remotes/origin").split() == [
        "refs/remotes/origin/HEAD",
        "refs/remotes/origin/main",
    ]


NETWORK = "fatal: unable to access 'https://example.com/x.git/': Could not resolve host: x"


@pytest.fixture
def mocked_push(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[GitOperations, MagicMock]:
    repo = MagicMock()
    repo.head.is_detached = False
    repo.active_branch.name = "main"
    git_ops = GitOperations(tmp_path)
    monkeypatch.setattr(git_ops, "get_repo", lambda _name: repo)
    return git_ops, repo.remote.return_value


def test_push_network_failure_is_retried_then_reported(
    mocked_push: tuple[GitOperations, MagicMock], sleeps: list[float]
) -> None:
    git_ops, remote = mocked_push
    remote.push.side_effect = GitCommandError(["git", "push"], 128, stderr=NETWORK)

    with pytest.raises(RemoteOperationError) as raised:
        git_ops.push("app")

    assert remote.push.call_count == 3
    assert len(sleeps) == 2
    assert "Could not resolve host" in raised.value.reason


@pytest.mark.usefixtures("sleeps")
def test_push_network_blip_that_recovers_succeeds(
    mocked_push: tuple[GitOperations, MagicMock],
) -> None:
    git_ops, remote = mocked_push
    ok = MagicMock(flags=0)
    remote.push.side_effect = [GitCommandError(["git", "push"], 128, stderr=NETWORK), [ok]]

    git_ops.push("app")

    assert remote.push.call_count == 2
