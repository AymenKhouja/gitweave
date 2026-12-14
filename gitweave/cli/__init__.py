"""Command-line interface for gitweave.

This module provides the main CLI entry point and command group for the
GitWeave tool.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import click

from gitweave._version import __version__
from gitweave.cli.context import (
    GitWeaveContext,
    WorkspaceContext,
    console,
    pass_context,
)
from gitweave.core.protocols import GitHubOperationsProtocol, GitOperationsProtocol


def install_rich_traceback(show_locals: bool = False, suppress_paths: bool = True) -> None:
    """Install rich traceback handler for better error display.

    This function installs rich's traceback handler globally, which provides
    syntax-highlighted, formatted tracebacks with optional local variable display.

    The handler is designed to work alongside the existing GitWeaveError handling:
    - GitWeaveError exceptions are caught and displayed via display_error()
    - Other unexpected exceptions will show rich-formatted tracebacks

    Args:
        show_locals: If True, display local variables in tracebacks.
            Useful for debugging but may expose sensitive data.
            Controlled by --debug flag or GITWEAVE_DEBUG environment variable.
        suppress_paths: If True, suppress frames from site-packages and
            standard library to focus on user code.

    Example:
        >>> install_rich_traceback(show_locals=True)  # For debugging
        >>> install_rich_traceback(show_locals=False)  # For production
    """
    from rich.traceback import install

    # Suppress paths to focus on user code (not site-packages noise)
    suppress = []
    if suppress_paths:
        import click as click_module
        import rich as rich_module

        # Suppress common dependency paths
        suppress = [click_module, rich_module]

    install(
        console=console,
        show_locals=show_locals,
        width=console.width,
        extra_lines=3,
        word_wrap=True,
        suppress=suppress,
    )


# =============================================================================
# Command Registration (Lazy Loading)
# =============================================================================

_commands_registered = False


def _register_commands() -> None:
    """Register all CLI commands.

    This function is called lazily to avoid circular imports when plugins
    import from gitweave.cli.helpers or gitweave.cli.context.
    """
    global _commands_registered
    if _commands_registered:
        return
    _commands_registered = True

    # Import commands from the new commands module
    # These imports work through the backward-compat re-export wrappers
    from gitweave.cli.commands.branch import branch, checkout
    from gitweave.cli.commands.commit import commit
    from gitweave.cli.commands.help import help_cmd
    from gitweave.cli.commands.setup import setup
    from gitweave.cli.commands.status import diff, status
    from gitweave.cli.commands.suggest import suggest
    from gitweave.cli.commands.sync import push, sync
    from gitweave.cli.commands.wiki import wiki_group

    # Import PR router for provider-based PR commands
    from gitweave.cli.pr_router import pr_group

    # Register commands with _cli_group
    _cli_group.add_command(setup)
    _cli_group.add_command(status)
    _cli_group.add_command(diff)
    _cli_group.add_command(sync)
    _cli_group.add_command(push)
    _cli_group.add_command(branch)
    _cli_group.add_command(checkout)
    _cli_group.add_command(commit)
    _cli_group.add_command(suggest)
    _cli_group.add_command(pr_group, name="pr")
    _cli_group.add_command(help_cmd, name="help")
    _cli_group.add_command(wiki_group, name="wiki")


# =============================================================================
# GitWeaveGroup: Custom Click Group for Git Pass-Through
# =============================================================================


class GitWeaveGroup(click.Group):
    """Custom Click Group that delegates unknown commands to git.

    When a command is not found among the registered CLI commands, this
    group creates a dynamic pass-through command that executes the
    corresponding git command across all (or selected) workspace
    repositories.
    """

    def get_command(self, ctx: click.Context, cmd_name: str) -> click.Command | None:
        """Look up a command, falling back to git pass-through.

        Args:
            ctx: The Click context.
            cmd_name: Name of the sub-command to look up.

        Returns:
            The resolved Click command, or a dynamic git pass-through command
            if the name does not match any built-in command.
        """
        # 1. Try built-in command first
        cmd = super().get_command(ctx, cmd_name)
        if cmd is not None:
            return cmd

        # 2. Create dynamic pass-through command
        @click.command(
            cmd_name,
            context_settings={
                "ignore_unknown_options": True,
                "allow_extra_args": True,
            },
            add_help_option=False,
        )
        @click.option("--gw-repos", default="all", help="Target repos (comma-separated)")
        @click.option("--gw-yes", is_flag=True, help="Skip destructive confirmation")
        @click.option(
            "--gw-no-label", is_flag=True, help="No [repo] line before piped output"
        )
        @click.pass_context
        def git_passthrough(
            ctx: click.Context, gw_repos: str, gw_yes: bool, gw_no_label: bool
        ) -> None:
            """Run a git command across workspace repositories."""
            ws_ctx: WorkspaceContext = ctx.find_root().obj

            # Resolve repos (a broken registry is a clean error, not a traceback)
            from gitweave.cli.helpers import display_error
            from gitweave.core.exceptions import GitWeaveError

            try:
                all_repo_names = ws_ctx.config.repo_names
            except GitWeaveError as e:
                display_error(e)
                ctx.exit(1)
                return
            if gw_repos == "all":
                target_repos = all_repo_names
            else:
                target_repos = [r.strip() for r in gw_repos.split(",") if r.strip()]
                invalid = [r for r in target_repos if r not in all_repo_names]
                if invalid:
                    from gitweave.cli.context import err_console

                    err_console.print(f"[red]Error:[/red] Unknown repos: {', '.join(invalid)}")
                    err_console.print(f"[dim]Available: {', '.join(all_repo_names)}[/dim]")
                    ctx.exit(1)
                    return

            # Build git args: cmd_name + remaining ctx.args
            git_args = [cmd_name, *ctx.args]

            # Check destructive
            from gitweave.cli.helpers import (
                is_destructive_command,
                is_interactive_command,
                print_passthrough_summary,
                run_git_in_repos,
            )
            from gitweave.git.operations import get_real_git

            if is_destructive_command(git_args) and not gw_yes:
                confirm = click.confirm(
                    f"This is a destructive command: git {' '.join(git_args)}\n"
                    f"Run across {len(target_repos)} repo(s)?",
                    default=False,
                    err=True,
                )
                if not confirm:
                    ctx.exit(0)
                    return

            interactive = is_interactive_command(git_args)
            git_binary = get_real_git()
            repos_dir = ws_ctx.config_manager.workspace_root / "repos"

            results = run_git_in_repos(
                git_binary=git_binary,
                git_args=git_args,
                repos=target_repos,
                repos_dir=repos_dir,
                console=console,
                interactive=interactive,
                is_tty=sys.stdout.isatty(),
                label=not gw_no_label,
            )

            from gitweave.cli.context import err_console

            # Errors go to stderr, so stdout carries only git's output
            exit_code = print_passthrough_summary(results, err_console)
            if exit_code != 0:
                sys.exit(exit_code)

        return git_passthrough

    def format_help(self, ctx: click.Context, formatter: click.HelpFormatter) -> None:
        """Extend the default help to document git pass-through.

        Args:
            ctx: The Click context.
            formatter: The Click help formatter.
        """
        super().format_help(ctx, formatter)
        formatter.write("\n")
        with formatter.section("Git Pass-Through"):
            formatter.write_text(
                "Any git command not listed above is automatically run across "
                "all configured repos. Examples:"
            )
            formatter.write_text("  gitweave log --oneline -5")
            formatter.write_text("  gitweave stash --gw-repos=api-service")
            formatter.write_text("  gitweave tag v1.0.0")
            formatter.write_text("")
            formatter.write_text("Use --gw-repos to target specific repos.")
            formatter.write_text("Use --gw-yes to skip destructive command prompts.")
            formatter.write_text("Use --gw-no-label for raw stdout when piping.")
            formatter.write_text("Use 'gitweave help <cmd>' for git documentation.")


# =============================================================================
# CLI Group Definition
# =============================================================================


@click.group(cls=GitWeaveGroup, invoke_without_command=True)
@click.option(
    "-v",
    "--verbose",
    is_flag=True,
    default=False,
    help="Enable verbose output.",
)
@click.option(
    "--debug",
    is_flag=True,
    default=False,
    envvar="GITWEAVE_DEBUG",
    show_envvar=True,
    help="Enable debug mode with detailed tracebacks showing local variables.",
)
@click.option(
    "--version",
    is_flag=True,
    default=False,
    help="Show version and exit.",
)
@click.pass_context
def _cli_group(ctx: click.Context, verbose: bool, debug: bool, version: bool) -> None:
    """GitWeave - Multi-repository development tool.

    Manage multiple git repositories as a unified workspace.
    Any git command not listed below is automatically run across
    all configured repos (e.g., 'gitweave log', 'gitweave stash').

    Use --gw-repos to target specific repos.
    Use 'gitweave help <cmd>' for git documentation.
    """
    # Install rich traceback handler for better error display
    # In debug mode, show local variables for easier debugging
    # Check environment variable as fallback for debug mode
    debug_mode = debug or os.environ.get("GITWEAVE_DEBUG", "").lower() in ("1", "true", "yes")
    install_rich_traceback(show_locals=debug_mode)

    ctx.ensure_object(WorkspaceContext)
    ctx.obj.verbose = verbose

    # Store debug flag in context for potential use by commands
    if not hasattr(ctx.obj, "debug"):
        ctx.obj.debug = debug_mode

    if version:
        console.print(f"gitweave version {__version__}")
        ctx.exit(0)

    if ctx.invoked_subcommand is None:
        console.print(ctx.get_help())


@_cli_group.command()
@pass_context
def version(ctx: WorkspaceContext) -> None:
    """Display the gitweave version information."""
    ctx.console.print(f"[bold blue]gitweave[/bold blue] version [green]{__version__}[/green]")


@_cli_group.command()
@pass_context
def info(ctx: WorkspaceContext) -> None:
    """Display information about gitweave and its configuration."""
    ctx.console.print("[bold]GitWeave CLI[/bold]")
    ctx.console.print(f"  Version: {__version__}")
    ctx.console.print("  Python package: gitweave")
    ctx.console.print("")
    ctx.console.print("[dim]Use 'gitweave --help' for available commands.[/dim]")


# =============================================================================
# CLI Wrapper for Lazy Loading
# =============================================================================


class _LazyCliWrapper:
    """Wrapper that ensures commands are registered before CLI invocation.

    This wrapper allows the CLI to be used directly (e.g., in tests) while
    ensuring that all commands are lazily loaded to avoid circular imports.
    """

    def __getattr__(self, name: str) -> object:
        """Delegate attribute access to _cli_group after registration."""
        _register_commands()
        return getattr(_cli_group, name)

    def __call__(self, *args: object, **kwargs: object) -> object:
        """Invoke the CLI after ensuring commands are registered."""
        _register_commands()
        return _cli_group(*args, **kwargs)


# Export 'cli' as a lazy wrapper
cli = _LazyCliWrapper()


# =============================================================================
# Workspace Discovery Helpers
# =============================================================================


def _find_workspace_root_fast() -> Path | None:
    """Walk up from cwd looking for .workspace/ directory.

    Returns:
        The workspace root ``Path`` if found, or ``None`` otherwise.
    """
    current = Path.cwd()
    while current != current.parent:
        if (current / ".workspace").is_dir():
            return current
        current = current.parent
    return None


def _is_inside_repo(workspace_root: Path) -> bool:
    """Check if cwd is inside a specific repo under workspace_root/repos/.

    Args:
        workspace_root: The detected workspace root directory.

    Returns:
        ``True`` if the current directory is inside a repo sub-directory.
    """
    cwd = Path.cwd()
    repos_dir = workspace_root / "repos"
    try:
        if not cwd.is_relative_to(repos_dir):
            return False
    except ValueError:
        return False
    relative = cwd.relative_to(repos_dir)
    return len(relative.parts) >= 1


# =============================================================================
# Main Entry Point
# =============================================================================


# Commands git does not have: they run gitweave anywhere, since handing them to
# git could only fail ("'pr' is not a git command"). Everything else is plain git
# outside a workspace and inside a repo, which keeps ``alias git=gitweave`` safe.
GITWEAVE_ONLY_COMMANDS = frozenset({"setup", "pr", "wiki", "suggest", "info"})


def _command_name(args: list[str]) -> str | None:
    """The first argument that is not an option: the command being run."""
    return next((arg for arg in args if not arg.startswith("-")), None)


def _hands_off_to_git(workspace_root: Path | None, args: list[str]) -> bool:
    """Whether this invocation is plain git rather than gitweave."""
    if _command_name(args) in GITWEAVE_ONLY_COMMANDS:
        return False
    return workspace_root is None or _is_inside_repo(workspace_root)


def main() -> None:
    """Main entry point for the gitweave CLI.

    This function serves as the CLI entry point as defined in pyproject.toml.
    Outside a workspace (no ``.workspace/`` found) or inside one of its
    repositories, it hands the command to the real git binary, except for
    the commands git does not have (``GITWEAVE_ONLY_COMMANDS``, such as
    ``setup``). Otherwise it launches the GitWeave CLI.
    """
    args = sys.argv[1:]
    if _hands_off_to_git(_find_workspace_root_fast(), args):
        from gitweave.git.operations import get_real_git

        real_git = get_real_git()
        os.execvp(real_git, [real_git, *args])

    install_rich_traceback(
        show_locals=os.environ.get("GITWEAVE_DEBUG", "").lower() in ("1", "true", "yes")
    )
    cli()


# Helpers are safe to import since they don't trigger pr_commands anymore
from gitweave.cli.helpers import (  # noqa: E402
    DEFAULT_REGISTRY_TEMPLATE,
    ConfigurationError,
    display_error,
    gitweave_error_handler,
    handle_gitweave_errors,
)

__all__ = [
    "DEFAULT_REGISTRY_TEMPLATE",
    "ConfigurationError",
    "GitWeaveContext",
    "GitHubOperationsProtocol",
    "GitOperationsProtocol",
    "GitWeaveGroup",
    "WorkspaceContext",
    "cli",
    "console",
    "gitweave_error_handler",
    "display_error",
    "handle_gitweave_errors",
    "install_rich_traceback",
    "main",
    "pass_context",
]


if __name__ == "__main__":
    main()
