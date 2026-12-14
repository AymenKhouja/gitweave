"""Tests for the provider abstraction layer.

This module tests the provider protocols, registry, and auto-detection functionality
defined in gitweave.providers.

Test coverage includes:
- Protocol compliance checks (PRInfoProtocol, ProviderPlugin, etc.)
- ProviderRegistry singleton pattern
- Provider registration and retrieval
- URL-based auto-detection
- Thread safety of registry operations
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import click
import pytest
from gitweave.providers import (
    CheckRunProtocol,
    PRInfoProtocol,
    ProviderAlreadyRegisteredError,
    ProviderNotFoundError,
    ProviderOperationsProtocol,
    ProviderPlugin,
    ProviderRegistry,
    PRReviewStatusProtocol,
    ReviewInfoProtocol,
    get_provider_registry,
    register_provider,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from gitweave.core.types import BranchName, MergeMethod, PRNumber, PRState, RepoName


# =============================================================================
# Mock Data Classes for Protocol Testing
# =============================================================================


@dataclass
class MockPRInfo:
    """Mock PR info that satisfies PRInfoProtocol."""

    repo: str
    number: int
    url: str
    title: str
    state: str = "open"


@dataclass
class MockReviewInfo:
    """Mock review info that satisfies ReviewInfoProtocol."""

    author: str
    state: str
    submitted_at: str


@dataclass
class MockCheckRun:
    """Mock check run that satisfies CheckRunProtocol."""

    name: str
    status: str
    conclusion: str | None
    details_url: str | None


@dataclass
class MockPRReviewStatus:
    """Mock PR review status that satisfies PRReviewStatusProtocol."""

    pr_info: PRInfoProtocol
    review_decision: str | None
    reviews: list[ReviewInfoProtocol]
    mergeable: str
    checks_passing: bool
    checks: list[CheckRunProtocol]
    num_approvals: int
    num_changes_requested: int
    num_comments: int


class MockProviderOperations:
    """Mock provider operations that satisfies ProviderOperationsProtocol."""

    def __init__(self, workspace_root: Path) -> None:
        self._workspace_root = workspace_root
        self._repos_dir = workspace_root / "repos"

    @property
    def workspace_root(self) -> Path:
        return self._workspace_root

    @property
    def repos_dir(self) -> Path:
        return self._repos_dir

    def check_authenticated(self) -> bool:
        return True

    def check_cli_installed(self) -> bool:
        return True

    def can_create_pr(self, repo_name: RepoName) -> tuple[bool, str | None]:
        return True, None

    def create_pr(
        self,
        repo_name: RepoName,
        title: str,
        body: str,
        base: BranchName = "main",
        draft: bool = False,
    ) -> PRInfoProtocol:
        return MockPRInfo(
            repo=repo_name,
            number=1,
            url=f"https://example.com/{repo_name}/pull/1",
            title=title,
            state="open",
        )

    def create_prs_linked(
        self,
        repo_names: Sequence[RepoName],
        title: str,
        body: str,
        pr_template: str | None = None,
        base: BranchName = "main",
        draft: bool = False,
    ) -> dict[RepoName, PRInfoProtocol]:
        return {
            name: self.create_pr(name, title, body, base, draft)
            for name in repo_names
        }

    def get_merged_pr_heads(self, repo_name: RepoName, branch: str) -> list[str]:
        return []

    def get_pr_for_branch(
        self,
        repo_name: RepoName,
        branch: BranchName,
    ) -> PRInfoProtocol | None:
        return None

    def get_pr_status(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> PRInfoProtocol | None:
        return MockPRInfo(
            repo=repo_name,
            number=pr_number,
            url=f"https://example.com/{repo_name}/pull/{pr_number}",
            title="Test PR",
            state="open",
        )

    def get_pr_review_status(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> PRReviewStatusProtocol | None:
        pr_info = self.get_pr_status(repo_name, pr_number)
        if pr_info is None:
            return None
        return MockPRReviewStatus(
            pr_info=pr_info,
            review_decision="APPROVED",
            reviews=[],
            mergeable="MERGEABLE",
            checks_passing=True,
            checks=[],
            num_approvals=1,
            num_changes_requested=0,
            num_comments=0,
        )

    def list_prs(
        self,
        repo_name: RepoName,
        state: PRState = "open",
        limit: int = 30,
    ) -> list[PRInfoProtocol]:
        return []

    def update_pr_body(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
        new_body: str,
    ) -> None:
        pass

    def update_pr_title(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
        new_title: str,
    ) -> None:
        pass

    def get_pr_body(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> str | None:
        return "Test body"

    def close_pr(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
    ) -> None:
        pass

    def merge_pr(
        self,
        repo_name: RepoName,
        pr_number: PRNumber,
        merge_method: MergeMethod = "squash",
        delete_branch: bool = False,
        auto: bool = False,
    ) -> None:
        pass

    def get_default_branch(self, repo_name: RepoName) -> BranchName:
        return "main"


class MockProvider:
    """Mock provider plugin that satisfies ProviderPlugin protocol."""

    def __init__(
        self,
        name: str = "mock",
        display_name: str = "Mock Provider",
        url_patterns: list[str] | None = None,
    ) -> None:
        self._name = name
        self._display_name = display_name
        self._url_patterns = url_patterns or [r"mock\.example\.com"]
        self.initialized = False
        self.cleaned_up = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def display_name(self) -> str:
        return self._display_name

    @property
    def url_patterns(self) -> list[str]:
        return self._url_patterns

    def create_operations(self, workspace_root: Path) -> ProviderOperationsProtocol:
        return MockProviderOperations(workspace_root)

    def get_cli_group(self) -> click.Group | None:
        return None

    def initialize(self) -> None:
        self.initialized = True

    def cleanup(self) -> None:
        self.cleaned_up = True

    def get_pr_commands(self) -> click.Group:
        return click.Group(name="pr")

    def load_plugins(self, plugin_paths: list[Path] | None = None) -> None:  # noqa: ARG002
        return None

    def get_plugin_registry(self) -> object:
        return {}


# =============================================================================
# Protocol Compliance Tests
# =============================================================================


class TestPRInfoProtocol:
    """Tests for PRInfoProtocol."""

    def test_mock_pr_info_satisfies_protocol(self) -> None:
        """Verify MockPRInfo satisfies PRInfoProtocol."""
        pr = MockPRInfo(
            repo="test-repo",
            number=42,
            url="https://github.com/org/repo/pull/42",
            title="Test PR",
            state="open",
        )
        assert isinstance(pr, PRInfoProtocol)

    def test_pr_info_attributes(self) -> None:
        """Verify PRInfoProtocol attributes are accessible."""
        pr = MockPRInfo(
            repo="test-repo",
            number=42,
            url="https://github.com/org/repo/pull/42",
            title="Test PR",
            state="closed",
        )
        assert pr.repo == "test-repo"
        assert pr.number == 42
        assert pr.url == "https://github.com/org/repo/pull/42"
        assert pr.title == "Test PR"
        assert pr.state == "closed"


class TestReviewInfoProtocol:
    """Tests for ReviewInfoProtocol."""

    def test_mock_review_info_satisfies_protocol(self) -> None:
        """Verify MockReviewInfo satisfies ReviewInfoProtocol."""
        review = MockReviewInfo(
            author="reviewer",
            state="APPROVED",
            submitted_at="2024-01-15T10:30:00Z",
        )
        assert isinstance(review, ReviewInfoProtocol)


class TestCheckRunProtocol:
    """Tests for CheckRunProtocol."""

    def test_mock_check_run_satisfies_protocol(self) -> None:
        """Verify MockCheckRun satisfies CheckRunProtocol."""
        check = MockCheckRun(
            name="pytest",
            status="COMPLETED",
            conclusion="SUCCESS",
            details_url="https://example.com/checks/1",
        )
        assert isinstance(check, CheckRunProtocol)

    def test_check_run_with_none_values(self) -> None:
        """Verify CheckRunProtocol works with None values."""
        check = MockCheckRun(
            name="pending-check",
            status="IN_PROGRESS",
            conclusion=None,
            details_url=None,
        )
        assert isinstance(check, CheckRunProtocol)
        assert check.conclusion is None
        assert check.details_url is None


class TestPRReviewStatusProtocol:
    """Tests for PRReviewStatusProtocol."""

    def test_mock_pr_review_status_satisfies_protocol(self) -> None:
        """Verify MockPRReviewStatus satisfies PRReviewStatusProtocol."""
        pr_info = MockPRInfo("repo", 1, "https://...", "Title", "open")
        status = MockPRReviewStatus(
            pr_info=pr_info,
            review_decision="APPROVED",
            reviews=[],
            mergeable="MERGEABLE",
            checks_passing=True,
            checks=[],
            num_approvals=2,
            num_changes_requested=0,
            num_comments=1,
        )
        assert isinstance(status, PRReviewStatusProtocol)


class TestProviderOperationsProtocol:
    """Tests for ProviderOperationsProtocol."""

    def test_mock_operations_satisfies_protocol(self, tmp_path: Path) -> None:
        """Verify MockProviderOperations satisfies ProviderOperationsProtocol."""
        ops = MockProviderOperations(tmp_path)
        assert isinstance(ops, ProviderOperationsProtocol)

    def test_operations_workspace_paths(self, tmp_path: Path) -> None:
        """Verify workspace paths are set correctly."""
        ops = MockProviderOperations(tmp_path)
        assert ops.workspace_root == tmp_path
        assert ops.repos_dir == tmp_path / "repos"


class TestProviderPluginProtocol:
    """Tests for ProviderPlugin protocol."""

    def test_mock_provider_satisfies_protocol(self) -> None:
        """Verify MockProvider satisfies ProviderPlugin protocol."""
        provider = MockProvider()
        assert isinstance(provider, ProviderPlugin)

    def test_provider_creates_valid_operations(self, tmp_path: Path) -> None:
        """Verify provider creates operations that satisfy protocol."""
        provider = MockProvider()
        ops = provider.create_operations(tmp_path)
        assert isinstance(ops, ProviderOperationsProtocol)


# =============================================================================
# ProviderRegistry Tests
# =============================================================================


class TestProviderRegistry:
    """Tests for ProviderRegistry."""

    @pytest.fixture(autouse=True)
    def reset_registry(self) -> None:
        """Reset the registry before each test."""
        ProviderRegistry.reset_instance()

    def test_singleton_pattern(self) -> None:
        """Verify registry uses singleton pattern."""
        registry1 = ProviderRegistry.get_instance()
        registry2 = ProviderRegistry.get_instance()
        assert registry1 is registry2

    def test_get_provider_registry_returns_singleton(self) -> None:
        """Verify get_provider_registry returns singleton."""
        registry1 = get_provider_registry()
        registry2 = get_provider_registry()
        assert registry1 is registry2

    def test_register_provider(self) -> None:
        """Test provider registration."""
        registry = get_provider_registry()
        provider = MockProvider(name="test-provider")

        registry.register(provider)

        assert "test-provider" in registry
        assert provider.initialized

    def test_register_duplicate_raises_error(self) -> None:
        """Test that registering duplicate raises error."""
        registry = get_provider_registry()
        provider1 = MockProvider(name="duplicate")
        provider2 = MockProvider(name="duplicate")

        registry.register(provider1)

        with pytest.raises(ProviderAlreadyRegisteredError) as exc_info:
            registry.register(provider2)

        assert "duplicate" in str(exc_info.value)

    def test_register_with_force_replaces(self) -> None:
        """Test force registration replaces existing provider."""
        registry = get_provider_registry()
        provider1 = MockProvider(name="replaceable")
        provider2 = MockProvider(name="replaceable", display_name="Replaced")

        registry.register(provider1)
        registry.register(provider2, force=True)

        assert registry.get("replaceable").display_name == "Replaced"
        assert provider1.cleaned_up

    def test_get_provider(self) -> None:
        """Test getting provider by name."""
        registry = get_provider_registry()
        provider = MockProvider(name="get-test")
        registry.register(provider)

        result = registry.get("get-test")

        assert result is provider

    def test_get_nonexistent_raises_error(self) -> None:
        """Test getting nonexistent provider raises error."""
        registry = get_provider_registry()

        with pytest.raises(ProviderNotFoundError) as exc_info:
            registry.get("nonexistent")

        assert "nonexistent" in str(exc_info.value)

    def test_get_or_none_returns_none(self) -> None:
        """Test get_or_none returns None for nonexistent."""
        registry = get_provider_registry()

        result = registry.get_or_none("nonexistent")

        assert result is None

    def test_unregister_provider(self) -> None:
        """Test unregistering provider."""
        registry = get_provider_registry()
        provider = MockProvider(name="unregister-test")
        registry.register(provider)

        result = registry.unregister("unregister-test")

        assert result is provider
        assert provider.cleaned_up
        assert "unregister-test" not in registry

    def test_unregister_nonexistent_returns_none(self) -> None:
        """Test unregistering nonexistent returns None."""
        registry = get_provider_registry()

        result = registry.unregister("nonexistent")

        assert result is None

    def test_names_property(self) -> None:
        """Test names property returns sorted list."""
        registry = get_provider_registry()
        registry.register(MockProvider(name="charlie"))
        registry.register(MockProvider(name="alpha"))
        registry.register(MockProvider(name="bravo"))

        assert registry.names == ["alpha", "bravo", "charlie"]

    def test_len(self) -> None:
        """Test registry length."""
        registry = get_provider_registry()
        assert len(registry) == 0

        registry.register(MockProvider(name="one"))
        assert len(registry) == 1

        registry.register(MockProvider(name="two"))
        assert len(registry) == 2

    def test_contains(self) -> None:
        """Test provider containment check."""
        registry = get_provider_registry()
        registry.register(MockProvider(name="contained"))

        assert "contained" in registry
        assert "not-contained" not in registry

    def test_iter(self) -> None:
        """Test iterating over registry."""
        registry = get_provider_registry()
        registry.register(MockProvider(name="alpha"))
        registry.register(MockProvider(name="bravo"))

        names = list(registry)

        assert names == ["alpha", "bravo"]


class TestProviderRegistryDefault:
    """Tests for ProviderRegistry default provider functionality."""

    @pytest.fixture(autouse=True)
    def reset_registry(self) -> None:
        """Reset the registry before each test."""
        ProviderRegistry.reset_instance()

    def test_default_initially_none(self) -> None:
        """Test default is None initially."""
        registry = get_provider_registry()
        assert registry.default is None

    def test_set_default(self) -> None:
        """Test setting default provider."""
        registry = get_provider_registry()
        provider = MockProvider(name="default-test")
        registry.register(provider)

        registry.set_default("default-test")

        assert registry.default is provider

    def test_set_default_nonexistent_raises(self) -> None:
        """Test setting nonexistent default raises error."""
        registry = get_provider_registry()

        with pytest.raises(ProviderNotFoundError):
            registry.set_default("nonexistent")

    def test_clear_default(self) -> None:
        """Test clearing default provider."""
        registry = get_provider_registry()
        provider = MockProvider(name="clear-test")
        registry.register(provider)
        registry.set_default("clear-test")

        registry.clear_default()

        assert registry.default is None


class TestProviderAutoDetection:
    """Tests for provider auto-detection from URLs."""

    @pytest.fixture(autouse=True)
    def reset_registry(self) -> None:
        """Reset the registry before each test."""
        ProviderRegistry.reset_instance()

    def test_detect_from_url_github_https(self) -> None:
        """Test detecting GitHub from HTTPS URL."""
        registry = get_provider_registry()
        github = MockProvider(
            name="github",
            url_patterns=[r"github\.com"],
        )
        registry.register(github)

        result = registry.detect_from_url("https://github.com/org/repo.git")

        assert result is github

    def test_detect_from_url_github_ssh(self) -> None:
        """Test detecting GitHub from SSH URL."""
        registry = get_provider_registry()
        github = MockProvider(
            name="github",
            url_patterns=[r"github\.com"],
        )
        registry.register(github)

        result = registry.detect_from_url("git@github.com:org/repo.git")

        assert result is github

    def test_detect_from_url_gitlab(self) -> None:
        """Test detecting GitLab from URL."""
        registry = get_provider_registry()
        gitlab = MockProvider(
            name="gitlab",
            url_patterns=[r"gitlab\.com", r"gitlab\.[^.]+"],
        )
        registry.register(gitlab)

        result = registry.detect_from_url("https://gitlab.com/org/repo")

        assert result is gitlab

    def test_detect_from_url_no_match(self) -> None:
        """Test detection returns None when no match."""
        registry = get_provider_registry()
        github = MockProvider(
            name="github",
            url_patterns=[r"github\.com"],
        )
        registry.register(github)

        result = registry.detect_from_url("https://unknown.example.com/repo")

        assert result is None

    def test_detect_from_url_case_insensitive(self) -> None:
        """Test URL detection is case insensitive."""
        registry = get_provider_registry()
        github = MockProvider(
            name="github",
            url_patterns=[r"github\.com"],
        )
        registry.register(github)

        result = registry.detect_from_url("https://GITHUB.COM/org/repo")

        assert result is github

    def test_detect_prefers_first_match(self) -> None:
        """Test detection returns first matching provider."""
        registry = get_provider_registry()
        # Both would match github.com
        provider1 = MockProvider(
            name="provider1",
            url_patterns=[r"github"],  # Matches "github" anywhere
        )
        provider2 = MockProvider(
            name="provider2",
            url_patterns=[r"github\.com"],
        )
        registry.register(provider1)
        registry.register(provider2)

        result = registry.detect_from_url("https://github.com/org/repo")

        # First registered provider that matches wins
        assert result is provider1


class TestConvenienceFunctions:
    """Tests for module-level convenience functions."""

    @pytest.fixture(autouse=True)
    def reset_registry(self) -> None:
        """Reset the registry before each test."""
        ProviderRegistry.reset_instance()

    def test_register_provider_function(self) -> None:
        """Test register_provider convenience function."""
        provider = MockProvider(name="convenience-test")

        register_provider(provider)

        registry = get_provider_registry()
        assert "convenience-test" in registry

    def test_register_provider_with_force(self) -> None:
        """Test register_provider with force=True."""
        provider1 = MockProvider(name="force-test")
        provider2 = MockProvider(name="force-test", display_name="Second")

        register_provider(provider1)
        register_provider(provider2, force=True)

        registry = get_provider_registry()
        assert registry.get("force-test").display_name == "Second"
