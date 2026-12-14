"""Helper utilities for creating plugins.

This module provides convenience functions for converting existing
Click commands to plugin format without rewriting them entirely.

Example:
    >>> from gitweave.plugins.helpers import command_to_plugin
    >>>
    >>> @click.command()
    >>> def my_command():
    ...     pass
    >>>
    >>> plugin = command_to_plugin(
    ...     name="my-cmd",
    ...     description="My command description",
    ...     command_factory=lambda: my_command,
    ... )
"""

from __future__ import annotations

from collections.abc import Callable

import click

from gitweave.plugins.base import BasePRCommandPlugin


def command_to_plugin(
    name: str,
    description: str,
    command_factory: Callable[[], click.Command],
) -> BasePRCommandPlugin:
    """Convert a Click command factory to a plugin.

    This is useful for wrapping existing commands without rewriting them.
    The command factory is called each time create_command() is invoked,
    ensuring a fresh command instance.

    Args:
        name: Plugin/command name (e.g., "create", "list")
        description: Short description for help text
        command_factory: Function that returns the Click command

    Returns:
        A plugin instance wrapping the command

    Example:
        >>> @click.command()
        >>> @click.option("--verbose", is_flag=True)
        >>> def my_cmd(verbose):
        ...     print("Hello!")
        >>>
        >>> plugin = command_to_plugin(
        ...     name="hello",
        ...     description="Say hello",
        ...     command_factory=lambda: my_cmd,
        ... )
        >>>
        >>> # Now plugin.name == "hello"
        >>> # plugin.create_command() returns the Click command
    """

    class WrappedPlugin(BasePRCommandPlugin):
        """Dynamically created plugin wrapping an existing command."""

        @property
        def name(self) -> str:
            return name

        @property
        def description(self) -> str:
            return description

        def create_command(self) -> click.Command:
            return command_factory()

    return WrappedPlugin()


def create_plugin_class(
    plugin_name: str,
    plugin_description: str,
) -> type[BasePRCommandPlugin]:
    """Create a plugin class that can be subclassed.

    This is useful when you need a class to subclass rather than an instance.

    Args:
        plugin_name: The name property value
        plugin_description: The description property value

    Returns:
        A plugin class (not instance) with name and description set

    Example:
        >>> BaseListPlugin = create_plugin_class("list", "List items")
        >>>
        >>> class MyListPlugin(BaseListPlugin):
        ...     def create_command(self):
        ...         @click.command()
        ...         def cmd():
        ...             pass
        ...         return cmd
    """

    class GeneratedPlugin(BasePRCommandPlugin):
        @property
        def name(self) -> str:
            return plugin_name

        @property
        def description(self) -> str:
            return plugin_description

    GeneratedPlugin.__name__ = f"{plugin_name.title().replace('-', '')}Plugin"
    GeneratedPlugin.__qualname__ = GeneratedPlugin.__name__

    return GeneratedPlugin


__all__ = [
    "command_to_plugin",
    "create_plugin_class",
]
