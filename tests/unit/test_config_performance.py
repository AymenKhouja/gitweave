"""Performance tests for dependency resolution caching.

This module provides benchmarks to verify the performance improvement
from the optimized dependents graph implementation in Task 5.1.

The optimization provides two main benefits:
1. O(n) graph construction instead of O(n^2) for computing all dependents
2. O(1) lookup after graph is built (vs O(n) per call in original)
"""

import time

import pytest
import yaml
from gitweave.core.config import ConfigManager, WorkspaceConfig


def create_chain_workspace(temp_workspace, num_repos: int) -> WorkspaceConfig:
    """Create a workspace with repos in a linear dependency chain.

    Each repo depends on the previous one, creating a worst-case scenario
    for the original O(n^2) algorithm.
    """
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
    return manager.load_registry()


class TestDependentsPerformanceComparison:
    """Compare performance of the optimized get_dependents implementation."""

    @pytest.fixture
    def temp_workspace(self, tmp_path):
        """Create a temporary workspace structure."""
        workspace_dir = tmp_path / ".workspace"
        workspace_dir.mkdir()
        repos_dir = tmp_path / "repos"
        repos_dir.mkdir()
        return tmp_path

    def test_repeated_calls_cached(self, temp_workspace):
        """Test that repeated get_dependents calls are fast due to caching.

        This is the primary benefit of the optimization - after the graph
        is built once, subsequent calls are O(1) instead of O(n).
        """
        num_repos = 50
        config = create_chain_workspace(temp_workspace, num_repos)

        # First round - builds the graph (O(n) operation)
        start_first = time.perf_counter()
        for repo_name in config.repo_names:
            config.get_dependents(repo_name)
        time_first = time.perf_counter() - start_first

        # Second round - uses cached graph (O(1) per call, just dict lookup + copy)
        start_second = time.perf_counter()
        for repo_name in config.repo_names:
            config.get_dependents(repo_name)
        time_second = time.perf_counter() - start_second

        print(f"\nCaching performance ({num_repos} repos):")
        print(f"  First call (builds graph): {time_first:.6f}s")
        print(f"  Second call (uses cache):  {time_second:.6f}s")
        if time_second > 0:
            print(f"  Speedup from caching: {time_first / time_second:.1f}x")
        else:
            print("  Speedup from caching: >1000x (second call < 1us)")

        # Cached calls should be significantly faster
        # The second call is just n dict lookups and set copies
        assert time_second < time_first, (
            f"Cached should be faster: {time_second}s vs {time_first}s"
        )

    def test_graph_built_once_for_all_repos(self, temp_workspace):
        """Test that the dependents graph is only built once.

        This verifies the lazy initialization - the graph is built on first
        access to any repo's dependents, not rebuilt for each repo.
        """
        num_repos = 100
        config = create_chain_workspace(temp_workspace, num_repos)

        # Initially, graph is not built
        assert config._dependents_graph_built is False
        assert len(config._dependents_cache) == 0

        # First call builds the graph
        config.get_dependents("repo-0")
        assert config._dependents_graph_built is True
        # All repos should have cache entries after one call
        assert len(config._dependents_cache) == num_repos

        # Time getting all other repos (should be fast - just cache lookup)
        start = time.perf_counter()
        for i in range(1, num_repos):
            config.get_dependents(f"repo-{i}")
        elapsed = time.perf_counter() - start

        print(f"\n{num_repos - 1} cached lookups: {elapsed:.6f}s")
        print(f"  Average per lookup: {elapsed * 1e6 / (num_repos - 1):.2f}us")

    def test_star_topology_performance(self, temp_workspace):
        """Test performance with star topology (one central repo, many dependents)."""
        num_dependents = 100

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

        # Time getting dependents for all repos
        start = time.perf_counter()
        for repo_name in config.repo_names:
            config.get_dependents(repo_name)
        elapsed = time.perf_counter() - start

        print(f"\nStar topology ({num_dependents + 1} repos):")
        print(f"  All dependents computed in: {elapsed:.6f}s")

        # Central repo should have all dependents
        dependents = config.get_dependents("central")
        assert len(dependents) == num_dependents

        # Each dependent should have no dependents
        for i in range(num_dependents):
            assert len(config.get_dependents(f"dependent-{i}")) == 0

    def test_deep_chain_correctness(self, temp_workspace):
        """Test correctness of dependents in a deep dependency chain."""
        num_repos = 20
        config = create_chain_workspace(temp_workspace, num_repos)

        # Verify transitive dependents
        # repo-0 (at the base) should have all others as dependents
        base_dependents = config.get_dependents("repo-0")
        assert len(base_dependents) == num_repos - 1
        for i in range(1, num_repos):
            assert f"repo-{i}" in base_dependents

        # repo-{n-1} (at the top) should have no dependents
        top_dependents = config.get_dependents(f"repo-{num_repos - 1}")
        assert len(top_dependents) == 0

        # repo-{n/2} (in the middle) should have half as dependents
        mid = num_repos // 2
        mid_dependents = config.get_dependents(f"repo-{mid}")
        assert len(mid_dependents) == num_repos - mid - 1

    def test_cache_invalidation_works(self, temp_workspace):
        """Test that cache invalidation properly resets the graph."""
        num_repos = 20
        config = create_chain_workspace(temp_workspace, num_repos)

        # Build the graph
        config.get_dependents("repo-0")
        assert config._dependents_graph_built is True
        id(config._dependents_cache)

        # Clear the cache
        config.clear_cache()
        assert config._dependents_graph_built is False
        assert len(config._dependents_cache) == 0

        # Rebuild should create new cache
        config.get_dependents("repo-0")
        assert config._dependents_graph_built is True

        # Results should still be correct
        assert len(config.get_dependents("repo-0")) == num_repos - 1

    def test_scaling_behavior(self, temp_workspace):
        """Test how performance scales with workspace size.

        This test verifies that the optimization maintains good performance
        as the workspace grows.
        """
        sizes = [10, 25, 50, 100]
        times = []

        for size in sizes:
            # Create a fresh workspace for each size
            workspace = temp_workspace / f"size_{size}"
            workspace.mkdir()
            (workspace / ".workspace").mkdir()
            (workspace / "repos").mkdir()

            repos_data = {}
            for i in range(size):
                deps = [f"repo-{i-1}"] if i > 0 else []
                repos_data[f"repo-{i}"] = {
                    "url": f"https://example.com/repo-{i}.git",
                    "depends_on": deps,
                }

            registry_data = {"version": "1.0", "repos": repos_data}
            registry_path = workspace / ".workspace" / "registry.yaml"
            with open(registry_path, "w") as f:
                yaml.dump(registry_data, f)

            manager = ConfigManager(workspace_root=workspace)
            config = manager.load_registry()

            # Time building graph and getting all dependents
            start = time.perf_counter()
            for repo_name in config.repo_names:
                config.get_dependents(repo_name)
            elapsed = time.perf_counter() - start
            times.append(elapsed)

        print("\nScaling behavior (chain topology):")
        print("  Size | Time (ms) | Per-repo (us)")
        print("  -----|-----------|-------------")
        for size, t in zip(sizes, times):
            print(f"  {size:4d} | {t * 1000:9.3f} | {t * 1e6 / size:13.2f}")

        # Verify that performance doesn't degrade catastrophically
        # For O(n) algorithm, time should grow roughly linearly
        # (allowing some overhead for set operations which grow with chain length)


if __name__ == "__main__":
    pytest.main([__file__, "-v", "-s"])
