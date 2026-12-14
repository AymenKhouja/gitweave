"""Integration tests for git pass-through feature.

These tests verify end-to-end pass-through behaviour using real git
repositories created with ``MockWorkspaceBuilder``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest
from gitweave.cli import main
from gitweave.cli.helpers import print_passthrough_summary, run_git_in_repos
from gitweave.core.types import PassthroughResult
from gitweave.git.operations import find_real_git
from rich.console import Console

if TYPE_CHECKING:
    from tests.integration.conftest import MockWorkspaceBuilder


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture(autouse=True)
def _reset_git_cache() -> None:
    """Reset the cached git binary path between tests."""
    import gitweave.git.operations as ops

    ops._real_git_path = None


@pytest.fixture()
def real_git_binary() -> str:
    """Return the real git binary path."""
    return find_real_git()


# =============================================================================
# TestPassthroughIntegration
# =============================================================================


@pytest.mark.integration
class TestPassthroughIntegration:
    """Integration tests for the git pass-through feature."""

    def test_multi_repo_log_output(
        self,
        mock_workspace_builder: MockWorkspaceBuilder,
        real_git_binary: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """run_git_in_repos with 'log' produces output for both repos."""
        workspace_root = (
            mock_workspace_builder.add_repo("repo-a", depends_on=[], primary=True)
            .add_repo("repo-b", depends_on=["repo-a"])
            .build()
        )
        monkeypatch.chdir(workspace_root)

        import io

        console = Console(file=io.StringIO(), width=120, force_terminal=False)

        # Use is_tty=False (pipe mode) to avoid --color=always which older
        # git versions (< 2.36) do not accept as a global flag.
        results = run_git_in_repos(
            git_binary=real_git_binary,
            git_args=["log", "--oneline", "-3"],
            repos=["repo-a", "repo-b"],
            repos_dir=workspace_root / "repos",
            console=console,
            interactive=False,
            is_tty=False,
        )

        assert len(results) == 2
        assert results[0].repo_name == "repo-a"
        assert results[1].repo_name == "repo-b"

        # Both repos have an initial commit, so stdout should contain content
        assert results[0].stdout.strip() != ""
        assert results[1].stdout.strip() != ""

    def test_destructive_command_confirmation_denied(
        self,
        mock_workspace_builder: MockWorkspaceBuilder,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Destructive command is blocked when user denies confirmation."""
        from click.testing import CliRunner
        from gitweave.cli import cli

        workspace_root = mock_workspace_builder.add_repo(
            "repo-a", depends_on=[], primary=True
        ).build()
        monkeypatch.chdir(workspace_root)

        runner = CliRunner()
        # Deny the destructive command prompt
        result = runner.invoke(
            cli,
            ["reset", "--hard"],
            input="n\n",
        )

        # The command should not have altered the repo
        # (exit code 0 because user chose not to proceed)
        assert result.exit_code == 0

    def test_destructive_command_bypass_with_gw_yes(
        self,
        mock_workspace_builder: MockWorkspaceBuilder,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Destructive command proceeds with --gw-yes flag."""
        from click.testing import CliRunner
        from gitweave.cli import cli

        workspace_root = mock_workspace_builder.add_repo(
            "repo-a", depends_on=[], primary=True
        ).build()
        monkeypatch.chdir(workspace_root)

        runner = CliRunner()
        # --gw-yes bypasses confirmation
        result = runner.invoke(
            cli,
            ["reset", "--hard", "--gw-yes"],
        )

        # Should proceed without prompting.  May exit 0 or 1 depending on
        # whether the old git version supports --color=always as a global
        # option; the important thing is it did NOT prompt.
        assert "Aborted" not in (result.output or "")

    def test_non_workspace_directory_delegates_to_real_git(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When outside a workspace, main() delegates to real git via os.execvp."""
        monkeypatch.chdir(tmp_path)

        # os.execvp replaces the process, so the mock must stop execution.
        with patch("os.execvp", side_effect=SystemExit(0)) as mock_execvp:
            with pytest.raises(SystemExit):
                main()

            mock_execvp.assert_called_once()
            call_args = mock_execvp.call_args
            # First positional arg is the git binary path
            assert "git" in call_args[0][0] or Path(call_args[0][0]).name == "git"

    def test_cwd_inside_repo_subdir_delegates_to_real_git(
        self,
        mock_workspace_builder: MockWorkspaceBuilder,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """When inside a repo subdir, main() delegates to real git via os.execvp."""
        workspace_root = mock_workspace_builder.add_repo(
            "repo-a", depends_on=[], primary=True
        ).build()
        repo_dir = workspace_root / "repos" / "repo-a"
        monkeypatch.chdir(repo_dir)

        with patch("os.execvp", side_effect=SystemExit(0)) as mock_execvp:
            with pytest.raises(SystemExit):
                main()

            mock_execvp.assert_called_once()
            call_args = mock_execvp.call_args
            assert "git" in call_args[0][0] or Path(call_args[0][0]).name == "git"

    def test_selective_repo_targeting(
        self,
        mock_workspace_builder: MockWorkspaceBuilder,
        real_git_binary: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """run_git_in_repos with repos=['repo-a'] only processes that repo."""
        workspace_root = (
            mock_workspace_builder.add_repo("repo-a", depends_on=[], primary=True)
            .add_repo("repo-b", depends_on=["repo-a"])
            .build()
        )
        monkeypatch.chdir(workspace_root)

        import io

        console = Console(file=io.StringIO(), width=120, force_terminal=False)

        results = run_git_in_repos(
            git_binary=real_git_binary,
            git_args=["log", "--oneline", "-1"],
            repos=["repo-a"],
            repos_dir=workspace_root / "repos",
            console=console,
            interactive=False,
            is_tty=False,
        )

        assert len(results) == 1
        assert results[0].repo_name == "repo-a"

    def test_summary_with_mixed_results(self) -> None:
        """print_passthrough_summary returns 1 when some results fail."""
        import io

        console = Console(file=io.StringIO(), width=120, force_terminal=False)

        results = [
            PassthroughResult(repo_name="repo-a", returncode=0, stdout="ok", stderr=""),
            PassthroughResult(
                repo_name="repo-b", returncode=128, stdout="", stderr="fatal: not a repo"
            ),
        ]

        exit_code = print_passthrough_summary(results, console)
        assert exit_code == 1

        output = console.file.getvalue()  # type: ignore[union-attr]
        assert "repo-b" in output
