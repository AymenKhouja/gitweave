# GitWeave Architecture

Technical design and implementation details for GitWeave.

## Table of Contents

- [Overview](#overview)
- [Design Principles](#design-principles)
- [System Architecture](#system-architecture)
- [Module Details](#module-details)
- [Data Flow](#data-flow)
- [Key Algorithms](#key-algorithms)
- [Technical Decisions](#technical-decisions)
- [Future Enhancements](#future-enhancements)

## Overview

GitWeave is a Python-based CLI tool that orchestrates multi-repository workflows. It's built as a modular system with clear separation of concerns:

- **Config Layer**: Reads and validates workspace configuration
- **Operations Layer**: Abstracts git and GitHub operations
- **Intelligence Layer**: Provides suggestions and validation
- **CLI Layer**: User interface with rich formatting

## Design Principles

### 1. Separation of Concerns

Each module has a single, well-defined responsibility:
- `config.py` - Configuration management
- `git_ops.py` - Git operations
- `github_ops.py` - GitHub PR operations
- `detector.py` - Repository suggestions
- `cli.py` - User interface
- `exceptions.py` - Error handling

### 2. Dependency Awareness

The system understands repository dependencies and uses this knowledge throughout:
- Topological sorting for operation ordering
- Dependency-based suggestions
- Validation of dependency integrity

### 3. Fail-Fast with Helpful Errors

Validation happens early, before expensive operations:
- Validate before creating PRs (commits, pushes, branch state)
- Provide actionable error messages
- Suggest recovery commands

### 4. Rich User Experience

Terminal output is designed for clarity:
- Color-coded status information
- Progress indicators for long operations
- Formatted tables and lists
- Helpful suggestions and tips

### 5. Lazy Loading

Expensive resources are loaded only when needed:
- Git repos loaded on first access
- GitHub auth checked only when needed
- Config cached after first load

## System Architecture

```
┌─────────────────────────────────────────────────────────┐
│                        CLI Layer                         │
│  (cli.py - Click commands, Rich formatting)            │
└─────────────────────────────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│                   Intelligence Layer                     │
│  (detector.py - Suggestions, validation)                │
└─────────────────────────────────────────────────────────┘
                           │
                           ▼
┌──────────────────────┬──────────────────────────────────┐
│   Operations Layer   │         Config Layer             │
│                      │                                  │
│  git_ops.py          │  config.py                       │
│  - Git operations    │  - Load registry.yaml            │
│  - GitPython wrapper │  - Dependency resolution         │
│                      │  - Topological sorting           │
│  github_ops.py       │                                  │
│  - PR creation       │                                  │
│  - PR linking        │                                  │
│  - gh CLI wrapper    │                                  │
└──────────────────────┴──────────────────────────────────┘
                           │
                           ▼
┌─────────────────────────────────────────────────────────┐
│                   Exception Layer                        │
│  (exceptions.py - Custom exceptions with suggestions)   │
└─────────────────────────────────────────────────────────┘
```

## Module Details

### `config.py` - Configuration Management

**Responsibility:** Load, validate, and provide access to workspace configuration.

**Key Classes:**

1. **`RepoConfig`** (dataclass, frozen):
   ```python
   @dataclass(frozen=True)
   class RepoConfig:
       url: str
       type: str
       primary: bool
       depends_on: list[str]
       test_command: Optional[str]
   ```
   - Immutable repository configuration
   - Validates type is in allowed values
   - Stores dependency relationships

2. **`WorkspaceConfig`**:
   ```python
   class WorkspaceConfig:
       repos: Dict[str, RepoConfig]
       suggestion_rules: List[SuggestionRule]
       pr_template: str
   ```
   - Contains all workspace configuration
   - Provides dependency analysis methods
   - Implements topological sorting

3. **`ConfigManager`**:
   ```python
   class ConfigManager:
       def load_registry(self) -> WorkspaceConfig
   ```
   - Finds workspace root
   - Loads and parses registry.yaml
   - Caches loaded configuration

**Key Methods:**

- `get_dependencies(repo)` - Get all transitive dependencies (DFS)
- `get_dependents(repo)` - Get all repos that depend on this one
- `topological_sort(repos)` - Order repos by dependencies (Kahn's algorithm)

**Algorithms:**

*Transitive Dependencies (DFS):*
```python
def get_dependencies(self, repo_name: str) -> List[str]:
    # Depth-first search to find all dependencies
    visited = set()
    result = []

    def dfs(name: str):
        if name in visited:
            return
        visited.add(name)

        for dep in self.repos[name].depends_on:
            dfs(dep)
            if dep not in result:
                result.append(dep)

    dfs(repo_name)
    return result
```

*Topological Sort (Kahn's Algorithm):*
```python
def topological_sort(self, repos: List[str]) -> List[str]:
    # Build in-degree map
    in_degree = {repo: 0 for repo in repos}
    for repo in repos:
        for dep in self.repos[repo].depends_on:
            if dep in in_degree:
                in_degree[dep] += 1

    # Process nodes with no dependencies
    queue = [repo for repo in repos if in_degree[repo] == 0]
    result = []

    while queue:
        repo = queue.pop(0)
        result.append(repo)

        for dep in self.repos[repo].depends_on:
            if dep in in_degree:
                in_degree[dep] -= 1
                if in_degree[dep] == 0:
                    queue.append(dep)

    if len(result) != len(repos):
        raise ValueError("Circular dependency detected")

    return result
```

### `git_ops.py` - Git Operations

**Responsibility:** Abstract git operations using GitPython.

**Key Classes:**

1. **`GitStatus`** (dataclass):
   ```python
   @dataclass
   class GitStatus:
       current_branch: str
       is_dirty: bool
       untracked_files: List[str]
       modified_files: List[str]
       staged_files: List[str]
       ahead: int
       behind: int
   ```

2. **`GitOperations`**:
   ```python
   class GitOperations:
       def __init__(self, workspace_root: Path)
   ```

**Key Methods:**

- `get_status(repo)` - Get repository status
- `has_uncommitted_changes(repo)` - Check if repo is dirty
- `create_branch(repo, name)` - Create new branch
- `checkout_branch(repo, name)` - Checkout existing branch
- `commit(repo, message)` - Create commit
- `push(repo, remote, branch)` - Push to remote
- `pull(repo, remote, branch)` - Pull from remote
- `get_diff_summary(repo)` - Get diff statistics

**Design Decisions:**

- **GitPython wrapper**: Provides Python-native interface to git
- **Error handling**: Converts GitPython exceptions to custom exceptions
- **Status caching**: Status objects can be cached short-term
- **Path handling**: All paths are absolute from workspace root

### `github_ops.py` - GitHub Operations

**Responsibility:** Manage GitHub PRs using gh CLI.

**Key Classes:**

1. **`PRInfo`** (dataclass):
   ```python
   @dataclass
   class PRInfo:
       number: int
       title: str
       state: str
       url: str
       body: Optional[str]
   ```

2. **`GitHubOperations`**:
   ```python
   class GitHubOperations:
       def __init__(self, workspace_root: Path)
   ```

**Key Methods:**

- `check_gh_installed()` - Verify gh CLI is available
- `check_gh_auth()` - Verify authentication
- `can_create_pr(repo)` - Check if PR creation is possible
- `create_pr(repo, title, body)` - Create single PR
- `create_prs_linked(repos, title_template, body_template, base)` - **core feature**
- `get_pr_for_branch(repo, branch)` - Find existing PR
- `update_pr_body(repo, pr_number, body)` - Update PR description

**Core Feature: `create_prs_linked()`**

This implements automatic bidirectional PR linking:

```python
def create_prs_linked(self, repos_data, base="main"):
    # Phase 1: Create PRs in dependency order
    for repo_name in sorted_repos:
        # Get dependencies for this repo
        deps = config.get_dependencies(repo_name)

        # Build "Related Changes" section with dependency PRs
        dep_links = [f"- {org}/{dep}#{prs[dep].number}"
                    for dep in deps if dep in prs]

        # Create PR with dependency links
        body = template.format(
            description=description,
            related_prs=dep_links or "(none)"
        )
        pr = self.create_pr(repo_name, title, body)
        prs[repo_name] = pr

    # Phase 2: Update earlier PRs with forward links
    for repo_name in sorted_repos:
        # Find repos that depend on this one
        dependents = config.get_dependents(repo_name)
        dependent_prs = [dep for dep in dependents if dep in prs]

        if dependent_prs:
            # Add "This change is used by:" section
            forward_links = [f"- {org}/{dep}#{prs[dep].number}"
                           for dep in dependent_prs]

            # Update PR body
            updated_body = original_body + "\n\n" + forward_section
            self.update_pr_body(repo_name, prs[repo_name].number, updated_body)
```

**Why gh CLI vs GitHub API:**
- Easier authentication (user's existing gh auth)
- No need to manage API tokens
- Respects user's GitHub configuration
- Simpler subprocess interface

### `detector.py` - Repository Suggestions

**Responsibility:** Suggest which repos need changes based on task description.

**Key Classes:**

1. **`Suggestion`** (dataclass):
   ```python
   @dataclass
   class Suggestion:
       repo: str
       confidence: float  # 0.0 to 1.0
       reasons: List[str]
   ```

2. **`RepoSuggestionEngine`**:
   ```python
   class RepoSuggestionEngine:
       def __init__(self, config: WorkspaceConfig)
       def suggest(self, task_description: str) -> List[Suggestion]
   ```

**Suggestion Algorithm:**

```python
def suggest(self, task_description: str) -> List[Suggestion]:
    suggestions = {}

    # Step 1: Keyword matching
    keywords = self._extract_keywords(task_description)
    for keyword in keywords:
        for repo in self._keyword_index.get(keyword, []):
            if repo not in suggestions:
                suggestions[repo] = []
            suggestions[repo].append(f"keyword: {keyword}")

    # Step 2: Explicit repo mentions
    for repo in self.config.repos:
        if repo in task_description.lower():
            if repo not in suggestions:
                suggestions[repo] = []
            suggestions[repo].append(f"mentioned explicitly")

    # Step 3: Add dependent repos
    base_repos = list(suggestions.keys())
    for repo in base_repos:
        dependents = self.config.get_dependents(repo)
        for dep in dependents:
            if dep not in suggestions:
                suggestions[dep] = []
            suggestions[dep].append(f"depends on: {repo}")

    # Step 4: Calculate confidence scores
    results = []
    for repo, reasons in suggestions.items():
        confidence = self._calculate_confidence(repo, reasons)
        results.append(Suggestion(repo, confidence, reasons))

    # Sort by confidence
    return sorted(results, key=lambda s: s.confidence, reverse=True)
```

**Confidence Scoring:**
- Base score: `len(reasons) * 0.15`
- Boost for explicit mention: `* 1.5`
- Boost for primary repos: `* 1.2`
- Penalty for dependency-only: `* 0.6`
- Capped at `1.0`

### `cli.py` - User Interface

**Responsibility:** Provide CLI commands and rich formatting.

**Key Classes:**

1. **`WorkspaceContext`**:
   ```python
   class WorkspaceContext:
       workspace_root: Optional[Path]
       _config: Optional[WorkspaceConfig]  # Lazy-loaded
       _git_ops: Optional[GitOperations]   # Lazy-loaded
       _github_ops: Optional[GitHubOperations]  # Lazy-loaded
   ```
   - Shared context across commands
   - Lazy-loads expensive resources
   - Validates workspace before operations

**Command Structure:**

All commands follow this pattern:
```python
@cli.command()
@click.option(...)
@gitweave_error_handler  # Catches and formats exceptions
def command_name(ctx, ...):
    # 1. Get context
    workspace_ctx = ctx.obj

    # 2. Validate prerequisites
    # ...

    # 3. Perform operation
    # ...

    # 4. Display results with Rich formatting
    console.print(...)
```

**Error Handling:**

```python
@contextmanager
def handle_gitweave_errors():
    try:
        yield
    except GitWeaveError as e:
        display_error(e.message, e.suggestion)
        sys.exit(1)
    except Exception as e:
        display_error(str(e), "Check logs for details")
        sys.exit(1)
```

### `exceptions.py` - Error Handling

**Responsibility:** Custom exception hierarchy with recovery suggestions.

**Exception Hierarchy:**

```
GitWeaveError
├── WorkspaceError
│   └── WorkspaceNotFoundError
├── ConfigError
│   ├── RegistryNotFoundError
│   ├── InvalidConfigError
│   └── CircularDependencyError
├── GitError
│   ├── RepositoryNotFoundError
│   ├── BranchNotFoundError
│   ├── CloneError
│   ├── RemoteOperationError
│   └── UncommittedChangesError
├── GitHubError
│   ├── GitHubAuthError
│   ├── GitHubCLINotFoundError
│   ├── PRCreationError
│   └── PRUpdateError
├── DependencyError
│   └── MissingDependencyError
└── ValidationError
```

**Design:**

Each exception includes:
- `message` - What went wrong
- `suggestion` - How to fix it

Example:
```python
raise WorkspaceNotFoundError(
    "Workspace not initialized",
    suggestion="Run `gitweave init` to create workspace structure"
)
```

## Data Flow

### PR Creation Flow

```
User: gitweave pr create
    │
    ▼
1. CLI validates workspace
    │
    ▼
2. Get repos with changes (GitOperations)
    │
    ▼
3. Check uncommitted/unpushed (GitOperations)
    │
    ▼
4. Topological sort (Config)
    │
    ▼
5. Create PRs in order (GitHubOperations)
   ├─ Create PR for repo A (no deps)
   │  └─ Link: none
   │
   ├─ Create PR for repo B (depends on A)
   │  └─ Link: "Depends on: A#123"
   │
   └─ Create PR for repo C (depends on A)
      └─ Link: "Depends on: A#123"
    │
    ▼
6. Update earlier PRs (GitHubOperations)
   └─ Update PR A#123
      └─ Add: "Used by: B#456, C#789"
    │
    ▼
7. Display summary (CLI with Rich)
```

### Suggestion Flow

```
User: gitweave suggest "add text classification"
    │
    ▼
1. CLI invokes SuggestionEngine
    │
    ▼
2. Extract keywords ["add", "classifier", "classification"]
    │
    ▼
3. Match against suggestion_rules
   ├─ "classifier" → ml-models (keyword match)
   └─ "classification" → ml-models (keyword match)
    │
    ▼
4. Add dependent repos
   └─ ml-models depends on core → suggest core
    │
    ▼
5. Calculate confidence scores
   ├─ ml-models: 85% (2 keywords, primary)
   └─ core: 45% (dependency only)
    │
    ▼
6. Format and display (CLI with Rich)
```

## Key Algorithms

### Topological Sort (Kahn's Algorithm)

**Purpose:** Order repos by dependencies for sequential operations.

**Complexity:** O(V + E) where V = repos, E = dependencies

**Implementation:**
1. Build in-degree map (count incoming edges)
2. Start with nodes of in-degree 0 (no dependencies)
3. Process each node:
   - Add to result
   - Decrease in-degree of dependents
   - Add dependents with in-degree 0 to queue
4. If result length < input length, circular dependency exists

**Usage:**
- PR creation order
- Dependency validation
- Test execution order (future)

### Transitive Dependencies (DFS)

**Purpose:** Find all dependencies of a repo (not just direct deps).

**Complexity:** O(V + E)

**Implementation:**
1. Maintain visited set to avoid cycles
2. Recursively visit all dependencies
3. Add to result in post-order (dependencies before dependents)

**Usage:**
- PR linking
- Dependency suggestions
- Validation

### Keyword Matching with Word Boundaries

**Purpose:** Match keywords without false positives from substrings.

**Implementation:**
```python
def _keyword_matches(self, text: str, keyword: str) -> bool:
    pattern = r'\b' + re.escape(keyword) + r'\b'
    return bool(re.search(pattern, text, re.IGNORECASE))
```

**Example:**
- "model" matches "add model endpoint" ✓
- "model" does NOT match "remodeling" ✗

## Technical Decisions

### Why Click for CLI?

**Alternatives considered:** argparse, typer

**Chosen:** Click

**Reasons:**
- Mature, widely used
- Excellent documentation
- Nested command groups
- Automatic help generation
- Context passing between commands

### Why Rich for Formatting?

**Alternatives considered:** colorama, termcolor

**Chosen:** Rich

**Reasons:**
- Beautiful tables, progress bars, panels
- Automatic terminal capability detection
- Consistent API for all formatting
- Active development

### Why GitPython?

**Alternatives considered:** subprocess with git commands

**Chosen:** GitPython

**Reasons:**
- Python-native API
- Type hints
- Better error handling
- Repository object model

### Why gh CLI for GitHub?

**Alternatives considered:** PyGithub, direct REST API

**Chosen:** gh CLI via subprocess

**Reasons:**
- User's existing authentication
- No token management
- Respects GitHub config
- Simple subprocess interface
- Official GitHub tool

### Why YAML for Config?

**Alternatives considered:** JSON, TOML, Python files

**Chosen:** YAML

**Reasons:**
- Human-readable
- Comments supported
- Standard for config files
- Good Python library (PyYAML)
- Familiar to developers

### Lazy Loading Pattern

Resources are loaded on first access:

```python
@property
def config(self) -> WorkspaceConfig:
    if self._config is None:
        config_mgr = ConfigManager(self.workspace_root)
        self._config = config_mgr.load_registry()
    return self._config
```

**Benefits:**
- Faster startup time
- Only pay for what you use
- Easy to test individual components

### Validation Before Action

All destructive operations validate first:

```python
def pr_create():
    # Validate first
    if has_uncommitted_changes():
        raise ValidationError("Commit changes first")
    if not branches_pushed():
        raise ValidationError("Push branches first")
    if on_base_branch():
        raise ValidationError("Create feature branch first")

    # Then act
    create_prs()
```

**Benefits:**
- Fail fast
- Clear error messages
- No partial state
- Easy to understand what's wrong

## Future Enhancements

### Phase 3 Features (Not Yet Implemented)

1. **Cross-Repo Test Runner**
   - Run tests in dependency order
   - Aggregate results
   - Stop on first failure

2. **Dependency Validation**
   - Check pyproject.toml version consistency
   - Detect stale dependencies
   - Validate dependency integrity

3. **Graph Visualization**
   - ASCII dependency graph
   - Graphviz integration
   - Interactive HTML visualization

### Phase 4 Enhancements

1. **Performance Optimization**
   - Parallel git operations
   - Cached git status
   - Async GitHub API calls

2. **Enhanced Suggestions**
   - Machine learning-based suggestions
   - Historical data analysis
   - File path pattern matching

3. **CI/CD Integration**
   - Automatic PR checks
   - Deployment coordination
   - Status aggregation

### Extensibility Points

The architecture supports future extensions:

1. **Custom Commands**: Add new Click commands to `cli.py`
2. **Custom Validators**: Extend `detector.py` with new validation logic
3. **Custom Exceptions**: Add domain-specific exceptions to `exceptions.py`
4. **Custom Operations**: Add new methods to `git_ops.py` or `github_ops.py`
5. **Config Extensions**: Add new fields to `registry.yaml` schema

---

## Summary

GitWeave is designed as a modular, extensible system with clear separation of concerns. The architecture prioritizes:

- **User experience** - Rich formatting, helpful errors
- **Reliability** - Validation before action, error handling
- **Performance** - Lazy loading, efficient algorithms
- **Maintainability** - Clear module boundaries, type hints, documentation

The core feature (automatic PR cross-linking) is implemented efficiently using topological sorting and a two-phase approach that ensures all PRs are properly linked bidirectionally.
