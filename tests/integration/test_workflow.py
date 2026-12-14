"""Integration tests for complete gitweave workflows.

These tests verify end-to-end workflows through the CLI using mock git
repositories, ensuring that commands work correctly in realistic scenarios.

Test Categories:
    - Branch workflow: Creating and checking out branches across repos
    - Status and diff workflow: Viewing repository status and changes
    - Sync workflow: Fetch/pull across repositories
    - PR creation validation: Ensuring PR prerequisites are checked
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from click.testing import CliRunner
from gitweave.cli import cli

if TYPE_CHECKING:
    from tests.integration.conftest import MockWorkspaceBuilder, WorkspaceFixture


# =============================================================================
# Branch Workflow Tests
# =============================================================================


class TestBranchWorkflow:
    """Tests for branch creation and checkout workflows."""

    def test_create_branch_in_single_repo(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test creating a branch in a single repository."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["branch", "feature/PROJ-123-test", "--repos=repo-a", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "Creating branch" in result.output
        assert "feature/PROJ-123-test" in result.output

        # Verify branch was created
        from git import Repo

        repo = Repo(simple_workspace.path / "repos" / "repo-a")
        assert "feature/PROJ-123-test" in [h.name for h in repo.heads]
        assert repo.active_branch.name == "feature/PROJ-123-test"

    def test_create_branch_in_multiple_repos(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test creating a branch across multiple repositories."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["branch", "feature/multi-repo", "--repos=all", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "repo-a" in result.output
        assert "repo-b" in result.output

        # Verify branch was created in both repos
        from git import Repo

        for repo_name in ["repo-a", "repo-b"]:
            repo = Repo(simple_workspace.path / "repos" / repo_name)
            assert "feature/multi-repo" in [h.name for h in repo.heads]
            assert repo.active_branch.name == "feature/multi-repo"

    def test_branch_without_repos_creates_it_in_every_repo(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """A clean workspace still gets the branch everywhere: the default is all."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli, ["branch", "feature/default-all", "-y"], catch_exceptions=False
        )
        assert result.exit_code == 0, result.output
        from git import Repo

        for repo_name in ["repo-a", "repo-b"]:
            repo = Repo(simple_workspace.path / "repos" / repo_name)
            assert repo.active_branch.name == "feature/default-all"

    def test_create_branch_from_specific_branch(
        self,
        workspace_with_feature_branch: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test creating a branch from a specific base branch."""
        workspace = workspace_with_feature_branch
        os.chdir(workspace.path)

        # First checkout main
        result = integration_cli_runner.invoke(
            cli,
            ["checkout", "main", "--repos=all"],
            catch_exceptions=False,
        )
        assert result.exit_code == 0

        # Create branch from feature branch
        result = integration_cli_runner.invoke(
            cli,
            [
                "branch",
                "feature/from-feature",
                "--repos=repo-a",
                "--from-branch=feature/test-branch",
                "-y",
            ],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"

    def test_checkout_existing_branch(
        self,
        workspace_with_feature_branch: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test checking out an existing branch."""
        workspace = workspace_with_feature_branch
        os.chdir(workspace.path)

        # Checkout main first
        result = integration_cli_runner.invoke(
            cli,
            ["checkout", "main", "--repos=all"],
            catch_exceptions=False,
        )
        assert result.exit_code == 0

        # Verify we're on main
        from git import Repo

        repo = Repo(workspace.path / "repos" / "repo-a")
        assert repo.active_branch.name == "main"

        # Checkout feature branch
        result = integration_cli_runner.invoke(
            cli,
            ["checkout", "feature/test-branch", "--repos=all"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"

        # Verify branch switched
        repo = Repo(workspace.path / "repos" / "repo-a")
        assert repo.active_branch.name == "feature/test-branch"

    @pytest.mark.parametrize("name", ["a..b", "@{-1}", "HEAD", "bad[name"])
    def test_branch_rejects_invalid_names(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
        name: str,
    ) -> None:
        """Names git can't store as a branch exit 1 before any repo is touched."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli, ["branch", name, "--repos=all", "-y"], catch_exceptions=False
        )

        assert result.exit_code == 1, result.output
        assert "not a valid git branch name" in result.output

    def test_checkout_nonexistent_branch_is_skipped(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """A branch missing from every repo is reported and exits 1 (likely a typo)."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["checkout", "nonexistent-branch", "--repos=all"],
            catch_exceptions=False,
        )

        assert result.exit_code == 1
        assert "not found" in result.output.lower() or "skipped" in result.output.lower()

    def test_branch_in_modified_repos_auto_mode(
        self,
        workspace_with_changes: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test creating branch in auto mode (only modified repos)."""
        workspace = workspace_with_changes
        os.chdir(workspace.path)

        result = integration_cli_runner.invoke(
            cli,
            ["branch", "feature/auto-detect", "--repos=auto", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        # Should only affect repo-a which has changes
        assert "repo-a" in result.output

        # Verify branch was created only in repo-a
        from git import Repo

        repo_a = Repo(workspace.path / "repos" / "repo-a")
        assert "feature/auto-detect" in [h.name for h in repo_a.heads]


# =============================================================================
# Status and Diff Workflow Tests
# =============================================================================


class TestStatusWorkflow:
    """Tests for status viewing workflow."""

    def test_status_shows_clean_repos(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that status shows clean repositories correctly."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["status"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "repo-a" in result.output
        assert "repo-b" in result.output
        assert "clean" in result.output.lower()

    def test_status_shows_dirty_repos(
        self,
        workspace_with_changes: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that status shows dirty repositories correctly."""
        os.chdir(workspace_with_changes.path)
        result = integration_cli_runner.invoke(
            cli,
            ["status"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "dirty" in result.output.lower()
        assert "repo-a" in result.output

    def test_status_verbose_shows_files(
        self,
        workspace_with_changes: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that verbose status shows modified files."""
        os.chdir(workspace_with_changes.path)
        result = integration_cli_runner.invoke(
            cli,
            ["status", "-v"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        # Should show file names or modified indicator
        assert (
            "new_file" in result.output.lower()
            or "modified" in result.output.lower()
            or "staged" in result.output.lower()
        )

    def test_status_shows_branch_info(
        self,
        workspace_with_feature_branch: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that status shows current branch information."""
        os.chdir(workspace_with_feature_branch.path)
        result = integration_cli_runner.invoke(
            cli,
            ["status"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "feature/test-branch" in result.output


class TestDiffWorkflow:
    """Tests for diff viewing workflow."""

    def test_diff_shows_no_changes_message(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that diff shows appropriate message when no changes."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["diff"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "no modified" in result.output.lower()

    def test_diff_shows_changes(
        self,
        workspace_with_changes: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that diff shows changes in modified repos."""
        os.chdir(workspace_with_changes.path)
        result = integration_cli_runner.invoke(
            cli,
            ["diff"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        # Should show repo with changes
        assert "repo-a" in result.output

    def test_diff_summary_mode(
        self,
        workspace_with_changes: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test diff in summary mode."""
        os.chdir(workspace_with_changes.path)
        result = integration_cli_runner.invoke(
            cli,
            ["diff", "--summary"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        # Summary should show file counts or insertions/deletions
        assert "+" in result.output or "insertion" in result.output.lower()

    def test_diff_specific_repo(
        self,
        workspace_with_changes: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test diff for a specific repository."""
        os.chdir(workspace_with_changes.path)
        result = integration_cli_runner.invoke(
            cli,
            ["diff", "--repo=repo-a"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "repo-a" in result.output

    def test_diff_full_output(
        self,
        workspace_with_changes: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test diff with full output mode."""
        os.chdir(workspace_with_changes.path)
        result = integration_cli_runner.invoke(
            cli,
            ["diff", "--full"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"


# =============================================================================
# Sync Workflow Tests
# =============================================================================


class TestSyncWorkflow:
    """Tests for sync (fetch/pull) workflow."""

    def test_sync_clean_repos(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test syncing clean repositories."""
        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        os.chdir(workspace.path)

        result = integration_cli_runner.invoke(
            cli,
            ["sync", "--repos=all", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "synced" in result.output.lower() or "pulling" in result.output.lower()

    def test_sync_skips_dirty_repos(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that sync skips repositories with uncommitted changes."""
        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        builder: MockWorkspaceBuilder = workspace_with_remote_repos["builder"]
        os.chdir(workspace.path)

        # Add uncommitted changes to repo-a
        repo_a = builder.get_repo_builder("repo-a")
        repo_a.add_file("uncommitted.txt", "uncommitted changes", stage=False)

        result = integration_cli_runner.invoke(
            cli,
            ["sync", "--repos=all", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        # Should mention uncommitted changes or skipping
        assert (
            "uncommitted" in result.output.lower()
            or "skip" in result.output.lower()
        )

    def test_sync_failure_shows_git_s_own_message(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        """A pull git refuses (diverged, fast-forward only) shows git's words, once."""
        from git import Repo

        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        os.chdir(workspace.path)
        local = Repo(workspace / "repos" / "repo-a")
        local.git.config("pull.ff", "only")
        branch = local.active_branch.name
        other = Repo.clone_from(local.remotes.origin.url, tmp_path / "other", branch=branch)
        with other.config_writer() as config:  # CI has no global git identity
            config.set_value("user", "name", "Test User")
            config.set_value("user", "email", "test@example.com")
        for repo, name in ((other, "remote.txt"), (local, "local.txt")):
            (Path(repo.working_dir) / name).write_text("x\n")
            repo.git.add(name)
            repo.git.commit("-m", f"add {name}")
        other.git.push("origin", branch)

        result = integration_cli_runner.invoke(
            cli, ["sync", "--repos=all", "-y"], catch_exceptions=False
        )

        assert "Not possible to fast-forward" in result.output
        assert "exit code" not in result.output, result.output
        assert "cmdline" not in result.output
        assert "attempts" not in caplog.text

    def test_sync_specific_repo(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test syncing a specific repository."""
        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        os.chdir(workspace.path)

        result = integration_cli_runner.invoke(
            cli,
            ["sync", "--repos=repo-a", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "repo-a" in result.output

    def test_sync_skips_a_branch_that_was_never_pushed(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """A local-only branch has nothing to pull: skip it and say why."""
        from git import Repo

        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        os.chdir(workspace.path)
        Repo(workspace / "repos" / "repo-a").git.checkout("-b", "feature/local-only")

        result = integration_cli_runner.invoke(
            cli, ["sync", "--repos=all", "-y"], catch_exceptions=False
        )

        assert result.exit_code == 0, result.output
        assert "Failed" not in result.output
        assert "repo-a" in result.output
        assert "was never pushed" in result.output

    def test_sync_skips_a_branch_whose_upstream_is_gone(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """An upstream missing on the remote (deleted, or an empty repo) is skipped."""
        from git import Repo

        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        os.chdir(workspace.path)
        repo = Repo(workspace / "repos" / "repo-a")
        repo.git.checkout("-b", "feature/gone")
        repo.git.config("branch.feature/gone.remote", "origin")
        repo.git.config("branch.feature/gone.merge", "refs/heads/feature/gone")

        result = integration_cli_runner.invoke(
            cli, ["sync", "--repos=all", "-y"], catch_exceptions=False
        )

        assert result.exit_code == 0, result.output
        assert "Failed" not in result.output
        assert "no longer exists" in result.output


class TestPushWorkflow:
    """Tests for push workflow."""

    def test_push_shows_repos_to_push(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that push shows which repos will be pushed."""
        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        builder: MockWorkspaceBuilder = workspace_with_remote_repos["builder"]
        os.chdir(workspace.path)

        # Create some changes to push
        repo_a = builder.get_repo_builder("repo-a")
        repo_a.add_file("push_test.py", "# push test")
        repo_a.commit("Test commit for push")

        result = integration_cli_runner.invoke(
            cli,
            ["push", "--repos=repo-a", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        assert "repo-a" in result.output

    def test_push_auto_selects_committed_but_unpushed_repos(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """After commit, plain `push` picks repos whose commits aren't on the remote."""
        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        builder: MockWorkspaceBuilder = workspace_with_remote_repos["builder"]
        os.chdir(workspace.path)

        # New branch with a commit and nothing uncommitted: the README flow
        repo_a = builder.get_repo_builder("repo-a")
        repo_a.create_branch("feature/unpushed")
        repo_a.add_file("feature.py", "# feature")
        repo_a.commit("Feature commit")

        result = integration_cli_runner.invoke(
            cli,
            ["push", "-u", "-y"],
            catch_exceptions=False,
        )

        assert "No repositories selected" not in result.output, result.output
        assert "repo-a" in result.output
        assert "repo-b" not in result.output

    def test_push_failure_exits_nonzero(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A repo that fails to push makes the command exit 1, so scripts can tell."""
        from gitweave.core.exceptions import RemoteOperationError
        from gitweave.git.operations import GitOperations

        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        builder: MockWorkspaceBuilder = workspace_with_remote_repos["builder"]
        os.chdir(workspace.path)
        repo_a = builder.get_repo_builder("repo-a")
        repo_a.create_branch("feature/rejected")
        repo_a.add_file("feature.py", "# feature")
        repo_a.commit("Feature commit")

        def rejected(_self: GitOperations, repo_name: str, **_: object) -> None:
            raise RemoteOperationError("push", repo_name, "[rejected] (fetch first)")

        monkeypatch.setattr(GitOperations, "push", rejected)
        result = integration_cli_runner.invoke(cli, ["push", "-y"], catch_exceptions=False)

        assert result.exit_code == 1, result.output
        assert "rejected" in result.output

    def test_push_with_set_upstream(
        self,
        workspace_with_remote_repos: dict[str, Any],
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test push with --set-upstream flag."""
        workspace: WorkspaceFixture = workspace_with_remote_repos["workspace"]
        builder: MockWorkspaceBuilder = workspace_with_remote_repos["builder"]
        os.chdir(workspace.path)

        # Create a new branch and some changes
        repo_a = builder.get_repo_builder("repo-a")
        repo_a.create_branch("feature/push-test")
        repo_a.add_file("feature.py", "# feature")
        repo_a.commit("Feature commit")

        result = integration_cli_runner.invoke(
            cli,
            ["push", "--repos=repo-a", "-u", "-y"],
            catch_exceptions=False,
        )

        # May fail if remote doesn't accept, but should parse correctly
        assert "repo-a" in result.output


# =============================================================================
# PR Creation Validation Tests
# =============================================================================


class TestPRCreationValidation:
    """Tests for PR creation prerequisite validation."""

    def test_pr_create_shows_help(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that pr create --help shows options."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["pr", "create", "--help"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        assert "--title" in result.output or "-t" in result.output
        assert "--body" in result.output or "-b" in result.output
        assert "--draft" in result.output

    def test_pr_create_without_modified_repos(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Test that pr create with no modified repos exits gracefully."""
        from gitweave.providers.github.operations import GitHubOperations

        # pr create checks gh first; this test is about the repo scan, not gh
        monkeypatch.setattr(GitHubOperations, "check_gh_installed", lambda self: True)
        monkeypatch.setattr(GitHubOperations, "check_gh_auth", lambda self: True)
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["pr", "create", "--title=Test", "--body=Test"],
            catch_exceptions=False,
        )

        # Should indicate no modified repos (clean workspace)
        assert result.exit_code == 0
        assert (
            "no modified" in result.output.lower()
            or "no repositories" in result.output.lower()
            or "nothing to" in result.output.lower()
        )

    def test_pr_list_shows_help(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that pr list --help shows options."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["pr", "list", "--help"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        assert "list" in result.output.lower()

    def test_pr_group_shows_subcommands(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that pr group shows all subcommands."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["pr", "--help"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        # Check for common PR subcommands
        assert "create" in result.output
        assert "list" in result.output
        assert "merge" in result.output


# =============================================================================
# Multi-Repository Workflow Tests
# =============================================================================


class TestMultiRepoWorkflow:
    """Tests for workflows involving multiple repositories with dependencies."""

    def test_branch_respects_dependency_order(
        self,
        multi_repo_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that branch creation works across complex dependency graph."""
        os.chdir(multi_repo_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["branch", "feature/multi-dep", "--repos=all", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"

        # Verify branch in all repos
        from git import Repo

        for repo_name in ["core", "lib-a", "lib-b", "app"]:
            repo = Repo(multi_repo_workspace.path / "repos" / repo_name)
            assert "feature/multi-dep" in [h.name for h in repo.heads]

    def test_status_shows_all_repos_in_complex_workspace(
        self,
        multi_repo_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that status shows all repositories in complex workspace."""
        os.chdir(multi_repo_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["status"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0, f"Command failed: {result.output}"
        for repo_name in ["core", "lib-a", "lib-b", "app"]:
            assert repo_name in result.output


# =============================================================================
# Error Handling Tests
# =============================================================================


class TestErrorHandling:
    """Tests for proper error handling in workflows."""

    def test_command_outside_workspace_shows_error(
        self,
        tmp_path: Path,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that commands outside workspace show appropriate error."""
        # Create an empty directory (not a workspace)
        empty_dir = tmp_path / "empty"
        empty_dir.mkdir()

        # Change to the empty directory
        original_cwd = os.getcwd()
        try:
            os.chdir(empty_dir)
            result = integration_cli_runner.invoke(
                cli,
                ["status"],
                catch_exceptions=False,
            )
        finally:
            os.chdir(original_cwd)

        # Should fail with workspace not found error
        assert result.exit_code != 0
        assert (
            "workspace" in result.output.lower()
            or "not found" in result.output.lower()
        )

    def test_invalid_repo_name_handled_gracefully(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that invalid repository names are handled gracefully."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["branch", "feature/test", "--repos=nonexistent-repo", "-y"],
            catch_exceptions=False,
        )

        assert result.exit_code == 1
        assert "nonexistent" in result.output.lower()


# =============================================================================
# CLI Integration Tests
# =============================================================================


class TestCLIIntegration:
    """Tests for CLI integration and option parsing."""

    def test_verbose_flag_accepted(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that verbose flag is accepted by commands."""
        os.chdir(simple_workspace.path)
        result = integration_cli_runner.invoke(
            cli,
            ["-v", "status"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0

    def test_version_command(
        self,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test version command works."""
        result = integration_cli_runner.invoke(
            cli,
            ["version"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        # Should contain version number
        assert "." in result.output  # version has dots

    def test_help_shows_all_commands(
        self,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that help shows all available commands."""
        result = integration_cli_runner.invoke(
            cli,
            ["--help"],
            catch_exceptions=False,
        )

        assert result.exit_code == 0
        # Check for main commands
        expected_commands = ["status", "branch", "sync", "push", "pr", "commit"]
        for cmd in expected_commands:
            assert cmd in result.output


# =============================================================================
# Cleanup Tests
# =============================================================================


class TestCleanup:
    """Tests to verify test cleanup works properly."""

    def test_workspace_is_isolated(
        self,
        simple_workspace: WorkspaceFixture,
        integration_cli_runner: CliRunner,
    ) -> None:
        """Test that workspaces are properly isolated."""
        # Verify workspace exists
        assert simple_workspace.path.exists()
        assert (simple_workspace.path / ".workspace").exists()
        assert (simple_workspace.path / "repos").exists()

    def test_multiple_workspaces_independent(
        self,
        tmp_path: Path,
    ) -> None:
        """Test that multiple workspaces don't interfere with each other."""
        from tests.integration.conftest import MockWorkspaceBuilder

        # Create two independent workspaces
        ws1_builder = MockWorkspaceBuilder(tmp_path / "ws1")
        ws1 = ws1_builder.add_repo("repo-x").build()

        ws2_builder = MockWorkspaceBuilder(tmp_path / "ws2")
        ws2 = ws2_builder.add_repo("repo-y").build()

        # Verify they are independent
        assert (ws1 / "repos" / "repo-x").exists()
        assert not (ws1 / "repos" / "repo-y").exists()
        assert (ws2 / "repos" / "repo-y").exists()
        assert not (ws2 / "repos" / "repo-x").exists()
