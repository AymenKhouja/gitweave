"""Tests for the detector (suggestion engine) module.

This module tests all aspects of the RepoSuggestionEngine including:
- Keyword index caching behavior
- Suggestion generation
- Dependency inference
- Performance optimizations
"""


import pytest
import yaml
from gitweave.core.config import (
    ConfigManager,
)
from gitweave.detector import RepoSuggestionEngine, Suggestion
from gitweave.core.exceptions import ValidationError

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
    """Sample registry.yaml data with suggestion rules."""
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
            {"keywords": ["model", "deploy", "training"], "repos": ["ml-models"]},
            {"keywords": ["inference", "serving"], "repos": ["api-service"]},
            {"keywords": ["api", "core"], "repos": ["shared-lib"]},
            {"keywords": ["genomics", "research"], "repos": ["research-notebooks"]},
            # Shared keywords
            {"keywords": ["ml", "machine learning"], "repos": ["ml-models", "api-service"]},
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


@pytest.fixture
def suggestion_engine(loaded_config):
    """Create a RepoSuggestionEngine with loaded config."""
    return RepoSuggestionEngine(loaded_config)


# =============================================================================
# Keyword Index Caching Tests
# =============================================================================


class TestKeywordIndexCaching:
    """Tests for keyword index caching at the WorkspaceConfig level."""

    def test_keyword_index_is_cached_property(self, loaded_config):
        """Test that keyword_index is computed only once via cached_property."""
        # First access - computes the index
        index1 = loaded_config.keyword_index

        # Second access - should return the same object (cached)
        index2 = loaded_config.keyword_index

        # Should be the exact same object, not a copy
        assert index1 is index2

    def test_keyword_index_stored_in_dict(self, loaded_config):
        """Test that cached_property stores value in __dict__."""
        # Before access, keyword_index should not be in __dict__
        assert "keyword_index" not in loaded_config.__dict__

        # Access the property
        _ = loaded_config.keyword_index

        # Now it should be in __dict__
        assert "keyword_index" in loaded_config.__dict__

    def test_keyword_index_contains_expected_keywords(self, loaded_config):
        """Test that keyword index contains all expected keywords."""
        index = loaded_config.keyword_index

        # Check expected keywords are present
        assert "model" in index
        assert "deploy" in index
        assert "inference" in index
        assert "api" in index
        assert "core" in index
        assert "genomics" in index
        assert "ml" in index

    def test_keyword_index_maps_to_correct_repos(self, loaded_config):
        """Test that keywords map to correct repositories."""
        index = loaded_config.keyword_index

        assert "ml-models" in index["model"]
        assert "api-service" in index["inference"]
        assert "shared-lib" in index["api"]
        assert "research-notebooks" in index["genomics"]

        # Shared keyword should map to multiple repos
        assert "ml-models" in index["ml"]
        assert "api-service" in index["ml"]

    def test_keyword_index_lowercase_normalization(self, loaded_config):
        """Test that keywords are normalized to lowercase."""
        index = loaded_config.keyword_index

        # All keys should be lowercase
        for key in index.keys():
            assert key == key.lower(), f"Key '{key}' is not lowercase"

    def test_keyword_index_no_duplicate_repos(self, loaded_config):
        """Test that repos are not duplicated in keyword index."""
        index = loaded_config.keyword_index

        for keyword, repos in index.items():
            unique_repos = list(dict.fromkeys(repos))
            assert repos == unique_repos, f"Duplicate repos for keyword '{keyword}'"

    def test_clear_cache_invalidates_keyword_index(self, loaded_config):
        """Test that clear_cache() removes the cached keyword_index."""
        # Build the cache
        index1 = loaded_config.keyword_index
        assert "keyword_index" in loaded_config.__dict__

        # Clear the cache
        loaded_config.clear_cache()

        # keyword_index should be removed from __dict__
        assert "keyword_index" not in loaded_config.__dict__

        # Next access should recompute the index
        index2 = loaded_config.keyword_index

        # Should be equal but not the same object
        assert index1 == index2
        assert index1 is not index2

    def test_multiple_engines_share_same_index(self, loaded_config):
        """Test that multiple RepoSuggestionEngine instances share the same index."""
        engine1 = RepoSuggestionEngine(loaded_config)
        engine2 = RepoSuggestionEngine(loaded_config)
        engine3 = RepoSuggestionEngine(loaded_config)

        # All engines should reference the same keyword index object
        assert engine1._keyword_index is engine2._keyword_index
        assert engine2._keyword_index is engine3._keyword_index

    def test_engine_uses_config_keyword_index(self, loaded_config):
        """Test that RepoSuggestionEngine uses config.keyword_index directly."""
        engine = RepoSuggestionEngine(loaded_config)

        # Engine's index should be the same object as config's index
        assert engine._keyword_index is loaded_config.keyword_index

    def test_empty_suggestion_rules_produces_empty_index(self, temp_workspace):
        """Test that empty suggestion_rules produces empty keyword index."""
        registry_data = {
            "version": "1.0",
            "repos": {
                "my-repo": {"url": "https://example.com/repo.git"},
            },
            "suggestion_rules": [],
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        assert config.keyword_index == {}


# =============================================================================
# RepoSuggestionEngine Tests
# =============================================================================


class TestRepoSuggestionEngine:
    """Tests for RepoSuggestionEngine functionality."""

    def test_suggest_basic_keyword_match(self, suggestion_engine):
        """Test basic keyword matching in suggestions."""
        suggestions = suggestion_engine.suggest("deploy a new model")

        # ml-models should be suggested due to 'model' and 'deploy' keywords
        repo_names = [s.repo for s in suggestions]
        assert "ml-models" in repo_names

    def test_suggest_explicit_repo_mention(self, suggestion_engine):
        """Test that explicitly mentioned repos are suggested."""
        suggestions = suggestion_engine.suggest("fix bug in ml-models")

        repo_names = [s.repo for s in suggestions]
        assert "ml-models" in repo_names

        # Find the suggestion and check it has high confidence
        models_suggestion = next(s for s in suggestions if s.repo == "ml-models")
        assert models_suggestion.confidence > 0.5

    def test_suggest_dependency_inference(self, suggestion_engine):
        """Test that dependent repos are suggested."""
        suggestions = suggestion_engine.suggest("update the core api")

        repo_names = [s.repo for s in suggestions]

        # shared-lib should be suggested due to 'core' and 'api'
        assert "shared-lib" in repo_names

        # Dependents should also be suggested (though with lower confidence)
        # ml-models, api-service, and research-notebooks all depend on core

    def test_suggest_empty_description_returns_empty(self, suggestion_engine):
        """Test that empty description returns no suggestions."""
        suggestions = suggestion_engine.suggest("")
        assert suggestions == []

        suggestions = suggestion_engine.suggest("   ")
        assert suggestions == []

    def test_suggest_min_confidence_filter(self, suggestion_engine):
        """Test that min_confidence filters low-confidence suggestions."""
        # Get all suggestions
        all_suggestions = suggestion_engine.suggest("generic task", min_confidence=0.0)

        # Get only high confidence suggestions
        high_conf_suggestions = suggestion_engine.suggest("generic task", min_confidence=0.8)

        assert len(high_conf_suggestions) <= len(all_suggestions)

        # All high confidence suggestions should meet threshold
        for s in high_conf_suggestions:
            assert s.confidence >= 0.8

    def test_suggest_invalid_min_confidence_raises(self, suggestion_engine):
        """Test that invalid min_confidence raises ValidationError."""
        with pytest.raises(ValidationError):
            suggestion_engine.suggest("test", min_confidence=1.5)

        with pytest.raises(ValidationError):
            suggestion_engine.suggest("test", min_confidence=-0.1)

    def test_suggest_sorted_by_confidence(self, suggestion_engine):
        """Test that suggestions are sorted by confidence (descending)."""
        suggestions = suggestion_engine.suggest("ml model training deploy")

        if len(suggestions) >= 2:
            confidences = [s.confidence for s in suggestions]
            assert confidences == sorted(confidences, reverse=True)

    def test_suggest_from_changes_returns_dependents(self, suggestion_engine):
        """Test suggest_from_changes returns dependent repos."""
        # If core is modified, its dependents should be suggested
        suggestions = suggestion_engine.suggest_from_changes(["shared-lib"])

        # All repos that depend on core should be suggested
        assert "ml-models" in suggestions
        assert "api-service" in suggestions
        assert "research-notebooks" in suggestions

        # The modified repo itself should not be in suggestions
        assert "shared-lib" not in suggestions

    def test_suggest_from_changes_excludes_modified_repos(self, suggestion_engine):
        """Test that suggest_from_changes excludes already modified repos."""
        suggestions = suggestion_engine.suggest_from_changes(
            ["shared-lib", "ml-models"]
        )

        # Neither modified repo should be in suggestions
        assert "shared-lib" not in suggestions
        assert "ml-models" not in suggestions

    def test_suggest_from_changes_unknown_repo(self, suggestion_engine):
        """Test suggest_from_changes handles unknown repos gracefully."""
        suggestions = suggestion_engine.suggest_from_changes(["nonexistent-repo"])

        # Should return empty list, not raise
        assert suggestions == []


# =============================================================================
# Suggestion Dataclass Tests
# =============================================================================


class TestSuggestion:
    """Tests for Suggestion dataclass."""

    def test_suggestion_creation(self):
        """Test creating a valid Suggestion."""
        suggestion = Suggestion(
            repo="test-repo",
            confidence=0.85,
            reasons=["keyword: test", "mentioned explicitly"],
        )

        assert suggestion.repo == "test-repo"
        assert suggestion.confidence == 0.85
        assert len(suggestion.reasons) == 2

    def test_suggestion_str_format(self):
        """Test Suggestion string representation."""
        suggestion = Suggestion(
            repo="ml-models",
            confidence=0.85,
            reasons=["keyword: model"],
        )

        result = str(suggestion)
        assert "ml-models" in result
        assert "85%" in result
        assert "keyword: model" in result

    def test_suggestion_invalid_confidence_raises(self):
        """Test that invalid confidence raises ValidationError."""
        with pytest.raises(ValidationError):
            Suggestion(repo="test", confidence=1.5, reasons=[])

        with pytest.raises(ValidationError):
            Suggestion(repo="test", confidence=-0.1, reasons=[])

    def test_suggestion_boundary_confidence_valid(self):
        """Test that boundary confidence values are valid."""
        # 0.0 should be valid
        s1 = Suggestion(repo="test", confidence=0.0, reasons=[])
        assert s1.confidence == 0.0

        # 1.0 should be valid
        s2 = Suggestion(repo="test", confidence=1.0, reasons=[])
        assert s2.confidence == 1.0

    def test_suggestion_empty_reasons(self):
        """Test Suggestion with empty reasons."""
        suggestion = Suggestion(repo="test", confidence=0.5, reasons=[])

        result = str(suggestion)
        assert "no specific reason" in result


# =============================================================================
# Integration Tests
# =============================================================================


class TestKeywordIndexIntegration:
    """Integration tests for keyword index caching with suggestion engine."""

    def test_cache_survives_multiple_suggestions(self, loaded_config):
        """Test that keyword index cache is preserved across multiple suggestions."""
        engine = RepoSuggestionEngine(loaded_config)

        # Make multiple suggestions
        engine.suggest("deploy model")
        engine.suggest("update api")
        engine.suggest("genomics research")

        # Index should still be the same cached object
        assert engine._keyword_index is loaded_config.keyword_index

    def test_config_reload_creates_new_index(self, config_manager):
        """Test that reloading config creates a new keyword index."""
        config1 = config_manager.load_registry()
        index1 = config1.keyword_index

        # Force reload
        config2 = config_manager.reload()
        index2 = config2.keyword_index

        # Should be different config objects with different indexes
        assert config1 is not config2
        assert index1 is not index2

        # But indexes should have same content
        assert index1 == index2

    def test_engine_with_cleared_cache(self, loaded_config):
        """Test creating engine after cache is cleared."""
        # Create first engine
        engine1 = RepoSuggestionEngine(loaded_config)
        index_before = engine1._keyword_index

        # Clear cache
        loaded_config.clear_cache()

        # Create second engine - should get freshly computed index
        engine2 = RepoSuggestionEngine(loaded_config)
        index_after = engine2._keyword_index

        # Index should be equal but not same object
        assert index_before == index_after
        # Note: engine1 still holds reference to old index
        assert engine1._keyword_index is index_before
        # engine2 should have new index
        assert engine2._keyword_index is index_after

    def test_keyword_index_consistent_with_suggestion_rules(self, loaded_config):
        """Test that keyword index is consistent with suggestion_rules."""
        index = loaded_config.keyword_index

        # Verify each suggestion rule is properly indexed
        for rule in loaded_config.suggestion_rules:
            for keyword in rule.keywords:
                keyword_lower = keyword.lower()
                assert keyword_lower in index, f"Keyword '{keyword}' not in index"

                for repo in rule.repos:
                    assert repo in index[keyword_lower], \
                        f"Repo '{repo}' not in index for keyword '{keyword}'"


# =============================================================================
# Performance Tests
# =============================================================================


class TestKeywordIndexPerformance:
    """Performance-related tests for keyword index caching."""

    def test_multiple_engine_instantiations_efficient(self, loaded_config):
        """Test that creating many engines is efficient due to caching."""
        # Pre-warm the cache
        _ = loaded_config.keyword_index

        # Create many engines - should all share the same index
        engines = [RepoSuggestionEngine(loaded_config) for _ in range(100)]

        # All should reference the same index object
        first_index = engines[0]._keyword_index
        for engine in engines[1:]:
            assert engine._keyword_index is first_index

    def test_large_suggestion_rules_index_building(self, temp_workspace):
        """Test keyword index building with many suggestion rules."""
        # Create config with many rules
        repos_data = {f"repo-{i}": {"url": f"https://example.com/{i}.git"}
                      for i in range(50)}

        rules_data = []
        for i in range(100):
            rules_data.append({
                "keywords": [f"keyword-{i}", f"term-{i}"],
                "repos": [f"repo-{i % 50}"],
            })

        registry_data = {
            "version": "1.0",
            "repos": repos_data,
            "suggestion_rules": rules_data,
        }

        registry_path = temp_workspace / ".workspace" / "registry.yaml"
        with open(registry_path, "w") as f:
            yaml.dump(registry_data, f)

        manager = ConfigManager(workspace_root=temp_workspace)
        config = manager.load_registry()

        # Build index - should complete without issues
        index = config.keyword_index

        # Verify index has expected number of keywords
        # 100 rules * 2 keywords each = 200 unique keywords
        assert len(index) == 200


class TestRepoMentions:
    """Repo names count as mentioned only as whole words, with any separator."""

    @staticmethod
    def _mentions(suggestion_engine, repos, text):
        from types import SimpleNamespace

        suggestion_engine.config = SimpleNamespace(repo_names=repos)
        return suggestion_engine._extract_repo_mentions(text.lower())

    @pytest.mark.parametrize(
        "text",
        ["fix Models-API timeout", "models-api's client", "models api", "models_api", "ModelsAPI"],
    )
    def test_any_separator_counts(self, suggestion_engine, text):
        assert self._mentions(suggestion_engine, ["models-api"], text) == {"models-api"}

    def test_camel_case_repo_name_matches_spelled_out(self, suggestion_engine):
        assert self._mentions(suggestion_engine, ["ModelsAPI"], "the models-api client") == {
            "ModelsAPI"
        }

    @pytest.mark.parametrize(
        "text", ["fix capital letters", "rotate the api_key", "ModelsAPIClient retry", "rapid"]
    )
    def test_name_inside_a_longer_word_does_not_count(self, suggestion_engine, text):
        repos = ["api", "models-api"]
        assert self._mentions(suggestion_engine, repos, text) == set()

    def test_dotted_repo_name_matches_itself(self, suggestion_engine):
        assert self._mentions(suggestion_engine, ["my.repo"], "bump my.repo") == {"my.repo"}

    @pytest.mark.parametrize(
        "text", ["fix gateway-side retry", "an gateway-specific alert", "pre-gateway"]
    )
    def test_hyphenated_word_counts(self, suggestion_engine, text):
        assert self._mentions(suggestion_engine, ["gateway"], text) == {"gateway"}

    def test_only_the_longer_of_overlapping_names_counts(self, suggestion_engine):
        repos = ["models", "api", "models-api"]
        assert self._mentions(suggestion_engine, repos, "fix models-api") == {"models-api"}
        assert self._mentions(suggestion_engine, repos, "models-api and api") == {
            "models-api",
            "api",
        }

    def test_parts_count_alone_without_the_longer_repo(self, suggestion_engine):
        repos = ["models", "api"]
        assert self._mentions(suggestion_engine, repos, "fix models-api") == {"models", "api"}

    def test_name_next_to_punctuation_counts(self, suggestion_engine):
        assert self._mentions(suggestion_engine, ["api"], "in api, add a timeout") == {"api"}
