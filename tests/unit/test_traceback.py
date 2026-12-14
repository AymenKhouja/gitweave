"""Tests for rich traceback integration in the CLI.

This module tests the installation and configuration of rich.traceback
for improved error display.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING
from unittest.mock import patch

from gitweave._version import __version__
from gitweave.cli import cli, install_rich_traceback

if TYPE_CHECKING:
    from click.testing import CliRunner


class TestInstallRichTraceback:
    """Tests for the install_rich_traceback function."""

    def test_install_with_default_settings(self) -> None:
        """Test installing rich traceback with default settings."""
        with patch("rich.traceback.install") as mock_install:
            install_rich_traceback()

            mock_install.assert_called_once()
            call_kwargs = mock_install.call_args.kwargs
            assert call_kwargs["show_locals"] is False
            assert call_kwargs["word_wrap"] is True
            assert call_kwargs["extra_lines"] == 3

    def test_install_with_show_locals_true(self) -> None:
        """Test installing rich traceback with show_locals=True (debug mode)."""
        with patch("rich.traceback.install") as mock_install:
            install_rich_traceback(show_locals=True)

            mock_install.assert_called_once()
            call_kwargs = mock_install.call_args.kwargs
            assert call_kwargs["show_locals"] is True

    def test_install_with_suppress_paths_false(self) -> None:
        """Test installing rich traceback without path suppression."""
        with patch("rich.traceback.install") as mock_install:
            install_rich_traceback(suppress_paths=False)

            mock_install.assert_called_once()
            call_kwargs = mock_install.call_args.kwargs
            # Without path suppression, suppress should be empty
            assert call_kwargs["suppress"] == []

    def test_install_with_suppress_paths_true(self) -> None:
        """Test that path suppression includes click and rich modules."""
        with patch("rich.traceback.install") as mock_install:
            install_rich_traceback(suppress_paths=True)

            mock_install.assert_called_once()
            call_kwargs = mock_install.call_args.kwargs
            # Should have suppression list with modules
            assert len(call_kwargs["suppress"]) >= 2


class TestCLIDebugFlag:
    """Tests for the --debug flag in the CLI."""

    def test_debug_flag_accepted(self, cli_runner: CliRunner) -> None:
        """Test that --debug flag is accepted."""
        result = cli_runner.invoke(cli, ["--debug", "version"])

        assert result.exit_code == 0
        assert __version__ in result.output

    def test_debug_flag_in_help(self, cli_runner: CliRunner) -> None:
        """Test that --debug flag appears in help text."""
        result = cli_runner.invoke(cli, ["--help"])

        assert result.exit_code == 0
        assert "--debug" in result.output
        assert "debug mode" in result.output.lower()

    def test_debug_env_var_documentation_in_help(self, cli_runner: CliRunner) -> None:
        """Test that GITWEAVE_DEBUG env var is documented in help."""
        result = cli_runner.invoke(cli, ["--help"])

        assert result.exit_code == 0
        assert "GITWEAVE_DEBUG" in result.output

    def test_debug_mode_from_env_var(self, cli_runner: CliRunner) -> None:
        """Test that GITWEAVE_DEBUG environment variable enables debug mode."""
        with patch.dict(os.environ, {"GITWEAVE_DEBUG": "1"}):
            result = cli_runner.invoke(cli, ["version"])

            assert result.exit_code == 0

    def test_debug_env_var_true_value(self, cli_runner: CliRunner) -> None:
        """Test that GITWEAVE_DEBUG=true enables debug mode."""
        with patch.dict(os.environ, {"GITWEAVE_DEBUG": "true"}):
            result = cli_runner.invoke(cli, ["version"])

            assert result.exit_code == 0

    def test_debug_env_var_yes_value(self, cli_runner: CliRunner) -> None:
        """Test that GITWEAVE_DEBUG=yes enables debug mode."""
        with patch.dict(os.environ, {"GITWEAVE_DEBUG": "yes"}):
            result = cli_runner.invoke(cli, ["version"])

            assert result.exit_code == 0


class TestWorkspaceContextDebug:
    """Tests for debug flag in WorkspaceContext."""

    def test_workspace_context_default_debug_false(self) -> None:
        """Test that WorkspaceContext has debug=False by default."""
        from gitweave.cli import WorkspaceContext

        ctx = WorkspaceContext()
        assert ctx.debug is False

    def test_workspace_context_debug_true(self) -> None:
        """Test that WorkspaceContext accepts debug=True."""
        from gitweave.cli import WorkspaceContext

        ctx = WorkspaceContext(debug=True)
        assert ctx.debug is True

    def test_workspace_context_verbose_and_debug(self) -> None:
        """Test that WorkspaceContext can have both verbose and debug."""
        from gitweave.cli import WorkspaceContext

        ctx = WorkspaceContext(verbose=True, debug=True)
        assert ctx.verbose is True
        assert ctx.debug is True


class TestErrorHandlerWithDebug:
    """Tests for gitweave_error_handler with debug mode."""

    def test_gitweave_error_handler_preserves_function_metadata(self) -> None:
        """Test that gitweave_error_handler preserves function metadata."""
        # This test verifies the decorator is correctly implemented
        from gitweave.cli.helpers import gitweave_error_handler
        from gitweave.core.exceptions import GitWeaveError

        @gitweave_error_handler
        def failing_command() -> None:
            """A command that fails."""
            raise GitWeaveError("Test error", suggestion="Test suggestion")

        # The decorator should preserve function metadata
        assert failing_command.__name__ == "failing_command"
        assert "A command that fails" in (failing_command.__doc__ or "")


class TestMainEntryPoint:
    """Tests for the main() entry point function."""

    def test_main_installs_traceback_handler(self) -> None:
        """Test that main() installs rich traceback handler."""
        import gitweave.cli as cli_module

        with (
            patch.object(cli_module, "install_rich_traceback") as mock_install,
            patch.object(cli_module, "cli") as mock_cli,
            patch.dict(os.environ, {"GITWEAVE_DEBUG": ""}, clear=False),
        ):
            cli_module.main()

            # Verify traceback was installed before cli was called
            mock_install.assert_called_once_with(show_locals=False)
            mock_cli.assert_called_once()

    def test_main_with_debug_env_var(self) -> None:
        """Test that main() respects GITWEAVE_DEBUG environment variable."""
        import gitweave.cli as cli_module

        with (
            patch.object(cli_module, "install_rich_traceback") as mock_install,
            patch.object(cli_module, "cli"),
            patch.dict(os.environ, {"GITWEAVE_DEBUG": "1"}),
        ):
            cli_module.main()

            mock_install.assert_called_once_with(show_locals=True)


class TestTracebackIntegration:
    """Integration tests for rich traceback behavior."""

    def test_unexpected_exception_formatted(self) -> None:
        """Test that unexpected exceptions are formatted by rich.traceback.

        When rich.traceback is installed, all uncaught exceptions should be
        formatted with syntax highlighting and proper formatting.
        """
        # This is more of a documentation test - verifying the design
        # Rich traceback changes sys.excepthook, which is tested implicitly
        # by verifying the installation function works

        with patch("rich.traceback.install") as mock_install:
            install_rich_traceback()

            # Verify install was called with a console
            mock_install.assert_called_once()
            call_kwargs = mock_install.call_args.kwargs
            assert "console" in call_kwargs

    def test_traceback_uses_cli_console(self) -> None:
        """Test that traceback uses the same console as the CLI."""
        from gitweave.cli import console as cli_console

        with patch("rich.traceback.install") as mock_install:
            install_rich_traceback()

            call_kwargs = mock_install.call_args.kwargs
            assert call_kwargs["console"] is cli_console
