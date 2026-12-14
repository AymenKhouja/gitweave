"""Tests for the reviewer and knowledge-risk parts of `pr create`."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from gitweave.core.config import QuireSettings
from gitweave.integrations.quire import quire_available
from gitweave.integrations.reviewers import ReviewerSuggestion
from gitweave.providers.github.plugins.pr_create import (
    create_command,
    knowledge_risk_section,
    plan_reviewers,
    request_reviews,
    reviewer_notice,
)


# Reading a wiki needs quire; without it pr create behaves as if there were none.
needs_quire = pytest.mark.skipif(not quire_available(), reason="quire is not installed")


def _git(cwd: Path, *args: str, name: str = "t", email: str = "t@t") -> str:
    return subprocess.run(
        ["git", "-c", f"user.name={name}", "-c", f"user.email={email}", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def ws(tmp_path: Path) -> tuple[MagicMock, dict[str, str]]:
    """A workspace with repos/api (two authors on up.py) and a one-page wiki."""
    root = tmp_path / "ws"
    api = root / "repos" / "api"
    api.mkdir(parents=True)
    _git(api, "init", "-q", "-b", "main")
    shas = {}
    for name, login, text in [("Ada Lovelace", "ada-l", "1\n"), ("Bob Ng", "bobng", "2\n")]:
        (api / "up.py").write_text(text)
        _git(api, "add", "up.py")
        _git(api, "commit", "-qm", "edit", name=name, email=f"{login}@example.com")
        shas[_git(api, "rev-parse", "HEAD")] = login
    page = root / ".workspace" / "wiki" / "concepts" / "api" / "upload-handling.md"
    page.parent.mkdir(parents=True)
    page.write_text(
        "---\ntitle: Upload handling\nrepo: api\nsummary: s\nsources:\n  - up.py\n"
        "aliases:\nauthors:\n  - Ada Lovelace\n---\n"
    )
    ctx = MagicMock()
    ctx.config_manager.workspace_root = root
    ctx.git_ops.repos_dir = root / "repos"
    ctx.git_ops.resolve_base_ref.return_value = "origin/main"
    ctx.git_ops.changed_files_not_in_base.return_value = ["up.py"]
    ctx.config.quire = QuireSettings(reviewers=2)
    return ctx, shas


def _gh(shas: dict[str, str], me: str | None = None) -> MagicMock:
    def answer(args: list[str], cwd: Path) -> str | None:
        if args[:2] == ["api", "user"]:
            return me
        if args[0] == "api":
            return shas.get(args[1].rsplit("/", 1)[1])
        return ""

    return MagicMock(side_effect=answer)


def test_plan_reviewers_without_wiki_returns_none(ws: tuple[MagicMock, dict[str, str]]) -> None:
    ctx, shas = ws
    ctx.config_manager.workspace_root = ctx.git_ops.repos_dir.parent.parent / "nowhere"
    assert plan_reviewers(ctx, ["api"], "main", gh=_gh(shas)) is None


@needs_quire
def test_plan_reviewers_from_changed_files(ws: tuple[MagicMock, dict[str, str]]) -> None:
    ctx, shas = ws
    plans = plan_reviewers(ctx, ["api"], "main", gh=_gh(shas, me="ada-l"))
    assert plans["api"].logins == ("bobng",)
    ctx.git_ops.changed_files_not_in_base.assert_called_once_with("api", "origin/main")


@needs_quire
def test_plan_reviewers_caches_logins_in_wiki(ws: tuple[MagicMock, dict[str, str]]) -> None:
    ctx, shas = ws
    plan_reviewers(ctx, ["api"], "main", gh=_gh(shas))
    assert (ctx.config_manager.workspace_root / ".workspace" / "wiki" / ".logins.json").exists()


@needs_quire
def test_plan_reviewers_survives_git_errors(ws: tuple[MagicMock, dict[str, str]]) -> None:
    ctx, shas = ws
    ctx.git_ops.resolve_base_ref.side_effect = RuntimeError("no remote")
    assert plan_reviewers(ctx, ["api"], "main", gh=_gh(shas)) == {}


def test_knowledge_risk_section_text() -> None:
    lines = ("Only Ada has worked on X recently.",)
    assert knowledge_risk_section(lines) == "### Knowledge risk\n- Only Ada has worked on X recently."
    assert knowledge_risk_section(()) == ""


def test_reviewer_notice_auto_without_wiki_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gitweave.integrations.quire.quire_available", lambda: True)
    notice = reviewer_notice(None, auto=True)
    assert notice is not None and "gitweave wiki build" in notice
    assert reviewer_notice(None, auto=False) is None


def test_reviewer_notice_without_quire_names_the_install(monkeypatch: pytest.MonkeyPatch) -> None:
    # `wiki build` would fail too: the hint must be the install
    monkeypatch.setattr("gitweave.integrations.quire.quire_available", lambda: False)
    notice = reviewer_notice(None, auto=True)
    assert notice is not None and "pip install" in notice and "wiki build" not in notice


def test_reviewer_notice_when_lookup_failed_adds_nothing() -> None:
    # plan_reviewers already printed why: no misleading "build the wiki" line
    assert reviewer_notice({}, auto=True) is None


def test_reviewer_notice_when_nobody_found_says_so() -> None:
    plans = {"lib": ReviewerSuggestion(logins=(), unmatched=())}
    notice = reviewer_notice(plans, auto=True)
    assert notice is not None and "No reviewers found" in notice


def test_request_reviews_adds_and_reports_failures(tmp_path: Path) -> None:
    ctx = MagicMock()
    ctx.git_ops.repos_dir = tmp_path
    prs = {"api": MagicMock(number=7), "web": MagicMock(number=9)}
    plans = {
        "api": ReviewerSuggestion(("ada-l",), ()),
        "web": ReviewerSuggestion(("bobng",), ()),
    }

    def gh(args: list[str], cwd: Path) -> str | None:
        return None if cwd == tmp_path / "web" else ""

    warnings = request_reviews(ctx, prs, plans, gh=gh)
    assert warnings == ["web: could not request reviews from bobng: gh refused the request"]


def test_create_command_has_reviewers_auto_option() -> None:
    [option] = [p for p in create_command.params if p.name == "reviewers"]
    assert list(option.type.choices) == ["auto"]  # type: ignore[attr-defined]


# --- the command: gh checks first, wiki notes opt-in, no lookups without auto ----


def _command_ctx(ws: tuple[MagicMock, dict[str, str]]) -> MagicMock:
    """A WorkspaceContext mock whose one repo, api, is ready for a PR."""
    from gitweave.cli.context import WorkspaceContext

    base, _ = ws
    ctx = MagicMock(spec=WorkspaceContext)
    ctx.config_manager = base.config_manager
    ctx.git_ops = base.git_ops
    ctx.config = base.config
    ctx.config.repos = {"api": MagicMock()}
    ctx.config.pr_template = ""
    ctx.config.topological_sort.side_effect = list
    ctx.git_ops.get_current_branch.return_value = "feature/x"
    ctx.git_ops.has_uncommitted_changes.return_value = False
    ctx.git_ops.has_unmerged_changes.return_value = True
    ctx.git_ops.has_remote_branch.return_value = True
    ctx.github_ops.get_merged_pr_heads.return_value = []
    ctx.github_ops.can_create_pr.return_value = (True, None)
    ctx.github_ops.create_pr.return_value = MagicMock(
        number=7, url="https://example.com/7", repo="api", title="t"
    )
    return ctx


def _run_create(ctx: MagicMock, *args: str, answer: str = "n\n") -> object:
    from click.testing import CliRunner

    return CliRunner().invoke(
        create_command, ["-t", "Title", "-b", "Body", "--no-link", *args], obj=ctx, input=answer
    )


@pytest.fixture
def no_gh_calls(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Fails the test if the reviewer code runs gh (a GitHub lookup)."""
    runner = MagicMock(side_effect=AssertionError("GitHub was called"))
    monkeypatch.setattr("gitweave.integrations.reviewers.run_gh", runner)
    return runner


@pytest.mark.parametrize(
    ("installed", "authed", "message"),
    [(False, True, "not installed"), (True, False, "not authenticated")],
)
def test_gh_problems_are_reported_before_comparing_branches(
    ws: tuple[MagicMock, dict[str, str]], installed: bool, authed: bool, message: str
) -> None:
    ctx = _command_ctx(ws)
    ctx.github_ops.check_gh_installed.return_value = installed
    ctx.github_ops.check_gh_auth.return_value = authed
    result = _run_create(ctx)
    assert result.exit_code == 1  # type: ignore[attr-defined]
    assert message in result.output  # type: ignore[attr-defined]
    assert "could not compare" not in result.output  # type: ignore[attr-defined]
    ctx.github_ops.get_merged_pr_heads.assert_not_called()


def test_no_wiki_sections_and_no_lookups_by_default(
    ws: tuple[MagicMock, dict[str, str]], no_gh_calls: MagicMock
) -> None:
    ctx = _command_ctx(ws)
    result = _run_create(ctx, answer="y\n")
    assert result.exit_code == 0, result.output  # type: ignore[attr-defined]
    assert ctx.github_ops.create_pr.call_args.kwargs["body"] == "Body"
    assert "reviewers" not in result.output.lower()  # type: ignore[attr-defined]
    no_gh_calls.assert_not_called()


@needs_quire
def test_wiki_notes_shown_before_prompt_and_use_live_authors(
    ws: tuple[MagicMock, dict[str, str]], no_gh_calls: MagicMock
) -> None:
    ctx = _command_ctx(ws)
    api = ctx.git_ops.repos_dir / "api"
    # The wiki says only Ada wrote up.py; git says Ada and Bob. store.py: only Bob.
    (api / "store.py").write_text("1\n")
    _git(api, "add", "store.py")
    _git(api, "commit", "-qm", "store", name="Bob Ng", email="bobng@example.com")
    page = ctx.config_manager.workspace_root / ".workspace" / "wiki" / "concepts" / "api"
    (page / "session-store.md").write_text(
        "---\ntitle: Session store\nrepo: api\nsummary: s\nsources:\n  - store.py\n"
        "authors:\n  - Ada Lovelace\n---\n"
    )
    ctx.git_ops.changed_files_not_in_base.return_value = ["up.py", "store.py"]

    result = _run_create(ctx, "--wiki-notes", answer="y\n")

    assert result.exit_code == 0, result.output  # type: ignore[attr-defined]
    out = result.output  # type: ignore[attr-defined]
    risk = "### Knowledge risk\n- Only Bob Ng has worked on Session store recently."
    assert risk in out
    assert out.index(risk) < out.index("Proceed with PR creation?")
    assert "Only Ada" not in out
    body = ctx.github_ops.create_pr.call_args.kwargs["body"]
    assert body == f"Body\n\n{risk}"
    no_gh_calls.assert_not_called()


@needs_quire
def test_wiki_notes_without_wiki_says_so(
    ws: tuple[MagicMock, dict[str, str]], tmp_path: Path, no_gh_calls: MagicMock
) -> None:
    ctx = _command_ctx(ws)
    ctx.config_manager.workspace_root = tmp_path / "nowhere"
    result = _run_create(ctx, "--wiki-notes")
    assert "No wiki notes: run `gitweave wiki build` first." in result.output  # type: ignore[attr-defined]


@needs_quire
def test_reviewers_auto_looks_up_reviewers(
    ws: tuple[MagicMock, dict[str, str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = _command_ctx(ws)
    _, shas = ws
    monkeypatch.setattr("gitweave.integrations.reviewers.run_gh", _gh(shas, me="ada-l"))
    result = _run_create(ctx, "--reviewers", "auto")
    assert "api: Will request reviews from bobng" in result.output  # type: ignore[attr-defined]
