"""Tests for PR merge readiness validation."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from gitweave.providers.github.plugins.pr_merge import _validate_merge_readiness


def _status(state: str, number: int = 1) -> SimpleNamespace:
    return SimpleNamespace(
        mergeable="MERGEABLE",
        review_decision="APPROVED",
        checks_passing=True,
        checks=[],
        pr_info=SimpleNamespace(state=state, number=number),
    )


def _ctx(
    statuses: dict[str, SimpleNamespace | None],
    branch_prs: dict[tuple[str, str], SimpleNamespace] | None = None,
    checked_out: dict[str, str] | None = None,
) -> MagicMock:
    """Workspace where `app` depends on `lib`; both on feature/x unless told otherwise.

    ``statuses`` is the PR status for each repo's checked-out branch.
    ``branch_prs`` maps (repo, branch) to the open PR for that branch, if any.
    """
    ctx = MagicMock()
    ctx.config.repos = {
        "lib": SimpleNamespace(depends_on=()),
        "app": SimpleNamespace(depends_on=("lib",)),
    }
    order = ["lib", "app"]
    ctx.config.topological_sort.side_effect = lambda names: [r for r in order if r in names]
    ctx.github_ops.get_current_branch_pr_status.side_effect = lambda repo: statuses[repo]
    branches = {"lib": "feature/x", "app": "feature/x", **(checked_out or {})}
    ctx.git_ops.get_current_branch.side_effect = lambda repo: branches[repo]
    if branch_prs is None:
        branch_prs = {
            (repo, "feature/x"): status.pr_info
            for repo, status in statuses.items()
            if status is not None and status.pr_info.state.upper() == "OPEN"
        }
    ctx.github_ops.get_pr_for_branch.side_effect = (
        lambda repo, branch: branch_prs.get((repo, branch))
    )
    return ctx


def test_blocks_repo_whose_dependency_pr_is_open_outside_merge_set() -> None:
    ctx = _ctx({"lib": _status("OPEN"), "app": _status("OPEN")})

    ready, blockers = _validate_merge_readiness(ctx, ["app"])

    assert ready == []
    assert any("lib" in reason for reason in blockers["app"])


def test_allows_repo_whose_dependency_pr_is_already_merged() -> None:
    ctx = _ctx({"lib": _status("MERGED"), "app": _status("OPEN")})

    ready, blockers = _validate_merge_readiness(ctx, ["app"])

    assert ready == ["app"]
    assert blockers == {}


def test_allows_repo_whose_dependency_has_no_pr() -> None:
    ctx = _ctx({"lib": None, "app": _status("OPEN")})

    ready, _ = _validate_merge_readiness(ctx, ["app"])

    assert ready == ["app"]


def test_dependency_inside_merge_set_is_merged_first() -> None:
    ctx = _ctx({"lib": _status("OPEN"), "app": _status("OPEN")})

    ready, blockers = _validate_merge_readiness(ctx, ["lib", "app"])

    assert ready == ["lib", "app"]
    assert blockers == {}


def test_blocks_when_dependency_feature_pr_open_but_repo_checked_out_on_main() -> None:
    ctx = _ctx(
        {"lib": None, "app": _status("OPEN")},
        branch_prs={("lib", "feature/x"): SimpleNamespace(state="OPEN", number=1)},
        checked_out={"lib": "main"},
    )

    ready, blockers = _validate_merge_readiness(ctx, ["app"])

    assert ready == []
    assert any("lib" in reason and "#1" in reason for reason in blockers["app"])


def test_ignores_dependency_pr_on_an_unrelated_branch() -> None:
    ctx = _ctx(
        {"lib": _status("OPEN", number=7), "app": _status("OPEN")},
        branch_prs={("lib", "fix/typo"): SimpleNamespace(state="OPEN", number=7)},
        checked_out={"lib": "fix/typo"},
    )

    ready, blockers = _validate_merge_readiness(ctx, ["app"])

    assert ready == ["app"]
    assert blockers == {}
