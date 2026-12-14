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
    ├── init.py       # gitweave setup
    ├── status.py     # gitweave status, gitweave diff
    ├── sync.py       # gitweave sync, gitweave push
    ├── branch.py     # gitweave branch, gitweave checkout
    ├── commit.py     # gitweave commit
    ├── suggest.py    # gitweave suggest
    ├── wiki.py       # gitweave wiki build/view/ask (optional, quire)
    └── help.py       # gitweave help <cmd> (git man-page delegation)
```

The optional quire integration the commands call into lives next door, in
`gitweave/integrations/` (`wiki.py`, `quire.py`, `describe.py`, `reviewers.py`).

## Quick Reference

### Command Summary

| Command | Description |
|---------|-------------|
| `gitweave setup` | Create the workspace folders and clone repositories |
| `gitweave status` | Show status across all repositories |
| `gitweave diff [--full]` | Show changes summary or full diff |
| `gitweave sync` | Pull latest changes from all remotes |
| `gitweave push [-u]` | Push repos with unpushed commits |
| `gitweave branch <name>` | Create branch in all repositories |
| `gitweave checkout <branch>` | Switch to branch in all repos |
| `gitweave commit -m <msg> [-a]` | Commit in repos with changes |
| `gitweave suggest <task>` | Get repository recommendations |
| `gitweave pr create` | Create cross-linked PRs |
| `gitweave pr list` | List open PRs |
| `gitweave pr merge` | Merge PRs in dependency order |
| `gitweave pr review-status` | Show PR review/check status |
| `gitweave pr checks` | Show CI/CD check status |
| `gitweave pr describe <repo>` | Print a repo's branch, commits and diff as context for a description |
| `gitweave wiki build` / `view` / `ask` | Optional wiki of the repos, built by quire |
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

### Set Up a Workspace

```bash
# Set up in the current directory, cloning what .workspace/registry.yaml lists
gitweave setup

# Copy a registry from elsewhere, set up in another folder, skip prompts
gitweave setup --registry ./registry.yaml --workspace-dir ~/my-ws -y
```

Creates `.workspace/` and `repos/`, writes a template `registry.yaml` if there is none,
and clones the repositories the registry lists into `repos/`.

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

# Push repos that have commits not on the remote
gitweave push

# Push and set upstream tracking
gitweave push -u
```

### Branch Operations

```bash
# Create branch in all repos
gitweave branch feature/new-feature

# Create from specific base branch
gitweave branch feature/new-feature --from-branch main

# Only create in specific repos
gitweave branch feature/new-feature --repos shared-lib,api-service

# Checkout existing branch in all repos (repos without it are skipped)
gitweave checkout feature/existing-branch
```

`branch`, `commit` and `push` ask for confirmation; `-y` skips it.

### Commit Changes

```bash
# Commit with message
gitweave commit -m "Add new feature"

# Stage everything first (git add -A, so untracked files too) and commit
gitweave commit -m "Add new feature" -a

# Only commit in specific repos
gitweave commit -m "Fix bug" --repos shared-lib,api-service
```

### Repository Suggestions

```bash
# Get suggestions for a task
gitweave suggest "fix authentication bug in API"

# With minimum confidence threshold
gitweave suggest "update model deployment" --min-confidence 0.3

# Show every suggestion, with no threshold
gitweave suggest "add model endpoint" --all
```

### PR Commands

PR commands are routed through the active provider (detected automatically).

```bash
# Create cross-linked PRs
gitweave pr create --title "Add feature" --body "Description"
gitweave pr create --title "Draft PR" --draft

# List open PRs for the current branches
gitweave pr list

# Show PR review status
gitweave pr review-status
gitweave pr review-status --repos api-service

# Show CI/CD checks
gitweave pr checks
gitweave pr checks --failed-only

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
gitweave stash --gw-repos=shared-lib,api-service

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
| `--gw-no-label` | No `[repo]` line before each repo's output when piped |

**Behavior by context:**

| Context | Behavior |
|---------|----------|
| Inside workspace root | Run across all configured repos |
| Inside a repo subdirectory | Delegate to real git (IDE compatibility) |
| Outside any workspace | `setup`, `pr`, `wiki` and `suggest` run GitWeave; everything else (including `--help`, `--version` and `init`) is plain git |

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
| `workspace_root` | `Path \| None` | Root directory of workspace (attribute, set by `initialize()`) |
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
from gitweave.cli import WorkspaceContext, display_error, gitweave_error_handler, pass_context
from gitweave.core import GitError

@click.command()
@pass_context
@gitweave_error_handler  # Automatically catches and displays GitWeaveError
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
@gitweave_error_handler
def my_function():
    pass

# Context manager for error handling
with handle_gitweave_errors():
    risky_operation()
```

### Validation

```python
from gitweave.cli.helpers import resolve_repos
from gitweave.cli.validators import ensure_repos_not_empty, validate_and_filter_repos

# "auto" (repos with uncommitted changes), "all", or "a,b"
target = resolve_repos(ctx, "all")

# Prints a message and returns False when the list is empty
if not ensure_repos_not_empty(ctx, target, "all"):
    return

# Drops repos that are not cloned or not git repos, with a warning
validated = validate_and_filter_repos(ctx, target, operation_name="push")
if not validated.has_valid:
    sys.exit(1)
for repo in validated.valid_repos:
    ...
```

`require_valid_repos(...)` does the same as a decorator on a command.

### Progress Indicators

```python
from gitweave.cli.progress import print_results_summary, repo_progress

with repo_progress(repo_names, ctx.console, "Syncing") as tracker:
    for repo in tracker:
        try:
            sync_repo(repo)
            tracker.mark_success("Synced")
        except Exception as e:
            tracker.mark_failure(str(e))

print_results_summary(tracker.results, ctx.console, success_msg="Synced")
```

## PR Router

The `pr_router.py` module routes PR commands to the appropriate provider.

```python
from gitweave.cli.pr_router import pr_group

# The pr_group contains all PR subcommands
# It auto-detects the provider and loads provider-specific commands

# Commands are loaded from:
# 1. gitweave/providers/<provider>/plugins/ (built-in)
# 2. ~/.gitweave/plugins/<provider>/ (user, provider-specific)
# 3. ~/.gitweave/plugins/ (user, any provider)
```

### Available PR Commands

| Command | Description |
|---------|-------------|
| `pr create` | Create cross-linked PRs |
| `pr list` | List open PRs for the current branches |
| `pr describe` | Print branch, commits and diff as context for a PR description (`--local`: a model writes it) |
| `pr edit` | Edit PR title/body |
| `pr merge` | Merge PRs in dependency order |
| `pr open` | Open related PRs in the browser |
| `pr checks` | Show CI/CD check status |
| `pr review-status` | Show review status |
| `pr review-tui` | (Experimental) Interactive TUI for reviewing PRs |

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

        # 2. Build a click command on the fly that runs
        #    'git <cmd_name> <args>' across the repos (--gw-repos, --gw-yes, --gw-no-label)
        ...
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
