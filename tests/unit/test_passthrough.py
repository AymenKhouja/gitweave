"""Unit tests for git pass-through feature.

Tests cover git binary discovery, command classification (destructive /
interactive), the GitWeaveGroup dynamic command creation, workspace
detection helpers, passthrough summary formatting, and the
``run_git_in_repos`` execution engine.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import click
import pytest
from gitweave.cli import GitWeaveGroup, _find_workspace_root_fast, _is_inside_repo
from gitweave.cli.helpers import (
    is_destructive_command,
    is_interactive_command,
    print_passthrough_summary,
    run_git_in_repos,
)
from gitweave.core.exceptions import GitBinaryNotFoundError
from gitweave.core.types import PassthroughResult
from gitweave.git.operations import find_real_git, get_real_git

if TYPE_CHECKING:
    from rich.console import Console


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture(autouse=True)
def _reset_git_cache() -> None:
    """Reset the cached git binary path between tests."""
    import gitweave.git.operations as ops

    ops._real_git_path = None


@pytest.fixture()
def rich_console() -> Console:
    """Create a Rich Console that captures output to a string buffer."""
    from rich.console import Console

    return Console(file=None, force_terminal=False, width=120)


# =============================================================================
# TestGitDiscovery
# =============================================================================


@pytest.mark.unit
class TestGitDiscovery:
    """Tests for ``find_real_git`` and ``get_real_git`` functions."""

    def test_find_real_git_returns_valid_path(self) -> None:
        """find_real_git() returns a valid path when git is on PATH."""
        result = find_real_git()

        assert result is not None
        assert Path(result).is_file()

    def test_find_real_git_skips_gitweave_itself(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """find_real_git() skips candidates that resolve to the same path as sys.argv[0]."""
        # Create a fake "git" that resolves to the same path as argv[0]
        fake_bin = tmp_path / "bin"
        fake_bin.mkdir()
        fake_git = fake_bin / "git"
        fake_git.write_text("#!/bin/sh\n")
        fake_git.chmod(0o755)

        # Make sys.argv[0] resolve to the same real path as our fake git
        monkeypatch.setattr("sys.argv", [str(fake_git)])
        monkeypatch.setenv("PATH", str(fake_bin))
        monkeypatch.delenv("GITWEAVE_GIT_PATH", raising=False)

        with pytest.raises(GitBinaryNotFoundError):
            find_real_git()

    def test_find_real_git_raises_when_no_git_found(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """find_real_git() raises GitBinaryNotFoundError when PATH is empty."""
        monkeypatch.setenv("PATH", "")
        monkeypatch.delenv("GITWEAVE_GIT_PATH", raising=False)

        with pytest.raises(GitBinaryNotFoundError):
            find_real_git()

    def test_get_real_git_caches_result(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """get_real_git() caches the result, calling find_real_git only once."""
        call_count = 0
        original_find = find_real_git

        def counting_find() -> str:
            nonlocal call_count
            call_count += 1
            return original_find()

        monkeypatch.setattr("gitweave.git.operations.find_real_git", counting_find)

        first = get_real_git()
        second = get_real_git()

        assert first == second
        assert call_count == 1

    def test_gitweave_git_path_env_overrides_path_scanning(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """GITWEAVE_GIT_PATH env var overrides PATH scanning."""
        fake_git = tmp_path / "my-git"
        fake_git.write_text("#!/bin/sh\n")
        fake_git.chmod(0o755)

        monkeypatch.setenv("GITWEAVE_GIT_PATH", str(fake_git))

        result = find_real_git()
        assert result == str(fake_git)


# =============================================================================
# TestDestructiveCommand
# =============================================================================


@pytest.mark.unit
class TestDestructiveCommand:
    """Tests for ``is_destructive_command`` helper."""

    @pytest.mark.parametrize(
        ("git_args", "expected"),
        [
            (["reset", "--hard"], True),
            (["clean", "-f"], True),
            (["clean", "-fd"], True),
            (["push", "--force"], True),
            (["push", "-f"], True),
            (["checkout", "."], True),
            (["restore", "."], True),
            (["branch", "-D"], True),
            # Extra arguments still match
            (["reset", "--hard", "HEAD~1"], True),
            # Order-independent
            (["--hard", "reset"], True),
            # Safe commands
            (["log"], False),
            (["status"], False),
            (["push"], False),
            (["diff"], False),
            (["branch"], False),
            (["checkout", "main"], False),
            # Empty args
            ([], False),
        ],
        ids=[
            "reset-hard",
            "clean-f",
            "clean-fd",
            "push-force",
            "push-f",
            "checkout-dot",
            "restore-dot",
            "branch-D",
            "reset-hard-extra-args",
            "order-independent-hard-reset",
            "safe-log",
            "safe-status",
            "safe-push",
            "safe-diff",
            "safe-branch",
            "safe-checkout-main",
            "empty-args",
        ],
    )
    def test_destructive_detection(self, git_args: list[str], expected: bool) -> None:
        """Verify destructive command detection for various inputs."""
        assert is_destructive_command(git_args) is expected


# =============================================================================
# TestInteractiveCommand
# =============================================================================


@pytest.mark.unit
class TestInteractiveCommand:
    """Tests for ``is_interactive_command`` helper."""

    @pytest.mark.parametrize(
        ("git_args", "expected"),
        [
            # Interactive flags
            (["-i"], True),
            (["--interactive"], True),
            (["-p"], True),
            (["--patch"], True),
            # Interactive commands
            (["mergetool"], True),
            (["citool"], True),
            (["gui"], True),
            # Combined
            (["rebase", "-i", "HEAD~3"], True),
            (["add", "--patch"], True),
            # Non-interactive
            (["log"], False),
            (["rebase", "main"], False),
            (["status"], False),
            ([], False),
        ],
        ids=[
            "flag-i",
            "flag-interactive",
            "flag-p",
            "flag-patch",
            "cmd-mergetool",
            "cmd-citool",
            "cmd-gui",
            "combined-rebase-i",
            "combined-add-patch",
            "non-interactive-log",
            "non-interactive-rebase-main",
            "non-interactive-status",
            "empty-args",
        ],
    )
    def test_interactive_detection(self, git_args: list[str], expected: bool) -> None:
        """Verify interactive command detection for various inputs."""
        assert is_interactive_command(git_args) is expected


# =============================================================================
# TestGitWeaveGroup
# =============================================================================


@pytest.mark.unit
class TestGitWeaveGroup:
    """Tests for the custom ``GitWeaveGroup`` Click group."""

    def _make_group(self) -> GitWeaveGroup:
        """Create a GitWeaveGroup with a known built-in command."""
        grp = GitWeaveGroup(name="test")

        @click.command("status")
        def _status() -> None:
            pass

        grp.add_command(_status)
        return grp

    def test_get_command_returns_builtin(self) -> None:
        """get_command() returns built-in command for known names."""
        grp = self._make_group()
        ctx = click.Context(grp)
        cmd = grp.get_command(ctx, "status")

        assert cmd is not None
        assert cmd.name == "status"

    def test_get_command_returns_dynamic_for_unknown(self) -> None:
        """get_command() returns a dynamic command for unknown names."""
        grp = self._make_group()
        ctx = click.Context(grp)
        cmd = grp.get_command(ctx, "stash")

        assert cmd is not None
        assert cmd.name == "stash"

    def test_dynamic_command_has_correct_context_settings(self) -> None:
        """Dynamic command has ignore_unknown_options and allow_extra_args."""
        grp = self._make_group()
        ctx = click.Context(grp)
        cmd = grp.get_command(ctx, "log")

        assert cmd is not None
        assert cmd.context_settings.get("ignore_unknown_options") is True
        assert cmd.context_settings.get("allow_extra_args") is True

    def test_format_help_includes_passthrough_section(self) -> None:
        """format_help() includes 'Git Pass-Through' in output."""
        grp = self._make_group()
        ctx = click.Context(grp)
        formatter = click.HelpFormatter()
        grp.format_help(ctx, formatter)
        help_text = formatter.getvalue()

        assert "Git Pass-Through" in help_text


# =============================================================================
# TestWorkspaceDetection
# =============================================================================


@pytest.mark.unit
class TestWorkspaceDetection:
    """Tests for ``_find_workspace_root_fast`` and ``_is_inside_repo``."""

    def test_find_workspace_root_in_current_dir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_find_workspace_root_fast() finds .workspace/ in current dir."""
        (tmp_path / ".workspace").mkdir()
        monkeypatch.chdir(tmp_path)

        result = _find_workspace_root_fast()
        assert result == tmp_path

    def test_find_workspace_root_in_parent_dir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_find_workspace_root_fast() finds .workspace/ in parent dir."""
        (tmp_path / ".workspace").mkdir()
        child = tmp_path / "subdir"
        child.mkdir()
        monkeypatch.chdir(child)

        result = _find_workspace_root_fast()
        assert result == tmp_path

    def test_find_workspace_root_returns_none_when_not_found(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_find_workspace_root_fast() returns None when no .workspace/ found."""
        monkeypatch.chdir(tmp_path)

        result = _find_workspace_root_fast()
        assert result is None

    def test_is_inside_repo_returns_true(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_is_inside_repo() returns True when cwd is workspace/repos/repo-a/."""
        workspace = tmp_path / "ws"
        repo_dir = workspace / "repos" / "repo-a"
        repo_dir.mkdir(parents=True)
        monkeypatch.chdir(repo_dir)

        assert _is_inside_repo(workspace) is True

    def test_is_inside_repo_deep_subdir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_is_inside_repo() returns True for workspace/repos/repo-a/src/deep/."""
        workspace = tmp_path / "ws"
        deep_dir = workspace / "repos" / "repo-a" / "src" / "deep"
        deep_dir.mkdir(parents=True)
        monkeypatch.chdir(deep_dir)

        assert _is_inside_repo(workspace) is True

    def test_is_inside_repo_at_workspace_root(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_is_inside_repo() returns False when cwd is workspace root."""
        workspace = tmp_path / "ws"
        workspace.mkdir(parents=True)
        (workspace / "repos").mkdir()
        monkeypatch.chdir(workspace)

        assert _is_inside_repo(workspace) is False

    def test_is_inside_repo_at_repos_dir(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """_is_inside_repo() returns False when cwd is workspace/repos/."""
        workspace = tmp_path / "ws"
        repos_dir = workspace / "repos"
        repos_dir.mkdir(parents=True)
        monkeypatch.chdir(repos_dir)

        # cwd == repos_dir, relative_to gives Path('.') which has 0 parts
        assert _is_inside_repo(workspace) is False


# =============================================================================
# TestPassthroughSummary
# =============================================================================


@pytest.mark.unit
class TestPassthroughSummary:
    """Tests for ``print_passthrough_summary``."""

    def _make_console(self) -> Console:
        """Create a console that writes to an in-memory string."""
        import io

        from rich.console import Console

        return Console(file=io.StringIO(), width=120, force_terminal=False)

    @patch("gitweave.cli.helpers.subprocess.run")
    def test_tty_output_with_brackets_is_shown_literally(
        self, mock_run: MagicMock, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A commit subject like "[WIP] x[/b]" must not be parsed as Rich markup."""
        mock_run.return_value = subprocess.CompletedProcess(
            args=["git", "log"],
            returncode=0,
            stdout="[WIP] x[/b] :bug:\n\x1b[31m-\treturn 1;\x1b[m\n" + "y" * 150 + "\n",
            stderr="50%\rdone [/i]\n",
        )
        (tmp_path / "repo-a").mkdir()
        console = self._make_console()

        run_git_in_repos(
            git_binary="/usr/bin/git",
            git_args=["log"],
            repos=["repo-a"],
            repos_dir=tmp_path,
            console=console,
            is_tty=True,
        )

        output = console.file.getvalue()  # type: ignore[attr-defined]
        # Git's bytes come through untouched: markup, emoji codes, ANSI + tabs,
        # carriage returns, and long lines without an inserted break
        assert "[WIP] x[/b] :bug:\n\x1b[31m-\treturn 1;\x1b[m\n" + "y" * 150 + "\n" in output
        # stderr goes to stderr, like plain git
        assert "50%\rdone [/i]\n" not in output
        assert capsys.readouterr().err == "50%\rdone [/i]\n"

    def test_stderr_with_brackets_is_shown_literally(self) -> None:
        """Git stderr like "x[/b]" must not be parsed as Rich markup."""
        console = self._make_console()
        results = [
            PassthroughResult(
                repo_name="repo-a", returncode=128, stdout="", stderr="bad object x[/b] y[i]z"
            ),
        ]

        assert print_passthrough_summary(results, console) == 1
        assert "x[/b] y[i]z" in console.file.getvalue()  # type: ignore[attr-defined]

    def test_all_repos_succeed_returns_zero(self) -> None:
        """All repos succeed (returncode 0) -> returns 0."""
        console = self._make_console()
        results = [
            PassthroughResult(repo_name="repo-a", returncode=0, stdout="ok", stderr=""),
            PassthroughResult(repo_name="repo-b", returncode=0, stdout="ok", stderr=""),
        ]

        assert print_passthrough_summary(results, console) == 0

    def test_one_repo_fails_returns_one(self) -> None:
        """One repo fails -> returns 1."""
        console = self._make_console()
        results = [
            PassthroughResult(repo_name="repo-a", returncode=0, stdout="ok", stderr=""),
            PassthroughResult(repo_name="repo-b", returncode=1, stdout="", stderr="error"),
        ]

        assert print_passthrough_summary(results, console) == 1

    def test_all_repos_fail_returns_one(self) -> None:
        """All repos fail -> returns 1."""
        console = self._make_console()
        results = [
            PassthroughResult(repo_name="repo-a", returncode=128, stdout="", stderr="fatal"),
            PassthroughResult(repo_name="repo-b", returncode=1, stdout="", stderr="error"),
        ]

        assert print_passthrough_summary(results, console) == 1

    def test_empty_results_returns_zero(self) -> None:
        """Empty results list -> returns 0."""
        console = self._make_console()

        assert print_passthrough_summary([], console) == 0


# =============================================================================
# TestRunGitInRepos
# =============================================================================


@pytest.mark.unit
class TestRunGitInRepos:
    """Tests for ``run_git_in_repos`` execution engine."""

    def _make_console(self) -> Console:
        """Create a console that writes to an in-memory string."""
        import io

        from rich.console import Console

        return Console(file=io.StringIO(), width=120, force_terminal=False)

    @patch("gitweave.cli.helpers.subprocess.run")
    def test_tty_mode_adds_color_and_headers(
        self,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        """TTY mode (is_tty=True) forces color.ui=always and prints [repo-name] headers."""
        mock_run.return_value = subprocess.CompletedProcess(
            args=["git", "-c", "color.ui=always", "log"],
            returncode=0,
            stdout="commit abc\n",
            stderr="",
        )

        console = self._make_console()
        # Track calls to console.print to verify the repo header is printed
        print_calls: list[str] = []
        original_print = console.print

        def tracking_print(*args: object, **kwargs: object) -> None:
            print_calls.append(str(args[0]) if args else "")
            original_print(*args, **kwargs)

        console.print = tracking_print  # type: ignore[assignment]

        repos_dir = tmp_path / "repos"
        (repos_dir / "repo-a").mkdir(parents=True)

        results = run_git_in_repos(
            git_binary="/usr/bin/git",
            git_args=["log"],
            repos=["repo-a"],
            repos_dir=repos_dir,
            console=console,
            interactive=False,
            is_tty=True,
        )

        assert len(results) == 1
        assert results[0].repo_name == "repo-a"
        assert results[0].returncode == 0

        # Verify subprocess was called with -c color.ui=always
        call_args = mock_run.call_args
        cmd = call_args[0][0]
        assert "color.ui=always" in cmd

        # Verify console.print was called with a header containing the repo name
        assert any("repo-a" in call for call in print_calls)

    @patch("gitweave.cli.helpers.subprocess.run")
    def test_pipe_mode_labels_each_repo_when_several(
        self,
        mock_run: MagicMock,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """Piped output across several repos starts each repo's output with a plain label."""
        mock_run.return_value = subprocess.CompletedProcess(
            args=["git", "log"], returncode=0, stdout="commit abc\n", stderr=""
        )
        repos_dir = tmp_path / "repos"
        (repos_dir / "repo-a").mkdir(parents=True)
        (repos_dir / "repo-b").mkdir(parents=True)

        run_git_in_repos(
            git_binary="/usr/bin/git",
            git_args=["log"],
            repos=["repo-a", "repo-b"],
            repos_dir=repos_dir,
            console=self._make_console(),
            interactive=False,
            is_tty=False,
        )

        assert capsys.readouterr().out == "[repo-a]\ncommit abc\n[repo-b]\ncommit abc\n"

        run_git_in_repos(
            git_binary="/usr/bin/git",
            git_args=["log"],
            repos=["repo-a", "repo-b"],
            repos_dir=repos_dir,
            console=self._make_console(),
            interactive=False,
            is_tty=False,
            label=False,
        )

        assert capsys.readouterr().out == "commit abc\ncommit abc\n"

    @patch("gitweave.cli.helpers.subprocess.run")
    def test_pipe_mode_no_headers_no_color(
        self,
        mock_run: MagicMock,
        tmp_path: Path,
    ) -> None:
        """Pipe mode (is_tty=False) has no forced colour and writes raw stdout."""
        mock_run.return_value = subprocess.CompletedProcess(
            args=["git", "log"],
            returncode=0,
            stdout="commit abc\n",
            stderr="",
        )

        console = self._make_console()
        repos_dir = tmp_path / "repos"
        (repos_dir / "repo-a").mkdir(parents=True)

        results = run_git_in_repos(
            git_binary="/usr/bin/git",
            git_args=["log"],
            repos=["repo-a"],
            repos_dir=repos_dir,
            console=console,
            interactive=False,
            is_tty=False,
        )

        assert len(results) == 1
        assert results[0].stdout == "commit abc\n"

        # Verify subprocess was called without forced color
        call_args = mock_run.call_args
        cmd = call_args[0][0]
        assert "color.ui=always" not in cmd
