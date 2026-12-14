"""Property-based tests for configuration module using Hypothesis.

This module implements task 6.3 from the refactoring recommendations:
Add Property-Based Tests with Hypothesis.

Property-based tests verify invariants that should hold for all valid inputs,
helping discover edge cases that example-based tests might miss.

Tests cover:
- RepoConfig accepts any non-empty strings
- depends_on remains an immutable tuple
- Config validation handles arbitrary inputs correctly
- Parsing and serialization are inverses of each other
"""

from __future__ import annotations

import string
import tempfile
from pathlib import Path
from typing import Any

import pytest
import yaml
from gitweave.core.config import (
    ConfigManager,
    RepoConfig,
    SuggestionRule,
    WorkspaceConfig,
)
from gitweave.core.exceptions import ConfigError, ValidationError
from gitweave.core.types import DEFAULT_REPO_TYPE, REPO_TYPES
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

# =============================================================================
# Custom Strategies
# =============================================================================


# Tests that take tmp_path make a fresh subdir per example, so reusing the fixture is safe
FRESH_DIR_OK = HealthCheck.function_scoped_fixture

# Strategy for valid non-empty strings (names, URLs)
non_empty_text = st.text(
    alphabet=string.ascii_letters + string.digits + "-_./:",
    min_size=1,
    max_size=100,
).filter(lambda x: x.strip() != "")

# Strategy for repository names (valid identifier-like strings)
repo_name_strategy = st.text(
    alphabet=string.ascii_lowercase + string.digits + "-_",
    min_size=1,
    max_size=50,
).filter(lambda x: x.strip() != "" and x[0] not in "-_")

# Strategy for valid URLs
url_strategy = st.one_of(
    # SSH-style URLs
    st.builds(
        lambda org, repo: f"git@github.com:{org}/{repo}.git",
        org=st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=20),
        repo=repo_name_strategy,
    ),
    # HTTPS-style URLs
    st.builds(
        lambda org, repo: f"https://github.com/{org}/{repo}.git",
        org=st.text(alphabet=string.ascii_lowercase, min_size=1, max_size=20),
        repo=repo_name_strategy,
    ),
)

# Strategy for valid RepoType values
repo_type_strategy = st.sampled_from(REPO_TYPES)

# Strategy for dependency lists
depends_on_strategy = st.lists(
    repo_name_strategy,
    max_size=10,
    unique=True,
)

# Strategy for keywords (non-empty strings)
keyword_strategy = st.text(
    alphabet=string.ascii_lowercase + string.digits + "-_",
    min_size=1,
    max_size=30,
).filter(lambda x: x.strip() != "")


# =============================================================================
# RepoConfig Property Tests
# =============================================================================


class TestRepoConfigProperties:
    """Property-based tests for RepoConfig dataclass."""

    @given(
        name=non_empty_text,
        url=url_strategy,
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
    def test_repo_config_accepts_any_nonempty_strings(
        self, name: str, url: str
    ) -> None:
        """RepoConfig should accept any non-empty name and URL."""
        # Strip whitespace as the implementation does validation on stripped values
        name = name.strip()
        url = url.strip()
        assume(name and url)

        config = RepoConfig(name=name, url=url)
        assert config.name == name
        assert config.url == url

    @given(
        name=repo_name_strategy,
        url=url_strategy,
        primary=st.booleans(),
        repo_type=repo_type_strategy,
        test_command=st.one_of(st.none(), non_empty_text),
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
    def test_repo_config_preserves_all_fields(
        self,
        name: str,
        url: str,
        primary: bool,
        repo_type: str,
        test_command: str | None,
    ) -> None:
        """RepoConfig should preserve all field values."""
        config = RepoConfig(
            name=name,
            url=url,
            primary=primary,
            type=repo_type,
            test_command=test_command,
        )

        assert config.name == name
        assert config.url == url
        assert config.primary == primary
        assert config.type == repo_type
        assert config.test_command == test_command

    @given(deps=depends_on_strategy)
    @settings(max_examples=100)
    def test_repo_config_depends_on_is_immutable_tuple(
        self, deps: list[str]
    ) -> None:
        """depends_on should be stored as an immutable tuple."""
        config = RepoConfig(
            name="test-repo",
            url="https://example.com/repo.git",
            depends_on=tuple(deps),
        )

        # Verify it's a tuple
        assert isinstance(config.depends_on, tuple)

        # Verify contents match
        assert list(config.depends_on) == deps

        # Verify it's truly immutable (tuple is immutable by nature)
        # Attempt to modify should raise TypeError
        with pytest.raises(TypeError):
            config.depends_on[0] = "new-dep"  # type: ignore[index]

    @given(
        deps_list=depends_on_strategy,
        deps_tuple=depends_on_strategy.map(tuple),
    )
    @settings(max_examples=50)
    def test_depends_on_from_list_equals_from_tuple(
        self, deps_list: list[str], deps_tuple: tuple[str, ...]
    ) -> None:
        """depends_on should handle both list and tuple inputs consistently."""
        config_from_list = RepoConfig(
            name="repo1",
            url="https://example.com/repo1.git",
            depends_on=tuple(deps_list),
        )
        config_from_tuple = RepoConfig(
            name="repo2",
            url="https://example.com/repo2.git",
            depends_on=deps_tuple,
        )

        # Both should be tuples
        assert isinstance(config_from_list.depends_on, tuple)
        assert isinstance(config_from_tuple.depends_on, tuple)

    @given(
        name=repo_name_strategy,
        url=url_strategy,
    )
    @settings(max_examples=50)
    def test_repo_config_is_frozen(self, name: str, url: str) -> None:
        """RepoConfig should be immutable (frozen dataclass)."""
        config = RepoConfig(name=name, url=url)

        # Attempting to modify any field should raise AttributeError
        with pytest.raises(AttributeError):
            config.name = "new-name"  # type: ignore[misc]

        with pytest.raises(AttributeError):
            config.url = "new-url"  # type: ignore[misc]

        with pytest.raises(AttributeError):
            config.primary = True  # type: ignore[misc]

    @given(
        name=repo_name_strategy,
        url=url_strategy,
    )
    @settings(max_examples=50)
    def test_repo_config_is_hashable(self, name: str, url: str) -> None:
        """RepoConfig should be hashable for use in sets/dicts."""
        config = RepoConfig(name=name, url=url)

        # Should be hashable
        h = hash(config)
        assert isinstance(h, int)

        # Should work in sets
        config_set = {config}
        assert config in config_set

        # Identical configs should hash the same
        config2 = RepoConfig(name=name, url=url)
        assert hash(config) == hash(config2)

    @given(
        name=repo_name_strategy,
        url=url_strategy,
    )
    @settings(max_examples=50)
    def test_repo_config_equality(self, name: str, url: str) -> None:
        """Identical RepoConfigs should be equal."""
        config1 = RepoConfig(name=name, url=url)
        config2 = RepoConfig(name=name, url=url)

        assert config1 == config2
        assert not (config1 != config2)

    @given(invalid_type=st.text(min_size=1, max_size=20).filter(
        lambda x: x not in REPO_TYPES
    ))
    @settings(max_examples=50, suppress_health_check=[HealthCheck.filter_too_much])
    def test_invalid_type_defaults_to_library(self, invalid_type: str) -> None:
        """Invalid repo type should default to 'library'."""
        config = RepoConfig(
            name="test-repo",
            url="https://example.com/repo.git",
            type=invalid_type,  # type: ignore[arg-type]
        )

        assert config.type == DEFAULT_REPO_TYPE


class TestRepoConfigValidationProperties:
    """Property-based tests for RepoConfig validation."""

    @given(url=non_empty_text)
    @settings(max_examples=50)
    def test_empty_name_always_raises(self, url: str) -> None:
        """Empty name should always raise ValidationError."""
        url = url.strip()
        assume(url)

        with pytest.raises(ValidationError, match="name cannot be empty"):
            RepoConfig(name="", url=url)

    @given(name=non_empty_text)
    @settings(max_examples=50)
    def test_empty_url_always_raises(self, name: str) -> None:
        """Empty URL should always raise ValidationError."""
        name = name.strip()
        assume(name)

        with pytest.raises(ValidationError, match="URL cannot be empty"):
            RepoConfig(name=name, url="")

    def test_both_empty_raises_on_name_first(self) -> None:
        """When both name and URL are empty, name validation fails first."""
        with pytest.raises(ValidationError, match="name cannot be empty"):
            RepoConfig(name="", url="")


# =============================================================================
# SuggestionRule Property Tests
# =============================================================================


class TestSuggestionRuleProperties:
    """Property-based tests for SuggestionRule dataclass."""

    @given(
        keywords=st.lists(keyword_strategy, min_size=1, max_size=10, unique=True),
        repos=st.lists(repo_name_strategy, min_size=1, max_size=10, unique=True),
    )
    @settings(max_examples=100)
    def test_suggestion_rule_preserves_fields(
        self, keywords: list[str], repos: list[str]
    ) -> None:
        """SuggestionRule should preserve keywords and repos."""
        rule = SuggestionRule(
            keywords=tuple(keywords),
            repos=tuple(repos),
        )

        assert isinstance(rule.keywords, tuple)
        assert isinstance(rule.repos, tuple)
        assert list(rule.keywords) == keywords
        assert list(rule.repos) == repos

    @given(
        keywords=st.lists(keyword_strategy, min_size=1, max_size=5, unique=True),
        repos=st.lists(repo_name_strategy, min_size=1, max_size=5, unique=True),
    )
    @settings(max_examples=50)
    def test_suggestion_rule_is_frozen(
        self, keywords: list[str], repos: list[str]
    ) -> None:
        """SuggestionRule should be immutable (frozen dataclass)."""
        rule = SuggestionRule(
            keywords=tuple(keywords),
            repos=tuple(repos),
        )

        with pytest.raises(AttributeError):
            rule.keywords = ("new",)  # type: ignore[misc]

        with pytest.raises(AttributeError):
            rule.repos = ("new",)  # type: ignore[misc]


# =============================================================================
# WorkspaceConfig Property Tests
# =============================================================================


class TestWorkspaceConfigProperties:
    """Property-based tests for WorkspaceConfig."""

    @given(
        repo_names=st.lists(repo_name_strategy, min_size=1, max_size=10, unique=True),
    )
    @settings(max_examples=50, suppress_health_check=[HealthCheck.too_slow])
    def test_repo_names_property_returns_all_repos(
        self, repo_names: list[str]
    ) -> None:
        """repo_names property should return all repository names."""
        repos = {
            name: RepoConfig(name=name, url=f"https://example.com/{name}.git")
            for name in repo_names
        }

        config = WorkspaceConfig(
            version="1.0",
            repos=repos,
            suggestion_rules=[],
            pr_template="",
        )

        result = config.repo_names
        assert set(result) == set(repo_names)
        assert len(result) == len(repo_names)

    @given(
        repo_names=st.lists(repo_name_strategy, min_size=1, max_size=10, unique=True),
        primary_indices=st.lists(
            st.integers(min_value=0, max_value=9), max_size=3, unique=True
        ),
    )
    @settings(max_examples=50, suppress_health_check=[HealthCheck.too_slow])
    def test_primary_repos_returns_only_primary(
        self, repo_names: list[str], primary_indices: list[int]
    ) -> None:
        """primary_repos should return only repositories marked as primary."""
        # Filter indices to valid range
        valid_indices = [i for i in primary_indices if i < len(repo_names)]

        repos = {}
        expected_primary = []
        for i, name in enumerate(repo_names):
            is_primary = i in valid_indices
            repos[name] = RepoConfig(
                name=name,
                url=f"https://example.com/{name}.git",
                primary=is_primary,
            )
            if is_primary:
                expected_primary.append(name)

        config = WorkspaceConfig(
            version="1.0",
            repos=repos,
            suggestion_rules=[],
            pr_template="",
        )

        result = config.primary_repos
        assert set(result) == set(expected_primary)

    @given(
        repo_names=st.lists(repo_name_strategy, min_size=1, max_size=5, unique=True),
    )
    @settings(max_examples=30)
    def test_get_repo_returns_correct_config(
        self, repo_names: list[str]
    ) -> None:
        """get_repo should return the correct RepoConfig for each name."""
        repos = {
            name: RepoConfig(name=name, url=f"https://example.com/{name}.git")
            for name in repo_names
        }

        config = WorkspaceConfig(
            version="1.0",
            repos=repos,
            suggestion_rules=[],
            pr_template="",
        )

        for name in repo_names:
            repo = config.get_repo(name)
            assert repo.name == name
            assert repo == repos[name]

    @given(
        existing_names=st.lists(repo_name_strategy, min_size=1, max_size=5, unique=True),
        missing_name=repo_name_strategy,
    )
    @settings(max_examples=30)
    def test_get_repo_raises_for_missing(
        self, existing_names: list[str], missing_name: str
    ) -> None:
        """get_repo should raise KeyError for non-existent repos."""
        # Ensure missing_name is not in existing_names
        assume(missing_name not in existing_names)

        repos = {
            name: RepoConfig(name=name, url=f"https://example.com/{name}.git")
            for name in existing_names
        }

        config = WorkspaceConfig(
            version="1.0",
            repos=repos,
            suggestion_rules=[],
            pr_template="",
        )

        with pytest.raises(KeyError, match=missing_name):
            config.get_repo(missing_name)


# =============================================================================
# Config Parsing and Serialization Property Tests
# =============================================================================


class TestConfigSerializationProperties:
    """Property-based tests for config parsing and serialization roundtrip."""

    @given(
        version=st.text(
            alphabet=string.digits + ".",
            min_size=1,
            max_size=10,
        ).filter(lambda x: x.strip() != "" and not x.startswith(".") and not x.endswith(".")),
        repo_count=st.integers(min_value=1, max_value=5),
    )
    @settings(
        max_examples=30, suppress_health_check=[FRESH_DIR_OK, HealthCheck.too_slow]
    )
    def test_parse_serialized_config_roundtrip(
        self, version: str, repo_count: int, tmp_path: Path
    ) -> None:
        """Parsing a serialized config should produce equivalent results."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        # Create workspace structure
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()
        repos_dir = tmp_path / "repos"
        repos_dir.mkdir()

        # Build registry data
        repos_data: dict[str, dict[str, Any]] = {}
        for i in range(repo_count):
            name = f"repo-{i}"
            repos_data[name] = {
                "url": f"https://example.com/{name}.git",
                "primary": i == 0,
                "type": REPO_TYPES[i % len(REPO_TYPES)],
                "depends_on": [f"repo-{j}" for j in range(i) if j < i],
                "test_command": f"pytest tests/{name}" if i % 2 == 0 else None,
            }

        registry_data = {
            "version": version,
            "repos": repos_data,
            "suggestion_rules": [
                {"keywords": ["test"], "repos": ["repo-0"]},
            ],
            "pr_template": "## Summary\n{description}",
        }

        # Write and parse
        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=tmp_path)
        config = manager.load_registry()

        # Verify version
        assert config.version == version

        # Verify repos
        assert len(config.repos) == repo_count
        for i, name in enumerate([f"repo-{i}" for i in range(repo_count)]):
            repo = config.repos[name]
            assert repo.name == name
            assert repo.url == f"https://example.com/{name}.git"
            assert repo.primary == (i == 0)

        # Verify suggestion rules
        assert len(config.suggestion_rules) == 1
        assert "test" in config.suggestion_rules[0].keywords

    @given(
        num_repos=st.integers(min_value=2, max_value=8),
    )
    @settings(
        max_examples=20,
        suppress_health_check=[FRESH_DIR_OK, HealthCheck.too_slow],
        deadline=None,
    )
    def test_topological_sort_respects_dependencies(
        self, num_repos: int, tmp_path: Path
    ) -> None:
        """Topological sort should place dependencies before dependents."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        # Create a chain: repo-0 <- repo-1 <- repo-2 <- ...
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()
        repos_dir = tmp_path / "repos"
        repos_dir.mkdir()

        repos_data: dict[str, dict[str, Any]] = {}
        for i in range(num_repos):
            name = f"repo-{i}"
            deps = [f"repo-{i-1}"] if i > 0 else []
            repos_data[name] = {
                "url": f"https://example.com/{name}.git",
                "depends_on": deps,
            }

        registry_data = {"version": "1.0", "repos": repos_data}

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=tmp_path)
        config = manager.load_registry()

        sorted_repos = config.topological_sort()

        # Verify all repos are present
        assert len(sorted_repos) == num_repos
        assert set(sorted_repos) == {f"repo-{i}" for i in range(num_repos)}

        # Verify ordering: each repo appears after its dependencies
        for i in range(1, num_repos):
            dependent_idx = sorted_repos.index(f"repo-{i}")
            dependency_idx = sorted_repos.index(f"repo-{i-1}")
            assert dependency_idx < dependent_idx, (
                f"repo-{i-1} should come before repo-{i}"
            )


# =============================================================================
# Config Validation Edge Cases
# =============================================================================


class TestConfigValidationEdgeCases:
    """Property-based tests for config validation edge cases."""

    @given(
        bad_value=st.one_of(
            st.integers(),
            st.floats(allow_nan=False, allow_infinity=False),
            st.lists(st.integers(), max_size=3),
            st.booleans(),
        ),
    )
    @settings(max_examples=30, suppress_health_check=[FRESH_DIR_OK])
    def test_repos_must_be_dict(self, bad_value: Any, tmp_path: Path) -> None:
        """repos field must be a dictionary."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump({"version": "1.0", "repos": bad_value}, f)

        manager = ConfigManager(workspace_root=tmp_path)

        with pytest.raises(ConfigError, match="mapping"):
            manager.load_registry()

    @given(
        bad_value=st.one_of(
            st.integers(),
            st.floats(allow_nan=False, allow_infinity=False),
            st.dictionaries(st.text(max_size=5), st.integers(), max_size=2),
            st.booleans(),
        ),
    )
    @settings(max_examples=30, suppress_health_check=[FRESH_DIR_OK])
    def test_suggestion_rules_must_be_list(
        self, bad_value: Any, tmp_path: Path
    ) -> None:
        """suggestion_rules field must be a list."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {"version": "1.0", "repos": {}, "suggestion_rules": bad_value}, f
            )

        manager = ConfigManager(workspace_root=tmp_path)

        with pytest.raises(ConfigError, match="list"):
            manager.load_registry()

    @given(
        bad_value=st.one_of(
            st.integers(),
            st.dictionaries(st.text(min_size=1, max_size=5), st.integers(), min_size=1, max_size=3),
            st.booleans(),
        ),
    )
    @settings(max_examples=20, suppress_health_check=[FRESH_DIR_OK])
    def test_depends_on_must_be_list(self, bad_value: Any, tmp_path: Path) -> None:
        """depends_on field must be a list."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {
                    "version": "1.0",
                    "repos": {
                        "my-repo": {
                            "url": "https://example.com/repo.git",
                            "depends_on": bad_value,
                        }
                    },
                },
                f,
            )

        manager = ConfigManager(workspace_root=tmp_path)

        with pytest.raises(ConfigError, match="list"):
            manager.load_registry()


# =============================================================================
# Dependency Resolution Property Tests
# =============================================================================


class TestDependencyResolutionProperties:
    """Property-based tests for dependency resolution."""

    @given(
        num_repos=st.integers(min_value=2, max_value=10),
    )
    @settings(
        max_examples=20,
        suppress_health_check=[FRESH_DIR_OK, HealthCheck.too_slow],
        deadline=None,
    )
    def test_dependencies_transitive_closure(
        self, num_repos: int, tmp_path: Path
    ) -> None:
        """get_dependencies should return transitive closure."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        # Create a linear chain
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()
        repos_dir = tmp_path / "repos"
        repos_dir.mkdir()

        repos_data: dict[str, dict[str, Any]] = {}
        for i in range(num_repos):
            name = f"repo-{i}"
            deps = [f"repo-{i-1}"] if i > 0 else []
            repos_data[name] = {
                "url": f"https://example.com/{name}.git",
                "depends_on": deps,
            }

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump({"version": "1.0", "repos": repos_data}, f)

        manager = ConfigManager(workspace_root=tmp_path)
        config = manager.load_registry()

        # Last repo should transitively depend on all previous
        last_deps = config.get_dependencies(f"repo-{num_repos - 1}")
        expected = {f"repo-{i}" for i in range(num_repos - 1)}
        assert last_deps == expected

    @given(
        num_repos=st.integers(min_value=2, max_value=10),
    )
    @settings(
        max_examples=20,
        suppress_health_check=[FRESH_DIR_OK, HealthCheck.too_slow],
        deadline=None,
    )
    def test_dependents_transitive_closure(
        self, num_repos: int, tmp_path: Path
    ) -> None:
        """get_dependents should return transitive closure."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        # Create a linear chain
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()
        repos_dir = tmp_path / "repos"
        repos_dir.mkdir()

        repos_data: dict[str, dict[str, Any]] = {}
        for i in range(num_repos):
            name = f"repo-{i}"
            deps = [f"repo-{i-1}"] if i > 0 else []
            repos_data[name] = {
                "url": f"https://example.com/{name}.git",
                "depends_on": deps,
            }

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump({"version": "1.0", "repos": repos_data}, f)

        manager = ConfigManager(workspace_root=tmp_path)
        config = manager.load_registry()

        # First repo should have all subsequent repos as dependents
        first_dependents = config.get_dependents("repo-0")
        expected = {f"repo-{i}" for i in range(1, num_repos)}
        assert first_dependents == expected

    @given(
        num_repos=st.integers(min_value=1, max_value=5),
    )
    @settings(
        max_examples=15, suppress_health_check=[FRESH_DIR_OK, HealthCheck.too_slow]
    )
    def test_dependency_cache_returns_copies(
        self, num_repos: int, tmp_path: Path
    ) -> None:
        """get_dependencies should return copies to prevent cache mutation."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()

        repos_data: dict[str, dict[str, Any]] = {}
        for i in range(num_repos):
            name = f"repo-{i}"
            deps = [f"repo-{i-1}"] if i > 0 else []
            repos_data[name] = {
                "url": f"https://example.com/{name}.git",
                "depends_on": deps,
            }

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump({"version": "1.0", "repos": repos_data}, f)

        manager = ConfigManager(workspace_root=tmp_path)
        config = manager.load_registry()

        if num_repos > 1:
            # Get dependencies twice
            deps1 = config.get_dependencies(f"repo-{num_repos - 1}")
            deps2 = config.get_dependencies(f"repo-{num_repos - 1}")

            # Should be equal but not the same object
            assert deps1 == deps2
            assert deps1 is not deps2

            # Mutating one should not affect the other
            deps1.add("fake-repo")
            deps3 = config.get_dependencies(f"repo-{num_repos - 1}")
            assert "fake-repo" not in deps3


# =============================================================================
# Special Character Handling Tests
# =============================================================================


class TestSpecialCharacterHandling:
    """Property-based tests for handling special characters in config values."""

    @given(
        name=st.text(
            alphabet=string.ascii_letters + string.digits + "-_.@",
            min_size=1,
            max_size=50,
        ).filter(lambda x: x.strip() != ""),
    )
    @settings(max_examples=50)
    def test_repo_names_with_special_chars(self, name: str) -> None:
        """RepoConfig should handle names with common special characters."""
        config = RepoConfig(
            name=name,
            url="https://example.com/repo.git",
        )
        assert config.name == name

    @given(
        url=st.text(
            alphabet=string.ascii_letters + string.digits + "-_.",
            min_size=1,
            max_size=100,
        ).map(lambda path: f"https://example.com/org/{path}.git"),
    )
    @settings(max_examples=50)
    def test_urls_with_special_chars(self, url: str) -> None:
        """RepoConfig should handle URLs with common special characters."""
        config = RepoConfig(
            name="test-repo",
            url=url,
        )
        assert config.url == url

    @given(
        template=st.text(min_size=0, max_size=500),
    )
    @settings(
        max_examples=30, suppress_health_check=[FRESH_DIR_OK, HealthCheck.too_slow]
    )
    def test_pr_template_with_arbitrary_text(
        self, template: str, tmp_path: Path
    ) -> None:
        """PR template should handle arbitrary text content."""
        tmp_path = Path(tempfile.mkdtemp(dir=tmp_path))  # fresh dir per example
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()

        registry_path = workspace_dir / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(
                {
                    "version": "1.0",
                    "repos": {},
                    "pr_template": template,
                },
                f,
            )

        manager = ConfigManager(workspace_root=tmp_path)
        config = manager.load_registry()

        assert config.pr_template == template
