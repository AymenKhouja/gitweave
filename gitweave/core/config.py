"""Configuration management for GitWeave.

This module provides type-safe configuration loading and management for the gitweave CLI tool.
It handles loading workspace configuration from `.workspace/registry.yaml` and provides
utilities for dependency resolution and repository management.

Example:
    >>> config_manager = ConfigManager()
    >>> config = config_manager.load_registry()
    >>> print(config.repo_names)
    ['ml-models', 'api-service', 'shared-lib']
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

import yaml

# Module logger
logger = logging.getLogger(__name__)

from gitweave.core.exceptions import (
    CircularDependencyError,
    ConfigError,
    InvalidConfigError,
    RegistryNotFoundError,
    ValidationError,
    WorkspaceNotFoundError,
)
from gitweave.core.types import (
    DEFAULT_REPO_TYPE,
    REPO_TYPES,
    RepoType,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping


# Re-export exceptions for backwards compatibility
# These were originally defined in this module
ConfigurationError = ConfigError
InvalidConfigurationError = InvalidConfigError


@dataclass(frozen=True, slots=True)
class RepoConfig:
    """Configuration for a single repository.

    This immutable dataclass holds all configuration data for a repository
    including its URL, type, dependencies, and test command.

    Attributes:
        name: The repository name (must be non-empty).
        url: The repository URL (must be non-empty and structurally valid).
        primary: Whether this is a primary repository for the workspace.
        type: Repository type. Must be one of: "library", "framework",
            "deployment", or "research". Defaults to "library".
        depends_on: Tuple of repository names this repo depends on.
        test_command: Command to run tests for this repository.

    Example:
        >>> config = RepoConfig(
        ...     name="my-repo",
        ...     url="git@github.com:org/my-repo.git",
        ...     primary=True,
        ...     type="library",
        ...     depends_on=("base-repo",),
        ...     test_command="pytest"
        ... )
        >>> config.name
        'my-repo'

    Raises:
        ValidationError: If name or URL is empty, URL format is invalid, or type is invalid.
    """

    # Class-level regex patterns for Git URL validation
    # SSH format: git@host:org/repo.git or user@host:path
    _SSH_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"^[a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+:[a-zA-Z0-9_./-]+(?:\.git)?$"
    )

    # HTTPS format: https://host/path or https://host/path.git
    _HTTPS_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"^https?://[a-zA-Z0-9.-]+(?::\d+)?/[a-zA-Z0-9_./-]+(?:\.git)?$"
    )

    # Git protocol: git://host/path or git://host/path.git
    _GIT_PROTOCOL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"^git://[a-zA-Z0-9.-]+(?::\d+)?/[a-zA-Z0-9_./-]+(?:\.git)?$"
    )

    # File protocol: file:///path/to/repo (Unix) or file:///C:/path (Windows)
    _FILE_PROTOCOL_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"^file://((/[a-zA-Z0-9_./-]+)+|/[a-zA-Z]:[/a-zA-Z0-9_./\\-]+)$"
    )

    # Absolute file path: /path/to/repo (Unix) or C:\path (Windows)
    _ABSOLUTE_PATH_PATTERN: ClassVar[re.Pattern[str]] = re.compile(
        r"^(/[a-zA-Z0-9_./-]+)+$|^[a-zA-Z]:[\\a-zA-Z0-9_./\\-]+$"
    )

    name: str
    url: str
    primary: bool = False
    type: RepoType = DEFAULT_REPO_TYPE
    depends_on: tuple[str, ...] = field(default_factory=tuple)
    test_command: str | None = None

    @classmethod
    def validate_git_url(cls, url: str) -> tuple[bool, str | None]:
        """Validate that a URL is a structurally valid Git URL.

        Validates the URL against common Git URL formats without checking
        whether the URL is actually reachable. This is a structural validation only.

        Supported formats:
            - SSH: ``git@github.com:org/repo.git``
            - HTTPS: ``https://github.com/org/repo.git``
            - Git protocol: ``git://github.com/org/repo.git``
            - File protocol: ``file:///path/to/repo``
            - Absolute paths: ``/path/to/repo`` or ``C:\\path\\to\\repo``

        Args:
            url: The URL string to validate.

        Returns:
            A tuple of (is_valid, error_message). If valid, error_message is None.
            If invalid, error_message contains a description of the issue.

        Example:
            >>> RepoConfig.validate_git_url("git@github.com:org/repo.git")
            (True, None)
            >>> RepoConfig.validate_git_url("not-a-valid-url")
            (False, 'URL does not match any known Git URL format')
        """
        if not url or not url.strip():
            return False, "URL cannot be empty or whitespace only"

        url = url.strip()

        # Check each pattern in order of common usage
        if cls._SSH_PATTERN.match(url):
            return True, None

        if cls._HTTPS_PATTERN.match(url):
            return True, None

        if cls._GIT_PROTOCOL_PATTERN.match(url):
            return True, None

        if cls._FILE_PROTOCOL_PATTERN.match(url):
            return True, None

        if cls._ABSOLUTE_PATH_PATTERN.match(url):
            return True, None

        return False, "URL does not match any known Git URL format"

    def __post_init__(self) -> None:
        """Validate fields after initialization.

        Raises:
            ValidationError: If name or URL is empty, URL format is invalid,
                or if type is invalid.
        """
        if not self.name:
            raise ValidationError(
                "Repository name cannot be empty",
                field="name",
                suggestion="Provide a non-empty repository name in registry.yaml.",
            )
        if not self.url:
            raise ValidationError(
                "Repository URL cannot be empty",
                field="url",
                suggestion="Provide a valid git URL (e.g., git@github.com:org/repo.git).",
            )

        # Validate URL structure
        is_valid, error_message = self.validate_git_url(self.url)
        if not is_valid:
            raise ValidationError(
                f"Invalid Git URL format: {error_message}",
                field="url",
                value=self.url,
                suggestion=(
                    "Provide a valid Git URL in one of the following formats:\n"
                    "  - SSH: git@github.com:org/repo.git\n"
                    "  - HTTPS: https://github.com/org/repo.git\n"
                    "  - Git protocol: git://github.com/org/repo.git\n"
                    "  - File path: /path/to/repo or file:///path/to/repo"
                ),
            )

        if self.type not in REPO_TYPES:
            # Use object.__setattr__ since dataclass is frozen
            object.__setattr__(self, "type", DEFAULT_REPO_TYPE)


@dataclass(frozen=True, slots=True)
class SuggestionRule:
    """Rule for suggesting repositories based on keywords.

    Used to automatically suggest relevant repositories when certain
    keywords are detected in branch names, commit messages, or file paths.

    Attributes:
        keywords: List of keywords that trigger this rule.
        repos: List of repository names to suggest when triggered.

    Example:
        >>> rule = SuggestionRule(
        ...     keywords=("model", "deploy"),
        ...     repos=("ml-models", "api-service")
        ... )
        >>> "model" in rule.keywords
        True
    """

    keywords: tuple[str, ...]
    repos: tuple[str, ...]


QUIRE_PROVIDERS: tuple[str, ...] = ("ollama", "anthropic", "gemini", "openai", "claude-code")


@dataclass(frozen=True, slots=True)
class QuireSettings:
    """Settings for the optional quire integration (the `quire:` block in registry.yaml).

    Attributes:
        provider: Model provider quire uses; anything but ``ollama`` sends code off the machine.
        model: Model name, or None for the provider's default.
        host: Where Ollama runs.
        num_ctx: Ollama context size, in tokens.
        reviewers: How many reviewers ``pr create --reviewers auto`` adds per PR.
        people: Fallback map from git name or email to GitHub login.
    """

    provider: str = "ollama"
    model: str | None = None
    host: str = "http://localhost:11434"
    num_ctx: int = 8192
    reviewers: int = 2
    people: Mapping[str, str] = field(default_factory=dict)


@dataclass
class WorkspaceConfig:
    r"""Complete workspace configuration.

    Contains all configuration data for a workspace including repository
    definitions, suggestion rules, and PR templates.

    Attributes:
        version: Configuration schema version.
        repos: Mapping of repository names to their configurations.
        suggestion_rules: Rules for suggesting repositories.
        pr_template: Template for pull request descriptions.
        plugin_paths: Optional list of additional plugin directories.

    Example:
        >>> config = WorkspaceConfig(
        ...     version="1.0",
        ...     repos={"my-repo": RepoConfig(name="my-repo", url="...")},
        ...     suggestion_rules=[],
        ...     pr_template="## Summary\n{description}"
        ... )
        >>> config.repo_names
        ['my-repo']
    """

    version: str
    repos: dict[str, RepoConfig]
    suggestion_rules: list[SuggestionRule]
    pr_template: str
    plugin_paths: list[str] = field(default_factory=list)
    quire: QuireSettings = field(default_factory=QuireSettings)

    # Cached dependency graph for performance
    _dependency_cache: dict[str, set[str]] = field(default_factory=dict, repr=False)
    _dependents_cache: dict[str, set[str]] = field(default_factory=dict, repr=False)
    _dependents_graph_built: bool = field(default=False, repr=False)

    @property
    def repo_names(self) -> list[str]:
        """Get all repository names.

        Returns:
            List of all repository names in the workspace.
        """
        return list(self.repos.keys())

    @property
    def primary_repos(self) -> list[str]:
        """Get primary repository names.

        Returns:
            List of repository names marked as primary.
        """
        return [name for name, config in self.repos.items() if config.primary]

    @cached_property
    def keyword_index(self) -> dict[str, list[str]]:
        """Build keyword to repository mapping from suggestion rules.

        Creates an inverted index mapping lowercase keywords to lists of
        repository names. This enables O(1) lookup during suggestion.
        The index is computed once and cached for subsequent accesses.

        Returns:
            Dictionary mapping lowercase keywords to lists of repo names.

        Example:
            >>> config.keyword_index
            {'model': ['ml-models'], 'deploy': ['ml-models', 'api-service']}
        """
        index: dict[str, list[str]] = {}

        for rule in self.suggestion_rules:
            for keyword in rule.keywords:
                keyword_lower = keyword.lower()
                if keyword_lower not in index:
                    index[keyword_lower] = []
                # Add repos, avoiding duplicates
                for repo in rule.repos:
                    if repo not in index[keyword_lower]:
                        index[keyword_lower].append(repo)

        return index

    def get_repo(self, name: str) -> RepoConfig:
        """Get configuration for a specific repository.

        Args:
            name: The repository name.

        Returns:
            The repository configuration.

        Raises:
            KeyError: If the repository is not found.
        """
        if name not in self.repos:
            raise KeyError(f"Repository not found: {name}")
        return self.repos[name]

    def get_dependencies(self, repo_name: str) -> set[str]:
        """Get all dependencies for a repository (transitive).

        Uses depth-first search to find all repositories that the given
        repository depends on, directly or transitively.

        Args:
            repo_name: The repository to get dependencies for.

        Returns:
            Set of all repository names this repo depends on.

        Raises:
            KeyError: If the repository is not found.
            CircularDependencyError: If a circular dependency is detected.

        Example:
            >>> # If A depends on B, and B depends on C
            >>> config.get_dependencies("A")
            {'B', 'C'}
        """
        if repo_name not in self.repos:
            raise KeyError(f"Repository not found: {repo_name}")

        # Check cache
        if repo_name in self._dependency_cache:
            return self._dependency_cache[repo_name].copy()

        # Use DFS to find all transitive dependencies
        all_deps: set[str] = set()
        path: list[str] = []

        def dfs(name: str) -> None:
            if name in path:
                # Found a cycle
                cycle_start = path.index(name)
                cycle = [*path[cycle_start:], name]
                raise CircularDependencyError(cycle)

            if name not in self.repos:
                # Dependency doesn't exist in workspace - skip it
                return

            path.append(name)
            for dep in self.repos[name].depends_on:
                if dep in self.repos and dep not in all_deps:
                    all_deps.add(dep)
                    dfs(dep)
            path.pop()

        dfs(repo_name)

        self._dependency_cache[repo_name] = all_deps
        return all_deps.copy()

    def _build_dependents_graph(self) -> None:
        """Pre-compute the dependents graph in a single pass.

        This method builds a complete mapping from each repository to the set
        of repositories that depend on it (directly or transitively). This is
        an O(n) operation that avoids the O(n^2) cost of calling get_dependencies()
        for every repo when computing dependents.

        The graph is built lazily on first access to get_dependents() and is
        cached for subsequent calls. The cache is invalidated when clear_cache()
        is called.
        """
        if self._dependents_graph_built:
            return

        # Initialize empty sets for all repos
        for repo in self.repos:
            self._dependents_cache[repo] = set()

        # First pass: build direct dependents for each repo
        # For each repo, add it to the dependents set of each of its direct dependencies
        for repo_name, config in self.repos.items():
            for dep in config.depends_on:
                if dep in self.repos:
                    self._dependents_cache[dep].add(repo_name)

        # Second pass: compute transitive dependents using the direct dependents
        # We need to propagate dependents up the dependency chain
        # If A depends on B, and B depends on C, then A is a dependent of C
        # We do this by iterating until no changes occur (fixed-point iteration)
        changed = True
        while changed:
            changed = False
            for repo_name in self.repos:
                current_dependents = self._dependents_cache[repo_name]
                new_dependents: set[str] = set()
                # For each direct dependent, add their dependents transitively
                for dependent in list(current_dependents):
                    for transitive_dependent in self._dependents_cache.get(dependent, set()):
                        if transitive_dependent not in current_dependents:
                            new_dependents.add(transitive_dependent)
                if new_dependents:
                    current_dependents.update(new_dependents)
                    changed = True

        self._dependents_graph_built = True

    def get_dependents(self, repo_name: str) -> set[str]:
        """Get all repositories that depend on this one.

        Finds all repositories that have this repository in their
        dependency chain (directly or transitively).

        This method uses a pre-computed dependents graph for O(1) lookup
        after an initial O(n) graph construction. The graph is cached and
        only rebuilt when clear_cache() is called.

        Args:
            repo_name: The repository to find dependents for.

        Returns:
            Set of all repository names that depend on this repo.

        Raises:
            KeyError: If the repository is not found.

        Example:
            >>> # If A depends on B, and B depends on C
            >>> config.get_dependents("C")
            {'A', 'B'}
        """
        if repo_name not in self.repos:
            raise KeyError(f"Repository not found: {repo_name}")

        # Build the dependents graph if not already built
        self._build_dependents_graph()

        return self._dependents_cache[repo_name].copy()

    def topological_sort(self, repo_names: list[str] | None = None) -> list[str]:
        """Sort repositories by dependency order.

        Uses Kahn's algorithm to produce a stable topological ordering
        where dependencies appear before their dependents.

        Args:
            repo_names: List of repositories to sort. If None, sorts all repos.

        Returns:
            List of repository names in dependency order (dependencies first).

        Raises:
            CircularDependencyError: If a circular dependency is detected.

        Example:
            >>> # If A depends on B, and B depends on C
            >>> config.topological_sort(["A", "B", "C"])
            ['C', 'B', 'A']
        """
        if repo_names is None:
            repo_names = self.repo_names

        # Filter to only include repos that exist
        repos_to_sort = [name for name in repo_names if name in self.repos]

        if not repos_to_sort:
            return []

        # Build adjacency list and in-degree count for Kahn's algorithm
        # Only consider dependencies within the repos_to_sort set
        repos_set = set(repos_to_sort)
        in_degree: dict[str, int] = dict.fromkeys(repos_to_sort, 0)
        graph: dict[str, list[str]] = {name: [] for name in repos_to_sort}

        for name in repos_to_sort:
            for dep in self.repos[name].depends_on:
                if dep in repos_set:
                    in_degree[name] += 1
                    graph[dep].append(name)

        # Find all nodes with no incoming edges
        queue: list[str] = sorted([name for name, deg in in_degree.items() if deg == 0])
        result: list[str] = []

        while queue:
            # Pop the first element (sorted for deterministic ordering)
            node = queue.pop(0)
            result.append(node)

            # For each neighbor, reduce in-degree
            for neighbor in sorted(graph[node]):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    # Insert in sorted position for stability
                    queue.append(neighbor)
                    queue.sort()

        # Check if we processed all nodes
        if len(result) != len(repos_to_sort):
            # There's a cycle - find it for error reporting
            remaining = repos_set - set(result)
            # Find any cycle in remaining nodes
            for name in remaining:
                try:
                    self.get_dependencies(name)
                except CircularDependencyError as e:
                    raise e from None
            # Shouldn't reach here, but provide fallback error
            raise CircularDependencyError(list(remaining))

        return result

    def iter_repos_by_dependency(self) -> Iterator[RepoConfig]:
        """Iterate over repositories in dependency order.

        Yields:
            RepoConfig objects in topological order (dependencies first).

        Raises:
            CircularDependencyError: If a circular dependency is detected.
        """
        for name in self.topological_sort():
            yield self.repos[name]

    def clear_cache(self) -> None:
        """Clear all cached data.

        Call this if the configuration is modified after loading.
        This resets the dependency cache, the pre-computed dependents graph,
        and the keyword index used by the suggestion engine.
        """
        self._dependency_cache.clear()
        self._dependents_cache.clear()
        self._dependents_graph_built = False
        # Clear the keyword_index cached_property by removing it from __dict__
        # This allows it to be recomputed on next access
        self.__dict__.pop("keyword_index", None)


def _check_dependencies(config: WorkspaceConfig) -> None:
    """Refuse a registry whose dependencies form a cycle.

    A cycle used to load silently and break the ordering commands later.
    Names in depends_on that are not repos here are allowed: they are
    external dependencies, outside the workspace, and are ignored.

    Raises:
        CircularDependencyError: If the dependencies form a cycle.
    """
    config.topological_sort()


class ConfigManager:
    """Manages workspace configuration loading and caching.

    Provides methods to locate the workspace root, load configuration
    from registry.yaml, and access repository paths.

    Attributes:
        workspace_root: The root directory of the workspace.

    Example:
        >>> manager = ConfigManager()
        >>> config = manager.load_registry()
        >>> print(config.version)
        '1.0'
    """

    def __init__(self, workspace_root: Path | None = None) -> None:
        """Initialize config manager.

        Args:
            workspace_root: Root directory of workspace. If None, auto-detect.

        Raises:
            WorkspaceNotFoundError: If auto-detection fails to find workspace.
        """
        self.workspace_root = workspace_root or self._find_workspace_root()
        self._config_cache: WorkspaceConfig | None = None

    @staticmethod
    def _find_workspace_root(start_path: Path | None = None) -> Path:
        """Find workspace root by looking for .workspace directory.

        Searches upward from the start path until a directory containing
        `.workspace` is found.

        Args:
            start_path: Path to start searching from. Defaults to cwd.

        Returns:
            The workspace root directory.

        Raises:
            WorkspaceNotFoundError: If no workspace root is found.
        """
        current = start_path or Path.cwd()
        original = current

        while current != current.parent:
            workspace_dir = current / ".workspace"
            if workspace_dir.is_dir():
                return current
            current = current.parent

        raise WorkspaceNotFoundError(original)

    def load_registry(self) -> WorkspaceConfig:
        """Load and parse registry.yaml.

        Loads configuration from the workspace's registry.yaml file,
        parsing and validating all entries. Results are cached for
        subsequent calls.

        Returns:
            Parsed workspace configuration.

        Raises:
            RegistryNotFoundError: If registry.yaml not found.
            yaml.YAMLError: If registry.yaml is invalid YAML.
            InvalidConfigurationError: If configuration data is invalid.

        Example:
            >>> manager = ConfigManager()
            >>> config = manager.load_registry()
            >>> 'ml-models' in config.repos
            True
        """
        if self._config_cache is not None:
            return self._config_cache

        registry_path = self.workspace_root / ".workspace" / "registry.yaml"

        if not registry_path.exists():
            raise RegistryNotFoundError(registry_path)

        with registry_path.open(encoding="utf-8") as f:
            try:
                data = yaml.safe_load(f)
            except yaml.YAMLError as e:
                raise ConfigError(
                    f"Failed to parse registry.yaml: {e}",
                    suggestion="Check your YAML syntax. Common issues include incorrect indentation or missing colons.",
                    config_path=registry_path,
                ) from e

        if data is None:
            raise ConfigError(
                "Registry file is empty",
                suggestion="Add repository definitions to .workspace/registry.yaml.",
                config_path=registry_path,
            )

        config = self._parse_config(data)
        _check_dependencies(config)
        self._config_cache = config
        return config

    def _parse_config(self, data: Any) -> WorkspaceConfig:
        """Parse raw YAML data into WorkspaceConfig.

        Args:
            data: Raw dictionary from YAML parsing.

        Returns:
            Validated WorkspaceConfig object.

        Raises:
            ConfigError: If configuration data is invalid.
        """
        if not isinstance(data, dict):
            raise ConfigError(
                "Registry must be a YAML mapping",
                suggestion="Ensure your registry.yaml starts with a mapping (key: value pairs).",
            )

        # Parse version
        version = data.get("version", "1.0")
        if not isinstance(version, str):
            version = str(version)

        # Parse repositories
        repos_data = data.get("repos", {})
        if not isinstance(repos_data, dict):
            raise ConfigError(
                "'repos' must be a mapping",
                suggestion="Define repos as a mapping, e.g.:\nrepos:\n  my-repo:\n    url: git@github.com:...",
                field="repos",
            )

        repos: dict[str, RepoConfig] = {}
        for name, repo_data in repos_data.items():
            if not isinstance(name, str):
                raise ConfigError(
                    f"Repository name must be a string, got {type(name).__name__}",
                    field="repos",
                    suggestion="Use string keys for repository names.",
                )
            if not isinstance(repo_data, dict):
                raise ConfigError(
                    f"Repository '{name}' configuration must be a mapping",
                    field=f"repos.{name}",
                    suggestion=f"Define '{name}' as a mapping with at least a 'url' field.",
                )

            try:
                repos[name] = self._parse_repo_config(name, repo_data)
            except (ValueError, ValidationError) as e:
                raise ConfigError(
                    str(e),
                    field=f"repos.{name}",
                    suggestion="Check the repository configuration in registry.yaml.",
                ) from e

        # Parse suggestion rules
        rules_data = data.get("suggestion_rules", [])
        if not isinstance(rules_data, list):
            raise ConfigError(
                "'suggestion_rules' must be a list",
                field="suggestion_rules",
                suggestion="Define suggestion_rules as a list of keyword/repos mappings.",
            )

        suggestion_rules: list[SuggestionRule] = []
        for i, rule_data in enumerate(rules_data):
            if not isinstance(rule_data, dict):
                raise ConfigError(
                    f"Rule at index {i} must be a mapping",
                    field=f"suggestion_rules[{i}]",
                    suggestion="Each rule should have 'keywords' and 'repos' lists.",
                )
            suggestion_rules.append(self._parse_suggestion_rule(rule_data, i))

        # Parse PR template
        pr_template = data.get("pr_template", "")
        if not isinstance(pr_template, str):
            raise ConfigError(
                "'pr_template' must be a string",
                field="pr_template",
                suggestion="Use a multiline string for pr_template, e.g.:\npr_template: |\n  ## Summary\n  {description}",
            )

        # Parse plugin paths (optional)
        plugin_paths = self._parse_plugin_paths(data.get("plugin_paths", []))

        return WorkspaceConfig(
            version=version,
            repos=repos,
            suggestion_rules=suggestion_rules,
            pr_template=pr_template,
            plugin_paths=plugin_paths,
            quire=self._parse_quire_settings(data.get("quire")),
        )

    def _parse_quire_settings(self, data: Any) -> QuireSettings:
        """Parse the optional `quire:` block.

        Args:
            data: The raw value of the block, or None if absent.

        Returns:
            QuireSettings, with defaults for every key left out.

        Raises:
            ConfigError: If the block or one of its keys has the wrong type or value.
        """
        if data is None:
            return QuireSettings()
        if not isinstance(data, dict):
            raise ConfigError(
                "'quire' must be a mapping",
                field="quire",
                suggestion="Example:\nquire:\n  provider: ollama\n  model: qwen3:8b",
            )
        defaults = QuireSettings()

        provider = data.get("provider", defaults.provider)
        if provider not in QUIRE_PROVIDERS:
            raise ConfigError(
                f"Unknown quire provider {provider!r}",
                field="quire.provider",
                suggestion=f"Use one of: {', '.join(QUIRE_PROVIDERS)}.",
            )

        model = data.get("model", defaults.model)
        if model is not None and not isinstance(model, str):
            raise ConfigError("'quire.model' must be a string", field="quire.model")

        host = data.get("host", defaults.host)
        if not isinstance(host, str):
            raise ConfigError("'quire.host' must be a string", field="quire.host")

        num_ctx = data.get("num_ctx", defaults.num_ctx)
        if not isinstance(num_ctx, int) or isinstance(num_ctx, bool) or num_ctx <= 0:
            raise ConfigError(
                "'quire.num_ctx' must be a positive integer",
                field="quire.num_ctx",
                suggestion="For example: num_ctx: 8192",
            )

        reviewers = data.get("reviewers", defaults.reviewers)
        if not isinstance(reviewers, int) or isinstance(reviewers, bool) or reviewers < 0:
            raise ConfigError(
                "'quire.reviewers' must be zero or a positive integer",
                field="quire.reviewers",
            )

        people = data.get("people", {})
        if not isinstance(people, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in people.items()
        ):
            raise ConfigError(
                "'quire.people' must map git names or emails to GitHub logins",
                field="quire.people",
                suggestion='For example:\npeople:\n  "Ada Lovelace": ada-l',
            )

        return QuireSettings(
            provider=provider,
            model=model,
            host=host,
            num_ctx=num_ctx,
            reviewers=reviewers,
            people=dict(people),
        )

    def _parse_repo_config(self, name: str, data: dict[str, Any]) -> RepoConfig:
        """Parse a single repository configuration.

        Args:
            name: The repository name.
            data: Raw dictionary for the repository.

        Returns:
            Validated RepoConfig object.

        Raises:
            ConfigError: If required fields are missing or invalid.
        """
        url = data.get("url")
        if not url:
            raise ConfigError(
                "Repository URL is required",
                field="url",
                suggestion=f"Add a 'url' field to '{name}', e.g.:\n  url: git@github.com:org/{name}.git",
            )
        if not isinstance(url, str):
            raise ConfigError(
                f"Repository URL must be a string, got {type(url).__name__}",
                field="url",
                suggestion="Provide the URL as a string value.",
            )

        primary = bool(data.get("primary", False))
        raw_type = str(data.get("type", DEFAULT_REPO_TYPE))
        # Validate and cast to RepoType, defaulting if invalid
        repo_type: RepoType = raw_type if raw_type in REPO_TYPES else DEFAULT_REPO_TYPE  # type: ignore[assignment]

        depends_on_raw = data.get("depends_on", [])
        if not isinstance(depends_on_raw, list):
            raise ConfigError(
                f"'depends_on' must be a list, got {type(depends_on_raw).__name__}",
                field="depends_on",
                suggestion="Use a list format: depends_on: [repo1, repo2]",
            )
        depends_on = tuple(str(dep) for dep in depends_on_raw)

        test_command = data.get("test_command")
        if test_command is not None and not isinstance(test_command, str):
            raise ConfigError(
                f"'test_command' must be a string, got {type(test_command).__name__}",
                field="test_command",
                suggestion="Provide a command string, e.g.: test_command: pytest",
            )

        return RepoConfig(
            name=name,
            url=url,
            primary=primary,
            type=repo_type,
            depends_on=depends_on,
            test_command=test_command,
        )

    def _parse_suggestion_rule(self, data: dict[str, Any], index: int) -> SuggestionRule:
        """Parse a suggestion rule.

        Args:
            data: Raw dictionary for the rule.
            index: Index of the rule in the list (for error messages).

        Returns:
            Validated SuggestionRule object.

        Raises:
            ConfigError: If rule data is invalid.
        """
        keywords_raw = data.get("keywords", [])
        if not isinstance(keywords_raw, list):
            raise ConfigError(
                "'keywords' must be a list",
                field=f"suggestion_rules[{index}].keywords",
                suggestion="Define keywords as a list: keywords: [keyword1, keyword2]",
            )
        keywords = tuple(str(k) for k in keywords_raw)

        repos_raw = data.get("repos", [])
        if not isinstance(repos_raw, list):
            raise ConfigError(
                "'repos' must be a list",
                field=f"suggestion_rules[{index}].repos",
                suggestion="Define repos as a list: repos: [repo1, repo2]",
            )
        repos = tuple(str(r) for r in repos_raw)

        return SuggestionRule(keywords=keywords, repos=repos)

    def _parse_plugin_paths(self, paths_raw: Any) -> list[str]:
        """Parse and validate plugin paths from configuration.

        Validates that plugin paths are provided as a list of strings.
        Invalid paths are logged as warnings but do not cause failures.

        Args:
            paths_raw: Raw plugin_paths value from YAML.

        Returns:
            List of validated plugin path strings.

        Note:
            This method validates the format of paths, not their existence.
            Directory existence is validated at discovery time.
        """
        if not paths_raw:
            return []

        if not isinstance(paths_raw, list):
            logger.warning(
                "'plugin_paths' should be a list of paths, got %s. Ignoring.",
                type(paths_raw).__name__,
            )
            return []

        paths: list[str] = []
        for i, path in enumerate(paths_raw):
            if not isinstance(path, str):
                logger.warning(
                    "plugin_paths[%d] is not a string (got %s). Skipping.",
                    i,
                    type(path).__name__,
                )
                continue
            if not path.strip():
                logger.warning("plugin_paths[%d] is empty. Skipping.", i)
                continue
            paths.append(path.strip())

        return paths

    def get_repos_path(self) -> Path:
        """Get the repos directory path.

        Returns:
            Path to the repos directory.
        """
        return self.workspace_root / "repos"

    def get_repo_path(self, repo_name: str) -> Path:
        """Get path to a specific repository.

        Args:
            repo_name: The repository name.

        Returns:
            Path to the repository directory.
        """
        return self.get_repos_path() / repo_name

    def reload(self) -> WorkspaceConfig:
        """Force reload configuration from disk.

        Clears the cache and reloads the registry.yaml file.

        Returns:
            Freshly loaded workspace configuration.
        """
        self._config_cache = None
        return self.load_registry()

    def is_valid_workspace(self) -> bool:
        """Check if the workspace is valid.

        Returns:
            True if workspace has valid structure and configuration.
        """
        try:
            self.load_registry()
            return True
        except (ConfigError, ConfigurationError):
            return False


def get_default_config_manager() -> ConfigManager:
    """Get a config manager for the current working directory.

    Convenience function to create a ConfigManager with auto-detection.

    Returns:
        ConfigManager instance.

    Raises:
        WorkspaceNotFoundError: If no workspace root is found.

    Example:
        >>> manager = get_default_config_manager()
        >>> config = manager.load_registry()
    """
    return ConfigManager()


# =============================================================================
# Plugin Directory Discovery
# =============================================================================

# Environment variable for additional plugin paths
GITWEAVE_PLUGIN_PATH_ENV = "GITWEAVE_PLUGIN_PATH"

# User plugin directory (relative to home)
USER_PLUGIN_DIR = ".gitweave/plugins"

# Cache for discovered plugin directories
_plugin_directories_cache: list[Path] | None = None


def get_builtin_plugins_dir() -> Path:
    """Get the path to the built-in plugins directory.

    Returns:
        Path to the plugins directory bundled with gitweave.

    Example:
        >>> builtin_dir = get_builtin_plugins_dir()
        >>> builtin_dir.name
        'plugins'
    """
    # Import here to avoid circular imports
    from gitweave.plugins.loader import get_builtin_plugins_dir as _get_builtin

    return _get_builtin()


def get_user_plugins_dir() -> Path:
    """Get the path to the user plugins directory.

    The user plugins directory is located at ~/.gitweave/plugins/.

    Returns:
        Path to the user plugins directory (may not exist).

    Example:
        >>> user_dir = get_user_plugins_dir()
        >>> str(user_dir).endswith('.gitweave/plugins')
        True
    """
    return Path.home() / USER_PLUGIN_DIR


def discover_plugin_directories(
    config: WorkspaceConfig | None = None,
    *,
    use_cache: bool = True,
) -> list[Path]:
    """Discover all plugin directories in priority order.

    Returns a list of plugin directories to search, in the following
    priority order (first directory wins for duplicate plugin names):

    1. **Built-in plugins** - ``gitweave/plugins/`` (always loaded first)
    2. **User plugins** - ``~/.gitweave/plugins/`` (if exists)
    3. **Environment variable** - ``GITWEAVE_PLUGIN_PATH`` (colon-separated paths)
    4. **Config file** - ``plugin_paths`` from registry.yaml (if provided)

    Only directories that exist and are accessible are returned.
    Invalid paths are logged as warnings but do not cause failures.

    Args:
        config: Optional WorkspaceConfig with plugin_paths. If None, only
            built-in, user, and environment paths are discovered.
        use_cache: If True (default), cache and reuse results. Set to False
            to force re-discovery.

    Returns:
        List of Path objects for existing plugin directories, in priority order.

    Example:
        >>> dirs = discover_plugin_directories()
        >>> len(dirs) >= 1  # At least built-in directory
        True
        >>> dirs[0].name
        'plugins'

    Note:
        The cache is global and only caches results when ``config`` is None.
        Passing a config always triggers fresh discovery for config-based paths.
    """
    global _plugin_directories_cache

    # If caching enabled and we have cached results (without config)
    if use_cache and config is None and _plugin_directories_cache is not None:
        return _plugin_directories_cache.copy()

    directories: list[Path] = []
    seen_paths: set[Path] = set()

    def add_directory(path: Path, source: str) -> None:
        """Add a directory if it exists and hasn't been seen."""
        try:
            resolved = path.resolve()
            if resolved in seen_paths:
                logger.debug(
                    "Plugin directory already seen, skipping: %s (from %s)",
                    path,
                    source,
                )
                return

            if resolved.is_dir():
                directories.append(resolved)
                seen_paths.add(resolved)
                logger.debug("Discovered plugin directory: %s (from %s)", resolved, source)
            else:
                logger.warning(
                    "Plugin directory does not exist or is not a directory: %s (from %s)",
                    path,
                    source,
                )
        except OSError as e:
            logger.warning(
                "Cannot access plugin directory: %s (from %s): %s",
                path,
                source,
                e,
            )

    # 1. Built-in plugins (always first, highest priority)
    builtin_dir = get_builtin_plugins_dir()
    add_directory(builtin_dir, "built-in")

    # 2. User plugins (~/.gitweave/plugins/)
    user_dir = get_user_plugins_dir()
    if user_dir.exists():
        add_directory(user_dir, "user")

    # 3. Environment variable (GITWEAVE_PLUGIN_PATH)
    env_paths = os.environ.get(GITWEAVE_PLUGIN_PATH_ENV, "")
    if env_paths:
        for raw_path in env_paths.split(os.pathsep):
            stripped_path = raw_path.strip()
            if stripped_path:
                add_directory(Path(stripped_path), f"env:{GITWEAVE_PLUGIN_PATH_ENV}")

    # 4. Config file paths
    if config is not None and config.plugin_paths:
        for path_str in config.plugin_paths:
            add_directory(Path(path_str), "config:plugin_paths")

    # Cache results if no config was provided
    if config is None:
        _plugin_directories_cache = directories.copy()

    return directories


def clear_plugin_directories_cache() -> None:
    """Clear the cached plugin directories.

    Call this function if plugin directories have changed and you need
    to force re-discovery.

    Example:
        >>> clear_plugin_directories_cache()
        >>> dirs = discover_plugin_directories(use_cache=False)
    """
    global _plugin_directories_cache
    _plugin_directories_cache = None


def get_provider_plugins_dir(provider_name: str) -> Path:
    """Get the path to the user's provider-specific plugins directory.

    The provider plugins directory is located at ~/.gitweave/plugins/<provider>/.
    This directory is used for plugins that are specific to a particular
    provider (e.g., GitHub, GitLab).

    Args:
        provider_name: Name of the provider (e.g., "github", "gitlab").

    Returns:
        Path to the provider-specific plugins directory (may not exist).

    Example:
        >>> github_dir = get_provider_plugins_dir("github")
        >>> str(github_dir).endswith('.gitweave/plugins/github')
        True
    """
    return get_user_plugins_dir() / provider_name


def ensure_provider_plugins_dir(provider_name: str) -> Path:
    """Ensure the provider-specific plugins directory exists.

    Creates the directory structure ~/.gitweave/plugins/<provider>/
    if it doesn't already exist.

    Args:
        provider_name: Name of the provider (e.g., "github", "gitlab").

    Returns:
        Path to the provider-specific plugins directory.

    Raises:
        OSError: If the directory cannot be created.

    Example:
        >>> github_dir = ensure_provider_plugins_dir("github")
        >>> github_dir.exists()
        True
    """
    provider_dir = get_provider_plugins_dir(provider_name)
    provider_dir.mkdir(parents=True, exist_ok=True)
    return provider_dir


# =============================================================================
# Module Exports
# =============================================================================

__all__ = [
    # Configuration classes
    "ConfigManager",
    "RepoConfig",
    "SuggestionRule",
    "WorkspaceConfig",
    # Backwards compatibility aliases
    "ConfigurationError",
    "InvalidConfigurationError",
    # Functions
    "clear_plugin_directories_cache",
    "discover_plugin_directories",
    "ensure_provider_plugins_dir",
    "get_builtin_plugins_dir",
    "get_default_config_manager",
    "get_provider_plugins_dir",
    "get_user_plugins_dir",
    # Constants
    "GITWEAVE_PLUGIN_PATH_ENV",
    "USER_PLUGIN_DIR",
]
