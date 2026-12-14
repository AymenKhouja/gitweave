# GitWeave Plugins Module

**Extensible plugin infrastructure for PR command plugins.**

The `gitweave.plugins` module provides the generic plugin infrastructure that enables GitWeave to be extended with custom PR commands. It includes protocol definitions, plugin discovery/loading, registry management, and helper utilities for creating plugins.

## Module Structure

```
plugins/
├── __init__.py       # Module exports and public API
├── base.py           # PRCommandPlugin protocol and base classes
├── loader.py         # Plugin discovery and loading
├── registry.py       # Plugin registry management
└── helpers.py        # Helper utilities for creating plugins
```

## Quick Reference

### Core Classes

| Class/Protocol | Purpose |
|----------------|---------|
| `PRCommandPlugin` | Protocol defining plugin interface |
| `BasePRCommandPlugin` | Convenient base class for plugins |
| `PluginContext` | Context provided to plugins |
| `PluginRegistry` | Manages collection of plugins |
| `PluginLoader` | Discovers and loads plugins |
| `ProviderPluginLoader` | Provider-specific plugin loading |

### Exceptions

| Exception | When Raised |
|-----------|-------------|
| `PluginError` | Base plugin exception |
| `PluginLoadError` | Plugin failed to load |
| `PluginInitializationError` | Plugin failed to initialize |
| `PluginNotFoundError` | Requested plugin not found |

### Key Functions

| Function | Description |
|----------|-------------|
| `discover_plugins()` | Discover plugins from default paths |
| `load_all_plugins()` | Discover and register all plugins |
| `register_plugin(plugin)` | Register a plugin globally |
| `get_registry()` | Get the global plugin registry |

## Creating a Plugin

### Basic Plugin

The simplest way to create a plugin is to extend `BasePRCommandPlugin`:

```python
# ~/.gitweave/plugins/github/pr_hello.py

from gitweave.plugins import BasePRCommandPlugin
import click

class HelloPlugin(BasePRCommandPlugin):
    """A simple hello world plugin."""

    @property
    def name(self) -> str:
        return "hello"

    @property
    def description(self) -> str:
        return "Say hello to the world"

    def create_command(self) -> click.Command:
        @click.command()
        @click.option("--name", default="World", help="Name to greet")
        def hello(name: str) -> None:
            """Say hello."""
            click.echo(f"Hello, {name}!")
        return hello

# Export the plugin instance
plugin = HelloPlugin()
```

After placing this file in `~/.gitweave/plugins/github/`, it becomes available as `gitweave pr hello`.

### Plugin with Context Access

Access workspace context for more advanced functionality:

```python
from gitweave.plugins import BasePRCommandPlugin, PluginContext
import click

class StatusPlugin(BasePRCommandPlugin):
    """Show PR status across all repos."""

    @property
    def name(self) -> str:
        return "workspace-status"

    @property
    def description(self) -> str:
        return "Show workspace PR status"

    def initialize(self, ctx: PluginContext) -> None:
        """Store context for later use."""
        super().initialize(ctx)
        # Now self.context is available

    def create_command(self) -> click.Command:
        plugin = self  # Capture for closure

        @click.command()
        @click.pass_context
        def workspace_status(ctx: click.Context) -> None:
            """Show PR status for all repos."""
            # Access via stored context
            git_ops = plugin.context.git_ops
            provider_ops = plugin.context.github_ops

            for repo in plugin.context.workspace_context.config.repo_names:
                status = git_ops.get_status(repo)
                click.echo(f"{repo}: {status.current_branch}")

        return workspace_status

plugin = StatusPlugin()
```

### Plugin Using Factory Pattern

Alternative: use a factory function instead of a module-level instance:

```python
# pr_factory.py

from gitweave.plugins import BasePRCommandPlugin
import click

class FactoryPlugin(BasePRCommandPlugin):
    def __init__(self, config: dict):
        self._config = config

    @property
    def name(self) -> str:
        return "factory"

    @property
    def description(self) -> str:
        return "Plugin created via factory"

    def create_command(self) -> click.Command:
        @click.command()
        def factory():
            pass
        return factory

def create_plugin() -> FactoryPlugin:
    """Factory function called by plugin loader."""
    config = {"setting": "value"}
    return FactoryPlugin(config)
```

## PRCommandPlugin Protocol

The `PRCommandPlugin` protocol defines the interface all plugins must implement:

```python
from typing import Protocol
import click

class PRCommandPlugin(Protocol):
    """Protocol for PR command plugins."""

    @property
    def name(self) -> str:
        """Unique command name (e.g., 'create', 'review')."""
        ...

    @property
    def description(self) -> str:
        """Short description for help text."""
        ...

    def create_command(self) -> click.Command:
        """Create and return the Click command."""
        ...

    def initialize(self, ctx: PluginContext) -> None:
        """Initialize with context (optional)."""
        ...

    def cleanup(self) -> None:
        """Clean up resources (optional)."""
        ...
```

## PluginContext

The `PluginContext` provides plugins with access to workspace resources:

```python
from gitweave.plugins import PluginContext

@dataclass
class PluginContext:
    workspace_context: WorkspaceContext  # Full workspace context
    verbose: bool = False                 # Verbose mode flag
    debug: bool = False                   # Debug mode flag
    extra: dict[str, object]              # Additional data

    @property
    def git_ops(self) -> GitOperationsProtocol:
        """Git operations instance."""
        ...

    @property
    def github_ops(self) -> GitHubOperationsProtocol:
        """GitHub operations instance."""
        ...
```

Usage in a plugin:

```python
def initialize(self, ctx: PluginContext) -> None:
    # Access git operations
    status = ctx.git_ops.get_status("my-repo")

    # Access GitHub operations
    if ctx.github_ops.check_authenticated():
        pr = ctx.github_ops.get_pr_for_branch("my-repo", "feature")

    # Check flags
    if ctx.verbose:
        print("Verbose mode enabled")
```

## Plugin Loading

### Plugin Discovery Locations

Plugins are discovered in priority order:

1. **Built-in** - `gitweave/providers/<provider>/plugins/pr_*.py`
2. **Provider-specific user** - `~/.gitweave/plugins/<provider>/pr_*.py`
3. **Generic user** - `~/.gitweave/plugins/pr_*.py`
4. **Environment** - `$GITWEAVE_PLUGIN_PATH/<provider>/pr_*.py`
5. **Config** - Paths in `registry.yaml` `plugin_paths`

When duplicate names are found, the first-loaded (higher priority) wins.

### File Naming Convention

Plugin files must follow the pattern `pr_*.py`:
- `pr_create.py`
- `pr_my_custom_command.py`
- `pr_review_stats.py`

### Plugin Export Methods

Plugins can be exported in two ways:

1. **Module-level `plugin` attribute**:
   ```python
   # pr_example.py
   plugin = MyPlugin()  # Instance at module level
   ```

2. **Factory function**:
   ```python
   # pr_example.py
   def create_plugin() -> MyPlugin:
       return MyPlugin()
   ```

### Using PluginLoader

```python
from gitweave.plugins import PluginLoader, discover_plugins

# Discover from default locations
plugins = discover_plugins()

# Custom loader with specific directories
loader = PluginLoader(plugins_dirs=[
    Path("/custom/plugins"),
    Path.home() / ".gitweave/plugins",
])
plugins = loader.discover()

# Load and register all plugins
from gitweave.plugins import load_all_plugins
load_all_plugins()
```

### Provider-Specific Loading

```python
from gitweave.plugins import ProviderPluginLoader

# Load plugins for GitHub provider
loader = ProviderPluginLoader(
    provider_name="github",
    include_builtin=True,       # Include gitweave built-in plugins
    include_builtin_provider=True,  # Include provider built-in plugins
)
plugins = loader.discover()

# With custom config
loader = ProviderPluginLoader(
    provider_name="github",
    config=workspace_config,  # Uses config.plugin_paths
)
```

## Plugin Registry

The `PluginRegistry` manages the collection of loaded plugins.

### Registration

```python
from gitweave.plugins import PluginRegistry, get_registry, register_plugin

# Using global registry
register_plugin(MyPlugin())

# Or directly
registry = get_registry()
registry.register(MyPlugin())

# Check registration
"my-command" in registry  # True
registry.has("my-command")  # True
```

### Retrieval

```python
registry = get_registry()

# Get by name (raises if not found)
plugin = registry.get("create")

# Get optionally (returns None if not found)
plugin = registry.get_optional("unknown")

# List all plugins
names = registry.names      # ['create', 'list', 'merge', ...]
plugins = registry.plugins  # [CreatePlugin(), ListPlugin(), ...]

# Iterate
for plugin in registry:
    print(f"{plugin.name}: {plugin.description}")
```

### Lifecycle Management

```python
from gitweave.plugins import PluginContext

registry = get_registry()

# Initialize all plugins
context = PluginContext(workspace_context=ctx)
failed = registry.initialize_all(context)
if failed:
    print(f"Failed to initialize: {failed}")

# Initialize specific plugin
registry.initialize("my-plugin", context)

# Cleanup
registry.cleanup("my-plugin")
registry.cleanup_all()

# Clear all
registry.clear()
```

### Testing

```python
from gitweave.plugins import reset_registry

# Reset to clean state
reset_registry()

# Now registry is fresh
registry = get_registry()
assert len(registry) == 0
```

## Helper Utilities

### Converting Commands to Plugins

```python
from gitweave.plugins import command_to_plugin
import click

@click.command()
@click.option("--verbose", is_flag=True)
def my_command(verbose: bool) -> None:
    """My command description."""
    pass

# Convert to plugin
plugin = command_to_plugin(
    command=my_command,
    name="my-command",
    description="My command description"
)
```

### Creating Plugin Classes Dynamically

```python
from gitweave.plugins import create_plugin_class
import click

@click.command()
def example_cmd() -> None:
    pass

# Create plugin class dynamically
PluginClass = create_plugin_class(
    command=example_cmd,
    name="example",
    description="Example plugin"
)

plugin = PluginClass()
```

## Best Practices

### 1. Keep Plugins Focused

Each plugin should do one thing well:

```python
class ReviewStatsPlugin(BasePRCommandPlugin):
    """Show PR review statistics - focused on one task."""

    @property
    def name(self) -> str:
        return "review-stats"
```

### 2. Handle Errors Gracefully

```python
def create_command(self) -> click.Command:
    @click.command()
    def my_cmd() -> None:
        try:
            # Plugin logic
            pass
        except Exception as e:
            click.echo(f"Error: {e}", err=True)
            raise click.Abort()
    return my_cmd
```

### 3. Use Type Hints

```python
from gitweave.plugins import BasePRCommandPlugin, PluginContext
import click

class TypedPlugin(BasePRCommandPlugin):
    _context: PluginContext | None = None

    def initialize(self, ctx: PluginContext) -> None:
        self._context = ctx

    def create_command(self) -> click.Command:
        # Type checker knows the return type
        ...
```

### 4. Document Your Plugins

```python
class WellDocumentedPlugin(BasePRCommandPlugin):
    """Plugin that demonstrates good documentation.

    This plugin shows how to properly document a GitWeave plugin
    with docstrings and command help text.

    Example:
        gitweave pr my-command --option value
    """

    @property
    def name(self) -> str:
        return "my-command"

    @property
    def description(self) -> str:
        return "Short description for plugin listing"

    def create_command(self) -> click.Command:
        @click.command()
        @click.option("--option", help="Detailed option description")
        def my_command(option: str) -> None:
            """Full command help text.

            This text appears when running 'gitweave pr my-command --help'.
            Include examples and usage notes here.
            """
            pass
        return my_command
```

### 5. Clean Up Resources

```python
class ResourcePlugin(BasePRCommandPlugin):
    _resource: SomeResource | None = None

    def initialize(self, ctx: PluginContext) -> None:
        super().initialize(ctx)
        self._resource = SomeResource()

    def cleanup(self) -> None:
        if self._resource:
            self._resource.close()
            self._resource = None
        super().cleanup()
```

## Example: Complete Plugin

```python
# ~/.gitweave/plugins/github/pr_summary.py
"""Plugin to show summary of all PRs in workspace."""

from gitweave.plugins import BasePRCommandPlugin, PluginContext
import click
from rich.console import Console
from rich.table import Table

class PRSummaryPlugin(BasePRCommandPlugin):
    """Show summary of PRs across all repositories."""

    @property
    def name(self) -> str:
        return "summary"

    @property
    def description(self) -> str:
        return "Show PR summary across workspace"

    def create_command(self) -> click.Command:
        plugin = self

        @click.command()
        @click.option("--state", default="open", help="PR state filter")
        @click.pass_context
        def summary(ctx: click.Context, state: str) -> None:
            """Display summary of PRs across all repositories.

            Shows a table with PR number, title, and status for each
            repository in the workspace.
            """
            console = Console()
            table = Table(title=f"PR Summary ({state})")
            table.add_column("Repository")
            table.add_column("PR #")
            table.add_column("Title")
            table.add_column("Status")

            workspace_ctx = ctx.obj
            config = workspace_ctx.config
            provider_ops = workspace_ctx.provider_ops

            for repo in config.repo_names:
                try:
                    prs = provider_ops.list_prs(repo, state=state, limit=5)
                    for pr in prs:
                        table.add_row(repo, str(pr.number), pr.title, pr.state)
                except Exception as e:
                    table.add_row(repo, "-", f"Error: {e}", "-")

            console.print(table)

        return summary

# Export plugin instance
plugin = PRSummaryPlugin()
```

## See Also

- [Main GitWeave Documentation](../README.md)
- [Providers Module](../providers/README.md) - Provider-specific plugins
- [CLI Module](../cli/README.md) - CLI integration
- [Core Module](../core/README.md) - Protocols and types
