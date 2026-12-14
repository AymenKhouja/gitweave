# GitWeave CLI Module

**Command-line interface for multi-repository workflow orchestration.**

The `gitweave.cli` module provides the command-line interface for GitWeave, built on Click with rich terminal output. It includes workspace management commands, a context system for sharing state between commands, and a router for provider-specific PR commands.

## Module Structure

```
cli/
├── __init__.py       # Main CLI entry point and command group
├── context.py        # WorkspaceContext for shared state
├── helpers.py        # Helper functions and decorators
├── validators.py     # Input validation utilities
├── progress.py       # Progress indicators and spinners
├── pr_router.py      # Router for provider-specific PR commands
└── commands/         # Individual CLI commands
    ├── __init__.py   # Command exports
    ├── init.py       # gitweave init
    ├── status.py     # gitweave status, gitweave diff
    ├── sync.py       # gitweave sync, gitweave push
    ├── branch.py     # gitweave branch, gitweave checkout
    ├── commit.py     # gitweave commit
    ├── suggest.py    # gitweave suggest
    └── help.py       # gitweave help <cmd> (git man-page delegation)
```

## Quick Reference

### Command Summary

| Command | Description |
|---------|-------------|
| `gitweave init` | Initialize workspace and clone repositories |
| `gitweave status` | Show status across all repositories |
| `gitweave diff [--full]` | Show changes summary or full diff |
| `gitweave sync` | Pull latest changes from all remotes |
| `gitweave push [-u]` | Push branches to remote |
| `gitweave branch <name>` | Create branch across repositories |
| `gitweave checkout <branch>` | Switch to branch across repos |
| `gitweave commit -m <msg> [-a]` | Commit changes |
| `gitweave suggest <task>` | Get repository recommendations |
| `gitweave pr create` | Create cross-linked PRs |
| `gitweave pr list` | List open PRs |
| `gitweave pr merge` | Merge PRs in dependency order |
| `gitweave pr review-status` | Show PR review/check status |
| `gitweave pr checks` | Show CI/CD check status |
| `gitweave <git-cmd> [args]` | Run any git command across all repos (pass-through) |
| `gitweave help <cmd>` | Show git's man-page help for any command |
| `gw <any-command>` | Short alias for `gitweave` (identical behavior) |

### Key Classes

| Class | Purpose |
|-------|---------|
| `WorkspaceContext` | Shared context with lazy-loaded operations |
| `pass_context` | Decorator to inject context into commands |
| `console` | Rich Console for formatted output |
| `GitWeaveGroup` | Custom Click Group that delegates unknown commands to git |

## Command-Line Usage

### Global Options

```bash
gitweave --help              # Show help for all commands
gitweave --version           # Show version
gitweave -v, --verbose       # Enable verbose output
gitweave --debug             # Enable debug mode with detailed tracebacks
```

The `--debug` flag (or `GITWEAVE_DEBUG=1` environment variable) enables:
- Rich-formatted tracebacks
- Local variable display in stack traces
- More detailed error information

### Initialize Workspace

```bash
# Initialize new workspace in current directory
gitweave init

# With verbose output
gitweave init -v
```

Creates `.workspace/registry.yaml` and clones repositories defined in the configuration.

### Check Status

```bash
# Show status across all repos
gitweave status

# Show changes summary
gitweave diff

# Show full diff output
gitweave diff --full
```

Status shows:
- Current branch for each repo
- Uncommitted changes
- Ahead/behind remote tracking branch

### Sync with Remote

```bash
# Pull updates from all repos
gitweave sync

# Push all repos to remote
gitweave push

# Push and set upstream tracking
gitweave push -u
```

### Branch Operations

```bash
# Create branch across all repos
gitweave branch feature/new-feature

# Create from specific base branch
gitweave branch feature/new-feature --from main

# Only create in specific repos
gitweave branch feature/new-feature --repos repo1,repo2

# Checkout existing branch across repos
gitweave checkout feature/existing-branch

# Only checkout in repos where branch exists
gitweave checkout feature/existing-branch --if-exists
```

### Commit Changes

```bash
# Commit with message
gitweave commit -m "Add new feature"

# Commit all tracked changes (auto-stage)
gitweave commit -m "Add new feature" -a

# Only commit in specific repos
gitweave commit -m "Fix bug" --repos repo1,repo2
```

### Repository Suggestions

```bash
# Get suggestions for a task
gitweave suggest "fix authentication bug in API"

# With minimum confidence threshold
gitweave suggest "update model deployment" --min-confidence 0.3

# Output as JSON
gitweave suggest "add dashboard widget" --json
```

### PR Commands

PR commands are routed through the active provider (detected automatically).

```bash
# Create cross-linked PRs
gitweave pr create --title "Add feature" --body "Description"
gitweave pr create --title "Draft PR" --draft

# List open PRs
gitweave pr list
gitweave pr list --state closed

# Show PR review status
gitweave pr review-status
gitweave pr review-status --pr 42

# Show CI/CD checks
gitweave pr checks
gitweave pr checks --pr 42

# Merge PRs
gitweave pr merge --method squash
gitweave pr merge --method squash --delete-branch
```

### Git Pass-Through

Any command not recognized as a built-in gitweave command is automatically forwarded to `git` and executed across all configured repositories.

```bash
# Any git command works
gitweave log --oneline -5              # git log across all repos
gitweave stash                         # git stash in all repos
gitweave tag v1.0.0                    # git tag in all repos
gw log --oneline -5               # short alias

# Target specific repos
gitweave stash --gw-repos=frontend,backend

# Destructive commands prompt for confirmation
gitweave reset --hard HEAD~1           # shows confirmation prompt
gitweave reset --hard --gw-yes         # skip confirmation

# Interactive commands run one repo at a time
gitweave rebase -i HEAD~3              # per-repo interactive session

# Help
gitweave help stash                    # shows git's man-page help
```

**Pass-through flags** (prefixed with `gw-` to avoid git flag conflicts):

| Flag | Description |
|------|-------------|
| `--gw-repos=<repos>` | Comma-separated repo names to target (default: all) |
| `--gw-yes` | Skip destructive command confirmation |

**Behavior by context:**

| Context | Behavior |
|---------|----------|
| Inside workspace root | Run across all configured repos |
| Inside a repo subdirectory | Delegate to real git (IDE compatibility) |
| Outside any workspace | Delegate to real git transparently |

## WorkspaceContext

The `WorkspaceContext` class provides shared state and lazy-loaded access to operations.

### Basic Usage

```python
from gitweave.cli import WorkspaceContext, pass_context
import click

@click.command()
@pass_context
def my_command(ctx: WorkspaceContext) -> None:
    """Example command using workspace context."""
    # Access configuration
    config = ctx.config
    print(f"Repositories: {config.repo_names}")

    # Access git operations
    for repo in config.repo_names:
        status = ctx.git_ops.get_status(repo)
        print(f"{repo}: {status.current_branch}")

    # Access provider operations (GitHub, GitLab, etc.)
    if ctx.provider_ops.check_authenticated():
        print(f"Provider: {ctx.provider.display_name}")
```

### Properties

| Property | Type | Description |
|----------|------|-------------|
| `workspace_root` | `Path` | Root directory of workspace |
| `verbose` | `bool` | Verbose output enabled |
| `debug` | `bool` | Debug mode enabled |
| `console` | `Console` | Rich console for output |
| `config_manager` | `ConfigManager` | Configuration loader |
| `config` | `WorkspaceConfig` | Workspace configuration |
| `git_ops` | `GitOperationsProtocol` | Git operations |
| `provider` | `ProviderPlugin` | Active provider (GitHub, etc.) |
| `provider_ops` | `ProviderOperationsProtocol` | Provider operations |
| `github_ops` | `GitHubOperationsProtocol` | GitHub operations (backward compat) |

### Dependency Injection for Testing

```python
from gitweave.cli import WorkspaceContext

# Create context with mock implementations
ctx = WorkspaceContext()
ctx._git_ops = MockGitOperations()
ctx._provider_ops = MockProviderOperations()

# Now commands using ctx will use mocks
```

### Provider Auto-Detection

The context automatically detects the appropriate provider from repository remote URLs:

```python
ctx = WorkspaceContext()
ctx.initialize()

# Provider is auto-detected from first repo's remote URL
print(ctx.provider.name)         # "github"
print(ctx.provider.display_name) # "GitHub"
```

## Creating Custom Commands

### Simple Command

```python
import click
from gitweave.cli import pass_context, WorkspaceContext

@click.command()
@click.option("--verbose", "-v", is_flag=True, help="Verbose output")
@pass_context
def my_command(ctx: WorkspaceContext, verbose: bool) -> None:
    """My custom command description."""
    ctx.initialize()  # Ensure workspace is loaded

    for repo in ctx.config.repo_names:
        status = ctx.git_ops.get_status(repo)
        if verbose:
            ctx.console.print(f"[bold]{repo}[/bold]: {status.current_branch}")
```

### Command with Error Handling

```python
import click
from gitweave.cli import pass_context, handle_gitweave_errors, display_error
from gitweave.core import GitWeaveError, GitError

@click.command()
@pass_context
@handle_gitweave_errors  # Automatically catches and displays GitWeaveError
def my_command(ctx: WorkspaceContext) -> None:
    """Command with automatic error handling."""
    ctx.initialize()

    try:
        # Operations that might fail
        ctx.git_ops.push("my-repo")
    except GitError as e:
        display_error(e)
        raise click.Abort()
```

### Registering with CLI

```python
from gitweave.cli import cli

# Commands are registered in cli/__init__.py
# Add your command to _register_commands():

def _register_commands() -> None:
    from your_module import my_command
    _cli_group.add_command(my_command)
```

## Helper Functions

### Error Handling

```python
from gitweave.cli.helpers import (
    display_error,
    handle_gitweave_errors,
    gitweave_error_handler,
)

# Display error with formatting
display_error(error)

# Decorator for automatic error handling
@handle_gitweave_errors
def my_function():
    pass

# Context manager for error handling
with gitweave_error_handler():
    risky_operation()
```

### Validation

```python
from gitweave.cli.validators import (
    validate_branch_name,
    validate_repo_names,
    BranchNameValidator,
    RepoNamesValidator,
)

# Validate branch name format
validate_branch_name("feature/new-feature")  # OK
validate_branch_name("invalid branch name")  # Raises ValidationError

# Validate repository names against config
validate_repo_names(["repo1", "repo2"], config)  # OK
validate_repo_names(["unknown-repo"], config)    # Raises ValidationError

# Click validators for options
@click.option("--branch", callback=BranchNameValidator())
@click.option("--repos", callback=RepoNamesValidator(ctx))
```

### Progress Indicators

```python
from gitweave.cli.progress import (
    create_progress_spinner,
    create_multi_repo_progress,
    RepoProgressTask,
)

# Simple spinner
with create_progress_spinner("Cloning...") as progress:
    clone_repository()

# Multi-repo progress
with create_multi_repo_progress(repo_names) as progress:
    for repo in repo_names:
        progress.update_repo(repo, "Syncing...")
        sync_repo(repo)
        progress.complete_repo(repo)
```

## PR Router

The `pr_router.py` module routes PR commands to the appropriate provider.

```python
from gitweave.cli.pr_router import pr_group

# The pr_group contains all PR subcommands
# It auto-detects the provider and loads provider-specific commands

# Commands are loaded from:
# 1. gitweave/providers/<provider>/plugins/ (built-in)
# 2. ~/.gitweave/providers/<provider>/plugins/ (user)
# 3. GITWEAVE_PLUGIN_PATH/<provider>/ (environment)
```

### Available PR Commands

| Command | Description |
|---------|-------------|
| `pr create` | Create cross-linked PRs |
| `pr list` | List open PRs |
| `pr describe` | Show PR details |
| `pr edit` | Edit PR title/body |
| `pr merge` | Merge PRs |
| `pr open` | Open PR in browser |
| `pr checks` | Show CI/CD check status |
| `pr review-status` | Show review status |
| `pr review` | Submit a review |

## Environment Variables

| Variable | Description |
|----------|-------------|
| `GITWEAVE_DEBUG` | Enable debug mode (`1`, `true`, or `yes`) |
| `GITWEAVE_PLUGIN_PATH` | Colon-separated paths for plugins |
| `GITWEAVE_GIT_PATH` | Override path to the real git binary (for pass-through) |

## Design Patterns

### Lazy Loading

Commands are registered lazily to avoid circular imports:

```python
# In cli/__init__.py
_commands_registered = False

def _register_commands() -> None:
    global _commands_registered
    if _commands_registered:
        return
    _commands_registered = True

    # Import commands here to avoid circular imports
    from gitweave.cli.commands.status import status
    _cli_group.add_command(status)
```

### Git Pass-Through (GitWeaveGroup)

The `GitWeaveGroup` custom Click group intercepts unknown commands and creates dynamic pass-through commands:

```python
# In cli/__init__.py
class GitWeaveGroup(click.Group):
    def get_command(self, ctx, cmd_name):
        # 1. Try built-in command first
        cmd = super().get_command(ctx, cmd_name)
        if cmd is not None:
            return cmd

        # 2. Create dynamic pass-through command
        # Runs 'git <cmd_name> <args>' across all repos
        return create_passthrough_command(cmd_name)
```

### Context Decorator

The `pass_context` decorator injects `WorkspaceContext`:

```python
from gitweave.cli import pass_context

@click.command()
@pass_context
def my_command(ctx: WorkspaceContext) -> None:
    # ctx is automatically injected
    pass
```

### Rich Output

All commands use Rich for formatted output:

```python
from gitweave.cli import console

console.print("[bold green]Success![/bold green]")
console.print("[red]Error:[/red] Something went wrong")

# Tables
from rich.table import Table
table = Table(title="Status")
table.add_column("Repo")
table.add_column("Branch")
console.print(table)
```

## See Also

- [Main GitWeave Documentation](../README.md)
- [Core Module](../core/README.md) - Configuration and types
- [Providers Module](../providers/README.md) - Provider implementations
- [Plugins Module](../plugins/README.md) - Plugin system for PR commands
