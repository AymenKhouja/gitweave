#!/usr/bin/env python3
"""Quick test for configuration module.

Before running:
1. Create .workspace/registry.yaml with your test repos
2. Run from workspace root: python test_scripts/test_config.py
"""

import sys
from pathlib import Path

# Add gitweave to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from gitweave.core.config import ConfigManager


def test_config():
    """Test configuration loading."""
    print("=" * 60)
    print("Testing Configuration Module")
    print("=" * 60)

    # Initialize config manager
    print("\n1. Finding workspace root...")
    try:
        config_mgr = ConfigManager()
        print(f"   ✓ Workspace root: {config_mgr.workspace_root}")
    except FileNotFoundError as e:
        print(f"   ✗ Error: {e}")
        return False

    # Load registry
    print("\n2. Loading registry.yaml...")
    try:
        config = config_mgr.load_registry()
        print(f"   ✓ Loaded config version: {config.version}")
    except Exception as e:
        print(f"   ✗ Error: {e}")
        return False

    # Display repos
    print(f"\n3. Repositories found ({len(config.repos)}):")
    for name, repo in config.repos.items():
        print(f"   - {name}")
        print(f"     URL: {repo.url}")
        print(f"     Type: {repo.type}")
        print(f"     Primary: {repo.primary}")
        print(f"     Dependencies: {repo.depends_on}")

    # Test primary repos
    print("\n4. Primary repositories:")
    primary = config.primary_repos
    if primary:
        for name in primary:
            print(f"   - {name}")
    else:
        print("   (none)")

    # Test dependency resolution
    print("\n5. Testing dependency resolution:")
    for name in list(config.repos.keys())[:2]:  # Test first 2 repos
        try:
            deps = config.get_dependencies(name)
            print(f"   {name} depends on: {deps if deps else '(none)'}")
        except Exception as e:
            print(f"   {name}: Error - {e}")

    # Test topological sort
    print("\n6. Testing topological sort:")
    try:
        sorted_repos = config.topological_sort(list(config.repos.keys()))
        print(f"   Dependency order: {' -> '.join(sorted_repos)}")
    except Exception as e:
        print(f"   Error: {e}")

    print("\n" + "=" * 60)
    print("Configuration test complete!")
    print("=" * 60)
    return True


if __name__ == "__main__":
    success = test_config()
    sys.exit(0 if success else 1)
