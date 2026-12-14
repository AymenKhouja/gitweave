"""Tests for the configuration management module.

This module tests all aspects of the gitweave configuration system including:
- RepoConfig validation and immutability
- WorkspaceConfig properties and dependency resolution
- ConfigManager loading and caching
- Plugin directory discovery
- Edge cases and error handling
"""

import os
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from gitweave.core.config import (
    GITWEAVE_PLUGIN_PATH_ENV,
    ConfigManager,
    RepoConfig,
    SuggestionRule,
    WorkspaceConfig,
    clear_plugin_directories_cache,
    discover_plugin_directories,
    get_default_config_manager,
    get_user_plugins_dir,
)
from gitweave.core.exceptions import (
    CircularDependencyError,
    ConfigError,
    RegistryNotFoundError,
    ValidationError,
    WorkspaceNotFoundError,
)

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def temp_workspace(tmp_path):
    """Create a temporary workspace structure."""
    workspace_dir = tmp_path / ".workspace"
    workspace_dir.mkdir()
    repos_dir = tmp_path / "repos"
    repos_dir.mkdir()
    return tmp_path


@pytest.fixture
def sample_registry_data():
    """Sample registry.yaml data."""
    return {
        "version": "1.0",
        "repos": {
            "ml-models": {
                "url": "git@github.com:org/ml-models.git",
                "primary": True,
                "type": "deployment",
                "depends_on": ["api-service", "shared-lib"],
                "test_command": "pytest tests/",
            },
            "api-service": {
                "url": "git@github.com:org/api-service.git",
                "type": "framework",
                "depends_on": ["shared-lib"],
                "test_command": "make test",
            },
            "shared-lib": {
                "url": "git@github.com:org/shared-lib.git",
                "type": "library",
                "depends_on": [],
                "test_command": "pytest",
            },
            "research-notebooks": {
                "url": "git@github.com:org/research-notebooks.git",
                "type": "research",
                "depends_on": ["shared-lib"],
                "test_command": "pytest tests/",
            },
        },
        "suggestion_rules": [
            {"keywords": ["model", "deploy"], "repos": ["ml-models"]},
            {"keywords": ["api"], "repos": ["shared-lib"]},
        ],
        "pr_template": "## Summary\n{description}",
    }


@pytest.fixture
def sample_registry_file(temp_workspace, sample_registry_data):
    """Create a sample registry.yaml file."""
    registry_path = temp_workspace / ".workspace" / "registry.yaml"
    with open(registry_path, "w") as f:
        yaml.dump(sample_registry_data, f)
    return registry_path


@pytest.fixture
def config_manager(temp_workspace, sample_registry_file):
    """Create a ConfigManager with sample data."""
    return ConfigManager(workspace_root=temp_workspace)


@pytest.fixture
def loaded_config(config_manager):
    """Load and return workspace configuration."""
    return config_manager.load_registry()


# =============================================================================
# RepoConfig Tests
# =============================================================================


class TestRepoConfig:
    """Tests for RepoConfig dataclass."""

    def test_valid_repo_config_creation(self):
        """Test creating a valid RepoConfig with all fields."""
        config = RepoConfig(
            name="test-repo",
            url="git@github.com:org/test-repo.git",
            primary=True,
            type="library",
            depends_on=("dep1", "dep2"),
            test_command="pytest",
        )

        assert config.name == "test-repo"
        assert config.url == "git@github.com:org/test-repo.git"
        assert config.primary is True
        assert config.type == "library"
        assert config.depends_on == ("dep1", "dep2")
        assert config.test_command == "pytest"

    def test_valid_repo_config_defaults(self):
        """Test RepoConfig default values."""
        config = RepoConfig(
            name="test-repo",
            url="git@github.com:org/test-repo.git",
        )

        assert config.primary is False
        assert config.type == "library"
        assert config.depends_on == ()
        assert config.test_command is None

    def test_empty_name_raises_validation_error(self):
        """Test that empty name raises ValidationError."""
        with pytest.raises(ValidationError, match="Repository name cannot be empty"):
            RepoConfig(name="", url="git@github.com:org/test.git")

    def test_empty_url_raises_validation_error(self):
        """Test that empty URL raises ValidationError."""
        with pytest.raises(ValidationError, match="Repository URL cannot be empty"):
            RepoConfig(name="test-repo", url="")

    def test_frozen_dataclass_immutable(self):
        """Test that RepoConfig is immutable (frozen)."""
        config = RepoConfig(name="test", url="https://example.com/repo.git")

        with pytest.raises(AttributeError):
            config.name = "new-name"  # type: ignore[misc]

        with pytest.raises(AttributeError):
            config.url = "new-url"  # type: ignore[misc]

    def test_repo_config_hashable(self):
        """Test that RepoConfig is hashable (can be used in sets)."""
        config1 = RepoConfig(name="test", url="https://example.com/repo.git")
        config2 = RepoConfig(name="test", url="https://example.com/repo.git")

        # Should be hashable
        repo_set = {config1, config2}
        assert len(repo_set) == 1

    def test_repo_config_equality(self):
        """Test RepoConfig equality comparison."""
        config1 = RepoConfig(name="test", url="https://example.com/repo.git")
        config2 = RepoConfig(name="test", url="https://example.com/repo.git")
        config3 = RepoConfig(name="other", url="https://example.com/repo.git")

        assert config1 == config2
        assert config1 != config3

    def test_invalid_type_defaults_to_library(self):
        """Test that invalid type defaults to library."""
        config = RepoConfig(
            name="test",
            url="https://example.com/repo.git",
            type="invalid-type",
        )
        # Invalid types should fall through (constructor doesn't raise)
        # The code sets it to library for invalid types
        assert config.type == "library"


# =============================================================================
# SuggestionRule Tests
# =============================================================================


class TestSuggestionRule:
    """Tests for SuggestionRule dataclass."""

    def test_valid_suggestion_rule(self):
        """Test creating a valid SuggestionRule."""
        rule = SuggestionRule(
            keywords=("model", "deploy"),
            repos=("ml-models", "api-service"),
        )

        assert "model" in rule.keywords
        assert "deploy" in rule.keywords
        assert "ml-models" in rule.repos

    def test_suggestion_rule_immutable(self):
        """Test that SuggestionRule is frozen."""
        rule = SuggestionRule(keywords=("test",), repos=("repo",))

        with pytest.raises(AttributeError):
            rule.keywords = ("new",)  # type: ignore[misc]


# =============================================================================
# WorkspaceConfig Properties Tests
# =============================================================================


class TestWorkspaceConfigProperties:
    """Tests for WorkspaceConfig properties."""

    def test_repo_names_returns_all_repos(self, loaded_config):
        """Test that repo_names returns all repository names."""
        names = loaded_config.repo_names

        assert "ml-models" in names
        assert "api-service" in names
        assert "shared-lib" in names
        assert "research-notebooks" in names
        assert len(names) == 4

    def test_primary_repos_returns_only_primary(self, loaded_config):
        """Test that primary_repos returns only primary repositories."""
        primary = loaded_config.primary_repos

        assert "ml-models" in primary
        assert len(primary) == 1
        assert "api-service" not in primary

    def test_get_repo_returns_config(self, loaded_config):
        """Test get_repo returns correct configuration."""
        repo = loaded_config.get_repo("ml-models")

        assert repo.name == "ml-models"
        assert repo.primary is True
        assert "api-service" in repo.depends_on

    def test_get_repo_not_found(self, loaded_config):
        """Test get_repo raises KeyError for unknown repo."""
        with pytest.raises(KeyError, match="Repository not found: nonexistent"):
            loaded_config.get_repo("nonexistent")


# =============================================================================
# Dependency Resolution Tests
# =============================================================================


class TestDependencyResolution:
    """Tests for dependency resolution methods."""

    def test_get_dependencies_direct(self, loaded_config):
        """Test get_dependencies returns direct dependencies."""
        deps = loaded_config.get_dependencies("api-service")

        assert "shared-lib" in deps
        assert len(deps) == 1

    def test_get_dependencies_transitive(self, loaded_config):
        """Test get_dependencies returns transitive dependencies."""
        deps = loaded_config.get_dependencies("ml-models")

        # ml-models -> api-service -> shared-lib
        # ml-models -> shared-lib
        assert "api-service" in deps
        assert "shared-lib" in deps
        assert len(deps) == 2

    def test_get_dependencies_no_deps(self, loaded_config):
        """Test get_dependencies for repo with no dependencies."""
        deps = loaded_config.get_dependencies("shared-lib")

        assert len(deps) == 0

    def test_get_dependencies_not_found(self, loaded_config):
        """Test get_dependencies raises KeyError for unknown repo."""
        with pytest.raises(KeyError, match="Repository not found"):
            loaded_config.get_dependencies("nonexistent")

    def test_get_dependencies_caches_result(self, loaded_config):
        """Test that dependency results are cached."""
        # First call
        deps1 = loaded_config.get_dependencies("ml-models")
        # Second call should use cache
        deps2 = loaded_config.get_dependencies("ml-models")

        assert deps1 == deps2
        # Verify cache contains the result
        assert "ml-models" in loaded_config._dependency_cache

    def test_get_dependents_returns_reverse_deps(self, loaded_config):
        """Test get_dependents returns repositories that depend on this one."""
        dependents = loaded_config.get_dependents("shared-lib")

        # All repos depend on shared-lib
        assert "ml-models" in dependents
        assert "api-service" in dependents
        assert "research-notebooks" in dependents
        assert len(dependents) == 3

    def test_get_dependents_no_dependents(self, loaded_config):
        """Test get_dependents for repo with no dependents."""
        dependents = loaded_config.get_dependents("ml-models")

        assert len(dependents) == 0

    def test_get_dependents_not_found(self, loaded_config):
        """Test get_dependents raises KeyError for unknown repo."""
        with pytest.raises(KeyError, match="Repository not found"):
            loaded_config.get_dependents("nonexistent")


# =============================================================================
# Topological Sort Tests
# =============================================================================


class TestTopologicalSort:
    """Tests for topological sort functionality."""

    def test_topological_sort_orders_correctly(self, loaded_config):
        """Test topological sort produces correct dependency order."""
        sorted_repos = loaded_config.topological_sort()

        # shared-lib should come before api-service
        core_idx = sorted_repos.index("shared-lib")
        inf_idx = sorted_repos.index("api-service")
        models_idx = sorted_repos.index("ml-models")

        assert core_idx < inf_idx
        assert inf_idx < models_idx
        assert core_idx < models_idx

    def test_topological_sort_with_subset(self, loaded_config):
        """Test topological sort with subset of repos."""
        sorted_repos = loaded_config.topological_sort(["ml-models", "api-service"])

        # api-service should come before ml-models
        assert sorted_repos.index("api-service") < sorted_repos.index("ml-models")

    def test_topological_sort_single_repo(self, loaded_config):
        """Test topological sort with single repository."""
        sorted_repos = loaded_config.topological_sort(["shared-lib"])

        assert sorted_repos == ["shared-lib"]

    def test_topological_sort_empty_list(self, loaded_config):
        """Test topological sort with empty list."""
        sorted_repos = loaded_config.topological_sort([])

        assert sorted_repos == []

    def test_topological_sort_none_sorts_all(self, loaded_config):
        """Test topological sort with None sorts all repos."""
        sorted_repos = loaded_config.topological_sort(None)

        assert len(sorted_repos) == 4
        assert set(sorted_repos) == set(loaded_config.repo_names)

    def test_topological_sort_deterministic(self, loaded_config):
        """Test that topological sort is deterministic."""
        result1 = loaded_config.topological_sort()
        result2 = loaded_config.topological_sort()

        assert result1 == result2

    def test_topological_sort_ignores_unknown_repos(self, loaded_config):
        """Test topological sort ignores unknown repositories."""
        sorted_repos = loaded_config.topological_sort(["ml-models", "nonexistent"])

        assert "ml-models" in sorted_repos
        assert "nonexistent" not in sorted_repos


# =============================================================================
# Circular Dependency Tests
# =============================================================================


class TestCircularDependencies:
    """Tests for circular dependency detection."""

    def test_circular_dependency_detection(self, temp_workspace):
        """Test that circular dependencies are detected."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-b"],
                },
                "repo-b": {
                    "url": "https://example.com/b.git",
                    "depends_on": ["repo-c"],
                },
                "repo-c": {
                    "url": "https://example.com/c.git",
                    "depends_on": ["repo-a"],  # Creates cycle
                },
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        with pytest.raises(CircularDependencyError) as exc_info:
            config.get_dependencies("repo-a")

        # Verify cycle information
        assert len(exc_info.value.cycle) > 0

    def test_circular_dependency_self_reference(self, temp_workspace):
        """Test detection of self-referencing dependency."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-a"],  # Self reference
                },
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        with pytest.raises(CircularDependencyError):
            config.get_dependencies("repo-a")

    def test_topological_sort_with_cycle(self, temp_workspace):
        """Test topological sort detects cycles."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-b"],
                },
                "repo-b": {
                    "url": "https://example.com/b.git",
                    "depends_on": ["repo-a"],
                },
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        with pytest.raises(CircularDependencyError):
            config.topological_sort()


# =============================================================================
# ConfigManager Tests
# =============================================================================


class TestConfigManager:
    """Tests for ConfigManager class."""

    def test_finds_workspace_root(self, temp_workspace):
        """Test that ConfigManager finds workspace root."""
        # Create a subdirectory and test detection
        subdir = temp_workspace / "repos" / "some-repo"
        subdir.mkdir(parents=True)

        with patch("gitweave.core.config.Path.cwd", return_value=subdir):
            manager = ConfigManager()
            assert manager.workspace_root == temp_workspace

    def test_loads_valid_registry(self, config_manager):
        """Test loading a valid registry.yaml."""
        config = config_manager.load_registry()

        assert config.version == "1.0"
        assert len(config.repos) == 4
        assert "ml-models" in config.repos

    def test_caches_configuration(self, config_manager):
        """Test that configuration is cached after first load."""
        config1 = config_manager.load_registry()
        config2 = config_manager.load_registry()

        assert config1 is config2
        assert config_manager._config_cache is config1

    def test_reload_forces_reread(self, config_manager, temp_workspace, sample_registry_data):
        """Test that reload forces re-reading the file."""
        config1 = config_manager.load_registry()

        # Modify the file
        sample_registry_data["version"] = "2.0"
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(sample_registry_data, f)

        # Reload should get new version
        config2 = config_manager.reload()

        assert config2.version == "2.0"
        assert config1 is not config2

    def test_raises_on_missing_registry(self, temp_workspace):
        """Test FileNotFoundError when registry missing."""
        # Remove the registry file
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        if registry_path.exists():
            registry_path.unlink()

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(RegistryNotFoundError) as exc_info:
            manager.load_registry()

        assert "registry.yaml" in str(exc_info.value)

    def test_raises_on_invalid_yaml(self, temp_workspace):
        """Test ConfigError on invalid YAML."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            f.write("invalid: yaml: content: [")

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError, match="Failed to parse registry.yaml"):
            manager.load_registry()

    def test_raises_on_invalid_config_data(self, temp_workspace):
        """Test ConfigError on invalid config data."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {
                    "version": "1.0",
                    "repos": {
                        "invalid-repo": {
                            # Missing URL
                            "type": "library",
                        }
                    },
                },
                f,
            )

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError):
            manager.load_registry()

    def test_get_repos_path(self, config_manager, temp_workspace):
        """Test get_repos_path returns correct path."""
        repos_path = config_manager.get_repos_path()

        assert repos_path == temp_workspace / "repos"

    def test_get_repo_path(self, config_manager, temp_workspace):
        """Test get_repo_path returns correct path."""
        repo_path = config_manager.get_repo_path("ml-models")

        assert repo_path == temp_workspace / "repos" / "ml-models"

    def test_workspace_not_found_error(self, tmp_path):
        """Test WorkspaceNotFoundError when no workspace found."""
        # tmp_path has no .workspace directory
        with patch("gitweave.core.config.Path.cwd", return_value=tmp_path):
            with pytest.raises(WorkspaceNotFoundError) as exc_info:
                ConfigManager()

            assert ".workspace" in str(exc_info.value)

    def test_is_valid_workspace_true(self, config_manager):
        """Test is_valid_workspace returns True for valid workspace."""
        assert config_manager.is_valid_workspace() is True

    def test_is_valid_workspace_false(self, temp_workspace, sample_registry_file):
        """Test is_valid_workspace returns False for invalid workspace."""
        # Remove registry (sample_registry_file ensures it exists first)
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        registry_path.unlink()

        manager = ConfigManager(workspace_root=temp_workspace)
        assert manager.is_valid_workspace() is False


# =============================================================================
# Edge Cases Tests
# =============================================================================


class TestEdgeCases:
    """Tests for edge cases and boundary conditions."""

    def test_empty_repos_list(self, temp_workspace):
        """Test handling of empty repository list."""
        registry_data = {
            "version": "1.0",
            "repos": {},
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.repo_names == []
        assert config.primary_repos == []
        assert config.topological_sort() == []

    def test_repo_with_external_dependency(self, temp_workspace):
        """Test repo with dependency not in workspace."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "my-repo": {
                    "url": "https://example.com/repo.git",
                    "depends_on": ["external-repo"],  # Not in workspace
                },
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # Should not raise - external deps are ignored
        deps = config.get_dependencies("my-repo")
        assert len(deps) == 0

    def test_multiple_levels_of_dependencies(self, temp_workspace):
        """Test deep dependency chains."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "level-0": {"url": "https://example.com/0.git", "depends_on": []},
                "level-1": {"url": "https://example.com/1.git", "depends_on": ["level-0"]},
                "level-2": {"url": "https://example.com/2.git", "depends_on": ["level-1"]},
                "level-3": {"url": "https://example.com/3.git", "depends_on": ["level-2"]},
                "level-4": {"url": "https://example.com/4.git", "depends_on": ["level-3"]},
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # level-4 should depend on all others
        deps = config.get_dependencies("level-4")
        assert deps == {"level-0", "level-1", "level-2", "level-3"}

        # level-0 should have all as dependents
        dependents = config.get_dependents("level-0")
        assert dependents == {"level-1", "level-2", "level-3", "level-4"}

        # Topological sort should be in order
        sorted_repos = config.topological_sort()
        for i in range(5):
            assert sorted_repos[i] == f"level-{i}"

    def test_diamond_dependency(self, temp_workspace):
        """Test diamond-shaped dependency graph."""
        #       A
        #      / \
        #     B   C
        #      \ /
        #       D
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-b", "repo-c"],
                },
                "repo-b": {"url": "https://example.com/b.git", "depends_on": ["repo-d"]},
                "repo-c": {"url": "https://example.com/c.git", "depends_on": ["repo-d"]},
                "repo-d": {"url": "https://example.com/d.git", "depends_on": []},
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # A should depend on B, C, D
        deps = config.get_dependencies("repo-a")
        assert deps == {"repo-b", "repo-c", "repo-d"}

        # D should have A, B, C as dependents
        dependents = config.get_dependents("repo-d")
        assert dependents == {"repo-a", "repo-b", "repo-c"}

        # Topological sort should have D first, A last
        sorted_repos = config.topological_sort()
        assert sorted_repos.index("repo-d") < sorted_repos.index("repo-b")
        assert sorted_repos.index("repo-d") < sorted_repos.index("repo-c")
        assert sorted_repos.index("repo-b") < sorted_repos.index("repo-a")
        assert sorted_repos.index("repo-c") < sorted_repos.index("repo-a")

    def test_empty_registry_file(self, temp_workspace):
        """Test handling of empty registry file."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            f.write("")

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError, match="empty"):
            manager.load_registry()

    def test_repos_not_a_dict(self, temp_workspace):
        """Test error when repos is not a dictionary."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump({"version": "1.0", "repos": ["not", "a", "dict"]}, f)

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError, match="must be a mapping"):
            manager.load_registry()

    def test_suggestion_rules_not_a_list(self, temp_workspace):
        """Test error when suggestion_rules is not a list."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {
                    "version": "1.0",
                    "repos": {},
                    "suggestion_rules": "not a list",
                },
                f,
            )

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError, match="must be a list"):
            manager.load_registry()

    def test_clear_cache(self, loaded_config):
        """Test cache clearing."""
        # Populate caches
        loaded_config.get_dependencies("ml-models")
        loaded_config.get_dependents("shared-lib")
        _ = loaded_config.keyword_index  # Access to populate cached_property

        assert len(loaded_config._dependency_cache) > 0
        assert len(loaded_config._dependents_cache) > 0
        assert loaded_config._dependents_graph_built is True
        assert "keyword_index" in loaded_config.__dict__

        loaded_config.clear_cache()

        assert len(loaded_config._dependency_cache) == 0
        assert len(loaded_config._dependents_cache) == 0
        assert loaded_config._dependents_graph_built is False
        assert "keyword_index" not in loaded_config.__dict__

    def test_iter_repos_by_dependency(self, loaded_config):
        """Test iterating repos by dependency order."""
        repos = list(loaded_config.iter_repos_by_dependency())

        # Should return RepoConfig objects
        assert all(isinstance(r, RepoConfig) for r in repos)
        assert len(repos) == 4

        # Find positions
        core_pos = next(i for i, r in enumerate(repos) if r.name == "shared-lib")
        inf_pos = next(i for i, r in enumerate(repos) if r.name == "api-service")
        models_pos = next(i for i, r in enumerate(repos) if r.name == "ml-models")

        assert core_pos < inf_pos
        assert inf_pos < models_pos


# =============================================================================
# Dependents Graph Optimization Tests
# =============================================================================


class TestDependentsGraphOptimization:
    """Tests for the optimized dependents graph implementation.

    These tests verify that the pre-computed dependents graph works correctly
    and provides the expected performance benefits for large workspaces.
    """

    def test_dependents_graph_built_lazily(self, loaded_config):
        """Test that dependents graph is built on first access."""
        # Initially, the graph should not be built
        assert loaded_config._dependents_graph_built is False
        assert len(loaded_config._dependents_cache) == 0

        # Access dependents to trigger graph building
        loaded_config.get_dependents("shared-lib")

        # Now the graph should be built
        assert loaded_config._dependents_graph_built is True
        # All repos should have entries in the cache
        assert len(loaded_config._dependents_cache) == len(loaded_config.repos)

    def test_dependents_graph_built_once(self, loaded_config):
        """Test that dependents graph is only built once."""
        # First call builds the graph
        loaded_config.get_dependents("shared-lib")
        assert loaded_config._dependents_graph_built is True

        # Store the cache reference
        cache_after_first = loaded_config._dependents_cache

        # Second call should use cached graph
        loaded_config.get_dependents("api-service")

        # Cache should be the same object (not rebuilt)
        assert loaded_config._dependents_cache is cache_after_first

    def test_dependents_cache_invalidation(self, loaded_config):
        """Test that cache is properly invalidated on clear_cache()."""
        # Build the graph
        loaded_config.get_dependents("shared-lib")
        assert loaded_config._dependents_graph_built is True

        # Clear the cache
        loaded_config.clear_cache()

        # Graph should be marked as not built
        assert loaded_config._dependents_graph_built is False
        assert len(loaded_config._dependents_cache) == 0

        # Next access should rebuild the graph
        loaded_config.get_dependents("shared-lib")
        assert loaded_config._dependents_graph_built is True

    def test_direct_dependents_computed_correctly(self, temp_workspace):
        """Test that direct dependents are computed correctly."""
        # A -> B (A depends on B, so B has A as dependent)
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-b"],
                },
                "repo-b": {
                    "url": "https://example.com/b.git",
                    "depends_on": [],
                },
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        dependents = config.get_dependents("repo-b")
        assert dependents == {"repo-a"}

        # repo-a has no dependents
        assert config.get_dependents("repo-a") == set()

    def test_transitive_dependents_computed_correctly(self, temp_workspace):
        """Test that transitive dependents are computed correctly."""
        # A -> B -> C (A depends on B, B depends on C)
        # So C has {A, B} as dependents
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-b"],
                },
                "repo-b": {
                    "url": "https://example.com/b.git",
                    "depends_on": ["repo-c"],
                },
                "repo-c": {
                    "url": "https://example.com/c.git",
                    "depends_on": [],
                },
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # C should have A and B as transitive dependents
        dependents_c = config.get_dependents("repo-c")
        assert dependents_c == {"repo-a", "repo-b"}

        # B should have A as dependent
        dependents_b = config.get_dependents("repo-b")
        assert dependents_b == {"repo-a"}

        # A has no dependents
        assert config.get_dependents("repo-a") == set()

    def test_diamond_dependency_dependents(self, temp_workspace):
        """Test dependents in diamond-shaped dependency graph."""
        #       A
        #      / \
        #     B   C
        #      \ /
        #       D
        # D has dependents: A, B, C
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-b", "repo-c"],
                },
                "repo-b": {"url": "https://example.com/b.git", "depends_on": ["repo-d"]},
                "repo-c": {"url": "https://example.com/c.git", "depends_on": ["repo-d"]},
                "repo-d": {"url": "https://example.com/d.git", "depends_on": []},
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # D is depended on by A, B, and C (transitively through B and C)
        dependents_d = config.get_dependents("repo-d")
        assert dependents_d == {"repo-a", "repo-b", "repo-c"}

        # B is depended on by A
        dependents_b = config.get_dependents("repo-b")
        assert dependents_b == {"repo-a"}

        # C is depended on by A
        dependents_c = config.get_dependents("repo-c")
        assert dependents_c == {"repo-a"}

    def test_multiple_dependents_from_same_level(self, temp_workspace):
        """Test repos at same level all depending on one repo."""
        # A, B, C all depend on D
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {"url": "https://example.com/a.git", "depends_on": ["repo-d"]},
                "repo-b": {"url": "https://example.com/b.git", "depends_on": ["repo-d"]},
                "repo-c": {"url": "https://example.com/c.git", "depends_on": ["repo-d"]},
                "repo-d": {"url": "https://example.com/d.git", "depends_on": []},
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        dependents = config.get_dependents("repo-d")
        assert dependents == {"repo-a", "repo-b", "repo-c"}

    def test_external_dependency_ignored_in_dependents(self, temp_workspace):
        """Test that external dependencies don't affect dependents calculation."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "repo-a": {
                    "url": "https://example.com/a.git",
                    "depends_on": ["repo-b", "external-repo"],  # external-repo not in workspace
                },
                "repo-b": {"url": "https://example.com/b.git", "depends_on": []},
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # B should have A as dependent
        dependents = config.get_dependents("repo-b")
        assert dependents == {"repo-a"}

    def test_empty_workspace_dependents(self, temp_workspace):
        """Test dependents in empty workspace."""
        registry_data = {"version": "1.0", "repos": {}}

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # Graph should be built but empty
        config._build_dependents_graph()
        assert config._dependents_graph_built is True
        assert len(config._dependents_cache) == 0

    def test_returns_copy_of_dependents(self, loaded_config):
        """Test that get_dependents returns a copy, not the original set."""
        dependents1 = loaded_config.get_dependents("shared-lib")
        dependents2 = loaded_config.get_dependents("shared-lib")

        # Should be equal but not the same object
        assert dependents1 == dependents2
        assert dependents1 is not dependents2

        # Modifying one should not affect the cached version
        dependents1.add("fake-repo")
        dependents3 = loaded_config.get_dependents("shared-lib")
        assert "fake-repo" not in dependents3

    def test_all_repos_have_cache_entries(self, loaded_config):
        """Test that all repos get cache entries after graph is built."""
        # Trigger graph build
        loaded_config.get_dependents("shared-lib")

        # All repos should have entries
        for repo_name in loaded_config.repo_names:
            assert repo_name in loaded_config._dependents_cache

    def test_consistency_with_original_behavior(self, loaded_config):
        """Test that optimized version produces same results as original.

        This test verifies that for every repo, the dependents returned
        match what we'd get from the original O(n^2) algorithm.
        """
        # Get dependents using optimized method
        optimized_results = {}
        for repo_name in loaded_config.repo_names:
            optimized_results[repo_name] = loaded_config.get_dependents(repo_name)

        # Verify against manual calculation
        # shared-lib: depended on by ml-models, api-service, research-notebooks
        assert optimized_results["shared-lib"] == {
            "ml-models",
            "api-service",
            "research-notebooks",
        }

        # api-service: depended on by ml-models
        assert optimized_results["api-service"] == {"ml-models"}

        # ml-models: no dependents
        assert optimized_results["ml-models"] == set()

        # research-notebooks: no dependents
        assert optimized_results["research-notebooks"] == set()


class TestDependentsGraphPerformance:
    """Performance-related tests for the dependents graph optimization."""

    def test_large_workspace_graph_building(self, temp_workspace):
        """Test that graph building scales well for larger workspaces.

        This test creates a workspace with many repos to verify the
        optimization handles scale appropriately.
        """
        # Create a workspace with 50 repos in a chain
        num_repos = 50
        repos_data = {}
        for i in range(num_repos):
            deps = [f"repo-{i-1}"] if i > 0 else []
            repos_data[f"repo-{i}"] = {
                "url": f"https://example.com/repo-{i}.git",
                "depends_on": deps,
            }

        registry_data = {"version": "1.0", "repos": repos_data}

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # Build graph - should complete without issues
        config._build_dependents_graph()
        assert config._dependents_graph_built is True

        # First repo (repo-0) should have all others as dependents
        dependents_0 = config.get_dependents("repo-0")
        assert len(dependents_0) == num_repos - 1

        # Last repo should have no dependents
        dependents_last = config.get_dependents(f"repo-{num_repos - 1}")
        assert len(dependents_last) == 0

    def test_multiple_get_dependents_calls_efficient(self, loaded_config):
        """Test that multiple get_dependents calls use cached graph."""
        # First call - builds graph
        loaded_config.get_dependents("shared-lib")
        assert loaded_config._dependents_graph_built is True

        # Record the fact that graph is built
        initial_built = loaded_config._dependents_graph_built

        # Multiple subsequent calls should not rebuild
        for repo_name in loaded_config.repo_names:
            loaded_config.get_dependents(repo_name)
            # Flag should remain True (graph not rebuilt)
            assert loaded_config._dependents_graph_built is True
            assert loaded_config._dependents_graph_built == initial_built

    def test_wide_dependency_tree(self, temp_workspace):
        """Test graph with many repos depending on one."""
        # Create a star topology: one central repo with many dependents
        num_dependents = 30
        repos_data = {
            "central": {"url": "https://example.com/central.git", "depends_on": []},
        }
        for i in range(num_dependents):
            repos_data[f"dependent-{i}"] = {
                "url": f"https://example.com/dependent-{i}.git",
                "depends_on": ["central"],
            }

        registry_data = {"version": "1.0", "repos": repos_data}

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # Central repo should have all dependents
        dependents = config.get_dependents("central")
        assert len(dependents) == num_dependents
        for i in range(num_dependents):
            assert f"dependent-{i}" in dependents


# =============================================================================
# Validation Tests
# =============================================================================


class TestValidation:
    """Tests for configuration validation."""

    def test_invalid_depends_on_type(self, temp_workspace):
        """Test error when depends_on is not a list."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {
                    "version": "1.0",
                    "repos": {
                        "my-repo": {
                            "url": "https://example.com/repo.git",
                            "depends_on": "not-a-list",
                        }
                    },
                },
                f,
            )

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError, match="must be a list"):
            manager.load_registry()

    def test_invalid_test_command_type(self, temp_workspace):
        """Test error when test_command is not a string."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {
                    "version": "1.0",
                    "repos": {
                        "my-repo": {
                            "url": "https://example.com/repo.git",
                            "test_command": ["not", "a", "string"],
                        }
                    },
                },
                f,
            )

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError, match="must be a string"):
            manager.load_registry()

    def test_invalid_url_type(self, temp_workspace):
        """Test error when URL is not a string."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {
                    "version": "1.0",
                    "repos": {
                        "my-repo": {
                            "url": 12345,  # Not a string
                        }
                    },
                },
                f,
            )

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError, match="must be a string"):
            manager.load_registry()

    def test_version_coerced_to_string(self, temp_workspace):
        """Test that numeric version is coerced to string."""
        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump({"version": 1.0, "repos": {}}, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.version == "1.0"
        assert isinstance(config.version, str)


# =============================================================================
# Git URL Validation Tests
# =============================================================================


class TestGitUrlValidation:
    """Tests for Git URL structural validation in RepoConfig."""

    # -------------------------------------------------------------------------
    # Valid SSH URL Tests
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize(
        "url",
        [
            "git@github.com:org/repo.git",
            "git@github.com:org/repo",
            "git@github.com:user/my-repo.git",
            "git@gitlab.com:group/subgroup/project.git",
            "git@bitbucket.org:team/repository.git",
            "git@my-git-server.company.com:org/repo.git",
            "user@host.example.com:path/to/repo.git",
            "deploy@192.168.1.100:repos/myproject.git",
            "git@github.com:org/repo_with_underscores.git",
            "git@github.com:org/repo-with-dashes.git",
            "git@github.com:ORG/REPO.git",
        ],
    )
    def test_valid_ssh_urls(self, url):
        """Test that valid SSH URLs are accepted."""
        is_valid, error = RepoConfig.validate_git_url(url)
        assert is_valid is True
        assert error is None

        # Also test that RepoConfig can be created with these URLs
        config = RepoConfig(name="test-repo", url=url)
        assert config.url == url

    # -------------------------------------------------------------------------
    # Valid HTTPS URL Tests
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize(
        "url",
        [
            "https://github.com/org/repo.git",
            "https://github.com/org/repo",
            "https://gitlab.com/group/project.git",
            "https://bitbucket.org/team/repository.git",
            "https://git.example.com/path/to/repo.git",
            "http://git.internal.local/org/repo.git",
            "https://github.com/user/my-awesome-repo.git",
            "https://github.com/user/repo_with_underscores.git",
            "https://git.company.com:8443/org/repo.git",
            "http://localhost:3000/org/repo.git",
            "https://github.com/ORG/REPO.git",
        ],
    )
    def test_valid_https_urls(self, url):
        """Test that valid HTTPS URLs are accepted."""
        is_valid, error = RepoConfig.validate_git_url(url)
        assert is_valid is True
        assert error is None

        # Also test that RepoConfig can be created with these URLs
        config = RepoConfig(name="test-repo", url=url)
        assert config.url == url

    # -------------------------------------------------------------------------
    # Valid Git Protocol URL Tests
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize(
        "url",
        [
            "git://github.com/org/repo.git",
            "git://github.com/org/repo",
            "git://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git",
            "git://git.example.com/path/to/repo.git",
            "git://example.com:9418/org/repo.git",
        ],
    )
    def test_valid_git_protocol_urls(self, url):
        """Test that valid Git protocol URLs are accepted."""
        is_valid, error = RepoConfig.validate_git_url(url)
        assert is_valid is True
        assert error is None

        config = RepoConfig(name="test-repo", url=url)
        assert config.url == url

    # -------------------------------------------------------------------------
    # Valid File Path URL Tests
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize(
        "url",
        [
            "file:///home/user/repos/myproject",
            "file:///var/git/repo.git",
            "file:///C:/Users/name/repos/project",
            "/home/user/repos/myproject",
            "/var/git/repositories/repo.git",
            "/path/to/local/repo",
            "/repos/my-project_v2.0",
        ],
    )
    def test_valid_file_paths(self, url):
        """Test that valid file paths and file:// URLs are accepted."""
        is_valid, error = RepoConfig.validate_git_url(url)
        assert is_valid is True
        assert error is None

        config = RepoConfig(name="test-repo", url=url)
        assert config.url == url

    # -------------------------------------------------------------------------
    # Invalid URL Tests
    # -------------------------------------------------------------------------

    @pytest.mark.parametrize(
        "url,expected_pattern",
        [
            ("", "cannot be empty"),
            ("   ", "cannot be empty"),
            ("not-a-url", "does not match"),
            ("just-some-text", "does not match"),
            ("ftp://example.com/repo.git", "does not match"),
            ("mailto:user@example.com", "does not match"),
            ("github.com:org/repo.git", "does not match"),  # Missing user@
            ("git@:org/repo.git", "does not match"),  # Missing host
            ("git@github.com:", "does not match"),  # Missing path
            ("https://", "does not match"),  # Incomplete HTTPS
            ("git://", "does not match"),  # Incomplete git://
            ("://github.com/org/repo", "does not match"),  # Missing scheme
            ("@github.com:org/repo.git", "does not match"),  # Missing user
            ("relative/path/to/repo", "does not match"),  # Relative path
            ("./local/repo", "does not match"),  # Relative path with ./
            ("../parent/repo", "does not match"),  # Relative path with ../
        ],
    )
    def test_invalid_urls_rejected(self, url, expected_pattern):
        """Test that invalid URLs are rejected with appropriate errors."""
        is_valid, error = RepoConfig.validate_git_url(url)
        assert is_valid is False
        assert error is not None
        assert expected_pattern in error.lower()

    @pytest.mark.parametrize(
        "url",
        [
            "not-a-url",
            "invalid://scheme/repo",
            "github.com/org/repo",  # No scheme, no SSH format
        ],
    )
    def test_invalid_urls_raise_validation_error(self, url):
        """Test that invalid URLs raise ValidationError when creating RepoConfig."""
        with pytest.raises(ValidationError) as exc_info:
            RepoConfig(name="test-repo", url=url)

        error = exc_info.value
        assert error.field == "url"
        assert error.suggestion is not None
        # Check that suggestion contains example formats
        assert "git@github.com" in error.suggestion
        assert "https://" in error.suggestion

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "   ",
        ],
    )
    def test_empty_urls_raise_validation_error(self, url):
        """Test that empty URLs raise ValidationError with appropriate message."""
        with pytest.raises(ValidationError) as exc_info:
            RepoConfig(name="test-repo", url=url)

        error = exc_info.value
        assert error.field == "url"
        # Empty URLs get a different error message (from the first check)
        assert "cannot be empty" in str(error).lower() or "empty" in str(error).lower()

    def test_invalid_url_error_includes_value(self):
        """Test that ValidationError includes the invalid URL value."""
        invalid_url = "totally-invalid-url"
        with pytest.raises(ValidationError) as exc_info:
            RepoConfig(name="test-repo", url=invalid_url)

        error = exc_info.value
        assert error.value == invalid_url

    def test_invalid_url_error_message_format(self):
        """Test that error message includes 'Invalid Git URL format'."""
        with pytest.raises(ValidationError, match="Invalid Git URL format"):
            RepoConfig(name="test-repo", url="bad-url")

    # -------------------------------------------------------------------------
    # Edge Case Tests
    # -------------------------------------------------------------------------

    def test_url_with_leading_trailing_whitespace(self):
        """Test that URLs with whitespace are handled correctly."""
        # validate_git_url strips whitespace before validation
        is_valid, error = RepoConfig.validate_git_url("  git@github.com:org/repo.git  ")
        assert is_valid is True
        assert error is None

    def test_url_validation_is_case_sensitive_for_scheme(self):
        """Test URL validation handles mixed case appropriately."""
        # These should work since the patterns allow lowercase
        assert RepoConfig.validate_git_url("https://github.com/org/repo.git")[0] is True
        assert RepoConfig.validate_git_url("git://github.com/org/repo.git")[0] is True

    def test_url_with_port_number_https(self):
        """Test HTTPS URLs with explicit port numbers."""
        is_valid, error = RepoConfig.validate_git_url("https://git.example.com:8443/org/repo.git")
        assert is_valid is True
        assert error is None

    def test_url_with_port_number_git_protocol(self):
        """Test Git protocol URLs with explicit port numbers."""
        is_valid, error = RepoConfig.validate_git_url("git://git.example.com:9418/org/repo.git")
        assert is_valid is True
        assert error is None

    def test_url_with_deeply_nested_path(self):
        """Test URLs with deeply nested repository paths."""
        deep_ssh = "git@github.com:org/group/subgroup/project.git"
        deep_https = "https://gitlab.com/a/b/c/d/e/repo.git"

        assert RepoConfig.validate_git_url(deep_ssh)[0] is True
        assert RepoConfig.validate_git_url(deep_https)[0] is True

    def test_url_without_dot_git_extension(self):
        """Test that URLs without .git extension are valid."""
        urls = [
            "git@github.com:org/repo",
            "https://github.com/org/repo",
            "git://github.com/org/repo",
        ]
        for url in urls:
            is_valid, error = RepoConfig.validate_git_url(url)
            assert is_valid is True, f"URL without .git should be valid: {url}"

    def test_url_with_special_characters_in_repo_name(self):
        """Test URLs with underscores, dashes, and dots in repo names."""
        urls = [
            "git@github.com:org/my_repo.git",
            "git@github.com:org/my-repo.git",
            "git@github.com:org/my.repo.git",
            "https://github.com/org/repo_v2.0.git",
        ]
        for url in urls:
            is_valid, error = RepoConfig.validate_git_url(url)
            assert is_valid is True, f"URL with special chars should be valid: {url}"

    # -------------------------------------------------------------------------
    # Integration with ConfigManager Tests
    # -------------------------------------------------------------------------

    def test_config_manager_rejects_invalid_url(self, temp_workspace):
        """Test that ConfigManager rejects repos with invalid URLs."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "bad-repo": {
                    "url": "not-a-valid-git-url",
                }
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)

        with pytest.raises(ConfigError) as exc_info:
            manager.load_registry()

        assert "Invalid Git URL format" in str(exc_info.value)

    def test_config_manager_accepts_valid_urls(self, temp_workspace):
        """Test that ConfigManager accepts repos with valid URLs."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "ssh-repo": {"url": "git@github.com:org/ssh-repo.git"},
                "https-repo": {"url": "https://github.com/org/https-repo.git"},
                "git-repo": {"url": "git://github.com/org/git-repo.git"},
                "file-repo": {"url": "/path/to/local/repo"},
            },
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert len(config.repos) == 4
        assert "ssh-repo" in config.repos
        assert "https-repo" in config.repos
        assert "git-repo" in config.repos
        assert "file-repo" in config.repos

    # -------------------------------------------------------------------------
    # Classmethod Access Tests
    # -------------------------------------------------------------------------

    def test_validate_git_url_is_classmethod(self):
        """Test that validate_git_url can be called on the class directly."""
        # Should be callable without instance
        is_valid, error = RepoConfig.validate_git_url("git@github.com:org/repo.git")
        assert is_valid is True

    def test_validate_git_url_on_instance(self):
        """Test that validate_git_url can also be called on an instance."""
        config = RepoConfig(name="test", url="git@github.com:org/repo.git")
        is_valid, error = config.validate_git_url("https://github.com/other/repo.git")
        assert is_valid is True


# =============================================================================
# get_default_config_manager Tests
# =============================================================================


class TestGetDefaultConfigManager:
    """Tests for get_default_config_manager function."""

    def test_returns_config_manager(self, temp_workspace):
        """Test that function returns ConfigManager."""
        with patch("gitweave.core.config.Path.cwd", return_value=temp_workspace):
            manager = get_default_config_manager()

        assert isinstance(manager, ConfigManager)
        assert manager.workspace_root == temp_workspace

    def test_raises_when_no_workspace(self, tmp_path):
        """Test that function raises when no workspace found."""
        with patch("gitweave.core.config.Path.cwd", return_value=tmp_path):
            with pytest.raises(WorkspaceNotFoundError):
                get_default_config_manager()


# =============================================================================
# Exception Tests
# =============================================================================


class TestExceptions:
    """Tests for custom exception classes."""

    def test_circular_dependency_error_attributes(self):
        """Test CircularDependencyError has correct attributes."""
        cycle = ["repo-a", "repo-b", "repo-c", "repo-a"]
        error = CircularDependencyError(cycle)

        assert error.cycle == cycle
        assert "repo-a -> repo-b -> repo-c -> repo-a" in str(error)

    def test_registry_not_found_error_attributes(self):
        """Test RegistryNotFoundError has correct attributes."""
        path = Path("/some/path/registry.yaml")
        error = RegistryNotFoundError(path)

        assert error.path == path
        assert "/some/path/registry.yaml" in str(error)

    def test_workspace_not_found_error_attributes(self):
        """Test WorkspaceNotFoundError has correct attributes."""
        start = Path("/start/path")
        error = WorkspaceNotFoundError(start)

        assert error.search_start == start
        assert "/start/path" in str(error)

    def test_config_error_with_field(self):
        """Test ConfigError with field specified."""
        error = ConfigError("value is wrong", field="repos.my-repo")

        assert error.field == "repos.my-repo"
        assert "repos.my-repo" in str(error)
        assert "value is wrong" in str(error)

    def test_config_error_without_field(self):
        """Test ConfigError without field."""
        error = ConfigError("general error")

        assert error.field is None
        assert "general error" in str(error)

    def test_config_error_is_exception(self):
        """Test ConfigError is an Exception."""
        error = ConfigError("test")
        assert isinstance(error, Exception)

    def test_all_errors_inherit_from_config_error(self):
        """Test config-related errors inherit from ConfigError."""
        assert issubclass(CircularDependencyError, ConfigError)
        assert issubclass(RegistryNotFoundError, ConfigError)
        # WorkspaceNotFoundError inherits from WorkspaceError, not ConfigError


# =============================================================================
# Plugin Paths Configuration Tests
# =============================================================================


class TestPluginPathsConfig:
    """Tests for plugin_paths configuration field."""

    def test_workspace_config_has_plugin_paths_field(self):
        """Test that WorkspaceConfig has plugin_paths field with default."""
        config = WorkspaceConfig(
            version="1.0",
            repos={},
            suggestion_rules=[],
            pr_template="",
        )
        assert hasattr(config, "plugin_paths")
        assert config.plugin_paths == []

    def test_workspace_config_with_plugin_paths(self):
        """Test WorkspaceConfig with plugin_paths specified."""
        config = WorkspaceConfig(
            version="1.0",
            repos={},
            suggestion_rules=[],
            pr_template="",
            plugin_paths=["/path/to/plugins", "/another/path"],
        )
        assert config.plugin_paths == ["/path/to/plugins", "/another/path"]

    def test_parse_plugin_paths_from_yaml(self, temp_workspace):
        """Test parsing plugin_paths from registry.yaml."""
        registry_data = {
            "version": "1.0",
            "repos": {},
            "plugin_paths": [
                "/opt/my-plugins",
                "~/custom-plugins",
            ],
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.plugin_paths == ["/opt/my-plugins", "~/custom-plugins"]

    def test_parse_plugin_paths_empty(self, temp_workspace):
        """Test parsing with no plugin_paths in registry."""
        registry_data = {
            "version": "1.0",
            "repos": {},
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.plugin_paths == []

    def test_parse_plugin_paths_invalid_type_warns(self, temp_workspace, caplog):
        """Test that invalid plugin_paths type logs warning."""
        registry_data = {
            "version": "1.0",
            "repos": {},
            "plugin_paths": "not-a-list",  # Invalid type
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.plugin_paths == []
        assert "should be a list" in caplog.text

    def test_parse_plugin_paths_skips_non_strings(self, temp_workspace, caplog):
        """Test that non-string entries in plugin_paths are skipped."""
        registry_data = {
            "version": "1.0",
            "repos": {},
            "plugin_paths": [
                "/valid/path",
                123,  # Invalid
                "/another/valid",
                None,  # Invalid
            ],
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.plugin_paths == ["/valid/path", "/another/valid"]
        assert "not a string" in caplog.text

    def test_parse_plugin_paths_skips_empty_strings(self, temp_workspace, caplog):
        """Test that empty strings in plugin_paths are skipped."""
        registry_data = {
            "version": "1.0",
            "repos": {},
            "plugin_paths": [
                "/valid/path",
                "",
                "  ",
            ],
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.plugin_paths == ["/valid/path"]
        assert "empty" in caplog.text

    def test_parse_plugin_paths_strips_whitespace(self, temp_workspace):
        """Test that whitespace is stripped from plugin_paths."""
        registry_data = {
            "version": "1.0",
            "repos": {},
            "plugin_paths": [
                "  /path/with/spaces  ",
            ],
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.plugin_paths == ["/path/with/spaces"]


# =============================================================================
# Plugin Directory Discovery Tests
# =============================================================================


class TestPluginDirectoryDiscovery:
    """Tests for plugin directory discovery function."""

    @pytest.fixture(autouse=True)
    def clear_cache(self):
        """Clear plugin directories cache before and after each test."""
        clear_plugin_directories_cache()
        yield
        clear_plugin_directories_cache()

    def test_discover_returns_builtin_first(self):
        """Test that built-in plugins directory is always first."""
        dirs = discover_plugin_directories()

        assert len(dirs) >= 1
        # Built-in should be first and should end with 'plugins'
        assert dirs[0].name == "plugins"
        assert "gitweave" in str(dirs[0])

    def test_discover_includes_user_dir_if_exists(self, tmp_path, monkeypatch):
        """Test that user plugins directory is included if it exists."""
        # Create a fake user plugins directory
        user_plugins = tmp_path / ".gitweave" / "plugins"
        user_plugins.mkdir(parents=True)

        # Monkeypatch Path.home to return our temp directory
        monkeypatch.setattr(Path, "home", lambda: tmp_path)

        dirs = discover_plugin_directories(use_cache=False)

        # User dir should be included after built-in
        user_dirs = [d for d in dirs if ".gitweave" in str(d)]
        assert len(user_dirs) == 1
        assert user_dirs[0] == user_plugins.resolve()

    def test_discover_excludes_nonexistent_user_dir(self, tmp_path, monkeypatch):
        """Test that user plugins directory is excluded if it doesn't exist."""
        # Monkeypatch Path.home to return our temp directory (no .gitweave/plugins)
        monkeypatch.setattr(Path, "home", lambda: tmp_path)

        dirs = discover_plugin_directories(use_cache=False)

        # No user dir should be included
        user_dirs = [d for d in dirs if ".gitweave" in str(d)]
        assert len(user_dirs) == 0

    def test_discover_includes_env_paths(self, tmp_path, monkeypatch):
        """Test that GITWEAVE_PLUGIN_PATH environment variable paths are included."""
        # Create plugin directories
        env_dir1 = tmp_path / "env-plugins-1"
        env_dir2 = tmp_path / "env-plugins-2"
        env_dir1.mkdir()
        env_dir2.mkdir()

        # Set environment variable
        env_value = f"{env_dir1}{os.pathsep}{env_dir2}"
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, env_value)

        # Ensure no user dir to simplify test
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "nonexistent")

        dirs = discover_plugin_directories(use_cache=False)

        # Both env dirs should be included
        assert env_dir1.resolve() in dirs
        assert env_dir2.resolve() in dirs

    def test_discover_skips_nonexistent_env_paths(self, tmp_path, monkeypatch, caplog):
        """Test that nonexistent env paths are skipped with warning."""
        # Create one valid directory
        env_dir = tmp_path / "valid-plugins"
        env_dir.mkdir()

        # Set env with one valid and one invalid path
        nonexistent = tmp_path / "nonexistent"
        env_value = f"{env_dir}{os.pathsep}{nonexistent}"
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, env_value)
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "nonexistent-home")

        dirs = discover_plugin_directories(use_cache=False)

        # Only valid dir should be included
        assert env_dir.resolve() in dirs
        dir_strs = [str(d) for d in dirs]
        assert str(nonexistent) not in dir_strs
        assert "does not exist" in caplog.text

    def test_discover_includes_config_paths(self, tmp_path):
        """Test that config plugin_paths are included."""
        # Create config plugin directories
        config_dir = tmp_path / "config-plugins"
        config_dir.mkdir()

        config = WorkspaceConfig(
            version="1.0",
            repos={},
            suggestion_rules=[],
            pr_template="",
            plugin_paths=[str(config_dir)],
        )

        dirs = discover_plugin_directories(config, use_cache=False)

        # Config dir should be included
        assert config_dir.resolve() in dirs

    def test_discover_priority_order(self, tmp_path, monkeypatch):
        """Test that directories are returned in correct priority order."""
        # Create directories
        user_dir = tmp_path / ".gitweave" / "plugins"
        env_dir = tmp_path / "env-plugins"
        config_dir = tmp_path / "config-plugins"

        user_dir.mkdir(parents=True)
        env_dir.mkdir()
        config_dir.mkdir()

        monkeypatch.setattr(Path, "home", lambda: tmp_path)
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, str(env_dir))

        config = WorkspaceConfig(
            version="1.0",
            repos={},
            suggestion_rules=[],
            pr_template="",
            plugin_paths=[str(config_dir)],
        )

        dirs = discover_plugin_directories(config, use_cache=False)

        # Find indices
        builtin_idx = next(i for i, d in enumerate(dirs) if "gitweave" in str(d) and d.name == "plugins")
        user_idx = dirs.index(user_dir.resolve())
        env_idx = dirs.index(env_dir.resolve())
        config_idx = dirs.index(config_dir.resolve())

        # Priority: builtin < user < env < config
        assert builtin_idx < user_idx
        assert user_idx < env_idx
        assert env_idx < config_idx

    def test_discover_deduplicates_paths(self, tmp_path, monkeypatch):
        """Test that duplicate paths are not included multiple times."""
        # Create a single directory
        plugin_dir = tmp_path / "plugins"
        plugin_dir.mkdir()

        # Set it in both env and config
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, str(plugin_dir))
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "nonexistent")

        config = WorkspaceConfig(
            version="1.0",
            repos={},
            suggestion_rules=[],
            pr_template="",
            plugin_paths=[str(plugin_dir)],
        )

        dirs = discover_plugin_directories(config, use_cache=False)

        # Count occurrences of the plugin directory
        count = sum(1 for d in dirs if d == plugin_dir.resolve())
        assert count == 1  # Should only appear once

    def test_discover_caches_results(self, tmp_path, monkeypatch):
        """Test that results are cached when use_cache=True."""
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "nonexistent")

        # First call
        dirs1 = discover_plugin_directories(use_cache=True)

        # Create a new directory that would be found
        env_dir = tmp_path / "new-env-plugins"
        env_dir.mkdir()
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, str(env_dir))

        # Second call should return cached results
        dirs2 = discover_plugin_directories(use_cache=True)

        assert dirs1 == dirs2
        assert env_dir.resolve() not in dirs2  # New dir not included

    def test_discover_bypass_cache(self, tmp_path, monkeypatch):
        """Test that use_cache=False bypasses the cache."""
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "nonexistent")

        # First call
        discover_plugin_directories(use_cache=False)

        # Create a new directory
        env_dir = tmp_path / "new-env-plugins"
        env_dir.mkdir()
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, str(env_dir))

        # Second call with use_cache=False
        dirs2 = discover_plugin_directories(use_cache=False)

        assert env_dir.resolve() in dirs2  # New dir should be included

    def test_clear_cache_allows_rediscovery(self, tmp_path, monkeypatch):
        """Test that clear_plugin_directories_cache allows re-discovery."""
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "nonexistent")

        # First call (populates cache)
        discover_plugin_directories(use_cache=True)

        # Create a new directory
        env_dir = tmp_path / "new-env-plugins"
        env_dir.mkdir()
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, str(env_dir))

        # Clear cache
        clear_plugin_directories_cache()

        # Second call should find new directory
        dirs2 = discover_plugin_directories(use_cache=True)

        assert env_dir.resolve() in dirs2

    def test_get_user_plugins_dir(self):
        """Test get_user_plugins_dir returns correct path."""
        user_dir = get_user_plugins_dir()

        assert user_dir.name == "plugins"
        assert user_dir.parent.name == ".gitweave"
        assert str(user_dir).endswith(".gitweave/plugins")

    def test_discover_handles_empty_env_value(self, monkeypatch):
        """Test that empty GITWEAVE_PLUGIN_PATH is handled."""
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, "")
        monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent"))

        # Should not raise
        dirs = discover_plugin_directories(use_cache=False)
        assert len(dirs) >= 1  # At least built-in

    def test_discover_handles_whitespace_in_env(self, tmp_path, monkeypatch):
        """Test that whitespace-only paths in env are skipped."""
        monkeypatch.setenv(GITWEAVE_PLUGIN_PATH_ENV, f"   {os.pathsep}  {os.pathsep}")
        monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent"))

        dirs = discover_plugin_directories(use_cache=False)

        # Should only have built-in
        assert len(dirs) == 1
        assert dirs[0].name == "plugins"

    def test_discover_with_none_config(self, monkeypatch):
        """Test discover with config=None uses only builtin/user/env."""
        monkeypatch.setattr(Path, "home", lambda: Path("/nonexistent"))

        dirs = discover_plugin_directories(config=None, use_cache=False)

        assert len(dirs) >= 1
        assert dirs[0].name == "plugins"

    def test_discover_config_does_not_cache(self, tmp_path, monkeypatch):
        """Test that passing config doesn't pollute the cache."""
        monkeypatch.setattr(Path, "home", lambda: tmp_path / "nonexistent")

        config_dir = tmp_path / "config-plugins"
        config_dir.mkdir()

        config = WorkspaceConfig(
            version="1.0",
            repos={},
            suggestion_rules=[],
            pr_template="",
            plugin_paths=[str(config_dir)],
        )

        # Call with config
        dirs_with_config = discover_plugin_directories(config, use_cache=True)
        assert config_dir.resolve() in dirs_with_config

        # Call without config - should not include config dir (different call, not cached)
        clear_plugin_directories_cache()
        dirs_without_config = discover_plugin_directories(use_cache=True)
        assert config_dir.resolve() not in dirs_without_config
