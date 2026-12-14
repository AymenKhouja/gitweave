"""Tests for choosing which repos get a PR in `pr create`."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from gitweave.core.exceptions import BranchNotFoundError
from gitweave.providers.github.plugins.pr_create import _select_pr_candidates

from git.exc import GitCommandError

if TYPE_CHECKING:
    from pathlib import Path


def _ctx(
    tmp_path: Path, branches: dict[str, str], registered: list[str] | None = None
) -> MagicMock:
    repos_dir = tmp_path / "repos"
    for name in branches:
        (repos_dir / name / ".git").mkdir(parents=True)
    ctx = MagicMock()
    ctx.config.repos = dict.fromkeys(branches if registered is None else registered)
    ctx.git_ops.repos_dir = repos_dir
    ctx.git_ops.get_current_branch.side_effect = lambda repo: branches[repo]
    ctx.git_ops.get_head_sha.side_effect = lambda repo: f"sha-{repo}"
    ctx.git_ops.has_unmerged_changes.return_value = True
    ctx.git_ops.has_uncommitted_changes.return_value = False
    ctx.github_ops.get_merged_pr_heads.return_value = []
    return ctx


def test_repo_on_base_branch_is_not_a_candidate(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"lib": "main", "app": "feature/x"})

    candidates, skipped, _, errors = _select_pr_candidates(ctx, "main")

    assert candidates == ["app"]
    assert skipped == []
    assert errors == []


def test_branch_whose_head_was_merged_on_github_is_skipped(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"app": "feature/x"})
    ctx.github_ops.get_merged_pr_heads.return_value = ["sha-app"]

    candidates, skipped, _, _ = _select_pr_candidates(ctx, "main")

    assert candidates == []
    assert skipped == ["app (feature/x)"]
    ctx.git_ops.has_unmerged_changes.assert_not_called()


def test_branch_with_commits_after_merged_pr_is_a_candidate(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"app": "feature/x"})
    ctx.github_ops.get_merged_pr_heads.return_value = ["older-sha"]

    candidates, skipped, _, _ = _select_pr_candidates(ctx, "main")

    assert candidates == ["app"]
    assert skipped == []


def test_branch_already_on_base_by_content_is_skipped(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"app": "feature/x"})
    ctx.git_ops.has_unmerged_changes.return_value = False

    candidates, skipped, _, _ = _select_pr_candidates(ctx, "main")

    assert candidates == []
    assert skipped == ["app (feature/x)"]


def test_comparison_error_is_reported_not_dropped(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"app": "feature/x"})
    ctx.git_ops.has_unmerged_changes.side_effect = GitCommandError("merge-base", 128)

    candidates, skipped, _, errors = _select_pr_candidates(ctx, "mian")

    assert candidates == []
    assert skipped == []
    assert len(errors) == 1
    assert errors[0].startswith("app: could not compare with 'mian'")


def test_get_merged_pr_heads_reads_last_commit_of_each_pr(tmp_path: Path) -> None:
    import json
    import subprocess
    from unittest.mock import patch

    from gitweave.providers.github.operations import GitHubOperations

    (tmp_path / "repos" / "app").mkdir(parents=True)
    ops = GitHubOperations(tmp_path)
    payload = json.dumps(
        [{"commits": [{"oid": "a1"}, {"oid": "a2"}]}, {"commits": []}, {"commits": [{"oid": "b1"}]}]
    )
    done = subprocess.CompletedProcess(args=[], returncode=0, stdout=payload, stderr="")
    with patch.object(ops, "_run_gh_command", return_value=done) as run:
        heads = ops.get_merged_pr_heads("app", "feature/x")

    assert heads == ["a2", "b1"]
    args = run.call_args[0][0]
    assert args[:4] == ["pr", "list", "--head", "feature/x"]
    assert "commits" in args


def test_repo_without_base_branch_is_skipped_not_fatal(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"app": "feature/x", "web": "master"})

    def has_unmerged(repo: str, base: str) -> bool:
        if repo == "web":
            raise BranchNotFoundError(repo, base)
        return True

    ctx.git_ops.has_unmerged_changes.side_effect = has_unmerged

    candidates, skipped, no_base, errors = _select_pr_candidates(ctx, "main")

    assert candidates == ["app"]
    assert no_base == ["web"]
    assert skipped == []
    assert errors == []


def test_branch_with_only_uncommitted_edits_stays_a_candidate(tmp_path: Path) -> None:
    # Kept so pr create's "commit your changes first" error reports it
    ctx = _ctx(tmp_path, {"app": "feature/x"})
    ctx.git_ops.has_uncommitted_changes.return_value = True
    ctx.git_ops.has_unmerged_changes.return_value = False

    candidates, skipped, _, _ = _select_pr_candidates(ctx, "main")

    assert candidates == ["app"]
    assert skipped == []


def test_only_registered_repos_are_considered(tmp_path: Path) -> None:
    # "scratch" is a git folder in repos/ but not in registry.yaml
    ctx = _ctx(tmp_path, {"app": "feature/x", "scratch": "feature/x"}, registered=["app"])

    candidates, skipped, no_base, errors = _select_pr_candidates(ctx, "main")

    assert candidates == ["app"]
    assert (skipped, no_base, errors) == ([], [], [])
    assert [c.args[0] for c in ctx.git_ops.get_current_branch.call_args_list] == ["app"]


def test_registered_repo_not_cloned_is_ignored(tmp_path: Path) -> None:
    ctx = _ctx(tmp_path, {"app": "feature/x"}, registered=["app", "missing"])

    candidates, _, no_base, errors = _select_pr_candidates(ctx, "main")

    assert candidates == ["app"]
    assert no_base == errors == []
