"""Unit tests for the gitweave review_tui module.

Tests the Terminal User Interface for reviewing cross-repo PRs.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pytest
from gitweave.review_tui import (
    CommentsWidget,
    DependencyInfoWidget,
    DetailsHeaderWidget,
    DiffViewerWidget,
    FileTreeWidget,
    PRDisplayData,
    PRListItem,
    PRListWidget,
    PRReviewApp,
)

if TYPE_CHECKING:
    from click.testing import CliRunner


# =============================================================================
# PRDisplayData Tests
# =============================================================================


class TestPRDisplayData:
    """Tests for PRDisplayData dataclass."""

    def test_create_pr_display_data(self) -> None:
        """Test creating PRDisplayData with required fields."""
        pr_data = PRDisplayData(
            repo_name="ml-models",
            pr_number=123,
            title="Add new feature",
            url="https://github.com/org/ml-models/pull/123",
            review_status="APPROVED",
            checks_passing=True,
            num_approvals=2,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert pr_data.repo_name == "ml-models"
        assert pr_data.pr_number == 123
        assert pr_data.title == "Add new feature"
        assert pr_data.review_status == "APPROVED"
        assert pr_data.checks_passing is True
        assert pr_data.num_approvals == 2
        assert pr_data.mergeable == "MERGEABLE"

    def test_pr_display_data_with_dependencies(self) -> None:
        """Test PRDisplayData with dependencies and dependents."""
        pr_data = PRDisplayData(
            repo_name="api-service",
            pr_number=456,
            title="Update inference",
            url="https://github.com/org/api-service/pull/456",
            review_status="REVIEW_REQUIRED",
            checks_passing=True,
            num_approvals=0,
            num_changes_requested=0,
            mergeable="MERGEABLE",
            dependencies=["ml-models", "core-lib"],
            dependents=["web-app"],
        )

        assert pr_data.dependencies == ["ml-models", "core-lib"]
        assert pr_data.dependents == ["web-app"]

    def test_status_icon_approved_passing(self) -> None:
        """Test status_icon for approved PR with passing checks."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status="APPROVED",
            checks_passing=True,
            num_approvals=1,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert "[green]OK[/green]" in pr_data.status_icon

    def test_status_icon_changes_requested(self) -> None:
        """Test status_icon for PR with changes requested."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status="CHANGES_REQUESTED",
            checks_passing=True,
            num_approvals=0,
            num_changes_requested=1,
            mergeable="MERGEABLE",
        )

        assert "[red]!![/red]" in pr_data.status_icon

    def test_status_icon_failing_checks(self) -> None:
        """Test status_icon for PR with failing checks."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status="APPROVED",
            checks_passing=False,
            num_approvals=1,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert "[red]X[/red]" in pr_data.status_icon

    def test_status_icon_pending_review(self) -> None:
        """Test status_icon for PR pending review."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status=None,
            checks_passing=True,
            num_approvals=0,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert "[yellow]?[/yellow]" in pr_data.status_icon

    def test_checks_icon_passing(self) -> None:
        """Test checks_icon for passing checks."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status=None,
            checks_passing=True,
            num_approvals=0,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert "[green]+[/green]" in pr_data.checks_icon

    def test_checks_icon_failing(self) -> None:
        """Test checks_icon for failing checks."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status=None,
            checks_passing=False,
            num_approvals=0,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert "[red]X[/red]" in pr_data.checks_icon

    def test_approval_text_with_approvals(self) -> None:
        """Test approval_text with approvals."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status="APPROVED",
            checks_passing=True,
            num_approvals=2,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert "2 approval" in pr_data.approval_text
        assert "[green]" in pr_data.approval_text

    def test_approval_text_with_changes_requested(self) -> None:
        """Test approval_text with changes requested."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status="CHANGES_REQUESTED",
            checks_passing=True,
            num_approvals=1,
            num_changes_requested=2,
            mergeable="MERGEABLE",
        )

        assert "changes requested" in pr_data.approval_text
        assert "[red]" in pr_data.approval_text

    def test_approval_text_no_reviews(self) -> None:
        """Test approval_text with no reviews."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status=None,
            checks_passing=True,
            num_approvals=0,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        assert "No reviews" in pr_data.approval_text


# =============================================================================
# Widget Tests
# =============================================================================


class TestDependencyInfoWidget:
    """Tests for DependencyInfoWidget."""

    def test_dependency_info_widget_creation(self) -> None:
        """Test creating DependencyInfoWidget."""
        widget = DependencyInfoWidget()
        assert widget._pr_data is None

    def test_set_pr_updates_content(self) -> None:
        """Test that set_pr updates the widget content."""
        widget = DependencyInfoWidget()
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status=None,
            checks_passing=True,
            num_approvals=0,
            num_changes_requested=0,
            mergeable="MERGEABLE",
            dependencies=["dep1"],
            dependents=["dependent1"],
        )

        widget.set_pr(pr_data)
        assert widget._pr_data == pr_data


class TestDetailsHeaderWidget:
    """Tests for DetailsHeaderWidget."""

    def test_details_header_widget_creation(self) -> None:
        """Test creating DetailsHeaderWidget."""
        widget = DetailsHeaderWidget()
        assert widget._pr_data is None

    def test_format_mergeable_states(self) -> None:
        """Test _format_mergeable for different states."""
        assert "[green]Yes[/green]" in DetailsHeaderWidget._format_mergeable("MERGEABLE")
        assert "[red]Conflicts[/red]" in DetailsHeaderWidget._format_mergeable(
            "CONFLICTING"
        )
        assert "[yellow]Unknown[/yellow]" in DetailsHeaderWidget._format_mergeable(
            "UNKNOWN"
        )


class TestDiffViewerWidget:
    """Tests for DiffViewerWidget."""

    def test_diff_viewer_widget_creation(self) -> None:
        """Test creating DiffViewerWidget."""
        widget = DiffViewerWidget()
        assert widget._diff_content == ""

    def test_set_diff_with_content(self) -> None:
        """Test set_diff with actual diff content."""
        widget = DiffViewerWidget()
        diff_content = """diff --git a/file.py b/file.py
index abc123..def456 100644
--- a/file.py
+++ b/file.py
@@ -1,3 +1,4 @@
 def hello():
+    print("Hello")
     pass
"""
        widget.set_diff(diff_content)
        assert widget._diff_content == diff_content

    def test_set_diff_empty(self) -> None:
        """Test set_diff with empty content."""
        widget = DiffViewerWidget()
        widget.set_diff("")
        assert widget._diff_content == ""


class TestFileTreeWidget:
    """Tests for FileTreeWidget."""

    def test_file_tree_widget_creation(self) -> None:
        """Test creating FileTreeWidget."""
        widget = FileTreeWidget()
        assert widget._files == []

    def test_set_files_updates_content(self) -> None:
        """Test that set_files updates the widget content."""
        widget = FileTreeWidget()
        files = ["src/main.py", "tests/test_main.py", "config.yaml"]
        widget.set_files(files)
        assert widget._files == files


class TestCommentsWidget:
    """Tests for CommentsWidget."""

    def test_comments_widget_creation(self) -> None:
        """Test creating CommentsWidget."""
        widget = CommentsWidget()
        assert widget._comments == []

    def test_set_comments_updates_content(self) -> None:
        """Test that set_comments updates the widget content."""
        widget = CommentsWidget()
        comments = [
            {"author": "user1", "body": "LGTM!"},
            {"author": "user2", "body": "Please fix the typo."},
        ]
        widget.set_comments(comments)
        assert widget._comments == comments


class TestPRListItem:
    """Tests for PRListItem."""

    def test_pr_list_item_creation(self) -> None:
        """Test creating PRListItem."""
        pr_data = PRDisplayData(
            repo_name="test-repo",
            pr_number=42,
            title="Test PR",
            url="http://test",
            review_status="APPROVED",
            checks_passing=True,
            num_approvals=1,
            num_changes_requested=0,
            mergeable="MERGEABLE",
        )

        item = PRListItem(pr_data)
        assert item.pr_data == pr_data


class TestPRListWidget:
    """Tests for PRListWidget."""

    def test_pr_list_widget_creation(self) -> None:
        """Test creating PRListWidget with PR list."""
        pr_list = [
            PRDisplayData(
                repo_name="repo1",
                pr_number=1,
                title="PR 1",
                url="http://test1",
                review_status="APPROVED",
                checks_passing=True,
                num_approvals=1,
                num_changes_requested=0,
                mergeable="MERGEABLE",
            ),
            PRDisplayData(
                repo_name="repo2",
                pr_number=2,
                title="PR 2",
                url="http://test2",
                review_status=None,
                checks_passing=False,
                num_approvals=0,
                num_changes_requested=0,
                mergeable="CONFLICTING",
            ),
        ]

        widget = PRListWidget(pr_list)
        assert widget.pr_list == pr_list
        assert len(widget.pr_list) == 2


# =============================================================================
# PRReviewApp Tests
# =============================================================================


class TestPRReviewApp:
    """Tests for PRReviewApp."""

    @pytest.fixture
    def mock_context(self) -> MagicMock:
        """Create a mock WorkspaceContext."""
        ctx = MagicMock()
        ctx.config.get_dependencies.return_value = set()
        ctx.config.get_dependents.return_value = set()
        ctx.config.topological_sort.return_value = ["repo1", "repo2"]
        ctx.github_ops.repos_dir = Path("/tmp/test")
        return ctx

    @pytest.fixture
    def mock_pr_statuses(self) -> dict:
        """Create mock PR review statuses."""
        status1 = MagicMock()
        status1.pr_info.number = 1
        status1.pr_info.title = "PR 1"
        status1.pr_info.url = "http://test1"
        status1.review_decision = "APPROVED"
        status1.checks_passing = True
        status1.num_approvals = 1
        status1.num_changes_requested = 0
        status1.mergeable = "MERGEABLE"

        status2 = MagicMock()
        status2.pr_info.number = 2
        status2.pr_info.title = "PR 2"
        status2.pr_info.url = "http://test2"
        status2.review_decision = None
        status2.checks_passing = False
        status2.num_approvals = 0
        status2.num_changes_requested = 0
        status2.mergeable = "CONFLICTING"

        return {"repo1": status1, "repo2": status2}

    def test_pr_review_app_creation(
        self, mock_context: MagicMock, mock_pr_statuses: dict
    ) -> None:
        """Test creating PRReviewApp."""
        app = PRReviewApp(mock_context, mock_pr_statuses)

        assert app.ctx == mock_context
        assert app.pr_statuses == mock_pr_statuses
        assert len(app.pr_list) == 2

    def test_build_pr_list(
        self, mock_context: MagicMock, mock_pr_statuses: dict
    ) -> None:
        """Test _build_pr_list builds correct PR data."""
        app = PRReviewApp(mock_context, mock_pr_statuses)

        assert len(app.pr_list) == 2

        # Check first PR
        pr1 = next(pr for pr in app.pr_list if pr.repo_name == "repo1")
        assert pr1.pr_number == 1
        assert pr1.title == "PR 1"
        assert pr1.review_status == "APPROVED"

        # Check second PR
        pr2 = next(pr for pr in app.pr_list if pr.repo_name == "repo2")
        assert pr2.pr_number == 2
        assert pr2.checks_passing is False

    def test_app_bindings(
        self, mock_context: MagicMock, mock_pr_statuses: dict
    ) -> None:
        """Test that app has correct bindings."""
        app = PRReviewApp(mock_context, mock_pr_statuses)

        binding_keys = [b.key for b in app.BINDINGS]
        assert "q" in binding_keys
        assert "o" in binding_keys
        assert "r" in binding_keys
        assert "n" in binding_keys
        assert "p" in binding_keys

    def test_app_title(
        self, mock_context: MagicMock, mock_pr_statuses: dict
    ) -> None:
        """Test app title is set."""
        app = PRReviewApp(mock_context, mock_pr_statuses)
        assert app.TITLE == "GitWeave PR Review"


# =============================================================================
# CLI Command Tests
# =============================================================================


class TestReviewTuiCommand:
    """Tests for the review-tui CLI command."""

    def test_review_tui_help(self, cli_runner: CliRunner) -> None:
        """Test that review-tui --help shows options."""
        from gitweave.cli import cli

        result = cli_runner.invoke(cli, ["pr", "review-tui", "--help"])

        assert result.exit_code == 0
        assert "--related-to" in result.output
        assert "--repos" in result.output
        assert "interactive tui" in result.output.lower()

    def test_pr_group_includes_review_tui(self, cli_runner: CliRunner) -> None:
        """Test that pr group lists review-tui command."""
        from gitweave.cli import cli

        result = cli_runner.invoke(cli, ["pr", "--help"])

        assert result.exit_code == 0
        assert "review-tui" in result.output


# =============================================================================
# Integration Tests
# =============================================================================


class TestReviewTuiIntegration:
    """Integration tests for review TUI functionality."""

    def test_run_review_tui_function_exists(self) -> None:
        """Test that run_review_tui function exists and is callable."""
        from gitweave.review_tui import run_review_tui

        assert callable(run_review_tui)

    def test_pr_display_data_defaults(self) -> None:
        """Test PRDisplayData has correct defaults."""
        pr_data = PRDisplayData(
            repo_name="test",
            pr_number=1,
            title="Test",
            url="http://test",
            review_status=None,
            checks_passing=True,
            num_approvals=0,
            num_changes_requested=0,
            mergeable="UNKNOWN",
        )

        assert pr_data.dependencies == []
        assert pr_data.dependents == []

    @patch("subprocess.run")
    def test_diff_fetch_handles_timeout(self, mock_run: MagicMock) -> None:
        """Test that diff fetch handles timeout gracefully."""
        import subprocess

        mock_run.side_effect = subprocess.TimeoutExpired(cmd="gh", timeout=30)

        widget = DiffViewerWidget()

        # Use asyncio to run the async method
        import asyncio

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(
                widget.fetch_diff(Path("/tmp/test"), 123)
            )
        finally:
            loop.close()

        assert "Timeout" in widget._diff_content

    @patch("subprocess.run")
    def test_diff_fetch_handles_missing_gh(self, mock_run: MagicMock) -> None:
        """Test that diff fetch handles missing gh CLI."""
        mock_run.side_effect = FileNotFoundError()

        widget = DiffViewerWidget()

        import asyncio

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(
                widget.fetch_diff(Path("/tmp/test"), 123)
            )
        finally:
            loop.close()

        assert "not found" in widget._diff_content.lower()

    @patch("subprocess.run")
    def test_diff_fetch_success(self, mock_run: MagicMock) -> None:
        """Test successful diff fetch."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="diff --git a/test.py b/test.py\n+hello\n",
        )

        widget = DiffViewerWidget()

        import asyncio

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(
                widget.fetch_diff(Path("/tmp/test"), 123)
            )
        finally:
            loop.close()

        assert "diff --git" in widget._diff_content

    @patch("subprocess.run")
    def test_file_fetch_success(self, mock_run: MagicMock) -> None:
        """Test successful file list fetch."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="src/main.py\ntests/test_main.py\n",
        )

        widget = FileTreeWidget()

        import asyncio

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(
                widget.fetch_files(Path("/tmp/test"), 123)
            )
        finally:
            loop.close()

        assert "src/main.py" in widget._files
        assert "tests/test_main.py" in widget._files

    @patch("subprocess.run")
    def test_comments_fetch_success(self, mock_run: MagicMock) -> None:
        """Test successful comments fetch."""
        import json

        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps(
                {
                    "comments": [
                        {"author": {"login": "user1"}, "body": "LGTM!"},
                        {"author": {"login": "user2"}, "body": "Nice work!"},
                    ]
                }
            ),
        )

        widget = CommentsWidget()

        import asyncio

        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(
                widget.fetch_comments(Path("/tmp/test"), 123)
            )
        finally:
            loop.close()

        assert len(widget._comments) == 2
        assert widget._comments[0]["author"] == "user1"
        assert widget._comments[1]["body"] == "Nice work!"
