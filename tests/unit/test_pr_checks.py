"""Tests for `gitweave pr checks`: it must say why there is nothing to show."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from click.testing import CliRunner
from gitweave.cli.context import WorkspaceContext
from gitweave.providers.github.plugins.pr_checks import checks_command


def _check(conclusion: str = "SUCCESS") -> SimpleNamespace:
    return SimpleNamespace(
        name="tests", status="COMPLETED", conclusion=conclusion, url="", started_at=None,
        completed_at=None,
    )


def _status(number: int, checks: list[SimpleNamespace]) -> SimpleNamespace:
    return SimpleNamespace(pr_info=SimpleNamespace(number=number), checks=checks)


def _run(statuses: dict[str, object]) -> tuple[int, str]:
    """Run `pr checks`; a status that is an Exception is raised for that repo."""
    ctx = MagicMock(spec=WorkspaceContext)
    ctx.config = SimpleNamespace(repo_names=list(statuses))

    def status_for(repo: str) -> object:
        value = statuses[repo]
        if isinstance(value, Exception):
            raise value
        return value

    ctx.github_ops = MagicMock()
    ctx.github_ops.get_current_branch_pr_status.side_effect = status_for
    result = CliRunner().invoke(checks_command, [], obj=ctx, catch_exceptions=False)
    return result.exit_code, " ".join(result.output.split())


def test_pr_without_checks_says_no_checks_ran_instead_of_create_prs() -> None:
    code, out = _run({"lib": _status(3, []), "app": _status(4, [])})

    assert code == 0
    assert "Create PRs" not in out
    assert "lib #3" in out and "app #4" in out
    assert "no checks" in out


def test_no_pr_anywhere_points_to_pr_create() -> None:
    code, out = _run({"lib": None, "app": None})

    assert code == 0
    assert "No open PRs" in out
    assert "gitweave pr create" in out


def test_error_reading_a_repo_is_reported_and_fails_the_command() -> None:
    code, out = _run({"lib": _status(3, [_check()]), "app": RuntimeError("gh: rate limited")})

    assert code == 1
    assert "app" in out and "gh: rate limited" in out
    assert "All 1 checks passing" not in out


def test_summary_mentions_prs_that_ran_no_checks() -> None:
    code, out = _run({"lib": _status(3, [_check()]), "app": _status(4, []), "docs": None})

    assert code == 0
    assert "1 checks passing" in out
    assert "app #4" in out and "no checks" in out
    assert "docs" in out and "no PR" in out
