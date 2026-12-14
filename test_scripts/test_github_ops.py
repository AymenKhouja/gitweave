#!/usr/bin/env python3
"""Quick test for GitHub operations module.

Before running:
1. Install gh CLI: https://cli.github.com/
2. Authenticate: gh auth login
3. Have at least one repo cloned in repos/
4. Run from workspace root: python test_scripts/test_github_ops.py
"""

import sys
from pathlib import Path

# Add gitweave to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from gitweave.github_ops import GitHubOperations


def test_github_ops():
    """Test GitHub operations."""
    print("=" * 60)
    print("Testing GitHub Operations Module")
    print("=" * 60)

    # Initialize
    workspace_root = Path.cwd()
    print(f"\nWorkspace: {workspace_root}")

    gh_ops = GitHubOperations(workspace_root)

    # Check if gh CLI is installed
    print("\n1. Checking if gh CLI is installed...")
    try:
        gh_ops.check_gh_installed()
        print("   ✓ gh CLI is installed")
    except Exception as e:
        print(f"   ✗ Error: {e}")
        print("\n   Install gh CLI from: https://cli.github.com/")
        return False

    # Check authentication
    print("\n2. Checking gh CLI authentication...")
    try:
        is_authed = gh_ops.check_gh_auth()
        if is_authed:
            print("   ✓ gh CLI is authenticated")
        else:
            print("   ! gh CLI is NOT authenticated")
            print("   Run: gh auth login")
            print("   (Continuing with remaining tests...)")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Find available repos
    repos_dir = workspace_root / "repos"
    print(f"\n3. Looking for repositories in {repos_dir}...")

    if not repos_dir.exists():
        print("   ✗ repos/ directory not found!")
        return False

    available_repos = [d.name for d in repos_dir.iterdir() if d.is_dir() and not d.name.startswith('.')]
    if not available_repos:
        print("   ✗ No repositories found in repos/")
        return False

    print(f"   ✓ Found {len(available_repos)} repo(s): {', '.join(available_repos)}")

    # Test with first repo
    test_repo = available_repos[1]
    print(f"\n4. Testing with repo: {test_repo}")

    # Get current branch
    print("\n5. Getting current branch...")
    try:
        branch = gh_ops.get_current_branch(test_repo)
        print(f"   ✓ Current branch: {branch}")
    except Exception as e:
        print(f"   ✗ Error: {e}")
        branch = None

    # Get default branch
    print("\n6. Getting default branch...")
    try:
        default_branch = gh_ops.get_default_branch(test_repo)
        print(f"   ✓ Default branch: {default_branch}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Check if can create PR
    print("\n7. Checking if can create PR...")
    try:
        can_create, error_msg = gh_ops.can_create_pr(test_repo)
        if can_create:
            print("   ✓ Can create PR on current branch")
        else:
            print(f"   ! Cannot create PR: {error_msg}")
    except Exception as e:
        print(f"   ✗ Error: {e}")

    # Check for existing PR (if we have a branch)
    if branch:
        print(f"\n8. Checking for existing PR on branch '{branch}'...")
        try:
            pr = gh_ops.get_pr_for_branch(test_repo, branch)
            if pr:
                print(f"   ✓ Found PR: #{pr.number} - {pr.title}")
                print(f"   URL: {pr.url}")
                print(f"   State: {pr.state}")
            else:
                print("   ! No PR found for this branch")
        except Exception as e:
            print(f"   ✗ Error: {e}")
        print(f"\n8. Checking for existing PR on branch '{branch}'...")
        try:
            pr = gh_ops.create_pr(
                repo_name=test_repo,
                title="Add polars",
                body="PR that does nothing",
                base="main",
                draft=True
            )
            if pr:
                print(f"   ✓ Created PR: #{pr.number} - {pr.title}")
                print(f"   URL: {pr.url}")
                print(f"   State: {pr.state}")
        except Exception as e:
            print(f"   ✗ Error: {e}")
    print("\n" + "=" * 60)
    print("GitHub operations test complete!")
    print("=" * 60)
    print("\nNote: Some operations require authentication.")
    print("If not authenticated, run: gh auth login")
    return True


if __name__ == "__main__":
    success = test_github_ops()
    sys.exit(0 if success else 1)
