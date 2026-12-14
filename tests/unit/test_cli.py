"""Unit tests for the gitweave CLI module."""

from __future__ import annotations

from typing import TYPE_CHECKING

from gitweave._version import __version__
from gitweave.cli import cli

if TYPE_CHECKING:
    from click.testing import CliRunner


class TestCLIVersion:
    """Tests for version display functionality."""

    def test_version_flag_shows_version(self, cli_runner: CliRunner) -> None:
        """Test that --version flag displays the version."""
        result = cli_runner.invoke(cli, ["--version"])

        assert result.exit_code == 0
        assert __version__ in result.output

    def test_version_command_shows_version(self, cli_runner: CliRunner) -> None:
        """Test that 'version' subcommand displays the version."""
        result = cli_runner.invoke(cli, ["version"])

        assert result.exit_code == 0
        assert __version__ in result.output


class TestCLIHelp:
    """Tests for help display functionality."""

    def test_help_flag_shows_help(self, cli_runner: CliRunner) -> None:
        """Test that --help flag displays help text."""
        result = cli_runner.invoke(cli, ["--help"])

        assert result.exit_code == 0
        assert "GitWeave" in result.output
        assert "--version" in result.output
        assert "--verbose" in result.output

    def test_no_args_shows_help(self, cli_runner: CliRunner) -> None:
        """Test that running without arguments shows help."""
        result = cli_runner.invoke(cli, [])

        assert result.exit_code == 0
        assert "GitWeave" in result.output


class TestCLIInfo:
    """Tests for info command functionality."""

    def test_info_command_shows_info(self, cli_runner: CliRunner) -> None:
        """Test that 'info' command displays information."""
        result = cli_runner.invoke(cli, ["info"])

        assert result.exit_code == 0
        assert "GitWeave CLI" in result.output
        assert __version__ in result.output


class TestCLIVerbose:
    """Tests for verbose mode functionality."""

    def test_verbose_flag_accepted(self, cli_runner: CliRunner) -> None:
        """Test that -v flag is accepted."""
        result = cli_runner.invoke(cli, ["-v", "version"])

        assert result.exit_code == 0

    def test_verbose_long_flag_accepted(self, cli_runner: CliRunner) -> None:
        """Test that --verbose flag is accepted."""
        result = cli_runner.invoke(cli, ["--verbose", "version"])

        assert result.exit_code == 0


class TestCLICommit:
    """Tests for commit command functionality."""

    def test_commit_help_shows_options(self, cli_runner: CliRunner) -> None:
        """Test that 'commit --help' displays all options."""
        result = cli_runner.invoke(cli, ["commit", "--help"])

        assert result.exit_code == 0
        assert "--message" in result.output or "-m" in result.output
        assert "--repos" in result.output
        assert "--all" in result.output or "-a" in result.output
        assert "--yes" in result.output or "-y" in result.output

    def test_commit_requires_message(self, cli_runner: CliRunner) -> None:
        """Test that commit fails without a message."""
        result = cli_runner.invoke(cli, ["commit"])

        assert result.exit_code != 0
        assert "Missing option" in result.output or "required" in result.output.lower()

    def test_commit_message_short_flag(self, cli_runner: CliRunner) -> None:
        """Test that -m short flag is accepted and parsed correctly."""
        # This will fail because no workspace, but should parse the flag
        result = cli_runner.invoke(cli, ["commit", "-m", "test message"])

        # Should either succeed with no-op message or fail gracefully
        # (no flag parsing errors like "no such option")
        assert "no such option" not in result.output.lower()


class TestCLIPush:
    """Tests for push command functionality."""

    def test_push_help_shows_options(self, cli_runner: CliRunner) -> None:
        """Test that 'push --help' displays all options."""
        result = cli_runner.invoke(cli, ["push", "--help"])

        assert result.exit_code == 0
        assert "--repos" in result.output
        assert "--remote" in result.output
        assert "--set-upstream" in result.output or "-u" in result.output
        assert "--yes" in result.output or "-y" in result.output

    def test_push_default_remote_is_origin(self, cli_runner: CliRunner) -> None:
        """Test that push help shows origin as default remote."""
        result = cli_runner.invoke(cli, ["push", "--help"])

        assert result.exit_code == 0
        assert "origin" in result.output

    def test_push_set_upstream_flag(self, cli_runner: CliRunner) -> None:
        """Test that -u flag is accepted and parsed correctly."""
        # This will fail because no workspace, but should parse the flag
        result = cli_runner.invoke(cli, ["push", "-u"])

        # Should either succeed with no-op message or fail gracefully
        # (no flag parsing errors like "no such option")
        assert "no such option" not in result.output.lower()


class TestCLIPRCreate:
    """Tests for pr create command functionality."""

    def test_pr_group_help_shows_subcommands(self, cli_runner: CliRunner) -> None:
        """Test that 'pr --help' displays subcommands."""
        result = cli_runner.invoke(cli, ["pr", "--help"])

        assert result.exit_code == 0
        assert "create" in result.output
        assert "list" in result.output
        assert "merge" in result.output
        assert "open" in result.output

    def test_pr_create_help_shows_options(self, cli_runner: CliRunner) -> None:
        """Test that 'pr create --help' displays all options."""
        result = cli_runner.invoke(cli, ["pr", "create", "--help"])

        assert result.exit_code == 0
        assert "--title" in result.output or "-t" in result.output
        assert "--body" in result.output or "-b" in result.output
        assert "--draft" in result.output
        assert "--atomic" in result.output


class TestCLIPROpen:
    """Tests for pr open command functionality."""

    def test_pr_open_help_shows_options(self, cli_runner: CliRunner) -> None:
        """Test that 'pr open --help' displays all options."""
        result = cli_runner.invoke(cli, ["pr", "open", "--help"])

        assert result.exit_code == 0
        assert "--related-to" in result.output
        assert "--only-dependencies" in result.output
        assert "--only-dependents" in result.output
        assert "--repos" in result.output

    def test_pr_open_in_pr_group(self, cli_runner: CliRunner) -> None:
        """Test that 'open' appears in pr group commands."""
        result = cli_runner.invoke(cli, ["pr", "--help"])

        assert result.exit_code == 0
        assert "open" in result.output
        assert "Open related PRs" in result.output

    def test_pr_open_shows_examples(self, cli_runner: CliRunner) -> None:
        """Test that 'pr open --help' shows usage examples."""
        result = cli_runner.invoke(cli, ["pr", "open", "--help"])

        assert result.exit_code == 0
        assert "gitweave pr open" in result.output
        assert "api-service#123" in result.output

    def test_pr_open_mutually_exclusive_flags_error(
        self, cli_runner: CliRunner
    ) -> None:
        """Test that using both --only-dependencies and --only-dependents fails."""
        result = cli_runner.invoke(
            cli,
            ["pr", "open", "--only-dependencies", "--only-dependents"],
        )

        # Should fail with validation error
        assert result.exit_code != 0
        # Should mention the conflict
        assert (
            "both" in result.output.lower()
            or "dependencies" in result.output.lower()
        )


class TestParsePRReference:
    """Tests for _parse_pr_reference helper function."""

    def test_parse_full_reference(self) -> None:
        """Test parsing a full PR reference like 'repo#123'."""
        from gitweave.providers.github.plugins.shared import (
            parse_pr_reference as _parse_pr_reference,
        )

        repo, number = _parse_pr_reference("api-service#123")
        assert repo == "api-service"
        assert number == 123

    def test_parse_reference_with_spaces(self) -> None:
        """Test parsing reference with extra spaces."""
        from gitweave.providers.github.plugins.shared import (
            parse_pr_reference as _parse_pr_reference,
        )

        repo, number = _parse_pr_reference(" ml-models # 456 ")
        assert repo == "ml-models"
        assert number == 456

    def test_parse_short_reference(self) -> None:
        """Test parsing a short PR reference like '#123'."""
        from gitweave.providers.github.plugins.shared import (
            parse_pr_reference as _parse_pr_reference,
        )

        repo, number = _parse_pr_reference("#789")
        assert repo == ""
        assert number == 789

    def test_parse_invalid_no_hash(self) -> None:
        """Test that missing # raises ValidationError."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import (
            parse_pr_reference as _parse_pr_reference,
        )

        try:
            _parse_pr_reference("invalid-reference")
            assert False, "Should have raised ValidationError"
        except ValidationError as e:
            assert "Invalid PR reference format" in str(e)

    def test_parse_invalid_non_numeric(self) -> None:
        """Test that non-numeric PR number raises ValidationError."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import (
            parse_pr_reference as _parse_pr_reference,
        )

        try:
            _parse_pr_reference("repo#abc")
            assert False, "Should have raised ValidationError"
        except ValidationError as e:
            assert "Invalid PR number" in str(e)

    def test_parse_invalid_negative_number(self) -> None:
        """Test that negative PR number raises ValidationError."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import (
            parse_pr_reference as _parse_pr_reference,
        )

        try:
            _parse_pr_reference("repo#-5")
            assert False, "Should have raised ValidationError"
        except ValidationError as e:
            assert "positive" in str(e).lower()

    def test_parse_invalid_zero(self) -> None:
        """Test that zero PR number raises ValidationError."""
        from gitweave.core.exceptions import ValidationError
        from gitweave.providers.github.plugins.shared import (
            parse_pr_reference as _parse_pr_reference,
        )

        try:
            _parse_pr_reference("repo#0")
            assert False, "Should have raised ValidationError"
        except ValidationError as e:
            assert "positive" in str(e).lower()


class TestPRNotFoundError:
    """Tests for PRNotFoundError exception."""

    def test_pr_not_found_error_message(self) -> None:
        """Test PRNotFoundError message format."""
        from gitweave.core.exceptions import PRNotFoundError

        error = PRNotFoundError("ml-models#123")
        assert "ml-models#123" in str(error)
        assert error.pr_reference == "ml-models#123"

    def test_pr_not_found_error_default_suggestion(self) -> None:
        """Test PRNotFoundError has default suggestion."""
        from gitweave.core.exceptions import PRNotFoundError

        error = PRNotFoundError("test#456")
        assert error.suggestion is not None
        assert "gitweave pr list" in error.suggestion

    def test_pr_not_found_error_custom_suggestion(self) -> None:
        """Test PRNotFoundError accepts custom suggestion."""
        from gitweave.core.exceptions import PRNotFoundError

        custom = "Try a different PR"
        error = PRNotFoundError("test#789", suggestion=custom)
        assert error.suggestion == custom
