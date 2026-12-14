"""Built-in help command that delegates to git help."""

from __future__ import annotations

import os

import click


@click.command("help")
@click.argument("command", required=False, default=None)
def help_cmd(command: str | None) -> None:
    """Show git help for a command.

    Runs 'git help <command>' to display git's man-page documentation.
    Without a command, shows 'git help'.
    """
    from gitweave.git.operations import get_real_git

    real_git = get_real_git()
    args = [real_git, "help"]
    if command:
        args.append(command)
    os.execvp(real_git, args)
